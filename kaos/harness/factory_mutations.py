"""Bounded differential probes for an explicitly approved, known-good snapshot."""

import ast
import io
import re
import tokenize
from itertools import zip_longest

from kaos.harness import acceptance_examples as checks, example_review, regression
from kaos.harness.shared import find_secret

_OPERATORS = {
    "<": "<=",
    ">": ">=",
    "<=": "<",
    ">=": ">",
    "==": "!=",
    "!=": "==",
    "===": "!==",
    "!==": "===",
}


def variants(path, data):
    """One comparison per copy. Never rewrite a string, comment or JS template."""
    if len(data) > 32768:
        return
    try:
        source = data.decode()
        if find_secret(source):
            return
        if path.endswith(".py"):
            ast.parse(source)
            lines = source.splitlines(keepends=True)
            for token in tokenize.generate_tokens(io.StringIO(source).readline):
                if token.type != tokenize.OP or token.string not in _OPERATORS:
                    continue
                n, offset = token.start
                i = sum(map(len, lines[: n - 1])) + offset
                yield (
                    source[:i]
                    + _OPERATORS[token.string]
                    + source[i + len(token.string) :]
                ).encode()
        else:
            # Ignore strings/comments. Stop on ambiguous regex, templates or division.
            pattern = r"""//[^\n]*|/\*[\s\S]*?\*/|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[/'"`]|[<>=!]+"""
            for match in re.finditer(pattern, source):
                op = match.group()
                if op in ("/", "'", '"', "`"):
                    return
                if op in _OPERATORS:
                    yield (
                        source[: match.start()] + _OPERATORS[op] + source[match.end() :]
                    ).encode()
    except (SyntaxError, UnicodeError, tokenize.TokenError, ValueError, RecursionError):
        return


def _numbers(value, path=()):
    """Collect small integer leaves without guessing an application's field names."""
    if type(value) is int and abs(value) <= 2**31:
        yield path, value
    elif len(path) < 4:
        if isinstance(value, list):
            for i, child in enumerate(value):
                yield from _numbers(child, (*path, i))
        elif isinstance(value, dict):
            for key in sorted(value):
                yield from _numbers(value[key], (*path, key))


def _ties(call):
    from copy import deepcopy
    from itertools import islice

    leaves = list(islice(_numbers(call["args"]), 16))
    if not leaves:
        return
    # A scalar control can meet a boundary in a record or a second argument.
    # Prefer crossing arguments to changing two fields on the same object.
    for path, old in sorted(leaves, key=lambda pair: len(pair[0])):
        for other, value in leaves:
            if path[0] == other[0] or value == old:
                continue
            # When copying a record field into a scalar control, avoid
            # crossing zero or inverting two controls. Direct comparisons
            # between scalar arguments still need exact equality probes.
            if len(path) == 1 and len(other) > 1:
                if old and (not value or (old < 0) != (value < 0)):
                    continue
                if any(
                    type(x) is int and min(old, value) < x < max(old, value)
                    for x in call["args"]
                ):
                    continue
            args = deepcopy(call["args"])
            node = args
            for index in path[:-1]:
                node = node[index]
            node[path[-1]] = value
            yield "tie inputs", dict(call, args=args)


def _interactions(call):
    """Exercise relations between observed values without assuming field names."""
    args = call["args"]
    for pos, values in enumerate(args):
        if not isinstance(values, list) or len(values) < 2:
            continue

        def replace(rows):
            return dict(call, args=[*args[:pos], rows, *args[pos + 1 :]])

        a, b = values[:2]
        if type(a) is type(b) is int:
            yield "equal elements", replace([a, a, *values[2:]])
            distances = [abs(b - a), a + b]
        elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and a:
            distances = []
            if type(a[0]) is type(b[0]) is int:
                distances.append(abs(a[0] - b[0]))
            if len(a) > 1 and type(a[0]) is type(b[0]) in (int, str):
                yield "repeat key", replace([a, [a[0], *b[1:]], *values[2:]])
            if (
                len(a) == 2
                and all(type(x) is int for x in [*a, *b])
                and a[0] < a[1] < b[1]
            ):
                yield "touching intervals", replace([a, [a[1], b[1]], *values[2:]])
        else:
            continue
        for i, x in enumerate(args):
            if type(x) is not int or x <= 0:
                continue
            for y in distances:
                if 0 < y <= 2**31 and y != x:
                    yield (
                        "pair boundary",
                        dict(call, args=[*args[:i], y, *args[i + 1 :]]),
                    )


