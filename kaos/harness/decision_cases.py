"""Choose test inputs and apply explicit project rules without extra model calls."""

import re

_TIE = "tie unequal candidates in reverse priority order"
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
        _TIE,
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
_RULES = [(re.compile(r"\b(?:" + signal + r")\b", re.I), text) for signal, text in _SIGNALS]


def obligations(text):
    """Use a bounded vocabulary and prefer an explicit decision over a parameter domain."""
    cues = []
    for signal, cue in _RULES:
        if signal.search(text):
            cues.append(cue)
    for token in re.findall(r"(?:>=|<=|(?<![<>=])[<>])\s*(-?\d{1,10})(?![\w.]|,\d)", text):
        cues.append("test exactly " + token)
    return list(dict.fromkeys(cues))[:2]


def _contrast_cues(text, cues):
    # Leading cues are especially useful for an example grounded in project data.
    leading = []
    if re.search(r"\bcase[ -]sensitive\b", text, re.I):
        leading.append("differ only by letter case")
    if re.search(r"\b(?:earliest|latest|ties?|tied)\b", text, re.I):
        leading.append("tie distinct winners")
    if re.search(r"\b(?:half-open|strictly (?:greater|less))\b", text, re.I):
        leading.append("hit the limit exactly")
    if "tie distinct winners" in leading:
        cues = [cue for cue in cues if cue != _TIE]
    return list(dict.fromkeys(leading + cues))[:2]


def planner_prompt(task, fallback, *, contrast=False):
    request = task.split("\nProject assertions [", 1)[0]
    cases = []
    for line in request.splitlines():
        found = re.fullmatch(
            r"[\w./-]+\.(?:py|[cm]?js):\s+([a-zA-Z_]\w{0,39})\([^()]*\)\s+(.+)", line
        )
        if not found:
            continue
        cues = obligations(found[2])
        if contrast:
            cues = _contrast_cues(found[2], cues)
        if cues:
            cases.append(found[1] + "(" + (", ".join(cues) if contrast else cues[0]) + ")")
    if not cases:
        return fallback
    return (
        "For each pure Python or JS export test a plausible bug. Use tiny valid inputs. Try "
        + ", ".join(cases[:3])
        + ". Trace each expected result. Use strict JSON with quoted keys."
    )


def _contrasts(args, rule):
    """Move one value to a decision boundary seen in a project assertion."""
    for i, seq in enumerate(args):
        if not isinstance(seq, list) or not 2 <= len(seq) <= 12:
            continue
        a, b = seq[:2]
        if (
            isinstance(a, list)
            and isinstance(b, list)
            and len(a) == len(b) == 2
            and all(type(n) is int for n in a + b)
        ):
            if (
                re.search(r"\b(?:half-open|overlap\w*|intervals?|adjacent|touch\w*)\b", rule)
                and a[0] < a[1] < b[1]
            ):
                yield i, [a, [a[1], b[1]], *seq[2:]]
        if (
            isinstance(a, list)
            and isinstance(b, list)
            and len(a) == len(b) == 2
            and type(a[0]) is type(b[0])
            and type(a[0]) in (int, str)
            and a[0] != b[0]
            and type(a[1]) is type(b[1]) is int
            and re.search(r"\b(?:ties?|tie-break\w*|tied)\b", rule)
        ):
            yield i, [a, [b[0], a[1]], *seq[2:]]
        if (
            ("case sensitive" in rule or "case-sensitive" in rule)
            and all(type(v) is str and v and v.isascii() for v in seq)
            and a != a.swapcase()
        ):
            yield i, [a, a.swapcase(), *seq[2:]]


