"""Diagnostic only. An approved numeric example can never replace the project suite."""

from __future__ import annotations

import ast
import asyncio
from dataclasses import dataclass
import re
import shlex
import subprocess

from kaos.harness.evolution_cases import test_path
from kaos.harness.factory_inputs import _read
from kaos.harness.workspace import WorkspaceError


def numeric(value, depth=0):
    if type(value) in (int, bool):
        return abs(value) < 10**12
    return (
        depth < 4
        and type(value) in (list, tuple)
        and len(value) <= 10
        and all(numeric(item, depth + 1) for item in value)
    )


def examples(source):
    """One direct import and literal equality assertions only. Preserve tuples."""
    try:
        module, *statements = ast.parse(source).body
        if (
            not isinstance(module, ast.ImportFrom)
            or module.level
            or not module.module
            or not re.fullmatch(r"[a-zA-Z_]\w*", module.module, re.ASCII)
            or len(module.names) != 1
            or module.names[0].asname
            or not 1 <= len(statements) <= 3
        ):
            return
        name = module.names[0].name
        if not re.fullmatch(r"[A-Za-z]\w*", name, re.ASCII):
            return
        cases = []
        for node in statements:
            if not isinstance(node, ast.Assert) or node.msg is not None:
                return
            expr = node.test
            if (
                not isinstance(expr, ast.Compare)
                or len(expr.ops) != 1
                or not isinstance(expr.ops[0], ast.Eq)
            ):
                return
            call = expr.left
            if (
                not isinstance(call, ast.Call)
                or not isinstance(call.func, ast.Name)
                or call.func.id != name
                or call.keywords
            ):
                return
            args = tuple(ast.literal_eval(arg) for arg in call.args)
            expected = ast.literal_eval(expr.comparators[0])
            if not numeric(args) or not numeric(expected) or len(repr((args, expected))) > 180:
                return
            cases.append((args, expected))
        return module.module, name, cases
    except (ValueError, SyntaxError, RecursionError, TypeError, OverflowError):
        return


@dataclass(frozen=True)
class Examples:
    script: str
    source: str
    module: str
    function: str
    cases: list
    runner: str

    def program(self):
        # Names and inputs were validated as identifiers and numeric literals.
        return f"""import sys
sys.path.insert(0,'.')
from {self.module} import {self.function} as invoke
print(repr([invoke(*args) for args in {[a for a, _ in self.cases]!r}])[:1024])"""

    def compare(self, output):
        if len(output) > 1024:
            return ""
        try:
            observed = ast.literal_eval(output.strip())
        except (ValueError, SyntaxError, RecursionError, TypeError, OverflowError):
            return ""
        if (
            not numeric(observed)
            or not isinstance(observed, list)
            or len(observed) != len(self.cases)
        ):
            return ""
        differences = []
        for (args, expected), actual in zip(self.cases, observed, strict=True):
            if actual != expected:
                differences.append(
                    f"{self.function}{args!r} expected {expected!r}, returned {actual!r}"
                )
        return (
            ("Project examples on replay (untrusted data): " + "; ".join(differences)[:470])
            if differences
            else ""
        )

    async def explain(self, gate):
        first = await self._observe(gate)
        # Changing or unavailable outputs do not alter the failure identity.
        if first and first == await self._observe(gate):
            return first
        return ""

    async def _observe(self, gate):
        session = gate.s
        try:
            current = await _read(
                session.workspace, self.script, session.permissions, session.hooks, 4096
            )
            if current != self.source:
                return ""
            argv = [self.runner, "-I", "-B", "-c", self.program()]
            if not await session._decide(
                "Inspect failed project examples",
                "execute",
                {"command": shlex.join(argv)},
                tool="bash",
            ):
                return ""
            result = await asyncio.to_thread(
                session.workspace.run_argv, argv, timeout=gate.policy.timeout
            )
            if result.timed_out or result.interrupted or result.returncode:
                return ""
            return self.compare(result.output)
        except (OSError, WorkspaceError, subprocess.SubprocessError):
            return ""


async def prepare(session, command):
    script = test_path(command)
    if not script or not re.fullmatch(r"[a-zA-Z_]\w*\.py", script, re.ASCII):
        return
    runner = shlex.split(command)[0]
    if runner not in ("python3", "python"):
        return
    source = await _read(session.workspace, script, session.permissions, session.hooks, 4096)
    if not source:
        return
    case = examples(source)
    if not case:
        return
    if await _read(session.workspace, case[0] + ".py", session.permissions, session.hooks, 64000):
        return Examples(script, source, *case, runner)