def changes(seed):
    call = {k: v for k, v in seed.items() if k != "expect"}
    from itertools import islice

    yield from islice(_interactions(call), 3)
    yield from islice(_ties(call), 4)
    args = call["args"]
    for i, value in enumerate(args):
        if type(value) is int:
            candidates = [("lower", value - 1), ("higher", value + 1), ("zero", 0)]
        elif isinstance(value, list):
            candidates = [
                ("reverse", value[::-1]),
                ("repeat first", value[:1] + value),
                ("remove last", value[:-1]),
                ("empty", []),
            ]
        elif isinstance(value, str):
            candidates = [("swap case", value.swapcase()), ("remove last", value[:-1])]
        else:
            continue
        for label, changed in candidates:
            yield label, dict(call, args=args[:i] + [changed] + args[i + 1 :])
    for item in example_review.boundaries([call]):
        yield "boundary", item


def _alternate(streams):
    """Share a fixed probe budget even when the first input has many fields."""
    for group in zip_longest(*streams):
        for i, value in enumerate(group):
            if value is not None:
                yield i, value


async def strengthen(session, snapshot, seeds):
    """Select stable examples that catch additional mutations, then observed invariants."""
    rows = list(seeds)
    links = {}
    seen = {checks._key(c) for c in seeds}
    if len(seeds) < 3:
        for index, (label, call) in _alternate([changes(seed) for seed in seeds]):
            case = dict(call, expect=None)
            key = checks._key(case)
            if (
                key in seen
                or len(checks.encode(case)) > 3800
                or find_secret(checks.encode(case))
            ):
                continue
            links[len(rows)] = (index, label)
            rows.append(case)
            seen.add(key)
            if len(rows) >= 10:
                break
    workers = [dict(number=i + 1, examples=[case]) for i, case in enumerate(rows)]

    async def observe(replacement=None):
        results = await checks.evaluate(
            session,
            snapshot,
            workers,
            lambda: None,
            capture=True,
            replacement=replacement,
        )
        return {
            r["worker"] - 1: r["captured"]
            for r in results
            if "captured" in r and not find_secret(checks.encode(r["captured"]))
        }

    first, second = await observe(), await observe()
    stable = {
        i: v for i, v in first.items() if i in second and checks.equal(v, second[i])
    }
    for i, seed in enumerate(seeds):
        if i not in stable or not checks.equal(stable[i], seed["expect"]):
            raise ValueError(
                "Reference behavior changed during probing. Nothing was saved."
            )
    hits = {i: set() for i in stable}
    attempted = 0
    paths = dict.fromkeys(c["file"] for c in seeds)
    sources = [(path, regression._read(session.workspace.root, path)) for path in paths]
    streams = [variants(path, original) for path, original in sources]
    for index, proposed in _alternate(streams):
        if attempted >= 4:
            break
        path, original = sources[index]
        attempted += 1
        replacement = path, original, proposed
        result = await observe(replacement)
        differences = [
            i
            for i, v in stable.items()
            if i in result and not checks.equal(v, result[i])
        ]
        if differences:
            repeat = await observe(replacement)
            for i in differences:
                if i in repeat and checks.equal(repeat[i], result[i]):
                    hits[i].add(attempted)
    chosen = list(seeds)
    covered = set().union(*(hits[i] for i in range(len(seeds))))
    audit = dict(attempted=attempted, initial=len(covered), relations=[])
    while len(chosen) < 3 and links:
        options = []
        used = {relation["transform"] for relation in audit["relations"]}
        for i, (origin, transform) in links.items():
            if i not in stable:
                continue
            invariant = checks.equal(stable[origin], stable[i])
            options.append(
                (
                    len(hits[i] - covered),
                    invariant,
                    transform not in used,
                    transform == "reverse",
                    -i,
                )
            )
        if not options:
            break
        gain, invariant, _, _, negative = max(options)
        i = -negative
        origin, label = links.pop(i)
        if not (gain or invariant):
            break
        try:
            candidate = checks.validate([*chosen, dict(rows[i], expect=stable[i])])
        except ValueError:
            continue
        chosen = candidate
        covered.update(hits[i])
        audit["relations"].append(
            dict(
                seed=origin + 1,
                example=len(chosen),
                transform=label,
                same_output=invariant,
            )
        )
    if len(chosen) > len(seeds) and not checks.equal(
        chosen, await checks.baseline(session, snapshot, chosen)
    ):
        raise ValueError("Selected inputs were unstable. Nothing was saved.")
    return chosen, dict(audit, detected=len(covered), added=len(chosen) - len(seeds))
