"""Choose compact test obligations from a request. No inferred answers or extra model calls."""

import re

_SIGNALS = (
    (
        r"inverse|round[ -]?trip|undo(?:es)?|reversible",
        "round trip a nontrivial value in both directions",
    ),
    (
        r"last (?:one|entry|match|row|value|choice)|last wins|later wins|latest|overwrit\w*|supersed\w*",
        "repeat a key with a different final value",
    ),
    (
        r"ties?|tied|tie[ -]?break\w*",
        "tie unequal candidates in reverse priority order",
    ),
    (
        r"duplicate\w*|per (?:id|key)|each \w+ count|same (?:key|id)",
        "reuse a key with unequal values",
    ),
    (
        r"minimum (?:total )?(?:cost|price)|maximum (?:total )?(?:reward|profit)|cheapest|shortest",
        "make a later option beat the obvious choice",
    ),
    (
        r"at least|at most|no (?:more|less) than|at or (?:above|below)|inclusive|exclusive|reaches|exceed\w*|fewer than",
        "hit the limit exactly",
    ),
    (r"wrap\w*|midnight|cyclic", "cross the wrap point"),
)
_RULES = [
    (re.compile(r"\b(?:" + signal + r")\b", re.I), text) for signal, text in _SIGNALS
]


def obligations(text):
    """Use a bounded vocabulary and prefer an explicit decision over a parameter domain."""
    cues = []
    for signal, cue in _RULES:
        if signal.search(text):
            cues.append(cue)
    for token in re.findall(
        r"(?:>=|<=|(?<![<>=])[<>])\s*(-?\d{1,10})(?![\w.]|,\d)", text
    ):
        cues.append("test exactly " + token)
    return list(dict.fromkeys(cues))[:2]


def planner_prompt(task, fallback):
    request = task.split("\nProject assertions [", 1)[0]
    cases = []
    for line in request.splitlines():
        found = re.fullmatch(
            r"[\w./-]+\.(?:py|[cm]?js):\s+([a-zA-Z_]\w{0,39})\([^()]*\)\s+(.+)", line
        )
        if found and (cues := obligations(found[2])):
            cases.append(found[1] + "(" + cues[0] + ")")
    if not cases:
        return fallback
    return (
        "For each pure Python or JS export test a plausible bug. Use tiny valid inputs. "
        "Try "
        + ", ".join(cases[:3])
        + ". Trace each expected result. Use strict JSON with quoted keys."
    )


def derived_examples(reference, visible, units, saved, imports):
    """Expand a literal assertion only where a named contract states the relation."""
    from kaos.harness import acceptance_examples as checks, factory_inputs
    from kaos.harness.shared import find_secret

    taken = [c for u in units for c in u.examples]
    taken.extend(c for group in saved for c in group["examples"])
    added = 0
    for name, args, expected in visible:
        if len(args) != 1 or not isinstance(args[0], list) or not args[0]:
            continue
        owners = [
            (u, path)
            for u in units
            for path in u.files
            if factory_inputs.interface_name(reference, path) == name
        ]
        if len(owners) != 1:
            continue
        unit, path = owners[0]
        if imports.get(name) != {path}:
            continue
        body = next(
            s
            for line in reference.splitlines()
            if (s := factory_inputs._contract(line, path))
        )
        if not re.match(re.escape(name) + r"\([a-zA-Z_]\w*\)", body):
            continue
        sentences = {part.strip().lower() for part in body.split(".")}
        variants = []
        if sentences & {
            "input order does not matter",
            "input order does not affect the result",
        }:
            variants.append(args[0][::-1])
        if "duplicate entries do not affect the result" in sentences:
            variants.append(args[0][:1] + args[0])
        for rows in variants:
            candidate = dict(file=path, call=name, args=[rows], expect=expected)
            if checks.equal(args, [rows]) or any(
                c["file"] == path
                and c["call"] == name
                and checks.equal(c["args"], [rows])
                for c in taken
            ):
                continue
            if any(n == name and checks.equal(a, [rows]) for n, a, _ in visible):
                continue
            try:
                new = checks.validate([*unit.examples, candidate])
            except ValueError:
                continue
            if find_secret(checks.encode(candidate)):
                continue
            unit.examples[:] = new
            taken.append(candidate)
            added += 1
            if added == 2:
                return added
    return added


async def expand(ws, command, permissions, hooks, reference, visible, units, saved):
    from kaos.harness import factory_inputs

    if (
        not visible
        or "do not affect the result" not in reference.lower()
        and "input order does not" not in reference.lower()
    ):
        return 0
    script = factory_inputs.test_path(command)
    text = await factory_inputs._read(ws, script, permissions, hooks, 4096)
    if not text:
        return 0
    try:
        imports = {
            name: factory_inputs._imports(script, text, name) for name, _, _ in visible
        }
    except (ValueError, SyntaxError, RecursionError):
        return 0
    return derived_examples(reference, visible, units, saved, imports)


def wrong_order(reference, case, result):
    """Require a literal return-order clause and identical values on both sides."""
    from kaos.harness import acceptance_examples as checks, factory_inputs

    if (
        not isinstance(result, list)
        or not isinstance(case["expect"], list)
        or len(result) < 2
    ):
        return False
    if factory_inputs.interface_name(reference, case["file"]) != case["call"]:
        return False
    spec = next(
        line
        for line in reference.splitlines()
        if factory_inputs._contract(line, case["file"])
    )
    body = factory_inputs._contract(spec, case["file"])
    orders = re.findall(
        r"(?:^|\.\s+|\)\s+)returns? ([^.;\n]{1,180}) in (ascending|descending|row-major|lexicographic) order\s*(?:\.|$)",
        body,
        re.I,
    )
    if len(orders) != 1 or re.search(
        r"\b(?:unless|except|instead|conditionally|sometimes|if|when|otherwise|may)\b",
        body,
        re.I,
    ):
        return False
    description, order = (s.lower() for s in orders[0])
    if order == "row-major":
        if not re.search(r"\[row,\s*col(?:umn)?\]", description) or not all(
            isinstance(v, list) and len(v) == 2 and all(type(n) is int for n in v)
            for v in result
        ):
            return False
    elif order == "lexicographic":
        if not all(isinstance(v, str) and v.isascii() for v in result):
            return False
    elif not all(type(v) is int for v in result):
        return False
    ordered = sorted(result, reverse=order == "descending")
    return checks.equal(case["expect"], ordered) and not checks.equal(result, ordered)
