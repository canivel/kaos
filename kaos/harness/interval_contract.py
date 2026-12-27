"""Bounded independent witnesses for explicit contiguous integer search requirements."""

from __future__ import annotations

import math
import operator
import re

_REQUEST = re.compile(
    r"(?:[a-z_]\w*\(\w+\) )?(?:return|find|compute) (?:the )?length of (?:the )?"
    r"(shortest|longest) non[ -]?empty contiguous (?:window|segment|subarray|slice|sublist) "
    r"(?:with|whose) (sum|product|minimum|maximum) "
    r"(?:(?:is |of )?(exactly|equal to|at least|at most|greater than|less than) |is |of )?"
    r"(zero|-?\d{1,8})(?:,? or (?:none|null|-?\d+) if (?:none exists|there is no match))?"
)
_COMPARE = {
    "at least": operator.ge,
    "at most": operator.le,
    "greater than": operator.gt,
    "less than": operator.lt,
}


def contract(rule, symbol=None):
    # Abstain on additional qualifications. Never infer optional, negated,
    # conditional, circular, or domain-specific constraints.
    if len(rule) > 3200 or not re.search(r"\b(?:shortest|longest)\b", rule):
        return
    found = None
    for line in re.split(r"(?<!\.)\.(?: |$)", rule):
        if not line:
            continue
        match = _REQUEST.fullmatch(line)
        if match and not found:
            if symbol and "(" in line and line.split("(", 1)[0] != symbol.lower():
                return
            found = match.groups()
        elif not re.fullmatch(
            r"(?:fix|change only|edit only) [\w./-]+|(?:\w+ )?(?:are|is) signed integers|"
            r"preserve (?:all )?inputs|run (?:python[\d.]*|node|pytest) (?:-b )?[\w./-]+"
            r"(?: and (?:python[\d.]*|node|pytest) (?:-b )?[\w./-]+)?|"
            r"no (?:new )?(?:dependencies|commits|packages)(?: (?:or|and) (?:commits|packages|dependencies))?",
            line,
        ):
            return
    if found:
        direction, aggregate, compare, raw = found
        return (
            min if direction == "shortest" else max,
            {"sum": sum, "product": math.prod, "minimum": min, "maximum": max}[aggregate],
            _COMPARE.get(compare, operator.eq),
            0 if raw == "zero" else int(raw),
        )


def length(spec, args):
    """Only return a proof when there is a match. Never invent the no-match value."""
    if len(args) != 1 or not isinstance(args[0], list):
        return
    values = args[0]
    if not 1 <= len(values) <= 24 or any(type(n) is not int or abs(n) > 10**8 for n in values):
        return
    choose, aggregate, compare, threshold = spec
    if aggregate is math.prod and math.prod(max(1, abs(n)) for n in values) >= 2**53:
        return
    return choose(
        (
            end - start
            for end in range(1, len(values) + 1)
            for start in range(end)
            if compare(aggregate(values[start:end]), threshold)
        ),
        default=None,
    )


# Only derive a pair of indices if the request specifies the parameter binding,
# both endpoint conventions, a tie-break and an explicit no-match result.
_PAIR = re.compile(
    r"(?P<fn>[a-z_]\w*)\((?P<items>\w+), *(?P<limit>\w+)\) "
    r"(?:return|find) \[start, *end\] (?:of|for) the (?P<direction>shortest|longest) "
    r"non[ -]?empty (?:contiguous|consecutive) (?:stretch|window|segment|slice|subarray|sublist) "
    r"(?:with|whose) (?:sum|total(?: \w+)?) (?:is )?"
    r"(?P<op>at most|at least|less than|greater than|equal to|exactly) (?P=limit)"
)
_INDEX = re.compile(
    r"(?:use )?(zero|one|0|1)[ -]based (inclusive|half-open) (?:indices|indexes)"
    r"(?: and|,)? (?:prefer|choose|pick) (?:a |the )?(earlier|earliest|later|latest) start (?:on|for) ties"
)


class Bounds:
    hint = (
        "A later term can reverse a threshold crossing when signs vary. "
        "Never break on a failed sum alone. Compare all candidate ranges, then break ties."
    )

    def __init__(self, spec, indexing):
        self.longest = spec["direction"] == "longest"
        self.compare = _COMPARE.get(spec["op"], operator.eq)
        self.base = int(indexing[1] in ("one", "1"))
        self.exclusive = int(indexing[2] != "inclusive")
        self.later = indexing[3] in ("later", "latest")

    def answer(self, args):
        if not isinstance(args, list) or len(args) != 2:
            return
        values, limit = args
        if (
            not isinstance(values, list)
            or len(values) > 24
            or any(type(x) is not int or abs(x) > 10**8 for x in [*values, limit])
        ):
            return
        # Search widths in objective order and starts in preference order.
        # Each sum is independent of previous candidates and their signs.
        n = len(values)
        widths = range(n, 0, -1) if self.longest else range(1, n + 1)
        for width in widths:
            starts = range(n - width + 1)
            for i in reversed(starts) if self.later else starts:
                if self.compare(sum(values[i : i + width]), limit):
                    return [i + self.base, i + width - 1 + self.base + self.exclusive]
        return []


def bounds(goal, symbol):
    from kaos.harness.choice_contract import administrative

    if not symbol or len(goal) > 1600 or "[start," not in goal.lower():
        return
    spec = indexing = None
    empty = False
    for line in re.split(r"\.\s+|\.$", " ".join(goal.split())):
        if not line or administrative(line.lower()):
            continue
        if found := _PAIR.fullmatch(line.lower()):
            if spec or line.partition("(")[0] != symbol or found["items"] == found["limit"]:
                return
            spec = found
        elif found := _INDEX.fullmatch(line.lower()):
            if indexing:
                return
            indexing = found
        elif re.fullmatch(
            r"return \[\] if (?:none qualifies|none exists|there is no match)", line.lower()
        ):
            empty = True
        elif not re.fullmatch(r"\w+ (?:can be negative|are signed integers)", line.lower()):
            return
    if spec and indexing and empty:
        return Bounds(spec, indexing)
