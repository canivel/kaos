"""Derive test cases from prose and project observations, without executing a patch.

Every transformation has its own evidence requirements. A word identifying an
operation is never sufficient by itself to supply an expected value.
"""

import re

from kaos.harness.acceptance_examples import encode, equal


def bind(reference, facts, imports, units):
    """Attach a plain signature in a request to its unique direct test import."""
    lines = reference.splitlines()
    for name in {n for n, _, _ in facts}:
        paths = imports.get(name, set())
        if len(paths) != 1:
            continue
        path = next(iter(paths))
        matches = [
            i
            for i, line in enumerate(lines)
            if re.match(rf"^(?:[Ii]mplement |[Ff]ix )?{re.escape(name)}\([^()]*\)\s+", line)
        ]
        if len(matches) == 1:
            i = matches[0]
            lines[i] = path + ": " + lines[i][lines[i].index(name + "(") :]
    # A short standalone request can omit the signature when the visible
    # test identifies one unary export in the only assigned file.
    names = {n for n, _, _ in facts}
    files = [path for u in units for path in u.files]
    if len(names) == len(files) == 1 and all(len(a) == 1 for _, a, _ in facts):
        name = next(iter(names))
        body = " ".join(reference.split())
        if (
            imports.get(name) == {files[0]}
            and len(body) <= 450
            and "(" not in body
            and ":" not in body
            and "@" not in body
        ):
            return f"{files[0]}: {name}(value) {body}"
    return "\n".join(lines)


def _column(params, args, rule):
    """Find the query sequence, never a data table of the same length."""
    lists = [i for i, v in enumerate(args) if isinstance(v, list)]
    if len(lists) == 1:
        return lists[0]
    marked = [
        i
        for i in lists
        if re.search(r"\b(?:queries|requests|lookups|requested|probes)\b", params[i].lower())
    ]
    if len(marked) == 1:
        return marked[0]
    # e.g. "at each requested integer time" plus a parameter called times
    explicit = [
        i
        for i in lists
        if re.search(
            rf"\b(?:requested|query|given|supplied) (?:integer )?{re.escape(params[i].lower().removesuffix('s'))}s?\b",
            rule,
        )
    ]
    if len(explicit) == 1:
        return explicit[0]


def _sequence(params, rule, facts, single_slot):
    # A point lookup is independent of prior lookups. A running result only
    # depends on the prefix. The two properties imply different transformations.
    ordered = re.search(
        r"\b(?:in (?:the |their )?(?:same |original |input |query |request |requested |given |supplied )+order|keep (?:the )?(?:query|request|input) order|preserve (?:the )?(?:query|request|input) order)\b",
        rule,
    )
    # One output per request does not imply that reordering is valid.
    # Require independence or an explicit pointwise mapping to one helper.
    independent = re.search(r"\bindependent(?:ly)?\b", rule) or re.fullmatch(
        r"(?:use|call|apply) \w+ (?:to |for )?each \w+\. "
        r"(?:return|report|give) one (?:answer|value|result) per (?:query|request|lookup) "
        r"in (?:the )?(?:same|input|original) order\.?", rule,
    )
    if independent and re.search(
        r"\b(?:previous|prior|earlier|preceding|stateful|running|cumulative|shared|"
        r"consume\w*|deplet\w*|depend\w*|after each|so far)\b", rule,
    ):
        return
    stream = re.search(
        r"\b(?:running|cumulative|so far|prefix sums?|after (?:every|each) (?:input|item|event|action|reading|step|change))\b",
        rule,
    )
    if stream and re.search(
        r"\b(?:per|group|by key|summary|indices|positions|unique|pairs|rows of|count of|batch)\b",
        rule,
    ):
        return
    if not ((ordered and independent) or stream):
        return
    if re.search(
        r"\b(?:sorted queries|ascending order|strictly increasing|nondecreasing|chronological queries|fixed length|minimum length|at least \d+ (?:items|queries)|next event|lookahead|future|remaining|final total)\b",
        rule,
    ):
        return
    seen = {}
    probes = []
    for args, out in facts:
        i = _column(params, args, rule)
        if i is None or not isinstance(out, list) or len(args[i]) != len(out):
            return
        seq = args[i]
        if len(seq) > 32 or stream and isinstance(seq[0] if seq else None, (list, dict)):
            return

        def change(v):
            return args[:i] + [v] + args[i + 1 :]

        for j, y in enumerate(out):
            key = encode(change(seq[: j + 1] if stream else [seq[j]]))
            if key in seen and not equal(seen[key], y):
                return
            seen[key] = y
        if len(seq) < 2 or all(equal(y, out[0]) for y in out):
            continue
        if not stream:
            batch = [(change(seq[::-1]), out[::-1])]
            if not re.search(r"\b(?:unique|distinct|once|duplicates?)\b", rule):
                batch.append((change([seq[-1], *seq, seq[-1]]), [out[-1], *out, out[-1]]))
            # Combine reordering and repetition if only one slot is available.
            probes.extend(reversed(batch) if single_slot else batch)
        probes.append((change(seq[:-1]), out[:-1]))
    yield from probes


