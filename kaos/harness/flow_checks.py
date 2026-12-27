"""Replay independent, project-owned state traces across a Factory dependency graph."""

from __future__ import annotations

import ast
import asyncio
import re
import shlex
from dataclasses import dataclass, field

from kaos.harness import factory_inputs, factory_review, neutral_changes, regression
from kaos.harness.workspace import WorkspaceError

_SCRIPT = ".kaos_flow.py"
_ISOLATED = re.compile(
    r"(?:(?:independent |different |separate |each )?(?:instances?|sessions?|accounts?|stores?|"
    r"workspaces?|tenants?) (?:must (?:remain|be|stay)|are|is|remain|stay) (?:fully )?isolated|"
    r"(?:isolate|keep) (?:each |all )?(?:instances|sessions|accounts|tenants|workspaces)"
    r"(?: isolated| separate| independent)?)"
)
_READ_ONLY = re.compile(r"(?:queries|reads|query operations) (?:are|must be) read[- ]only")


def requirements(goal):
    sentences = re.split(r"[.!?\n]+", re.sub(r"[ \t]+", " ", goal.casefold()))
    if any(
        re.search(r"\b(?:unless|except|sometimes|not isolated|shared across|may share)\b", s)
        for s in sentences
    ):
        return False, False
    return tuple(
        any(pattern.fullmatch(s.strip()) for s in sentences) for pattern in (_ISOLATED, _READ_ONLY)
    )


@dataclass
class Trace:
    start: tuple
    changes: list = field(default_factory=list)
    check: tuple | None = None

    def operations(self):
        return (self.start, *self.changes, self.check[0])


def literal(node):
    if not all(
        isinstance(
            n, (ast.Constant, ast.Dict, ast.Tuple, ast.List, ast.UnaryOp, ast.USub, ast.Load)
        )
        for n in ast.walk(node)
    ):
        raise ValueError
    if any(
        isinstance(n, ast.Constant) and type(n.value) not in (str, int, bool, type(None))
        for n in ast.walk(node)
    ):
        raise ValueError
    return ast.literal_eval(node)


def parse(source):
    """Require the complete script to be independent literal traces, without setup or control flow."""
    tree = ast.parse(source)
    if len(tree.body) > 80 or sum(1 for _ in ast.walk(tree)) > 1000:
        raise ValueError
    names, traces = {}, {}

    def operation(node, with_state=True):
        if (
            not isinstance(node, ast.Call)
            or not isinstance(node.func, ast.Name)
            or node.func.id not in names
            or node.keywords
        ):
            raise ValueError
        args = node.args
        state = None
        if with_state:
            if not args or not isinstance(args[0], ast.Name):
                raise ValueError
            state = traces[args[0].id]
            if state.check:
                raise ValueError
            args = args[1:]
        return state, (*names[node.func.id], tuple(map(literal, args)))

    for line in tree.body:
        if isinstance(line, ast.ImportFrom) and not traces and line.module and not line.level:
            for item in line.names:
                name = item.asname or item.name
                if name in names or item.name.startswith("_") or not item.name.isidentifier():
                    raise ValueError
                names[name] = (line.module, item.name)
        elif (
            isinstance(line, ast.Assign)
            and len(line.targets) == 1
            and isinstance(line.targets[0], ast.Name)
        ):
            name = line.targets[0].id
            if name in names or name in traces or len(traces) >= 8:
                raise ValueError
            traces[name] = Trace(operation(line.value, False)[1])
        elif isinstance(line, ast.Expr):
            state, call = operation(line.value)
            state.changes.append(call)
        elif (
            isinstance(line, ast.Assert)
            and line.msg is None
            and isinstance(line.test, ast.Compare)
            and len(line.test.ops) == 1
            and isinstance(line.test.ops[0], ast.Eq)
        ):
            state, call = operation(line.test.left)
            state.check = (call, literal(line.test.comparators[0]))
        else:
            raise ValueError
    return list(traces.values())


def plan(source, workers):
    try:
        traces = parse(source)
        if len(traces) < 2 or any(not t.check or not t.changes for t in traces):
            return
        paths = {}
        for w in workers:
            for path in w["files"]:
                if path in paths:
                    return
                paths[path] = w["number"]
        touched = set()
        for t in traces:
            if t.start[:2] != traces[0].start[:2] or t.check[0][:2] != traces[0].check[0][:2]:
                return
            files = {module.replace(".", "/") + ".py" for module, _, _ in t.operations()}
            owners = {paths[path] for path in files}
            if len(owners) < 2 or not any(
                w["number"] in owners and owners <= {w["number"], *w["inputs"]} for w in workers
            ):
                return
            touched.update(files)
        if all(t.check == traces[0].check for t in traces):
            return
        return traces, sorted(touched)
    except (KeyError, SyntaxError, ValueError, TypeError, RecursionError, OverflowError):
        return


