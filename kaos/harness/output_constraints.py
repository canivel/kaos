"""Refute impossible predictions using output relations, never new answer keys.

A relation has three outcomes: satisfied, contradicted or outside its domain.
It must hold on every independently witnessed owner call and on the patch,
and specifically contradict each disputed prediction. No automatic acceptance.
"""

from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path

from kaos.harness import acceptance_examples as checks, factory_inputs, state_contracts


def _ints(xs):
    return isinstance(xs, list) and all(type(x) is int for x in xs)


def _groups(args, result):
    xs, cap = args
    if not (
        _ints(xs)
        and xs
        and type(cap) is int
        and min(*xs, cap) >= 0
        and isinstance(result, list)
        and all(_ints(g) and g for g in result)
    ):
        return None
    # Conservation, capacity and maximality of each prefix. An overweight
    # singleton cannot be combined, including with an adjacent zero.
    return (
        [x for g in result for x in g] == xs
        and all(len(g) == 1 or sum(g) <= cap for g in result)
        and all(sum(g) + h[0] > cap for g, h in zip(result, result[1:]))
    )


def _ordering(args, result, descending, base):
    xs = args[0]
    if not (_ints(xs) and xs and _ints(result) and len(result) == len(xs)):
        return None
    # Check the order relation, not one particular indexing algorithm.
    return min(result) == base and all(
        (a > b if descending else a < b) == (i < j)
        for a, i in zip(xs, result)
        for b, j in zip(xs, result)
    )


def _debit(args, result):
    initial, events = args
    if not (
        state_contracts._amounts(initial)
        and isinstance(events, list)
        and events
        and all(state_contracts._amounts(e) and e.keys() <= initial.keys() for e in events)
        and state_contracts._amounts(result)
    ):
        return None
    totals = {k: sum(e.get(k, 0) for e in events) for k in initial}
    if any(totals[k] > n for k, n in initial.items()):
        return None
    return result.keys() == initial.keys() and all(
        result[k] + totals[k] == v for k, v in initial.items()
    )


def ambiguous(rule):
    return re.search(
        r"\b(?:unless|except|instead|override|special case|discount|rounding|approximately|"
        r"(?:not|never|don.t|without) (?:skip|ignore|omit|exclude|excluding|count|discard|sort|remove|deduplicate)\w*|"
        r"include weekends|one.based index|1.based index)\b",
        rule,
    )


def relations(rule, params):
    """Bind explicit relationships to positional inputs, independent of export names."""
    if ambiguous(rule):
        return
    for i, name in enumerate(params):
        if re.search(
            r"\b(?:excluding|exclude|omit|never include) (?:the )?" + re.escape(name) + r"\b", rule
        ):

            def excludes(a, r, i=i):
                if isinstance(r, list) and r and type(a[i]) in (int, str):
                    return not any(checks.equal(v, a[i]) for v in r)

            yield "Excluded argument appears in the output", excludes

    if re.search(r"\boriginal (?:index|position)\b", rule) and re.search(
        r"\b(?:ignore|skip|exclude) (?:none|null)\b", rule
    ):

        def selected(a, r):
            arrays = [x for x in a if isinstance(x, list)]
            if (
                len(arrays) == 1
                and type(r) is int
                and arrays[0]
                and not re.search("one.based|1.based", rule)
            ):
                return 0 <= r < len(arrays[0]) and arrays[0][r] is not None

        yield "Index points outside the eligible input", selected

    if len(params) == 1 and "rank" in rule and "input order" in rule:
        order = re.search(
            r"\b(highest|largest|smallest|lowest) (?:\w+ )?ranks? (?:is )?([01])\b", rule
        )
        if order:
            yield (
                "Ranks violate the requested order",
                lambda a, r: _ordering(a, r, order[1] in ("highest", "largest"), int(order[2])),
            )

    if len(params) == 2:
        if (
            "greed" in rule
            and "in order" in rule
            and "exceed" in rule
            and re.search(r"\b(?:group|fill|pack|batch|partition)\w*", rule)
            and not re.search(
                r"\b(?:sort|reorder|split|overhead|maximum count|at most \d+ items)\b", rule
            )
        ):
            yield "Groups violate order, capacity or the greedy boundary", _groups
        if state_contracts.resources(rule):
            yield "Quantities are not conserved", _debit

    if len(params) != 3:
        return
    # A lattice result must lie in one period of the bound and on the grid.
    for i, x in enumerate(params):
        after = re.search(
            r"\b(?:earliest|first|smallest|least)\b[^.]{0,65}\b(?:at or after|no earlier than|at least) (?:integer )?"
            + re.escape(x)
            + r"\b",
            rule,
        )
        if not after:
            continue
        for j, origin in enumerate(params):
            step = 3 - i - j
            if j == i or not re.search(
                r"\b"
                + re.escape(origin)
                + r"\s*\+\s*(\w+)\s*\*\s*"
                + re.escape(params[step])
                + r"\b",
                rule,
            ):
                continue
            if not re.search(
                r"\b(?:any integer|all integers|negative (?:indices|multipliers))\b", rule
            ):
                continue

            def lattice(a, r, i=i, j=j, step=step):
                if _ints(a) and type(r) is int and a[step] > 0:
                    return a[i] <= r < a[i] + a[step] and (r - a[j]) % a[step] == 0

            yield "Result is outside the first permitted interval or off the grid", lattice

    # Validate a count on the open interval (start, result], without
    # searching for an answer. Refuse ambiguous day origins and negative counts.
    day = re.search(
        r"\bday (?:0|zero) (?:is )?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        rule,
    )
    if (
        day
        and re.search(r"\b(?:skip|exclude|ignore) weekends\b", rule)
        and re.search(r"\b(?:count|add|advance)\b[^.]{0,75}\bafter\b", rule)
        and re.search(r"\b(?:holidays|closed dates|blackout dates|closures)\b", rule)
    ):
        shift = "monday tuesday wednesday thursday friday saturday sunday".split().index(day[1])

        def calendar(a, r):
            start, n, blocked = a
            if not (_ints([start, n, r]) and _ints(blocked) and n > 0 and 0 <= r - start <= 3660):
                return None
            blocked = set(blocked)

            def open_day(x):
                return (x + shift) % 7 < 5 and x not in blocked

            return open_day(r) and sum(open_day(v) for v in range(start + 1, r + 1)) == n

        yield "The number of eligible days does not match the requested count", calendar