def _limit(params, rule, facts):
    """Taking a prefix is nested, including the empty prefix if expressly legal."""
    for i, param in enumerate(params):
        p = re.escape(param.lower())
        if not re.search(rf"\b(?:first|top|last) {p}\b", rule) or not re.search(
            rf"\b(?:{p} (?:is |must be )?(?:a )?non[- ]?negative|{p}\s*>=\s*0|non[- ]?negative (?:integer )?{p}|{p} (?:can|may) be zero)\b",
            rule,
        ):
            continue
        if re.search(
            r"\b(?:ties included|include ties|including ties|all ties|sample|random|exactly|per group|reorder|reverse|at least|when zero|zero means|unlimited)\b",
            rule,
        ):
            return
        if not all(
            type(a[i]) is int and a[i] >= 0 and isinstance(e, list) and len(e) <= a[i]
            for a, e in facts
        ):
            return
        for args, answer in facts:
            if not args[i] or not answer:
                continue
            yield args[:i] + [0] + args[i + 1 :], []
            if len(answer) > 1 and re.search(rf"\bfirst {p}\b", rule):
                yield args[:i] + [1] + args[i + 1 :], answer[:1]


def _numeric(rule, facts):
    """Use the entire observed trace to disambiguate running arithmetic."""
    if not re.search(r"\b(?:running|cumulative|prefix|so far)\b", rule):
        return
    if re.search(
        r"\b(?:round|window|reset|ignore|skip|excluding|initial|starting|cap|clip|limit|absolute|positive|negative|modulo|sorted|unique|distinct|weighted|percentage|until)\w*\b",
        rule,
    ):
        return
    families = [
        (r"sums?|totals?", lambda a, b: a + b),
        (r"min(?:imum|ima)?s?|lowest|smallest", min),
        (r"max(?:imum|ima)?s?|highest|largest", max),
    ]
    ops = [op for words, op in families if re.search(r"\b(?:" + words + r")\b", rule)]
    if len(ops) != 1 or not re.search(r"\b(?:integers?|numbers?|signed|values)\b", rule):
        return

    def trace(seq):
        result = []
        for x in seq:
            result.append(ops[0](result[-1], x) if result else x)
        return result

    if not all(
        len(a) == 1
        and isinstance(a[0], list)
        and len(a[0]) <= 32
        and all(type(v) is int and abs(v) < 2**40 for v in a[0])
        and equal(trace(a[0]), e)
        for a, e in facts
    ):
        return
    for (seq,), _ in facts:
        if len(set(seq)) >= 2:
            # A signed domain admits negative values and zero. Exercise both
            # sides of the neutral element before rearranging familiar values.
            if re.search(r"\bsigned integers?\b", rule) and not re.search(
                r"\b(?:nonzero|non-zero|between|range|from [1-9]|only|at least|greater|less|below|above|within|ascending|increasing)\b",
                rule,
            ):
                n = min(abs(v) for v in seq if v)
                for alt in ([-n, -n - 1, -n], [0, n, -n]):
                    yield [alt], trace(alt)
            for alt in [seq[::-1], [seq[0], seq[-1], seq[0]]]:
                yield [alt], trace(alt)


