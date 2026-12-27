"""Standalone legacy observation probe, run only in the approved workspace."""

import math
import sys
from collections import Counter
from pathlib import Path


def snapshot(value, budget, depth=0):
    budget[0] -= 1
    if budget[0] < 0 or depth > 8:
        raise ValueError
    if type(value) in (bool, int, type(None)):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    if type(value) is str and len(value) <= 512:
        return value
    if type(value) is list:
        return [snapshot(item, budget, depth + 1) for item in value]
    if (
        type(value) is dict
        and len(value) <= budget[0]
        and all(type(k) is str and len(k) <= 128 for k in value)
    ):
        return {k: snapshot(v, budget, depth + 1) for k, v in value.items()}
    raise ValueError


def capture(script, locations=None):
    path = Path(script).resolve()
    records = {}
    counts = Counter()

    def observe(frame, event, value):
        if event != "return" or not frame.f_back or frame.f_back.f_code.co_filename != str(path):
            return
        code = frame.f_code
        if code.co_name.startswith(("_", "<")) or code.co_flags & 0x2A0:
            return
        source = Path(code.co_filename)
        if not source.is_absolute() or not source.is_relative_to(path.parent) or source == path:
            return
        key = f"{frame.f_back.f_lineno}:{source.relative_to(path.parent)}:{code.co_qualname}"
        counts[key] += 1
        if len(records) >= 128:
            return
        try:
            identity = f"{key}:{counts[key]}"
            records[identity] = snapshot(value, [128])
            if locations is not None:
                locations[identity] = code.co_firstlineno
        except ValueError:
            pass

    old = sys.getprofile()
    try:
        sys.setprofile(observe)
        exec(
            compile(path.read_bytes(), str(path), "exec"),
            {"__name__": "__main__", "__file__": str(path)},
        )
    finally:
        sys.setprofile(old)
    return records


def same(before, after, *, additive=False):
    if type(before) is not type(after):
        return False
    if type(before) is list:
        return len(before) == len(after) and all(
            same(x, y, additive=additive) for x, y in zip(before, after)
        )
    if type(before) is dict:
        return (additive or len(before) == len(after)) and all(
            k in after and same(v, after[k], additive=additive) for k, v in before.items()
        )
    return before == after


def drift(first, repeat, current):
    """Report only previously stable outcomes. Additive fields are allowed."""
    return [
        k
        for k, v in first.items()
        if k in repeat
        and same(v, repeat[k])
        and (k not in current or not same(v, current[k], additive=True))
    ]


def fingerprints(records):
    """Keep dictionary additions compatible without returning values or keys."""
    from hashlib import sha256
    import json

    def digest(value):
        return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:32]

    def leaves(value, path):
        if type(value) is dict:
            yield digest(path) + ":dict"
            for key, item in value.items():
                yield from leaves(item, path + [key])
        elif type(value) is list:
            yield digest(path) + ":list:" + str(len(value))
            for i, item in enumerate(value):
                yield from leaves(item, path + [i])
        else:
            yield digest([path, type(value).__name__, value])

    return {k: sorted(leaves(v, [])) for k, v in records.items()}


def structured(records, targets):
    """Decode only explicitly declared JSON object returns. Reject ambiguous keys."""
    import json

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate key")
        return obj

    for key, value in records.items():
        _, source, symbol, _ = key.split(":")
        if f"{source.removesuffix('.py')}.{symbol}" in targets:
            if type(value) is not str:
                raise ValueError("Expected serialized JSON")
            obj = json.loads(value, object_pairs_hook=unique)
            if type(obj) is not dict:
                raise ValueError("Expected JSON object")
            records[key] = snapshot(obj, [128])
    return records


def execute(
    script, cases, expected_script=None, probes=(), files=(), baseline=False, json_returns=()
):
    import contextlib
    import hashlib
    import importlib
    import os

    sys.path.insert(0, os.getcwd())
    output = {}
    with (
        open(os.devnull, "w") as sink,
        contextlib.redirect_stdout(sink),
        contextlib.redirect_stderr(sink),
    ):
        output["duplicates"] = duplicates(files)
        if script:
            if Path(script).is_symlink():
                raise ValueError("Expected local compatibility script")
            output["script"] = hashlib.sha256(Path(script).read_bytes()).hexdigest()
            if expected_script and output["script"] != expected_script:
                return output
            output["observations"] = fingerprints(
                structured(capture(script, output.setdefault("locations", {})), json_returns)
            )
        failed = []
        for index, (module, name, arg, expected) in enumerate(cases):
            try:
                local = Path(module + ".py")
                if local.is_symlink() or not local.is_file():
                    raise ValueError("Expected local module")
                target = importlib.import_module(module)
                if Path(target.__file__).resolve() != local.resolve():
                    raise ValueError("Unexpected module origin")
                actual = getattr(target, name)(arg)
                if same(expected, actual):
                    continue
            except Exception:
                pass
            failed.append(index)
        output["failed"] = failed
        output["states"] = [state_trace(probe, baseline) for probe in probes]
    return output


