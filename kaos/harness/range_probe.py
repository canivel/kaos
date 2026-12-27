"""Check an explicit containment requirement using the project's literal input shape."""

from __future__ import annotations

import ast
import asyncio
from dataclasses import dataclass
import re
import shlex

from kaos.harness import factory_inputs
from kaos.harness.evolution_cases import test_path


@dataclass(frozen=True)
class Bounds:
    function: str
    params: tuple[str, ...]
    lower: int
    upper: int
    collection: int


def extract(request):
    """Require the endpoints, interval output and permission for outside inputs."""
    if not request or len(request) > 12000:
        return None
    found = re.findall(
        r"\b([A-Za-z]\w*)\(([\w, ]{4,160})\) returns? "
        r"[^.\n]{0,80}?\b(?:intervals|ranges|spans|segments)\b[^.\n]{0,100}?"
        r"\b(?:inside|within|contained in)\s+\[\s*(\w+)\s*,\s*(\w+)\s*\)",
        request,
        re.I | re.ASCII,
    )
    if len(found) != 1:
        return None
    fn, raw, lo, hi = found[0]
    params = tuple(p.strip() for p in raw.split(","))
    if (
        not 3 <= len(params) <= 8
        or len(set(params)) != len(params)
        or not all(p.isidentifier() for p in params)
        or lo == hi
        or not {lo, hi} <= set(params)
    ):
        return None
    for sentence in re.split(r"[.\n]", request):
        if not re.search(
            r"\b(?:may|can|allowed to)\b[^.]{0,90}\b(?:outside|beyond)\b", sentence, re.I
        ):
            continue
        if re.search(
            r"\b(?:not|no|never|only|cannot|unless|except|if|nonnegative|positive)\b",
            sentence,
            re.I,
        ):
            continue
        scopes = [
            i
            for i, p in enumerate(params)
            if p not in (lo, hi) and re.search(r"\b" + re.escape(p) + r"\b", sentence, re.I)
        ]
        if len(scopes) == 1:
            return Bounds(fn, params, params.index(lo), params.index(hi), scopes[0])
    return None


def _integer(x):
    return type(x) is int and abs(x) < 10**8


def _pair(x):
    return isinstance(x, (list, tuple)) and len(x) == 2 and all(map(_integer, x))


def variants(rule, args, expected):
    """Vary one list argument. Never guess which precise items should be returned."""
    if len(args) != len(rule.params) or not isinstance(expected, list) or not expected:
        return
    lo, hi = args[rule.lower], args[rule.upper]
    if not _integer(lo) or not _integer(hi) or lo >= hi:
        return
    if not all(_pair(x) and lo <= x[0] < x[1] <= hi for x in expected):
        return
    groups = [i for i, a in enumerate(args) if not _integer(a)]
    if groups != [rule.collection]:
        return
    idx = groups[0]
    rows = args[idx]
    if (
        not isinstance(rows, list)
        or not 1 <= len(rows) <= 8
        or not all(_pair(x) and x[0] < x[1] for x in rows)
    ):
        return
    pair = type(rows[0])
    if any(type(x) is not pair for x in rows):
        return
    width = rows[0][1] - rows[0][0]
    # Keep the pair type and length, use disjoint samples on either side.
    for n in (hi + 1, lo - width - 1):
        copy = list(args)
        copy[idx] = [pair((n, n + width))]
        yield copy


def _examples(name, source, fn):
    if name.endswith(".py"):
        for stmt in ast.parse(source).body:
            if not isinstance(stmt, ast.Assert):
                continue
            expr = stmt.test
            if (
                not isinstance(expr, ast.Compare)
                or len(expr.ops) != 1
                or not isinstance(expr.ops[0], ast.Eq)
            ):
                continue
            call = expr.left
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == fn
                and not call.keywords
            ):
                yield (
                    [ast.literal_eval(a) for a in call.args],
                    ast.literal_eval(expr.comparators[0]),
                )
    else:
        for case in factory_inputs._javascript(source):
            if case and case[0] == fn:
                yield case[1:]


@dataclass(frozen=True)
class Probe:
    module: str
    argv: tuple[str, ...]

    async def check(self, gate):
        session = gate.s
        for attempt in range(2):
            if not await session._decide(
                "Check interval containment",
                "execute",
                {"command": shlex.join(self.argv)},
                tool="bash",
            ):
                gate.blocked = True
                return "Interval check permission denied."
            result = await asyncio.to_thread(
                session.workspace.run_argv, list(self.argv), timeout=gate.policy.timeout
            )
            if (
                result.interrupted
                or result.timed_out
                or result.returncode != 0
                or result.output.strip() not in ("inside", "outside")
            ):
                gate.blocked = True
                return "Interval check was inconclusive. Review the project example."
            if result.output.strip() == "inside":
                if attempt:
                    gate.blocked = True
                    return "Interval check disagreed on replay. Review the project example."
                return ""
        return (
            "An output interval exceeds the requested bounds when the input lies entirely "
            "outside the window. Check both sides and keep the original checks intact."
        )


def derive(rule, script, source, runner):
    try:
        paths = factory_inputs._imports(script, source, rule.function)
        if len(paths) != 1:
            return
        module = paths.pop()
        if not re.fullmatch(r"[a-zA-Z_]\w*\.(?:py|mjs)", module, re.ASCII):
            return
        py = module.endswith(".py")
        if py != script.endswith(".py"):
            return
        for args, expected in _examples(script, source, rule.function):
            inputs = list(variants(rule, args, expected))
            if not inputs:
                continue
            low, high = args[rule.lower], args[rule.upper]
            if py:
                program = f"""import sys
sys.path.insert(0,'.')
from {module[:-3]} import {rule.function} as invoke
rows=[row for args in {inputs!r} for row in invoke(*args)]
print('outside' if any(a<{low} or b>{high} for a,b in rows) else 'inside')"""
                return Probe(module, (runner, "-I", "-B", "-c", program))
            program = f"""import {{ {rule.function} as invoke }} from './{module}';
const rows={inputs!r}.flatMap(args=>invoke(...args));
console.log(rows.some(([a,b])=>a<{low}||b>{high})?'outside':'inside')"""
            return Probe(module, (runner, "--input-type=module", "-e", program))
    except (SyntaxError, ValueError, TypeError, OverflowError, RecursionError):
        return None


async def prepare(session, command, rule):
    script = test_path(command)
    if not script or not re.fullmatch(r"[a-zA-Z_]\w*\.(py|mjs)", script, re.ASCII):
        return
    runner = shlex.split(command)[0]
    if runner not in ("python3", "python", "node"):
        return
    source = await factory_inputs._read(
        session.workspace, script, session.permissions, session.hooks, 4096
    )
    if not source:
        return
    probe = derive(rule, script, source, runner)
    if probe and await factory_inputs._read(
        session.workspace, probe.module, session.permissions, session.hooks, 64000
    ):
        return probe
