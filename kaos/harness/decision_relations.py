"""Compose independent project facts without running project code or reading a patch."""

import re
from itertools import chain
from kaos.harness import language_checks

from kaos.harness.acceptance_examples import encode, equal
from kaos.harness.decision_inputs import interfaces
from kaos.harness.factory_inputs import interface_name


def _choose(rule, facts):
    # A complete positional schema, comparison and tie policy are all required.
    match = re.fullmatch(
        r"(?:takes|accepts) (?:a list of )?\[([\w, ]+)\] (?:pairs|rows|records|triples)\. "
        r"returns? (?:the )?(?:(\w+) of (?:the )?)?(first|last) (?:row|record|pair|triple) "
        r"with (?:the )?(largest|highest|smallest|lowest) (\w+)\.?",
        rule,
        re.I,
    )
    if not match:
        return
    fields = [v.strip().lower() for v in match[1].split(",")]
    key, result = match[5].lower(), (match[2] or "").lower()
    if (
        len(set(fields)) != len(fields)
        or not 2 <= len(fields) <= 8
        or not all(f.isidentifier() for f in fields)
        or key not in fields
        or result
        and result not in fields
    ):
        return
    col = fields.index(key)
    best = max if match[4].lower() in ("largest", "highest") else min

    def pick(rows):
        choices = rows if match[3].lower() == "first" else reversed(rows)
        row = best(choices, key=lambda r: r[col])
        return row[fields.index(result)] if result else row

    for args, answer in facts:
        if len(args) != 1 or not isinstance(args[0], list):
            return
        rows = args[0]
        if not rows:
            continue
        if not all(
            isinstance(r, list) and len(r) == len(fields) and type(r[col]) is int for r in rows
        ):
            return
        if not equal(pick(rows), answer):
            return
    for args, _ in facts:
        rows = args[0]
        if len(rows) < 2:
            continue
        a, b = rows[:2]
        # Reuse field values and avoid inventing identifiers or new magnitudes.
        tie = list(b)
        tie[col] = a[col]
        if not equal(a, tie):
            for trial in ([tie, a], [a, tie]):
                yield [trial], pick(trial)
        yield [rows[::-1]], pick(rows[::-1])


def _composition(params, expression, lookup):
    """Join literal calls from the outside in. Never evaluate project expressions."""
    import ast

    if len(expression) > 512 or not re.fullmatch(r"[a-zA-Z0-9_(), ]+", expression):
        return
    try:
        root = ast.parse(expression, mode="eval").body
    except (SyntaxError, ValueError, RecursionError):
        return
    if not isinstance(root, ast.Call) or sum(1 for _ in ast.walk(root)) > 48:
        return
    # Each partial solution binds parameter names to exact JSON values. A
    # shared input must agree across branches, even for boolean vs integer.
    remaining = 512

    def bind(node, expected, env):
        nonlocal remaining
        if isinstance(node, ast.Name):
            if node.id in params and (node.id not in env or encode(env[node.id]) == encode(expected)):
                yield {**env, node.id: expected}
            return
        if (not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name)
                or node.func.id in params or not node.args or node.keywords):
            return
        for args, value in lookup(node.func.id, len(node.args)):
            remaining -= 1
            if remaining < 0:
                return
            if node is not root and encode(expected) != encode(value):
                continue
            partial = [env]
            for child, arg in zip(node.args, args, strict=True):
                partial = [row for state in partial for row in bind(child, arg, state)]
                if not partial or remaining < 0:
                    break
            if remaining < 0:
                return
            for row in partial:
                yield (row, value) if node is root else row

    rows = list(bind(root, None, {}))
    if remaining >= 0:
        for env, answer in rows:
            if len(env) == len(params):
                yield [env[k] for k in params], answer


