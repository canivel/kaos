"""Independent checks for fully specified selections on small ordered collections.

Only literal project examples can anchor a contract. Partial matches, user
qualifications and unsupported shapes leave the ordinary review path intact.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from kaos.harness import acceptance_examples as checks
from kaos.harness.shared import find_secret


@dataclass(frozen=True)
class Choice:
    kind: str
    last: bool = False
    least: bool = False
    limit: int = 1

    @property
    def hint(self):
        if self.kind == "window":
            return (
                "Compare every overlapping window on small lists. Check the tie-break separately."
            )
        order = "last" if self.last else "first"
        text = (
            f"Keep {order} positions separately from counts. Never rely on set iteration for order."
        )
        if self.kind == "groups":
            text += " Visit each group in input order and reset membership for each group."
        return text

    def flatten(self, args):
        if (
            not isinstance(args, list)
            or len(args) != 1
            or not isinstance(args[0], list)
            or len(args[0]) > 32
        ):
            return
        items = args[0]
        if self.kind == "groups":
            if any(not isinstance(g, list) for g in items) or sum(map(len, items)) > 32:
                return
            items = [v for g in items for v in g]
        if any(type(v) not in (int, str) or type(v) is not type(items[0]) for v in items):
            return
        if any(abs(v) > 2**53 - 1 if type(v) is int else len(v) > 64 for v in items):
            return
        return items

    def answer(self, args):
        items = self.flatten(args)
        if items is None or not items:
            return items
        if self.kind == "window":
            # Exhaustive, independent of the usual sliding-window implementation.
            best = []
            for start in range(len(items)):
                for end in range(start + 1, len(items) + 1):
                    window = items[start:end]
                    if window.count(items[end - 1]) > self.limit:
                        break
                    if len(window) > len(best) or (self.last and len(window) == len(best)):
                        best = window
            return best
        # Test endpoints directly instead of relying on hash iteration order.
        ordered = [
            x for i, x in enumerate(items) if x not in (items[i + 1 :] if self.last else items[:i])
        ]
        if self.kind == "distinct":
            return ordered
        counts = [
            sum(x in g for g in args[0]) if self.kind == "groups" else items.count(x)
            for x in ordered
        ]
        extreme = (min if self.least else max)(counts)
        return [x for x, n in zip(ordered, counts, strict=True) if n == extreme]


_ADMIN = re.compile(
    r"(?:fix|change only|edit only|modify only) [\w./-]+|preserve (?:all )?inputs|"
    r"run (?:python[\d.]*|node|pytest) (?:-b )?[\w./-]+(?: and (?:python[\d.]*|node|pytest) (?:-b )?[\w./-]+)?|"
    r"no (?:new )?(?:dependencies|commits|packages)(?: (?:or|and) (?:commits|packages|dependencies))?"
)
_NOUN = r"(?:names|ids|keys|values|items|strings|elements|labels|numbers|entries|tokens|codes|tags)"
_ORDER = r"(?:in|by) (?:order of )?(first|last)[ -](?:appearance|occurrence)(?: order)?"
_GROUP = re.compile(r"each (\w+) is a list of (?:\w+ )?" + _NOUN + r"(?:, possibly empty)?")
_COUNT = re.compile(
    r"count (?:one (?:vote|point|hit) per distinct \w+|each (?:distinct )?\w+ once) per (\w+)"
)
_WIN = re.compile(
    r"return (?:all )?"
    + _NOUN
    + r" tied for (?:the )?(highest|lowest) (?:total|count|frequency) "
    + _ORDER
    + r"(?: across all (\w+))?"
)
_FREQ = re.compile(r"return all (most|least) frequent " + _NOUN + " " + _ORDER)
_UNIQUE = re.compile(r"return (?:the )?(?:distinct|deduplicated) " + _NOUN + " " + _ORDER)
_WINDOW = re.compile(
    r"(?:find|select) the longest contiguous (?:subsequence|window|segment|slice|sublist|subarray) (?:in which|where) each (?:value|string|element|item) occurs at most (once|twice|[1-9] times)"
)
_TIE = re.compile(
    r"return the (earliest|latest) such (?:subsequence|window|segment|slice|sublist|subarray) as a list"
)


def administrative(line):
    return bool(_ADMIN.fullmatch(line))


def contract(goal, symbol):
    if len(goal) > 1600:
        return
    lines = []
    for sentence in re.split(r"\.\s+|\.$", " ".join(goal.split())):
        if not sentence:
            continue
        match = re.match(r"(\w+)\((\w+)\) ", sentence)
        if match:
            if match[1] != symbol:
                return
            sentence = sentence[match.end() :]
        line = sentence.lower()
        if administrative(line) or line in (
            "return [] for empty input",
            "return [] if nobody voted",
            "use exact string equality",
        ):
            continue
        if re.fullmatch(r"\w+ (?:are|is a list of) (?:strings|integers)", line):
            continue
        lines.append(line)
    if len(lines) == 1:
        if m := _FREQ.fullmatch(lines[0]):
            return Choice("frequency", m[2] == "last", m[1] == "least")
        if m := _UNIQUE.fullmatch(lines[0]):
            return Choice("distinct", m[1] == "last")
    if len(lines) == 2 and (m := _WINDOW.fullmatch(lines[0])) and (tie := _TIE.fullmatch(lines[1])):
        limit = {"once": 1, "twice": 2}.get(m[1]) or int(m[1][0])
        return Choice("window", tie[1] == "latest", limit=limit)
    if (
        len(lines) == 3
        and (g := _GROUP.fullmatch(lines[0]))
        and (c := _COUNT.fullmatch(lines[1]))
        and (w := _WIN.fullmatch(lines[2]))
    ):
        if g[1] == c[1] and w[3] in (None, g[1] + "s"):
            return Choice("groups", w[2] == "last", w[1] == "lowest")


def grounded(goal, examples):
    if not examples:
        return
    first = examples[0][0]
    rule = contract(goal, first["call"])
    if not rule:
        return
    witnessed = False
    for c, paths in examples:
        if paths or c["file"] != first["file"] or c["call"] != first["call"]:
            return
        answer = rule.answer(c["args"])
        if answer is None or not checks.equal(c["expect"], answer):
            return
        witnessed |= bool(answer)
    return rule if witnessed else None


def inputs(goal, examples):
    """Vary only existing atoms. Ties, reversed order and a repeated value use no model call."""
    rule = grounded(goal, examples)
    if not rule:
        return ()
    atoms = list(dict.fromkeys(v for c, _ in examples for v in rule.flatten(c["args"])))
    if len(atoms) < 2 or type(atoms[0]) is not type(atoms[1]):
        return ()
    a, b = atoms[:2]
    if rule.kind == "groups":
        variants = ([[a, a, b]], [[b, a, b]], [[a, a, a], [b], [b]])
    elif rule.kind == "window":
        variants = (
            [a] * (rule.limit + 1) + [b],
            [a, b] + [a] * rule.limit,
            [b, a] * rule.limit + [b],
        )
    else:
        variants = ([a, b, b, a], [b, a, a, b], [a, b, a])
    data = checks.encode(variants)
    if len(data) > 750 or "@" in data or find_secret(data):
        return ()
    return tuple([v] for v in variants if all([v] != c["args"] for c, _ in examples))