def duplicates(files):
    """Report direct definitions only, in the namespace that owns each name."""
    import ast

    findings = {}

    def scan(body, scope):
        names = {}
        for node in body:
            if isinstance(node, ast.ClassDef):
                scan(node.body, scope + node.name + ".")
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.decorator_list:
                continue
            names.setdefault(node.name, []).append(node.lineno)
        for name, lines in names.items():
            if len(lines) > 1:
                findings[scope + name] = lines

    for file in files:
        path = Path(file)
        if path.is_symlink():
            raise ValueError("Expected local Python source")
        if path.is_file():
            scan(ast.parse(path.read_bytes()).body, file + ":")
    return findings


def state_trace(probe, baseline):
    """Exercise only declared calls. Freeze observations before the next mutation."""
    import copy
    import importlib

    def load(name):
        module, fn = name.split(".")
        local = Path(module + ".py")
        if local.is_symlink() or not local.is_file():
            raise ValueError
        obj = importlib.import_module(module)
        if Path(obj.__file__).resolve() != local.resolve():
            raise ValueError
        return getattr(obj, fn)

    import json

    factory = load(probe["factory"])
    state = factory()

    def call(step):
        name, args = step[:2]
        args = copy.deepcopy(args)
        if "." in name:
            return load(name)(state, *args)
        return getattr(state, name)(*args)

    def observe():
        return fingerprints(
            {str(i): snapshot(call(q), [128]) for i, q in enumerate(probe["queries"])}
        )

    for step in probe["setup"]:
        if not same(step[2], snapshot(call(step), [128])):
            raise ValueError
    before = observe()
    issues = []
    fresh = state
    expected_views = {}

    def encode(value):
        return json.dumps(value, sort_keys=True, allow_nan=False)

    def verify(index, restored):
        prefix = "legacy " if restored else ""
        for j, (name, args, expected) in enumerate(probe.get("membership", ())):
            try:
                result = snapshot(call((name, args)), [128])
                if type(result) is list and Counter(map(encode, result)) == Counter(
                    map(encode, expected)
                ):
                    continue
                issue = "membership mismatch (check missing, extra or repeated members)"
            except Exception:
                issue = "membership query failed"
            sources = probe.get("membership_sources", ())
            if j < len(sources):
                operation, pos = sources[j]
                issue = f"must include all {len(expected)} members from argument {pos + 1} of successful {operation} calls in setup, including before any changes ({issue})"
            issues.append([index, prefix + name + " " + issue])
        for j, query in enumerate(probe.get("equivalent", ())):
            try:
                value = encode(snapshot(call(query), [128]))
                if not restored:
                    expected_views[index, j] = value
                elif value != expected_views.get((index, j)):
                    issues.append([index, "legacy " + query[0] + " differs from fresh state"])
            except Exception:
                issues.append([index, prefix + query[0] + " query failed"])

    for restored in [False, True] if probe.get("legacy") else [False]:
        prefix = "legacy " if restored else ""
        if restored:
            name, fixture = probe["legacy"]
            try:
                state = getattr(factory, name)(copy.deepcopy(fixture))
                if observe() != before:
                    issues.append([-1, "legacy initial observations differ"])
            except Exception:
                issues.append([-1, "legacy restore failed"])
                break
        else:
            state = fresh
        if baseline:
            if issues:
                raise ValueError("Invalid legacy fixture")
            continue
        verify(-1, restored)
        for i, step in enumerate(probe["steps"]):
            try:
                actual = snapshot(call(step), [128])
                if not same(step[2], actual):
                    issues.append([i, prefix + "return"])
                for key, value in observe().items():
                    if value != before[key]:
                        issues.append(
                            [
                                i,
                                int(key)
                                if not restored
                                else "legacy " + probe["queries"][int(key)][0] + " changed",
                            ]
                        )
            except Exception:
                issues.append([i, prefix + "exception"])
                break
            verify(i, restored)
    return {"before": before, "issues": issues[:32]}
