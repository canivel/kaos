"""A disproved constant stub is not independent evidence for a planner prediction."""

import ast
import asyncio
import json
import re

from kaos.harness import factory_inputs
from kaos.harness.shared import find_secret
from kaos.harness.workspace import WorkspaceError


def constant(source, case):
    """Only accept an entire module consisting of one literal-return function."""
    from kaos.harness.acceptance_examples import equal

    name = case["call"]
    try:
        if case["file"].endswith(".py"):
            module = ast.parse(source)
            if len(module.body) != 1 or not isinstance(module.body[0], ast.FunctionDef):
                return False
            fn = module.body[0]
            args = fn.args
            if (
                fn.name != name
                or fn.decorator_list
                or fn.returns
                or getattr(fn, "type_params", ())
                or args.defaults
                or args.vararg
                or args.kwonlyargs
                or args.kwarg
                or args.posonlyargs
                or any(a.annotation for a in args.args)
                or len(fn.body) != 1
                or not isinstance(fn.body[0], ast.Return)
            ):
                return False
            count = len(args.args)
            value = ast.literal_eval(fn.body[0].value)
        else:
            match = re.fullmatch(
                r"\s*export\s+function\s+"
                + re.escape(name)
                + r"\s*\(([^()]*)\)\s*\{\s*return[ \t]+([^;\r\n]+?)\s*;?\s*\}\s*;?\s*",
                source,
            )
            if not match:
                return False
            params = [p.strip() for p in match[1].split(",")] if match[1].strip() else []
            if not all(re.fullmatch(r"[a-zA-Z_]\w*", p) for p in params):
                return False
            count = len(params)
            value = json.loads(match[2])
        return count == len(case["args"]) and equal(value, case["expect"])
    except (ValueError, TypeError, SyntaxError, RecursionError, OverflowError):
        return False


def _old_source(ws, snapshot, path):
    key = f"{snapshot}:{path}"
    if int(ws._shadow("cat-file", "-s", key).stdout) > 4096:
        return ""
    return ws._shadow("cat-file", "blob", key).stdout


async def refuted(session, before, after, script, owner, case, checkpoint):
    """Require the same directly imported function to fail a project test before and pass it after."""
    from kaos.harness import acceptance_examples as checks

    ws = session.workspace
    path, name = case["file"], case["call"]
    source = await factory_inputs._read(ws, script, session.permissions, session.hooks, 4096)
    if not source or not await factory_inputs._read(
        ws, path, session.permissions, session.hooks, 32768
    ):
        return False
    try:
        if factory_inputs._imports(script, source, name) != {path}:
            return False
        old = await asyncio.to_thread(_old_source, ws, before, path)
        if not old or find_secret(old) or not constant(old, case):
            return False
        probe = next(
            (
                dict(file=path, call=name, args=args, expect=expected)
                for symbol, args, expected in owner
                if symbol == name
                and len(args) == len(case["args"])
                and not checks.equal(expected, case["expect"])
            ),
            None,
        )
        if not probe:
            return False
        group = [dict(number=1, examples=checks.validate([probe]))]
    except (ValueError, TypeError, SyntaxError, RecursionError, WorkspaceError, OSError):
        return False
    for snap, status in ((before, "failed"), (after, "passed")):
        first = await checks.evaluate(session, snap, group, checkpoint, fingerprint=True)
        if len(first) != 1 or first[0]["status"] != status:
            return False
        if first != await checks.evaluate(session, snap, group, checkpoint, fingerprint=True):
            return False
    return True