def challenge(task, covered):
    from kaos.harness.acceptance_examples import encode, equal
    from kaos.harness.shared import find_secret

    request = task.split("\nProject assertions [", 1)[0]
    for name, args, _ in covered:
        matches = re.findall(
            r"^[\w./-]+\.(?:py|[cm]?js):\s+" + re.escape(name) + r"\(([^()\n]*)\) +(.+)$",
            request,
            re.M,
        )
        if len(matches) != 1:
            continue
        fields, rule = matches[0]
        params = [p.strip() for p in fields.split(",")]
        if (
            len(set(params)) != len(params)
            or not all(p.isidentifier() for p in params)
            or len(params) != len(args)
        ):
            continue
        for pos, value in _contrasts(args, rule.lower()):
            alternate = [*args[:pos], value, *args[pos + 1 :]]
            if any(n == name and equal(a, alternate) for n, a, _ in covered):
                continue
            hint = encode([name, alternate])
            if len(hint) <= 104 and not find_secret(hint):
                return " Candidate [function,args] if valid: " + hint + "."
    from kaos.harness.decision_inputs import probe

    return probe(request, covered)


def _variants(body, name, args, expected):
    """Yield (input, answer) only for unconditional, explicitly stated laws."""
    import operator

    if len(args) != 1:
        return
    match = re.fullmatch(re.escape(name) + r"\(([A-Za-z_]\w*)\)\s+(.+)", body)
    if not match:
        return
    value = args[0]
    spec = " ".join(match[2].split())
    # Full match so that domain restrictions, exceptions and ranges cannot be lost.
    predicate = re.fullmatch(
        r"(?i:(?:takes|accepts) (?:any |an? )?(?:signed )?integer(?:s)?[.,;] "
        r"returns? (?:true (?:iff|if and only if) )?)"
        + re.escape(match[1])
        + r"\s*(>=|<=|==|!=|>|<)\s*(-?[0-9]{1,12})\.?",
        spec,
    )
    if predicate and type(value) is int and type(expected) is bool:
        compare = {
            ">=": operator.ge,
            "<=": operator.le,
            "==": operator.eq,
            "!=": operator.ne,
            ">": operator.gt,
            "<": operator.lt,
        }[predicate[1]]
        limit = int(predicate[2])
        if compare(value, limit) is expected:
            for n in (limit, limit - 1, limit + 1):
                yield n, compare(n, limit)
        else:
            yield value, compare(value, limit)  # veto inconsistent facts
        return
    sentences = {part.strip().lower() for part in spec.split(".")}
    if sentences & {"this function is idempotent", "applying it twice gives the same result"}:
        yield expected, expected
    if sentences & {"this function is an involution", "applying it twice restores the input"}:
        yield expected, value
    if isinstance(value, list) and value:
        if sentences & {"input order does not matter", "input order does not affect the result"}:
            yield value[::-1], expected
        if "duplicate entries do not affect the result" in sentences:
            yield value[:1] + value, expected


def _make_room(proposed, target, args, answer, facts, protected, known):
    """Replace only generated examples of this export. Keep other exports covered."""
    from kaos.harness.acceptance_examples import equal

    replaceable = []
    for i, case in enumerate(proposed):
        if (case["file"], case["call"]) != target:
            continue
        inputs = case["args"]
        if any(equal(inputs, a) for a, _ in protected):
            continue
        # The project still runs its own test. Replace only the planner's copy.
        if any(equal(inputs, a) and equal(case["expect"], e) for a, e in facts):
            proposed.pop(i)
            return
        if not any(equal(inputs, a) for a, _ in known):
            replaceable.append(i)

    # If reversing the rows changes the winner, keep both orders. One order
    # alone cannot rule out a fixed secondary sort key.
    completes_pair = (
        len(args) == 1
        and isinstance(args[0], list)
        and len(args[0]) == 2
        and any(equal(a, [args[0][::-1]]) and not equal(e, answer) for a, e in known)
    )
    # Give a directly supported case priority over the only unconfirmed
    # guess for this function, preserving the other functions in the plan.
    single = sum((c["file"], c["call"]) == target for c in proposed) == 1
    if len(replaceable) >= 2 or (replaceable and ((single and facts) or completes_pair)):
        proposed.pop(replaceable[-1])
    elif not replaceable and isinstance(answer, list):
        # Repeated short traces can all end just as a threshold is crossed.
        # Prefer one longer trace for the same function. Keep each length
        # already covered, and never trade away a saved or unconfirmed case.
        sizes = set()
        for i, c in enumerate(proposed):
            if (c["file"], c["call"]) != target or not isinstance(c["expect"], list):
                continue
            if any(equal(c["args"], a) for a, _ in protected):
                continue
            size = len(c["expect"])
            if size in sizes and 1 < size < len(answer):
                proposed.pop(i)
                return
            sizes.add(size)