def _winner(rule):
    """Require a row schema, a named objective, a result field and tie direction."""
    fields = re.findall(r"\[([a-z_]\w*(?:,\s*[a-z_]\w*)+)\]", rule)
    if len(fields) != 1 or re.search(
        r"\b(?:then|secondary|unless|valid|positive|negative|discard|filter|eligible|only|except|without|latest time|by date|lexicographic|weighted|absolute|priority order|per|group|within)\w*\b",
        rule,
    ):
        return
    schema = [x.strip() for x in fields[0].split(",")]
    targets = re.findall(
        r"\b(highest|largest|greatest|maximum|smallest|lowest|minimum|least) (\w+)", rule
    )
    results = re.findall(
        r"\b(?:return|returns|give|output|report|choose|pick|select|send back) (?:the )?(\w+)", rule
    )
    returned = {r for r in results if r in schema}
    if len(targets) != 1 or len(returned) != 1 or targets[0][1] not in schema:
        return
    if not re.search(r"\b(?:tie|ties|tied|equal|same)\b", rule):
        return
    if re.search(
        r"\b(?:first|last|earliest|latest|earlier|later) (?:date|timestamp|time|year|day)\b", rule
    ):
        return
    first = bool(re.search(r"\b(?:first|earlier|earliest)\b", rule))
    last = bool(re.search(r"\b(?:last|later|latest)\b", rule))
    if first == last:
        return
    policy = "first" if first else "last"
    comp = "highest" if targets[0][0] in ("highest", "largest", "greatest", "maximum") else "lowest"
    return f"takes [{fields[0]}] rows. Return the {returned.pop()} of the {policy} row with the {comp} {targets[0][1]}."


def _threshold(rule, params, facts):
    if len(params) != 1:
        return
    match = re.fullmatch(
        r"(?:(?:accepts?|takes?) (?:any |an? )?(?:signed )?(?:integer|whole number)s?[.,;] )?"
        r"(?:return(?:s)? true (?:only )?(?:if|when|iff)|(?:is|are) (?:valid|allowed|eligible) (?:if|when)) "
        r"(?:(?:the )?(?:input|value|number|" + re.escape(params[0].lower()) + r") (?:is )?)?"
        r"(at least|no less than|at most|no more than|less than|below|under|greater than|above|over) (-?\d{1,12})"
        r"(?:[,;] (?:otherwise |else )?(?:return )?false(?: otherwise)?)?\.?",
        rule,
    )
    if not match:
        return
    n = int(match[2])

    def check(v):
        return {
            "at least": v >= n,
            "no less than": v >= n,
            "at most": v <= n,
            "no more than": v <= n,
            "less than": v < n,
            "below": v < n,
            "under": v < n,
            "greater than": v > n,
            "above": v > n,
            "over": v > n,
        }[match[1]]

    if all(type(a[0]) is int and check(a[0]) is e for a, e in facts):
        for value in (n, n - 1, n + 1):
            yield [value], check(value)


def _text(rule, facts):
    """A validated ordered composition of elementary ASCII transformations."""
    if not re.search(r"\bascii\b", rule):
        return
    steps = []
    for part in re.split(r", (?:and )?| (?:and |then )+", rule.rstrip(".")):
        if re.fullmatch(
            r"(?:strip|trim)s? (?:the )?(?:surrounding whitespace|an ascii string|ascii whitespace|spaces)",
            part,
        ):
            steps.append(str.strip)
        elif re.fullmatch(r"(?:lowercase|uppercase)s?(?: it| ascii| the text)?", part):
            steps.append(str.lower if part.startswith("lower") else str.upper)
        elif re.fullmatch(
            r"(?:convert|replace|turn)s? underscores (?:to|into|with) (?:dashes|hyphens)", part
        ):
            steps.append(lambda x: x.replace("_", "-"))
        elif re.fullmatch(
            r"replaces? (?:every|each) run of whitespace with (?:one|a) (?:dash|hyphen)", part
        ):
            steps.append(lambda x: re.sub(r"\s+", "-", x))
        else:
            return

    def run(x):
        for step in steps:
            x = step(x)
        return x

    if len(steps) >= 2 and all(
        len(a) == 1 and isinstance(a[0], str) and a[0].isascii() and run(a[0]) == e
        for a, e in facts
    ):
        for args, _ in facts:
            x = args[0].strip()
            if x:
                # Combine case, trimming and the documented separator in the
                # first check so a small assignment exercises the whole pipeline.
                sep = "__" if "underscores" in rule else "\t "
                for t in (
                    " " + x.swapcase() + sep + x + " ",
                    " " + x.swapcase() + " ",
                    x + sep + x,
                ):
                    yield [t], run(t)


