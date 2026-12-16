"""Conservative, source-free identity for a local, independent owner case.

A working project can use any test command. Only unambiguous cases can
qualify an automatic repair. The specialist's language is independent of
the runner the owner uses for acceptance.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import shlex

from kaos.harness import call_sites, checks, regression


def _tokens(text, suffix):
    from pygments.token import Comment, Error

    tokens = []
    lexer = call_sites._lexers()[suffix](stripnl=False, ensurenl=True)
    for kind, value in lexer.get_tokens(text):
        if kind in Error:
            raise ValueError("Unrecognized syntax")
        if kind not in Comment and value.strip():
            tokens.append(value)
    return tokens


def structural(path, text):
    """Comment and formatting changes cannot create new independent deliveries."""
    if text is None:
        return "absent"
    suffix = Path(path).suffix
    try:
        if suffix == ".py":
            text = ast.dump(ast.parse(text))
        elif suffix in call_sites.SUFFIXES:
            text = json.dumps(_tokens(text, suffix))
    except (SyntaxError, ValueError, RecursionError):
        pass
    return regression.digest(text.encode())


def _inputs(text, suffix):
    """Only literal inputs to one asserted function, excluding expected values."""
    if suffix == ".py":
        tree = ast.parse(text)
        assertions = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
        if len(assertions) != 1 or assertions[0] not in tree.body:
            return None
        test = assertions[0].test
        call = test.left if isinstance(test, ast.Compare) else test
        if not isinstance(call, ast.Call) or not call.args or call.keywords:
            return None
        return [ast.literal_eval(arg) for arg in call.args]
    # Recognize a direct call inside assert()/assert.equal()/expect().
    # Dynamic expressions or nested calls are deliberately unsupported.
    tokens = _tokens(text, suffix)
    markers = [
        i
        for i, t in enumerate(tokens)
        if t in ("assert", "expect") and tokens[i + 1 : i + 2] in (["."], ["("])
    ]
    if len(markers) != 1:
        return None
    tail = "".join(tokens[markers[0] :])
    match = re.match(
        r"(?:assert(?:\.(?:deepStrictEqual|strictEqual|equal|deepEqual))?|expect)\((?:\w+\.)*\w+\(([^()]{1,1024})\)",
        tail,
    )
    if not match:
        return None
    return json.loads("[" + match[1] + "]")


def case_id(path, text):
    if not text or len(text) > 64000:
        return None
    try:
        inputs = _inputs(text, Path(path).suffix)
        if inputs:
            return regression.digest(json.dumps(inputs, sort_keys=True, allow_nan=False).encode())
    except (ValueError, TypeError, SyntaxError, RecursionError, OverflowError, KeyError):
        pass
    return None


def test_path(command):
    """Find a single named project script without evaluating a command."""
    try:
        parts = shlex.split(command)
    except ValueError:
        return None
    paths = [p for p in parts if Path(p).suffix in call_sites.SUFFIXES | {".py"}]
    if len(paths) != 1 or not re.fullmatch(r"[\w./-]+", paths[0]):
        return None
    path = Path(paths[0])
    # A rooted Windows path without a drive is still outside the project.
    if path.anchor or ".." in path.parts or path.name.startswith("-"):
        return None
    # The command must invoke this script directly. A path passed to an
    # unrelated wrapper or inline expression is not evidence of a test run.
    if parts[-1] != paths[0]:
        return None
    runner = Path(parts[0]).name.removesuffix(".exe").lower()
    options = parts[1:-1]
    if len(parts) == 1:
        return path.as_posix()
    if path.suffix == ".py":
        direct = re.fullmatch(r"(?:python|pypy)(?:[23](?:\.\d+)?)?", runner)
        if not direct or any(opt not in {"-B", "-E", "-s", "-S", "-u"} for opt in options):
            return None
    elif runner in {"node", "nodejs", "bun", "tsx", "ts-node", "deno"}:
        if path.suffix not in {".js", ".ts", ".mjs", ".cjs", ".jsx", ".tsx"}:
            return None
        if options not in ([], ["--test"], ["test"], ["run"]):
            return None
        if options in (["test"], ["run"]) and runner not in {"deno", "bun"}:
            return None
    elif runner == "go":
        if options not in (["run"], ["test"]) or path.suffix != ".go":
            return None
    elif options or path.suffix != {
        "dart": ".dart",
        "swift": ".swift",
        "java": ".java",
        "ruby": ".rb",
        "kotlin": ".kt",
    }.get(runner):
        return None
    return path.as_posix()


def seal(run, ws, base, rules):
    """Commit the proposal before any worker supplies code or receives feedback."""
    from kaos.harness.evolution_repair import rewrite, signature
    from kaos.harness.factory import _existing_file, _permissions
    from kaos.harness.permissions import denied

    if "evolution_revision" not in run or run.get("recheck_of"):
        return
    permissions = _permissions(ws).rules()["deny"]
    for worker in run["workers"]:
        if worker.get("evolution") not in ("review", "auto") or "prediction" in worker:
            continue
        approved = worker.pop("repair", None)
        path = worker["outputs"][0]
        owner = test_path(worker.get("acceptance") or run["acceptance"])
        if (
            not owner
            or owner == path
            or not all(
                _existing_file(ws.root, name) and not denied("read", name, permissions)
                for name in (path, owner)
            )
        ):
            continue
        try:
            original = checks._source(ws, path, base)
            if not original or len(original) > 12000:
                continue
            # The prediction mechanism sees only the original implementation
            # and local checks. Owner data is fingerprinted separately.
            predictions = {}
            for rule, entry in rules:
                if entry["status"] == "active" and (draft := rewrite(rule, path, original)):
                    predictions[signature(rule)] = regression.digest(draft.encode())
            test = checks._source(ws, owner, base)
            if case := case_id(owner, test):
                worker["prediction"] = dict(
                    case=case,
                    test=regression.digest(test.encode()),
                    drafts=predictions,
                    evaluator=evaluator(owner, test),
                )
                if (
                    approved
                    and worker["prediction"]["evaluator"]
                    and worker["prediction"]["evaluator"] == worker.get("repair_evaluator")
                ):
                    worker["repair"] = approved
        except (OSError, ValueError, RecursionError):
            continue


def verify(worker, run, ws, after, lesson, corrected):
    record = worker.get("prediction")
    if not record:
        return {}
    path = test_path(worker.get("acceptance") or run["acceptance"])
    if not path:
        return {}
    try:
        source = checks._source(ws, path, after)
        if not source or regression.digest(source.encode()) != record["test"]:
            return {}
    except (ValueError, OSError):
        return {}
    return dict(
        case=record["case"],
        evaluator=record.get("evaluator"),
        predicted=record["drafts"].get(lesson) == regression.digest(corrected.encode()),
    )


def evaluator(path, text):
    """Changing an evaluator's logic invalidates any earlier repair approval."""
    try:
        if path.endswith(".py"):
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Assert):
                    for part in ast.walk(node.test):
                        if isinstance(part, ast.Constant):
                            part.value = type(part.value).__name__
            normalized = ast.dump(tree)
        else:
            tokens = _tokens(text, Path(path).suffix)
            normalized = json.dumps(["#" if t.isnumeric() else t for t in tokens])
    except (KeyError, ValueError, RecursionError, SyntaxError):
        return None
    return regression.digest(normalized.encode())


def approval(state, item):
    """Bind manual promotion to this evidence, specialist and policy revision."""
    return regression.digest(
        json.dumps(
            [
                state["revision"],
                item["id"],
                item["latest"],
                item["candidate"],
                item["confirmations"],
                item["evaluator"],
            ]
        ).encode()
    )


def unchanged(service, cwd, item):
    from kaos.harness.factory import KEY
    from kaos.harness.permissions import denied, Permissions
    from kaos.harness.workspace import scope_key

    run = service.afs.get_state_or(item["latest"], KEY, {})
    worker = next(
        (w for w in run.get("workers", []) if w.get("evaluation", {}).get("key") == item["id"]), {}
    )
    path = test_path(worker.get("acceptance") or run.get("acceptance", ""))
    if not path:
        return False
    root = Path(cwd).resolve()
    permissions = Permissions("auto")
    permissions.bind(scope_key(root))
    if denied("read", path, permissions.rules()["deny"]):
        return False
    current = regression._read(root, path)
    return bool(current and regression.digest(current) == worker.get("prediction", {}).get("test"))