def _chain(params, rule, lookup):
    """Use only documented connections between tested exports."""
    match = re.fullmatch(r"(?i:returns?) (.+?)\.?", rule)
    if match and "(" in match[1]:
        yield from _composition(params, match[1], lookup)
        return
    if len(params) == 1:
        # Preserve helper spelling. Only the connecting language is case insensitive.
        natural = re.fullmatch(
            r"(?i:(?:first )?(?:calls?|runs?|appl(?:y|ies)|uses?)) (\w+)"
            rf"(?: (?i:to|on|with) {re.escape(params[0])})?,? (?i:(?:and )?then (?:pass(?:es)?|feed(?:s)?|send(?:s)?|pipe(?:s)?) (?:its |the |that )?(?:result|output) (?:to|into|through)) (\w+)\.?",
            rule,
        )
        if natural:
            for args, intermediate in lookup(natural[1], 1):
                for inputs, output in lookup(natural[2], 1):
                    if encode(inputs[0]) == encode(intermediate):
                        yield args, output
    if len(params) != 2:
        return
    state, events = map(re.escape, params)
    batch = re.fullmatch(
        rf"(?i:applies) (\w+)\({state},\s*(\w+)\) (?i:to each) (\w+) (?i:in) {events} "
        r"(?i:in order\. returns? the final state)\.?",
        rule,
    )
    if not batch or batch[2] != batch[3]:
        return
    steps = lookup(batch[1], 2)
    # Exercise a carried state before a single step. Extend only exact paths.
    ordered = sorted(steps, key=lambda step: equal(step[0][0], step[1]))
    frontier = [([start, [event]], end) for (start, event), end in ordered]
    for _ in range(2, 5):
        following = []
        for (start, history), current in frontier:
            for (prior, event), end in ordered:
                if encode(current) == encode(prior):
                    following.append(([start, [*history, event]], end))
                    if len(following) == 8:
                        break
            if len(following) == 8:
                break
        if not following:
            break
        yield from following
        frontier = following
    for (start, event), end in steps:
        yield [start, [event]], end


def derive(reference, visible, units, saved, imports, *, audit=None):
    """Collect up to 32 distinct witnesses for each documented interface."""
    catalog = interfaces(reference)
    verified = {}
    for name, (path, fields, _) in catalog.items():
        if imports.get(name) != {path} or interface_name(reference, path) != name:
            continue
        facts = [(args, e) for n, args, e in visible if n == name]
        stored = [
            (c["args"], c["expect"])
            for g in saved
            for c in g["examples"]
            if c["file"] == path and c["call"] == name
        ]
        if any(
            len(a) != len(fields) or any(equal(a, b) and not equal(e, y) for b, y in facts + stored)
            for a, e in facts
        ):
            continue
        verified[name] = facts

    from kaos.harness import state_checks

    eligible = {
        n: entry for n, entry in catalog.items()
        if interface_name(reference, entry[0]) == n
        and (n not in imports or n in verified)
        and (n in verified or sum(entry[0] in u.files for u in units) == 1)
    }
    traces = state_checks.derive(eligible, verified, units, saved, audit)
    result = {}
    for name, (path, params, description) in catalog.items():
        if interface_name(reference, path) != name or sum(path in u.files for u in units) != 1:
            continue
        if name in imports and name not in verified:
            continue

        def lookup(helper, arity, target=name, source=path):
            if helper not in verified or len(catalog[helper][1]) != arity:
                return []
            if helper == target or source.endswith(".py") != catalog[helper][0].endswith(".py"):
                return []
            return verified[helper]

        rule = " ".join(description.split())
        if len(params) == 1 and re.match("(?i:takes|accepts) ", rule):
            variants = _choose(rule, verified.get(name, ()))
        else:
            variants = chain(
                _chain(params, rule, lookup),
                language_checks.reduction(params, rule, catalog, lookup),
            )
        if name in verified:
            plan = next(u.examples for u in units if path in u.files)
            single = (
                len(plan) == 3 and sum((c["file"], c["call"]) == (path, name) for c in plan) == 1
            )
            variants = chain(
                variants,
                language_checks.infer(params, rule, verified[name], _choose, single_slot=single),
            )
        variants = chain(traces.get(name, ()), variants)
        # Evaluate all witnesses before accepting any. Ambiguous joins fail closed.
        distinct = []
        for args, e in variants:
            if any(equal(a, args) and not equal(e, y) for a, y in distinct):
                distinct = []
                break
            if not any(equal(a, args) for a, _ in distinct):
                distinct.append((args, e))
            if len(distinct) > 32:
                distinct = []
                break
        if distinct:
            result[name] = distinct
    return result