def infer(params, description, facts, choose, *, single_slot=False):
    if not facts or len(description) > 600 or any(len(a) != len(params) for a, _ in facts):
        return
    rule = " ".join(description.lower().split())
    if re.search(
        r"\b(?:unless|except|instead|otherwise use|special|provided|without|never|not|don't|ignore|only if|restricted|invalid|must be unique|disallow|excluding|conditional|fallback if|discount|bonus|penalty|disabled|ties? (?:go|goes) to (?:the )?(?:lowest|highest))\b",
        rule,
    ):
        return
    if re.search(r"\b(?:if|when|otherwise)\b", rule) and not re.search(
        r"\b(?:if|when) (?:tied|equal|\w+ tie|there is a tie)\b", rule
    ):
        yield from _threshold(rule, params, facts)
        return
    if len(params) == 1 and (canonical := _winner(rule)):
        yield from choose(canonical, facts)
    yield from _threshold(rule, params, facts)
    yield from _limit(params, rule, facts)
    if re.search(r"\b(?:running|cumulative|prefix|so far)\b", rule):
        yield from _numeric(rule, facts)
        return
    yield from _sequence(params, rule, facts, single_slot)
    yield from _text(rule, facts)


def _numbers(value):
    return (
        isinstance(value, list)
        and len(value) <= 64
        and all(type(x) is int and 0 < x < 2**40 for x in value)
    )


def _conserves(args, result):
    """Pairwise addition preserves the total. Each merge shortens the list by one."""
    if len(args) != 1 or not _numbers(args[0]) or not isinstance(result, list) or len(result) != 2:
        return None
    values, count = result
    if not _numbers(values) or type(count) is not int:
        return None
    return sum(args[0]) == sum(values) and len(args[0]) - len(values) == count >= 0


def _cycles(params, text, helper):
    """Recognize a repeated padded string and validate offsets modulo its period."""
    if len(params) != 4 or len(helper[1]) != 2 or params[:2] != helper[1]:
        return
    gap, offset, width = [re.escape(p.lower()) for p in params[1:]]
    # Require both the padding operation and a zero-based cyclic read.
    source = helper[2].lower()
    if re.search(
        r"\b(?:unless|except|reverse|truncate|strip|trim|one.based|uppercase|lowercase|before|limit|skip|remove|subtract|negative offset means)\b",
        text + " " + source,
    ):
        return
    if not (
        re.search(r"\bascii\b", source)
        and re.search(
            rf"\b(?:followed by|appends?|plus|suffixed with|padded on the right with) {gap} spaces\b",
            source,
        )
        and re.search(rf"\b{width} (?:characters|chars)\b", text)
        and re.search(r"\b(?:repeated|repeating|cyclic|wraps? around|wraparound|circular)\b", text)
        and re.search(
            rf"\b(?:start(?:ing|s)? (?:at|from)|from index|at position) (?:any )?(?:signed )?(?:integer )?{offset}\b",
            text,
        )
    ):
        return

    def calculate(args):
        if len(args) != 4:
            return
        s, g, o, w = args
        if (
            not isinstance(s, str)
            or not s
            or not s.isascii()
            or len(s) > 256
            or not all(type(v) is int for v in (g, o, w))
            or not (0 <= g <= 256 and 0 < w <= 256 and abs(o) < 2**40)
        ):
            return
        cycle = s + " " * g
        return "".join(cycle[(o + i) % len(cycle)] for i in range(w))

    return calculate


