"""Independent prefix totals and per-event contributions from integer contracts."""

import re
from itertools import accumulate, pairwise


def _natural(v):
    return type(v) is int and 0 <= v <= 10**6


def _weighted(count, rates):
    if not (
        _natural(count)
        and isinstance(rates, list)
        and 1 <= len(rates) <= 64
        and all(_natural(v) for v in rates)
    ):
        return
    return sum(rates[:count]) + max(0, count - len(rates)) * rates[-1]


def _periodic(lo, hi):
    def distance(a, b):
        if _natural(a) and _natural(b) and lo <= a <= hi and lo <= b <= hi:
            return (b - a) % (hi - lo + 1)

    return distance


def _parse(fields, description):
    if len(fields) != 2 or len(description) > 480:
        return
    first, second = map(re.escape, fields)
    if re.fullmatch(
        rf"nonnegative integer {first}\. {second} is a nonempty list of per-\w+ (?:rates|weights|costs|values)[.,] "
        r"(?:the )?last (?:rate|weight|cost|value) repeats (?:forever|indefinitely)\. return (?:the )?total\.?",
        description,
        re.I,
    ):
        return _weighted
    m = re.fullmatch(
        rf"(?:\w+ in \w+|distance|duration) from (?:\w+ )?{first} to {second}[.,] "
        r"wrap(?: overnight| around)? if end is earlier\. equal means zero\. "
        r"inputs (\d{1,6}) to (\d{1,6})\.?",
        description,
        re.I,
    )
    if m and int(m[1]) < int(m[2]):
        return _periodic(*map(int, m.groups()))


def _prefix(op, helper, fields, rule):
    """Both forms reduce to the change in a cumulative quantity after each input."""
    if len(fields) != 2:
        return
    dep = re.fullmatch(r"(?i:use|uses|call|calls) (\w+)\. (.+)", rule)
    if not dep or dep[1] != helper:
        return
    text = dep[2].lower()
    if op is _weighted:
        if not re.fullmatch(
            r"return (?:the )?incremental (?:costs|totals|amounts|weights) per \w+ "
            r"as if they were one continuous (?:order|sequence|stream|batch)\.?",
            text,
        ):
            return
    elif not re.fullmatch(
        r"given \[start, ?end\] pairs, (?:give|return) (?:the )?(?:overtime|excess) \w+ "
        rf"contributed by each \w+ after crossing (?:the )?cumulative {re.escape(fields[1].lower())}\.?",
        text,
    ):
        return

    def apply(seq, arg):
        if not isinstance(seq, list) or not 1 <= len(seq) <= 32:
            return
        if op is _weighted:
            if not all(_natural(n) for n in seq):
                return
            totals = [op(n, arg) for n in accumulate(seq, initial=0)]
            if None in totals:
                return
        else:
            if not _natural(arg) or not all(isinstance(v, list) and len(v) == 2 for v in seq):
                return
            spans = [op(*v) for v in seq]
            if None in spans:
                return
            totals = [max(0, v - arg) for v in accumulate(spans, initial=0)]
        return [y - x for x, y in pairwise(totals)]

    return apply


def derive(name, catalog, facts, protected, requested):
    path, fields, text = catalog[name]
    op = _parse(fields, text)
    if not op or not facts:
        return {}
    for args, expected in facts + protected:
        if len(args) != 2 or type(expected) is not int or op(*args) != expected:
            return {}
    # Require a visible observation of the nontrivial part of the rule.
    if op is _weighted:
        seeds = [[[len(r), 1, 1], r] for (n, r), _ in facts if n > len(r) > 1 and len(set(r)) > 1]
    else:
        # Reach the threshold, cross it, then stay above it. Two events alone
        # cannot distinguish incremental from cumulative excess.
        seeds = [[[[a, b], [a, b], [a, b]], n] for (a, b), n in facts if a > b]
    if not seeds:
        return {}
    out = {}
    for target, (other, params, rule) in catalog.items():
        if path.endswith(".py") != other.endswith(".py"):
            continue
        if name == target:
            fn, inputs = op, []
        else:
            if op is _weighted and (len(params) != 2 or params[1] != fields[1]):
                continue
            fn = _prefix(op, name, params, rule)
            inputs = seeds[:]
        if not fn:
            continue
        inputs.extend(requested(target))
        cases = [(a, v) for a in inputs if len(a) == 2 and (v := fn(*a)) is not None]
        if cases:
            out[target] = cases
    return out
