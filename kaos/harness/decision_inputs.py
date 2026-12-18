"""Bounded input suggestions from visible project data. Never predict an answer."""

import re


def interfaces(request):
    from kaos.harness.factory_inputs import _contract

    result = {}
    for line in request.splitlines():
        label = re.match(r"^ {0,3}(?:[-*+] +)?`?([\w./-]+\.(?:py|[cm]?js))`?:", line)
        if not label:
            continue
        body = _contract(line, label[1])
        match = re.fullmatch(
            r"(?:(?:export |async |function |def )*)([a-zA-Z_]\w*)\(([^()]*)\)`?\s+(.+)", body
        )
        if not match:
            continue
        name, raw, description = match.groups()
        params = tuple(p.strip() for p in raw.split(","))
        if len(set(params)) != len(params) or not all(p.isidentifier() for p in params):
            continue
        result[name] = None if name in result else (label[1], params, description)
    return {k: v for k, v in result.items() if v is not None}


_STATE = re.compile(
    r"\b(?:state|cumulative|reset\w*|recency|revisits?|expires?)\b",
    re.I,
)
_CHOICE = re.compile(
    r"\b(?:lowest|highest|minimum|maximum|cheapest|expensive|fewest|choose|select|prefer|largest|smallest)\b",
    re.I,
)


def _edits(value, rule):
    if not isinstance(value, list) or not 1 <= len(value) <= 12:
        return
    if re.search(
        r"\b(?:strictly increasing|unique (?:ids?|keys?)|no duplicates|distinct (?:ids?|keys?))\b",
        rule,
        re.I,
    ):
        return
    if (
        _CHOICE.search(rule)
        and not re.search(r"\b(?:matrix|grid|image|pixels?)\b", rule, re.I)
        and all(
            isinstance(v, list)
            and 2 <= len(v) <= 6
            and type(v[-1]) is int
            and (isinstance(v[0], str) or len(v) > 2)
            for v in value
        )
    ):
        # Hold identity fields fixed. A different final value must compete with the first.
        first = value[0]
        if 0 < first[-1] < 2**53 - 1:
            yield [*value, [*first[:-1], first[-1] + 1]], "competing records"
    if _STATE.search(rule) and all(type(x) is type(value[0]) for x in value):
        if len(value) == 1:
            yield value + value, "carry state into a second step"
        elif value[0] != value[1] and type(value[0]) in (str, int):
            yield [*value[:2], value[0]], "return to the first value after a change"


def probe(request, covered):
    from kaos.harness.acceptance_examples import encode, equal
    from kaos.harness.shared import find_secret

    catalog = interfaces(request)
    for name, args, _ in covered:
        if name not in catalog:
            continue
        _, params, rule = catalog[name]
        if len(params) != len(args):
            continue
        link = re.match(r"uses (\w+)\.", rule, re.I)
        helper = link[1] if link and link[1] in catalog and link[1] != name else None
        for i, value in enumerate(args):
            signals = rule
            if helper and params[i] in catalog[helper][1]:
                signals += " " + catalog[helper][2]
            for alt, why in _edits(value, signals):
                changed = [*args[:i], alt, *args[i + 1 :]]
                if any(n == name and equal(a, changed) for n, a, _ in covered):
                    continue
                calls = [[name, changed]]
                if helper:
                    fields = catalog[helper][1]
                    if params[i] in fields and set(fields) <= set(params):
                        calls.insert(0, [helper, [changed[params.index(p)] for p in fields]])
                data = encode(calls)
                if len(data) <= 160 and not find_secret(data):
                    return (
                        " Check " + why + " if valid. Trace [function,args] in order: " + data + "."
                    )
    return ""