def _partition_conflicts(description, params, observed, stored, plans):
    """Only a lossless ordered partition can be checked by flattening it.

    The contract supplies the invariant, a literal project example confirms it.
    No prediction about where a group ends is needed.
    """
    if not observed or len(params) not in (1, 2):
        return []
    rule = " ".join(description.lower().split())
    match = re.fullmatch(
        r"(?:in order, )?(?:split|pack|divide|partition|group) (?:the )?(?:positive integer )?(\w+) "
        r"into (?:contiguous|consecutive) (?:groups|chunks|blocks|batches|segments)"
        r"(?: without exceeding (\w+))?\. "
        r"(?:start a new (?:batch|group|block|chunk|segment) only when necessary\. )?"
        r"(?:all \1 fit individually\. )?return (?:arrays|lists|groups|batches) of \1\.?",
        rule,
    )
    if not match or tuple(v for v in match.groups() if v) != tuple(p.lower() for p in params):
        return []

    def intact(args, out):
        if (len(args) != len(params) or not _numbers(args[0]) or not args[0]
                or not isinstance(out, list) or not all(_numbers(group) for group in out)):
            return None
        if len(args) == 2 and (type(args[1]) is not int or args[1] < max(args[0])):
            return None
        return [x for group in out for x in group] == args[0]

    if (not all(intact(a, e) for a, e in observed + stored)
            or not any(len(out) > 1 and any(len(g) > 1 for g in out) for _, out in observed)):
        return []
    return [c for c in plans if intact(c["args"], c["expect"]) is False
            and not any(equal(a, c["args"]) for a, _ in observed + stored)]


def screen(reference, facts, units, saved, imports):
    """Remove impossible planner guesses only. Never edit user or saved tests."""
    from kaos.harness.decision_inputs import interfaces
    from kaos.harness.factory_inputs import interface_name

    catalog = interfaces(reference)
    protected = [c for group in saved for c in group["examples"]]
    removed = 0
    for name, (path, params, body) in catalog.items():
        if imports.get(name) == {path} and interface_name(reference, path) == name:
            facts_here = [(a, e) for n, a, e in facts if n == name]
            saved_here = [(c["args"], c["expect"]) for c in protected
                          if (c["file"], c["call"]) == (path, name)]
            for unit in units:
                plans = [c for c in unit.examples if path in unit.files
                         and (c["file"], c["call"]) == (path, name)]
                for case in _partition_conflicts(body, params, facts_here, saved_here, plans):
                    unit.examples.remove(case)
                    removed += 1
        dep = re.match(r"(?i:uses?|calls?|with|applies) (\w+)\b", body)
        if not dep or dep[1] == name or dep[1] not in catalog or imports.get(name) != {path}:
            continue
        helper = catalog[dep[1]]
        if (
            path.endswith(".py") != helper[0].endswith(".py")
            or interface_name(reference, path) != name
            or interface_name(reference, helper[0]) != dep[1]
            or imports.get(dep[1], {helper[0]}) != {helper[0]}
        ):
            continue
        rule = " ".join(body.lower().split())
        observed = [(a, e) for n, a, e in facts if n == name]
        if not observed or any(
            equal(a, b) and not equal(e, y) for a, e in observed for b, y in observed
        ):
            continue
        cycle = _cycles(params, rule, helper)
        # For a sequence of pairwise reductions, both length and mass must
        # balance. Do not infer which particular pairs must have been reduced.
        step = helper[2].lower()
        merging = (
            len(params) == 1
            and len(helper[1]) == 2
            and not re.search(
                r"\b(?:except|unless|ignore|skip|bonus|discard|double|remove|drop|limit|multiply|cap|subtract|penalty|round|reset|modulo)\w*",
                rule + " " + step,
            )
            and re.search(r"\b(?:start(?:s|ing)? empty|initially empty|from (?:an )?empty)\b", rule)
            and re.search(
                r"\[(?:final |remaining )?\w+,\s*(?:(?:number|count) of (?:individual )?merges|merge count|merges)\]",
                rule,
            )
            and re.search(
                r"\b(?:append|insert|push|add)s? (?:one |a |the )?(?:positive )?(?:integer|item|value|number)\b",
                step,
            )
            and re.search(r"\b(?:two|pair|both)\b", step)
            and re.search(
                r"\b(?:replace|combine|merge)\w* [^.]{0,70}\b(?:their|the|its) sum\b", step
            )
        )
        if cycle:
            if not any(len(a) == 4 and type(a[2]) is int and a[2] != 0 for a, _ in observed) or any(
                cycle(a) is None or cycle(a) != e for a, e in observed
            ):
                continue
        elif (
            not merging
            or not all(_conserves(a, e) for a, e in observed)
            or not any(e[1] > 0 for _, e in observed)
        ):
            continue

        def invalid(file, call, args, out):
            if (file, call) == (path, name):
                if cycle:
                    expected = cycle(args)
                    return expected is not None and expected != out
                return _conserves(args, out) is False
            if merging and (file, call) == (helper[0], dep[1]) and len(args) == 2:
                vals, x = args
                return (
                    _numbers(vals) and _numbers([x]) and _numbers(out) and sum(vals) + x != sum(out)
                )
            return False

        if any(invalid(c["file"], c["call"], c["args"], c["expect"]) for c in protected):
            continue
        if any(invalid(helper[0], n, a, e) for n, a, e in facts if n == dep[1]):
            continue
        for unit in units:
            for c in unit.examples[:]:
                if (
                    c["file"] in unit.files
                    and invalid(c["file"], c["call"], c["args"], c["expect"])
                    and not any(c["call"] == n and equal(c["args"], a) for n, a, _ in facts)
                ):
                    unit.examples.remove(c)
                    removed += 1
    return removed