def derived_examples(reference, visible, units, saved, imports, *, audit=None, recheck=()):
    """Cross-check against every literal assertion before touching a planner proposal."""
    from kaos.harness import acceptance_examples as checks, factory_inputs
    from kaos.harness.shared import find_secret

    from kaos.harness import decision_relations, language_checks

    reference = language_checks.bind(reference, visible, imports, units)
    if audit is not None:
        removed = language_checks.screen(reference, visible, units, saved, imports)
        if removed:
            audit["refuted"] = removed
    planning = units
    if recheck:
        from types import SimpleNamespace

        # Replay only the disputed inputs. The submitted predictions and the
        # patch output are both excluded from the source of expected values.
        planning = [
            SimpleNamespace(
                files=u.files,
                examples=[{k: c[k] for k in ("file", "call", "args")}
                          for c in recheck if c["file"] in u.files],
            )
            for u in units
        ]
    joined = decision_relations.derive(reference, visible, planning, saved, imports, audit=audit)
    corrections = []
    streams = []
    for name in dict.fromkeys([*joined, *(n for n, _, _ in visible)]):
        owners = [
            (u, path)
            for u in units
            for path in u.files
            if factory_inputs.interface_name(reference, path) == name
        ]
        if len(owners) != 1:
            continue
        unit, path = owners[0]
        if name not in joined and imports.get(name) != {path}:
            continue
        body = next(
            s for line in reference.splitlines() if (s := factory_inputs._contract(line, path))
        )
        facts = [(a, e) for n, a, e in visible if n == name]
        protected = [
            (c["args"], c["expect"])
            for group in saved
            for c in group["examples"]
            if (c["file"], c["call"]) == (path, name)
        ]
        variants = [([v], out) for a, e in facts for v, out in _variants(body, name, a, e)]
        variants.extend(joined.get(name, ()))
        known = facts + protected
        if any(
            checks.equal(a, b) and not checks.equal(e, y)
            for a, e in variants
            for b, y in known + variants
        ):
            continue
        pending = []
        for args, answer in variants:
            if any(checks.equal(a, args) for a, _ in known):
                continue
            def matches(c):
                return (c["file"] == path and c["call"] == name
                        and checks.equal(c["args"], args))

            if recheck and not any(matches(c) for c in recheck):
                continue
            candidate = dict(file=path, call=name, args=args, expect=answer)
            existing = next((c for c in unit.examples if matches(c)), None)
            if existing and checks.equal(existing["expect"], answer):
                known.append((args, answer))
                continue
            item = (unit, candidate, existing, facts, protected, known)
            (corrections if existing else pending).append(item)
        if pending:
            streams.append(pending)

    # Fix contradictions first, then alternate between exports. A prolific
    # helper must not consume the full budget before its caller is checked.
    from itertools import chain, zip_longest

    added = 0
    for item in chain(corrections, chain.from_iterable(zip_longest(*streams))):
        if not item:
            continue
        unit, candidate, existing, facts, protected, known = item
        args, answer = candidate["args"], candidate["expect"]
        if any(checks.equal(a, args) for a, _ in known):
            continue
        path, name = candidate["file"], candidate["call"]
        proposed = list(unit.examples)
        if existing:
            if existing not in proposed:
                continue
            proposed[proposed.index(existing)] = candidate
        else:
            if len(proposed) == 3 and name in joined:
                _make_room(proposed, (path, name), args, answer, facts, protected, known)
            proposed.append(candidate)
        try:
            new = checks.validate(proposed)
        except ValueError:
            continue
        if find_secret(checks.encode(candidate)):
            continue
        unit.examples[:] = new
        known.append((args, answer))
        if existing and audit is not None:
            audit["corrected"] = audit.get("corrected", 0) + 1
        added += 1
        if added == 3:
            break
    return added