# Only passed to the offline runner. Data is reconstructed by repr of bounded built-in literals.
# Keep original call order within each trace and preserve the owner's Python equality semantics.
_RUNNER = r"""
import importlib

def invoke(operation, *state):
    module, name, args = operation
    return getattr(importlib.import_module(module), name)(*state, *args)

def snapshot(x, budget, depth=0):
    budget[0] -= 1
    if depth > 24 or budget[0] < 0:
        raise ValueError
    if type(x) in (int, str, bool, float, type(None)):
        return type(x), x
    if type(x) in (list, tuple):
        return type(x), tuple(snapshot(i, budget, depth+1) for i in x)
    if type(x) is dict:
        return tuple((snapshot(k, budget, depth+1),snapshot(v, budget, depth+1)) for k,v in x.items())
    raise ValueError

def verify():
    states = [invoke(t[0]) for t in traces]
    for turn in range(max(len(t[1]) for t in traces)):
        for state, (_, changes, _) in zip(states, traces):
            if turn < len(changes):
                invoke(changes[turn], state)
    for index, (state, (_, _, (query, expected))) in enumerate(zip(states, traces), 1):
        before = snapshot(state, [10000]) if readonly else None
        result = invoke(query, state)
        if readonly and before != snapshot(state, [10000]):
            return f"mutation {index}"
        if not result == expected:
            return f"mismatch {index}"
    for index, (state, (_, _, (query, expected)), extras) in enumerate(zip(states, traces, neutral), 1):
        for op in extras:
            invoke(op, state)
            before = snapshot(state, [10000])
            if not invoke(query, state) == expected:
                return f"neutral {index}"
            if before != snapshot(state, [10000]):
                return f"mutation {index}"
    return "passed"

print("kaos-flow", verify())
"""


async def verify(session, run, snapshot, checkpoint):
    workers = run["workers"]
    if not any(w.get("inputs") for w in workers) or session.hooks or factory_review.skipped(run):
        return
    isolated, readonly = requirements(run["goal"])
    if not isolated or not any(
        g["worker"] == 0 and g["passed"] and g["exit"] == 0 for g in run.get("gates", [])
    ):
        return
    command = run["acceptance"]
    name = factory_inputs.test_path(command)
    if (
        not name
        or "/" in name
        or not name.endswith(".py")
        or name in run["files"]
        or not re.fullmatch(r"python(?:3(?:\.\d+)?)?", shlex.split(command)[0])
    ):
        return
    source = await factory_inputs._read(
        session.workspace, name, session.permissions, session.hooks, 16384
    )
    selected = source and plan(source, workers)
    if not selected:
        return
    traces, files = selected
    entry = dict(
        relation="Independent instances",
        file=traces[0].check[0][0].replace(".", "/") + ".py",
        workers=sorted(w["number"] for w in workers if set(w["files"]).intersection(files)),
        files=files,
        traces=len(traces),
        read_only=readonly,
        status="unverified",
    )
    run.setdefault("state_checks", []).append(entry)
    data = [(t.start, t.changes, t.check) for t in traces]
    neutral = neutral_changes.probes(run["goal"], traces) if readonly else []
    if any(neutral):
        entry["neutral_checks"] = sum(map(len, neutral))
    script = f"traces = {data!r}\nreadonly = {readonly!r}\nneutral = {neutral!r}\n" + _RUNNER
    argv = shlex.split(command)[:-1]
    if "-B" not in argv:
        argv.append("-B")
    command = " ".join([*argv, _SCRIPT])
    checkpoint()
    if await regression._permit(session, command, "Check isolation across dependent assignments"):
        checkpoint()
        try:
            result = await asyncio.to_thread(
                regression._run,
                session.workspace,
                snapshot,
                command,
                overlay=(_SCRIPT, script.encode()),
            )
            checkpoint()
            if result.returncode == 0:
                value = result.output.strip().rpartition("\n")[2]
                if value == "kaos-flow passed":
                    entry["status"] = "passed"
                    return
                failure = re.fullmatch(r"kaos-flow (mutation|mismatch|neutral) ([1-8])", value)
                if failure and int(failure[2]) <= len(traces):
                    entry.update(
                        status="failed",
                        scenario=int(failure[2]),
                        reason=(
                            "A read-only query changed state."
                            if failure[1] == "mutation"
                            else "An operation required to have no effect changed the result."
                            if failure[1] == "neutral"
                            else "Interleaving independent instances changed an expected result."
                        ),
                    )
        except (OSError, WorkspaceError):
            pass
    entry.setdefault(
        "reason", "Could not confirm isolation. Check permissions and the test environment."
    )
    raise ValueError(entry["reason"])