def contrast(case, facts):
    """Classify a single changed argument without returning any expected outputs."""
    for name, args, out in facts:
        if name != case["call"] or len(args) != len(case["args"]):
            continue
        changed = [(a, b) for a, b in zip(args, case["args"]) if not equal(a, b)]
        if len(changed) != 1:
            continue
        a, b = changed[0]
        if (
            isinstance(a, list)
            and equal(a[::-1], b)
            and isinstance(out, list)
            and len(out) == len(a)
            and equal(case["expect"], out[::-1])
        ):
            return "permutation"
        if type(a) is int and type(b) is int and b == 0 and case["expect"] == []:
            return "zero_limit"
    return "input"


def _prefix_lengths(facts):
    """Join the exact post-event states asserted by the project for every prefix."""
    lengths = {}
    for args, value in facts:
        events = args[0]
        if not all(isinstance(v, list) or isinstance(v, str) and v.isascii()
                   for v in (events, value)) or len(events) > 64:
            return
        lengths[encode(events)] = len(value)
    for args, _ in facts:
        events = args[0]
        trace = [lengths.get(encode(events[:i])) for i in range(1, len(events) + 1)]
        if trace and None not in trace:
            yield args, trace


def _unused(params, helper, rule, facts):
    """Project a documented capacity over groups already asserted by the project.

    Do not infer how to group items. Only unambiguous integer weights and
    printable ASCII have the same measure in both supported runtimes.
    """
    match = re.fullmatch(
        r"(?:(sum|total|maximum|minimum) (?:of )?)?(squared )?unused (width|capacity|space) "
        r"(?:(?:on|over|across) all(?: (?:except|but) the (?:final|last) (\w+)| (\w+)s)"
        r"|(?:in|for) each (\w+))(?:\. unused \3 cannot be negative)?",
        rule,
    )
    if not match or len(params) != 2 or not facts:
        return
    op, squared, measure, omit_last, all_items, each = match.groups()
    group = omit_last or all_items or each
    if not group or (not op and not each) or group not in {
        "row", "line", "group", "chunk", "block", "batch", "bin", "segment",
    }:
        return
    # The helper must explicitly identify the bound and the units it groups.
    spec = " ".join(helper.split())
    limit = re.escape(params[1])
    if not re.search(rf"\b{group}(?:es|s)\b", spec, re.I) or not re.search(
        rf"\b(?i:{measure} (?:at most|limit|of|<=)|without exceeding) {limit}(?=[., ]|$)", spec
    ) or re.search(r"\b(?:pixels?|bytes?|tabs?|font|columns?|padding|overhead|rounding)\b", spec, re.I):
        return
    rows = []
    for args, values in facts:
        bound = args[1]
        if (type(bound) is not int or not 0 < bound <= 10**6
                or not isinstance(values, list) or not 1 <= len(values) <= 64):
            return
        if measure == "width" and all(
            isinstance(v, str) and v.isascii() and v.isprintable() for v in values
        ):
            sizes = list(map(len, values))
        elif measure != "width" and all(_numbers(v) for v in values) and re.search(
            r"\b(?:weights|sizes|lengths)\b", spec, re.I
        ):
            sizes = list(map(sum, values))
        else:
            return
        if omit_last:
            sizes = sizes[:-1]
        if not sizes or (max(sizes) > bound and "cannot be negative" not in rule):
            continue
        remaining = [max(0, bound - size) ** (2 if squared else 1) for size in sizes]
        rows.append((args, {"sum": sum, "total": sum, "maximum": max, "minimum": min}.get(
            op, list
        )(remaining)))
    yield from rows