async def expand(ws, command, permissions, hooks, reference, visible, units, saved, *, audit=None, recheck=()):
    from kaos.harness import factory_inputs
    from kaos.harness.shared import find_secret

    if not visible or not reference or len(reference) > 4000:
        return 0
    script = factory_inputs.test_path(command)
    text = await factory_inputs._read(ws, script, permissions, hooks, 4096)
    if not text:
        return 0
    try:
        facts = [c for c in factory_inputs._calls(script, text) if c]
        if len(facts) > 32:
            return 0
        names = {n for n, _, _ in facts}
        if any("@" in str(c) or find_secret(str(c)) for c in facts):
            return 0
        imports = {name: factory_inputs._imports(script, text, name) for name in names}
    except (ValueError, TypeError, SyntaxError, RecursionError, OverflowError):
        return 0
    return derived_examples(reference, facts, units, saved, imports, audit=audit, recheck=recheck)


def wrong_order(reference, case, result):
    """Require a literal return-order clause and identical values on both sides."""
    from kaos.harness import acceptance_examples as checks, factory_inputs

    if not isinstance(result, list) or not isinstance(case["expect"], list) or len(result) < 2:
        return False
    if factory_inputs.interface_name(reference, case["file"]) != case["call"]:
        return False
    spec = next(
        line for line in reference.splitlines() if factory_inputs._contract(line, case["file"])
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
            isinstance(v, list) and len(v) == 2 and all(type(n) is int for n in v) for v in result
        ):
            return False
    elif order == "lexicographic":
        if not all(isinstance(v, str) and v.isascii() for v in result):
            return False
    elif not all(type(v) is int for v in result):
        return False
    ordered = sorted(result, reverse=order == "descending")
    return checks.equal(case["expect"], ordered) and not checks.equal(result, ordered)


def order_source(reference, case, result):
    """Identify an explicit stable deduplication of a named helper's output."""
    from kaos.harness import decision_inputs, factory_inputs

    catalog = decision_inputs.interfaces(reference)
    target = catalog.get(case["call"])
    if not target or target[0] != case["file"] or len(target[1]) != len(case["args"]):
        return
    match = re.fullmatch(
        r"(?i:uses?|calls?) (\w+)\. (?i:return (?:distinct|unique) \w+ in (?:the )?order of "
        r"(first|last) (?:occurrence|appearance)(?:, earliest \2 (?:occurrence|appearance) first)?\.?)",
        " ".join(target[2].split()),
    )
    if not match or match[1] not in catalog:
        return
    path, params, _ = catalog[match[1]]
    if (path == target[0] or params != target[1] or path.endswith(".py") != target[0].endswith(".py")
            or factory_inputs.interface_name(reference, path) != match[1]
            or factory_inputs.interface_name(reference, target[0]) != case["call"]):
        return
    expected = case["expect"]
    if (not _identifiers(expected) or not _identifiers(result) or expected == result
            or len(set(result)) != len(result) or set(expected) != set(result) or len(expected) != len(result)):
        return
    return path, match[1], match[2].lower()


def _identifiers(values):
    return isinstance(values, list) and 2 <= len(values) <= 64 and (
        all(type(x) is int and abs(x) < 2**53 for x in values)
        or all(isinstance(x, str) and x.isascii() for x in values)
    )


