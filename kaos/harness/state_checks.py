"""Bounded integer traces and projections. No code or model outputs are evaluated."""

import re
from dataclasses import dataclass

from kaos.harness.acceptance_examples import equal
from kaos.harness import prefix_checks, trace_operations


def _integer(n):
    return type(n) is int and abs(n) <= 10**8


def _sequence(values):
    return isinstance(values, list) and len(values) <= 64 and all(map(_integer, values))


@dataclass(frozen=True)
class Counter:
    initial: int
    floor: int | None
    ceiling: int | None

    def run(self, args):
        if len(args) != 1 or not _sequence(args[0]):
            return None
        current = self.initial
        trace = []
        for delta in args[0]:
            current += delta
            if self.floor is not None:
                current = max(current, self.floor)
            if self.ceiling is not None:
                current = min(current, self.ceiling)
            trace.append(current)
        return trace

    def probes(self):
        # Cross a limit, reverse direction and return to the initial state.
        # Clipping only the reported value produces a different second step.
        for bound, direction in ((self.floor, -1), (self.ceiling, 1)):
            if bound is not None:
                delta = bound - self.initial
                yield [[delta + direction, -direction, direction, -delta]]
        yield [[1, -1, -1, 1]]


def counter(description):
    rule = " ".join(description.lower().split())
    if re.fullmatch(
        r"(?:return|report|record) (?:the )?(?:running|cumulative|prefix) (?:totals?|sums?) "
        r"of signed integers(?:,? starting (?:at|from) (?:0|zero))?\.?",
        rule,
    ):
        return Counter(0, None, None)
    match = re.fullmatch(
        r"start(?:ing)? (?:at|from|with) (?:(\w+) )?(-?\d{1,7})[.,] "
        r"(?:apply|add) (?:the |each )?signed (?:integer )?(?:deltas?|changes?|increments?)"
        r"(?: in order| one at a time)?\. (.+?)\. "
        r"(?:return|report|record) (?:the )?(?:new )?(\w+) after (?:each|every) \w+\.?",
        rule,
    )
    if not match or (match[1] and match[1] != match[4]):
        return None
    subject = re.escape(match[4])
    bound = rf"(?:{subject} )?(-?\d{{1,7}})"
    low = high = None
    if both := re.fullmatch(
        rf"clamp (?:it |the {subject} )?(?:to \[{bound}, ?{bound}\]|between {bound} and {bound})(?: after each \w+)?",
        match[3],
    ):
        low, high = map(int, (v for v in both.groups() if v is not None))
    elif single := re.fullmatch(
        rf"(?:never go|do not go|never let (?:the )?{subject} go) (below|above) {bound}", match[3]
    ):
        if single[1] == "below":
            low = int(single[2])
        else:
            high = int(single[2])
    else:
        return None
    start = int(match[2])
    if (low is not None and start < low) or (high is not None and start > high):
        return None
    return Counter(start, low, high)