def reduction(params, text, catalog, lookup):
    """Project a known numeric trace through a named, unconditional reduction.

    Only project assertions supply the trace. No worker or planner outputs are
    eligible. Require matching argument names and an explicit helper link.
    """
    match = re.fullmatch(r"(?i:uses?|calls?|runs?) (\w+)(?:\. | (?i:to |and ))(.+)", text)
    if not match or match[1] not in catalog or catalog[match[1]][1] != params:
        return
    description = match[2].lower().rstrip(".")
    rule = re.sub(r"^(?:return|give|report|compute|calculate|find) (?:the )?", "", description)
    if "unused " in rule:
        yield from _unused(params, catalog[match[1]][2], rule, lookup(match[1], len(params)))
        return
    if len(params) == 1 and re.fullmatch(
        r"(?:(?:text|state|list|queue|output|result) )?length after each (?:action|event|operation|step|input)",
        rule,
    ):
        yield from _prefix_lengths(lookup(match[1], 1))
        return
    magnitude = re.fullmatch(
        r"(?:largest|greatest|maximum) (?:amount|distance|shortfall|deficit) (?:below|under) "
        r"(zero|-?\d{1,10})(?: as (?:a )?positive (?:integer|number|value))?,? (?:or|otherwise) (?:0|zero) (?:if (?:none|never (?:negative|below|lower))|otherwise)",
        rule,
    )
    aggregate = re.fullmatch(
        r"(sum|total|minimum|maximum|range|length|count) of (?:the )?(?:resulting |returned )?(?:values|results|outputs|numbers|readings)",
        rule,
    )
    if magnitude and "never negative" in rule and magnitude[1] not in {"zero", "0"}:
        return
    distinct = re.fullmatch(
        r"(?:count|number) of (?:distinct|unique) (?:values|results|outputs|numbers|readings)", rule
    )
    if not (aggregate or magnitude or distinct):
        return
    grounded = lookup(match[1], len(params))
    if not all(
        isinstance(v, list)
        and 1 <= len(v) <= 64
        and all(type(x) is int and abs(x) < 2**40 for x in v)
        for _, v in grounded
    ):
        return
    for args, values in grounded:
        if magnitude:
            bound = 0 if magnitude[1] == "zero" else int(magnitude[1])
            yield args, max(0, bound - min(values))
        elif distinct:
            yield args, len(set(values))
        else:
            op = {
                "sum": sum,
                "total": sum,
                "minimum": min,
                "maximum": max,
                "range": lambda v: max(v) - min(v),
                "length": len,
                "count": len,
            }
            yield args, op[aggregate[1]](values)