def violates_order(sequence, order, expected):
    if not _identifiers(sequence) or len(sequence) == len(set(sequence)):
        return False
    last = order == "last"
    distinct = list(dict.fromkeys(reversed(sequence) if last else sequence))
    return (distinct[::-1] if last else distinct) == expected


def scope_contrast(request):
    """Suggest one counterexample when a scoped query selects competing records.

    The user may intend global selection. This is never a test oracle.
    """
    for paragraph in re.split(r"\n\s*\n", request[:12000]):
        if len(paragraph) > 2000 or re.search(
            r"\b(?:global(?:ly)?|across all|unique (?:ids?|keys?)|no duplicates|distinct (?:ids?|keys?))\b",
            paragraph,
            re.I,
        ):
            continue
        signature = re.search(r"\b\w+\(([\w, ]{3,160})\)", paragraph)
        if not signature:
            continue
        params = [word.strip() for word in signature[1].split(",")]
        if not 2 <= len(params) <= 8 or not all(p.isidentifier() for p in params):
            continue
        body = paragraph[signature.end() :]
        if not re.search(
            r"\b(?:highest|lowest|newest|oldest|latest|earliest|maximum|minimum|cheapest|deduplicat\w*|last wins)\b",
            body,
            re.I,
        ):
            continue
        key = re.search(r"\b(?:per|for each|by|same) [\x60']?(\w+)\b", body, re.I)
        if not key:
            continue
        for param in params:
            if key[1].lower() == param.lower():
                continue
            if re.search(
                r"\b(?:belonging to|within|for|matching|restricted to|inside|from) "
                r"(?:(?:the|that|each|given|specified|requested|selected|current) ){0,2}"
                r"[\x60']?" + re.escape(param) + r"\b",
                body,
                re.I,
            ):
                return (
                    "Check selection scope. Try the same key in two groups. "
                    "Can a stronger record outside the requested group hide a valid result?"
                )
    return ""


def rejection_candidates(request):
    """An unspecified failure convention is a question, never an inferred assertion."""
    if (
        not isinstance(request, str)
        or len(request) > 12000
        or not re.search(r"\b(?:reject\w*|invalid|malformed|disallow\w*)\b", request, re.I)
        or re.search(
            r"\b(?:throw\w*|rais\w*|exceptions?|panic\w*|errors?|false|null|none|undefined)\b",
            request,
            re.I,
        )
    ):
        return ()
    return tuple(dict.fromkeys(re.findall(r"\b([A-Za-z_]\w{0,64})\([\w, ]{1,160}\)", request)))[:8]


def predicate_contrast(names, content):
    """Recognize direct comparisons in a complete approved read. Never echo the file."""
    if not names or not isinstance(content, str) or len(content) > 4096:
        return ""
    numbered = content.splitlines()
    if not numbered or not all(line.startswith(f"{i:>6}\t") for i, line in enumerate(numbered, 1)):
        return ""
    source = "\n".join(line.split("\t", 1)[1] for line in numbered).strip()
    args = r"\(\s*([a-zA-Z_]\w*)\s*,\s*([a-zA-Z_]\w*)\s*\)"
    body = r"\s*([a-zA-Z_]\w*)\s*(?:===?|!==?|<=?|>=?)\s*([a-zA-Z_]\w*)\s*;?"
    for prefix, suffix in [(r"exports\.", r"\s*=\s*"), (r"def\s+", r"\s*")]:
        js = prefix.startswith("exports")
        match = re.fullmatch(
            prefix + r"(\w+)" + suffix + args + (r"\s*=>" if js else r"\s*:\s*return\s+") + body,
            source,
        )
        if match and match[1] in names and {match[2], match[3]} == {match[4], match[5]}:
            return (
                "The existing predicate returns a Boolean. Check that rejected inputs "
                "return false without throwing unless the contract requires an exception."
            )
    return ""