def _projection(rule, description, model):
    """Compile only unconditional whole-trace summaries."""
    rule = re.sub(r"^(?:return|report|give|compute) (?:the )?", "", rule.lower().rstrip("."))
    if model:
        if aggregate := re.fullmatch(
            r"(sum|total|minimum|maximum|range|number of distinct values|number of unique values)"
            r"(?: of (?:the )?(?:values|readings|results|outputs))?",
            rule,
        ):
            op = aggregate[1]
            if op.startswith("number"):
                return lambda a, v: len(set(v))
            if " of " in rule:
                if op in {"total", "sum"}:
                    return lambda a, v: sum(v)
                fn = {"minimum": min, "maximum": max, "range": lambda v: max(v) - min(v)}[op]
                return lambda a, v: fn(v) if v else None
    if isinstance(model, Counter) and re.fullmatch(
        r"count (?:visits|returns|moves|steps)(?: after (?:an? |each )?\w+)? to (?:any |an? )?"
        r"(?:already seen|previously visited) (\w+),? including (?:the )?(?:starting|initial) \1",
        rule,
    ):
        return lambda a, v: len(v) + 1 - len({model.initial, *v})
    if re.fullmatch(
        r"(?:number|count) of (?:repeated|duplicate) (?:values|results|outputs) (?:after|beyond) (?:the |their )?first (?:occurrence|appearance)",
        rule,
    ):
        return lambda a, v: len(v) - len(set(v))
    if re.fullmatch(
        r"sum of absolute (?:differences|changes) between (?:successive|consecutive|adjacent) (?:values|readings|results|outputs)",
        rule,
    ):
        return lambda a, v: sum(abs(x - y) for x, y in zip(v, v[1:]))
    if re.fullmatch(
        r"(?:last|final) (?:value|reading|result|output)(?:,? or (?:zero|0) if empty)?", rule
    ):
        return lambda a, v: v[-1] if v else 0 if rule.endswith("if empty") else None
    if re.fullmatch(
        r"(?:number of|count) (?:strict )?(increases|decreases) between (?:successive|consecutive|adjacent) (?:values|readings|results|outputs)",
        rule,
    ):
        return lambda a, v: sum(x < y if "increases" in rule else x > y for x, y in zip(v, v[1:]))
    if run := trace_operations.longest(rule):
        return run
    # Bind the input column and the name of the output quantity independently.
    residual = re.fullmatch(r"total (\w+) minus (?:the )?(?:total |sum of )?(\w+)", rule)
    if not residual:
        return
    body = description.lower()
    schema = re.findall(r"\[(\w+),\s*(\w+)\]", body)
    if len(schema) != 1 or schema[0][0] == schema[0][1] or residual[1] not in schema[0]:
        return
    quantity = re.escape(residual[2].removesuffix("s"))
    if not re.search(
        rf"\b(?:return(?:s)? (?:the |how much to )?{quantity}s? (?:on|for|per)|total {quantity}s? (?:on|per|for))\b",
        body,
    ):
        return
    index = schema[0].index(residual[1])

    def subtract(args, values):
        rows = [a for a in args if isinstance(a, list)]
        if len(rows) != 1 or len(rows[0]) != len(values):
            return
        if all(isinstance(r, list) and len(r) == 2 and _integer(r[index]) for r in rows[0]):
            return sum(r[index] for r in rows[0]) - sum(values)

    return subtract


def _saturated(params, description, facts):
    """Exercise reusing an exhausted key. Do not assume how a partial grant is split."""
    if len(params) != 2:
        return []
    rule = " ".join(description.lower().split())
    # Require an ordered allocation, nonnegative amounts, an explicit ceiling per
    # key, and permission to reuse the key. Rollover or exceptions invalidate it.
    match = re.fullmatch(
        r"for ordered \[(\w+), ?(\w+)\] integer pairs return (?:how much to |the )?"
        r"(charge|grant|allocation|payment|credit|award) (?:on|for) each \w+\. "
        r"\2s are positive\. total \3s (?:on|for) each \1 cannot exceed "
        + re.escape(params[1].lower())
        + r"\. (?:a|an) \1 may appear again\.?",
        rule,
    )
    if not match or match[1] == match[2]:
        return []
    probes = []
    for args, trace in facts:
        rows, limit = args
        if not (
            _integer(limit)
            and limit > 0
            and isinstance(rows, list)
            and 1 <= len(rows) == len(trace) <= 32
        ):
            return []
        totals = {}
        for pair, amount in zip(rows, trace):
            if not (
                isinstance(pair, list)
                and len(pair) == 2
                and all(map(_integer, pair))
                and 0 <= amount <= pair[1]
                and pair[1] > 0
            ):
                return []
            key = pair[0]
            totals[key] = totals.get(key, 0) + amount
            if totals[key] > limit:
                return []
        for row in rows:
            if totals[row[0]] == limit:
                probes.append(([[*rows, row], limit], [*trace, 0]))
                break
    return probes


def _agrees(probes, facts):
    return all(not equal(a, b) or equal(e, y) for a, e in probes for b, y in facts)


