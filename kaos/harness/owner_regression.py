"""Derive bounded replay data from an unchanged, independently run project check."""

from __future__ import annotations

import ast
import re

from kaos.harness import acceptance_examples as examples, factory_inputs as inputs


def _json(value, paths, path=()):
    if isinstance(value, tuple):
        if paths is None:
            raise ValueError("Tuple result needs a typed assertion")
        paths.append(list(path))
    if isinstance(value, (list, tuple)):
        return [_json(x, paths, (*path, i)) for i, x in enumerate(value)]
    if isinstance(value, dict):
        if any(type(k) is not str for k in value):
            raise ValueError("Non-string dictionary key")
        return {k: _json(v, paths, (*path, k)) for k, v in value.items()}
    return value


def _python(source):
    imports = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                if alias.asname or alias.name == "*" or alias.name in imports:
                    raise ValueError("Ambiguous import")
                imports[alias.name] = node.module.replace(".", "/") + ".py"
            continue
        if not isinstance(node, ast.Assert) or any(
            isinstance(t, ast.NamedExpr) for t in ast.walk(node)
        ):
            raise ValueError("Not a direct assertion file")
        expr = node.test
        if not (
            isinstance(expr, ast.Compare) and len(expr.ops) == 1 and isinstance(expr.ops[0], ast.Eq)
        ):
            continue
        call = expr.left
        if not (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and not call.keywords
            and call.args
            and call.func.id in imports
        ):
            continue
        if any(
            not isinstance(
                part, (ast.Constant, ast.Tuple, ast.List, ast.Dict, ast.Load, ast.USub, ast.UnaryOp)
            )
            for item in [*call.args, expr.comparators[0]]
            for part in ast.walk(item)
        ):
            continue
        paths = []
        args = _json([ast.literal_eval(arg) for arg in call.args], paths)
        expected = _json(ast.literal_eval(expr.comparators[0]), None)
        yield dict(file=imports[call.func.id], call=call.func.id, args=args, expect=expected), paths


def _node(name, source):
    # Reject wrappers, commented-out assertions, loose equality and shadowed imports.
    seen = set()
    strict = False
    for statement in re.split(r"[;\n]", source):
        code = statement.strip()
        if not code:
            continue
        if re.fullmatch(r"""import\s+assert\s+from\s+(['"])node:assert(?:/strict)?\1""", code):
            strict = True
            continue
        match = re.fullmatch(
            r"""import\s*\{([\w, ]+)\}\s*from\s*['"]\./[\w./-]+\.[cm]?js['"]""", code
        )
        if match:
            for symbol in match[1].split(","):
                if symbol.strip() in seen:
                    raise ValueError
                seen.add(symbol.strip())
            continue
        if not strict or not re.fullmatch(r"assert\.(?:strictEqual|deepStrictEqual)\(.+\)", code):
            raise ValueError
        for case in inputs._javascript(code):
            if case and case[0] in seen:
                call, args, expect = case
                paths = inputs._imports(name, source, call)
                if len(paths) == 1:
                    yield dict(file=paths.pop(), call=call, args=args, expect=expect), []


def candidates(name, source, changed, *, limit=3):
    found = {}
    try:
        iterator = _python(source) if name.endswith(".py") else _node(name, source)
        for case, paths in iterator:
            if case["file"] not in changed:
                continue
            case = examples.validate([case])[0]
            text = examples.encode(case)
            if len(text) > 512 or "@" in text or inputs.find_secret(text):
                continue
            key = examples._key(case)
            if key in found and found[key] != (case, paths):
                return []
            found[key] = case, paths
        return list(found.values())[:limit]
    except (TypeError, ValueError, SyntaxError, RecursionError, OverflowError):
        return []


async def qualify(session, before, after, run, checkpoint):
    if (
        run["mode"] == "off"
        or not run.get("acceptance")
        or run.get("issue")
        or run.get("qualified_examples")
        or any(r["status"] != "passed" for r in run.get("example_results", []))
    ):
        return
    proof = await witness(session, before, after, run, checkpoint)
    if proof:
        run.update(proof)


async def witness(session, before, after, run, checkpoint):
    """Return independent evidence. Only qualify() may attach it for learning."""
    name = inputs.test_path(run["acceptance"])
    if not name or name in run["files"] or not name.endswith((".py", ".js", ".mjs")):
        return
    source = await inputs._read(session.workspace, name, session.permissions, session.hooks, 4096)
    if not source:
        return
    known = {
        examples._key(c)
        for w in run.get("saved_examples", []) + run["workers"]
        for c in w.get("examples", [])
    }
    novel = [
        (c, p) for c, p in candidates(name, source, run["files"]) if examples._key(c) not in known
    ]
    if not novel or len(known) + len(novel) > 60:
        return
    group = [
        dict(
            number=-i,
            examples=[case],
            tuple_paths=paths,
            preserve_inputs=examples.preserves_inputs(run.get("goal")),
        )
        for i, (case, paths) in enumerate(novel, 1)
    ]
    try:
        examples.preflight(session.workspace, group, session.permissions.rules()["deny"])
    except ValueError:
        return

    async def check(snapshot):
        return await examples.evaluate(session, snapshot, group, checkpoint, fingerprint=True)

    old = await check(before)
    if not any(r["status"] == "failed" and r.get("observed") for r in old) or old != await check(
        before
    ):
        return
    new = await check(after)
    if (
        not new
        or len(new) != len(old)
        or any(r["status"] != "passed" or r.get("reason") for r in new)
        or new != await check(after)
    ):
        return
    proven = [novel[-r["worker"] - 1] for r in old if r["status"] == "failed" and r.get("observed")]
    return dict(
        qualified_examples=[case for case, _ in proven],
        owner_proof=dict(source=name, tuples=[paths for _, paths in proven]),
    )