def signature(goal, case):
    matches = re.findall(r"\b" + re.escape(case["call"]) + r"\(\s*([a-zA-Z_][\w, ]*)\)", goal)
    if len(matches) != 1:
        return
    names = [s.strip().lower() for s in matches[0].split(",")]
    if (
        len(names) == len(case["args"])
        and all(s.isidentifier() for s in names)
        and len(set(names)) == len(names)
    ):
        return names


def contradicts(predicate, owner, cases, actual):
    return (
        bool(owner)
        and bool(cases)
        and len(cases) == len(actual)
        and all(predicate(c["args"], c["expect"]) is True for c in owner)
        and all(
            predicate(c["args"], c["expect"]) is False and predicate(c["args"], r) is True
            for c, r in zip(cases, actual, strict=True)
        )
    )


async def _projection(session, snapshot, rule, owner, cases, checkpoint):
    """Use the project's own unchanged key function as an independent witness."""
    match = re.search(
        r"\b(?:matching|equal to) \w+ (?:under|using|via) (?:the )?(?:existing )?(\w+)\b", rule
    )
    if not (
        match
        and "original order" in rule
        and re.search(r"\b(?:without|omit|remove|excluding|discard) exact duplicates\b", rule)
        and not re.search(r"\b(?:skip|limit|except|unless|last|ignore|reverse)\b", rule)
    ):
        return
    target = cases[0]["file"]
    if not target.endswith(".py") or "/" in target:
        return
    rows = owner + cases
    if not all(
        len(c["args"]) == 2
        and isinstance(c["args"][0], list)
        and all(isinstance(x, str) for x in [*c["args"][0], c["args"][1]])
        for c in rows
    ):
        return
    values = list(dict.fromkeys(v for c in rows for v in [*c["args"][0], c["args"][1]]))
    if len(values) > 16:
        return
    helper = match[1]
    ws = session.workspace
    code = await factory_inputs._read(ws, target, session.permissions, session.hooks, 16384)
    if not code:
        return
    from kaos.harness.placeholder_review import _old_source

    try:
        old = await asyncio.to_thread(_old_source, ws, snapshot, target)
        paths = factory_inputs._imports(target, code, helper)
        if len(paths) != 1 or paths != factory_inputs._imports(target, old, helper):
            return
        path = paths.pop()
        if path == target or Path(path).parent != Path("."):
            return
        src = await factory_inputs._read(ws, path, session.permissions, session.hooks, 4096)
        if not src or src != await asyncio.to_thread(_old_source, ws, snapshot, path):
            return
        definitions = [
            f for f in ast.parse(src).body if isinstance(f, ast.FunctionDef) and f.name == helper
        ]
        if len(definitions) != 1 or definitions[0].decorator_list:
            return
        group = [
            dict(
                number=i,
                examples=checks.validate([dict(file=path, call=helper, args=[v], expect=None)]),
            )
            for i, v in enumerate(values, 1)
        ]
        checks.preflight(ws, group, session.permissions.rules()["deny"])
    except (ValueError, TypeError, SyntaxError, RecursionError, factory_inputs.WorkspaceError):
        return

    async def keys():
        return await checks.evaluate(
            session, snapshot, group, checkpoint, capture=True, protect=True
        )

    first = await keys()
    if (
        len(first) != len(values)
        or any(not isinstance(r.get("captured"), str) for r in first)
        or first != await keys()
    ):
        return
    mapping = {v: r["captured"] for v, r in zip(values, first, strict=True)}

    def membership(a, r):
        xs, key = a
        return checks.equal(r, list(dict.fromkeys(x for x in xs if mapping[x] == mapping[key])))

    return membership


async def explain(session, before, goal, evidence, cases, revised, checkpoint):
    if not cases or len(goal) > 3200 or len({(c["file"], c["call"]) for c in cases}) != 1:
        return
    names = signature(goal, cases[0])
    if not names:
        return
    proven = [
        c
        for c in evidence["qualified_examples"]
        if (c["file"], c["call"]) == (cases[0]["file"], cases[0]["call"])
    ]
    if not proven:
        return
    source = evidence["owner_proof"]["source"]
    text = await factory_inputs._read(
        session.workspace, source, session.permissions, session.hooks, 4096
    )
    if not text:
        return
    from kaos.harness.owner_regression import candidates

    owner = [
        c
        for c, _ in candidates(source, text, [cases[0]["file"]], limit=None)
        if c["call"] == cases[0]["call"]
    ]
    if not all(c in owner for c in proven) or any(
        len(c["args"]) != len(names) for c in owner + cases
    ):
        return
    rule = " ".join(goal.lower().split())
    if ambiguous(rule):
        return
    for reason, predicate in relations(rule, names):
        if contradicts(predicate, owner, cases, revised):
            return reason
    projection = await _projection(session, before, rule, owner, cases, checkpoint)
    if projection and contradicts(projection, owner, cases, revised):
        return "The existing project key function contradicts the predicted membership"