def derive(catalog, verified, units, saved, audit):
    """Check entire state models against independent facts before generating cases.

    A proposed input may be useful. Its expected value is never a source of truth.
    Unconfirmed paired predictions can reveal an inconsistency, but cannot
    supply a replacement answer. Only project evidence can do that.
    """
    result = {}
    protected = {
        name: [
            (c["args"], c["expect"])
            for g in saved
            for c in g["examples"]
            if (c["file"], c["call"]) == (row[0], name)
        ]
        for name, row in catalog.items()
    }

    def plans(name):
        path = catalog[name][0]
        return [
            (u, c)
            for u in units
            for c in u.examples
            if path in u.files and (c["file"], c["call"]) == (path, name)
        ]

    def inputs(name):
        return [c["args"] for _, c in plans(name)] + [
            a for a, _ in verified.get(name, []) + protected[name]
        ]

    for helper, facts in verified.items():
        path, params, description = catalog[helper]
        if facts and type(facts[0][1]) is int:
            batch = trace_operations.map_reduce(
                params,
                description,
                facts,
                protected[helper],
                trace_operations.reductions(catalog, helper),
                inputs,
            )
            batch.update(prefix_checks.derive(helper, catalog, facts, protected[helper], inputs))
            for n, rows in batch.items():
                if _agrees(rows, protected[n] + verified.get(n, [])):
                    result[n] = rows
            continue
        if (
            not facts
            or len(description) > 600
            or not all(
                isinstance(v, list) and len(v) <= 64 and all(x is None or _integer(x) for x in v)
                for _, v in facts
            )
        ):
            continue
        model = counter(description) if len(params) == 1 else None
        model = model or trace_operations.parse(params, description)
        if model and (
            not any(len(v) >= 2 and len(set(v)) > 1 for _, v in facts)
            or any(not equal(model.run(a), v) for a, v in facts + protected[helper])
        ):
            continue
        probes = _saturated(params, description, facts)
        if probes:
            if not _agrees(probes, facts + protected[helper]):
                continue
            result[helper] = probes
        if model:
            probes = [(a, model.run(a)) for a in model.probes()]
            for _, proposal in plans(helper):
                args = proposal["args"]
                trace = model.run(args)
                if trace is not None:
                    probes.append((args, trace))
            result[helper] = probes
        for name, (target, fields, rule) in catalog.items():
            if (
                name == helper
                or path.endswith(".py") != target.endswith(".py")
                or len(rule) > 600
                or (name in verified and not verified[name])
                or sum(target in unit.files for unit in units) != 1
            ):
                continue
            dep = re.fullmatch(r"(?i:uses?|calls?|runs?) (\w+)(?:\. | (?i:to |and ))(.+)", rule)
            if not dep or dep[1] != helper:
                continue
            known = verified.get(name, []) + protected[name]
            if fields != params:
                filtered = trace_operations.filtered(
                    params,
                    helper,
                    fields,
                    dep[2],
                    facts,
                    inputs(name),
                )
                if filtered and _agrees(filtered, known):
                    result[name] = filtered
                continue
            if not all(_sequence(v) for _, v in facts):
                continue
            project = _projection(dep[2], description, model)
            if not project:
                continue
            pairs = facts + probes
            if model:
                pairs = pairs + [(a, model.run(a)) for a in inputs(name)]
            projected = [(a, project(a, v)) for a, v in pairs if v is not None]
            if (
                not projected
                or any(e is None for _, e in projected)
                or not _agrees(projected, known)
            ):
                continue
            result[name] = projected
            if audit is None or not any(
                not any(equal(a, b) for b, _ in known) for a, _ in projected
            ):
                continue
            for u, c in plans(name):
                args = c["args"]
                if any(equal(args, a) for a, _ in known + projected + protected[helper]):
                    continue
                # If the planner's own pair violates the relation, retain its
                # helper test. Substitute a grounded projection for the caller.
                for _, other in plans(helper):
                    if not equal(other["args"], args) or not _sequence(other["expect"]):
                        continue
                    implied = project(args, other["expect"])
                    if implied is not None and not equal(implied, c["expect"]):
                        u.examples.remove(c)
                        audit["inconsistent_pairs"] = audit.get("inconsistent_pairs", 0) + 1
                    break
    return result
