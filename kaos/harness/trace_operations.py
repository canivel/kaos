"""Small, total operations on explicit window, event and filter contracts."""

from dataclasses import dataclass
from itertools import groupby
import operator
import re


def _natural(n):
    return type(n) is int and 0 <= n <= 10**8


@dataclass(frozen=True)
class Window:
    operation: str
    strings: bool

    def run(self, args):
        if len(args) != 2:
            return
        seq, size = args
        if not (_natural(size) and size and isinstance(seq, list) and len(seq) <= 64):
            return
        if self.strings:
            if not all(type(x) is str and x.isascii() and len(x) <= 64 for x in seq):
                return
        elif not all(type(x) is int and abs(x) <= 10**7 for x in seq):
            return
        fn = {"minimum": min, "maximum": max, "sum": sum, "distinct count": lambda a: len(set(a))}
        return [fn[self.operation](seq[max(0, i - size) : i]) for i in range(1, len(seq) + 1)]

    def probes(self):
        a, b = ("a", "b") if self.strings else (1, 2)
        yield [[a, b, a, b, b], 2]
        yield [[b, a], 1]


@dataclass(frozen=True)
class Queue:
    incoming: int
    serve_first: bool

    def run(self, args):
        if len(args) != 1 or not isinstance(args[0], list) or len(args[0]) > 64:
            return
        level = 0
        out = []
        for row in args[0]:
            if not isinstance(row, list) or len(row) != 2 or not all(map(_natural, row)):
                return
            add, remove = row[self.incoming], row[1 - self.incoming]
            level = (
                max(0, level - remove) + add if self.serve_first else max(0, level + add - remove)
            )
            out.append(level)
        return out

    def probes(self):
        rows = [[1, 3], [3, 0], [0, 3], [0, 1], [1, 0]]
        yield [rows if not self.incoming else [p[::-1] for p in rows]]


def parse(params, description):
    rule = " ".join(description.lower().split())
    if len(params) == 2:
        size = re.escape(params[1].lower())
        m = re.fullmatch(
            r"after (?:each|every) (string|integer) \w+ (?:give|return|report) (?:the )?"
            r"(distinct count|unique count|minimum|maximum|sum) (?:over|of) "
            rf"(?:at most |up to )?the last {size} \w+ including (?:this one|the current \w+)\. "
            rf"{size} is (?:a )?positive(?: integer)?\.?",
            rule,
        )
        if m and (m[1] == "integer" or m[2].endswith("count")):
            return Window(m[2].replace("unique", "distinct"), m[1] == "string")
    if len(params) != 1:
        return
    m = re.fullmatch(
        r"(?:integer pair|each integer pair) \[(\w+), ?(\w+)\] means (.+?)\. "
        r"both (?:are )?nonnegative\. (?:report|return|record) (?:the )?(\w+) "
        r"after (?:each|every) \w+,? initially (?:0|zero)\.?",
        rule,
    )
    if not m or m[1] == m[2] or m[4] not in {"backlog", "queue", "pending"}:
        return
    state = re.escape(m[4])
    for i, name in enumerate((m[1], m[2])):
        other = m[2 - i]
        if other not in {"capacity", "service", "limit"}:
            continue
        if m[3] == f"serve old {state} first, then add {name}":
            return Queue(i, True)
        if m[3] == f"add {name} first, then serve up to {other}":
            return Queue(i, False)


def longest(rule):
    m = re.fullmatch(
        r"(?:length of (?:the )?)?longest consecutive run of (positive|negative|zero|nonzero) "
        r"(?:values|outputs|readings|results|backlog|levels|balances|counts),? (?:or|otherwise) (?:zero|0)",
        rule,
    )
    if m:
        predicate = {
            "positive": lambda x: x > 0,
            "negative": lambda x: x < 0,
            "zero": lambda x: x == 0,
            "nonzero": lambda x: x != 0,
        }[m[1]]
        return lambda a, v: max(
            (len(list(g)) for hit, g in groupby(v, predicate) if hit), default=0
        )


def filtered(params, helper, fields, rule, facts, requested):
    """A caller may accept a threshold after all helper arguments."""
    if fields[:-1] != params or not fields or not facts:
        return []
    k = re.escape(fields[-1].lower())
    m = re.fullmatch(
        rf"(?:return the number of|count) (known )?(?:{re.escape(helper.lower())}|values|outputs|results|readings) "
        rf"(greater than|above|below|less than|at least|at most|equal to) {k},? "
        rf"where {k} is (?:a )?(nonnegative|positive)(?: integer)?\.?",
        rule.lower(),
    )
    if not m:
        return []
    compare = {
        "greater than": operator.gt,
        "above": operator.gt,
        "below": operator.lt,
        "less than": operator.lt,
        "at least": operator.ge,
        "at most": operator.le,
        "equal to": operator.eq,
    }[m[2]]
    start = int(m[3] == "positive")
    out = []
    for args, values in facts:
        xs = [v for v in values if v is not None or not m[1]]
        if not all(type(x) is int for x in xs):
            return []
        levels = [a[-1] for a in requested if a and a[:-1] == args]
        levels.extend([start, *[v for v in xs if v >= start][:2]])
        for cut in levels:
            if _natural(cut) and cut >= start:
                out.append(([*args, cut], sum(compare(v, cut) for v in xs)))
    return out


def _division(params, description):
    """Recognize explicit integer rounding and equal-width partitions."""
    if len(params) != 2 or len(description) > 480:
        return
    val, div = map(re.escape, params)
    if m := re.fullmatch(
        rf"(?:return|compute) (?:the )?(floor|ceiling) of {val} ?/ ?{div}\. "
        rf"{val} is (?:a )?(signed |nonnegative )?integer(?:,? and|[.,]) {div} is (?:a )?positive integer\.?",
        description,
        re.I,
    ):
        return m[1].lower() == "ceiling", (m[2] or "").lower() == "nonnegative "
    if re.fullmatch(
        rf"(?:return|report) (?:the )?zero-based (?:bin|bucket|interval) index for signed integer {val},? "
        rf"(?:bin |bucket |interval )?(?:size|width) {div} *> *0,? with (?:half-open (?:bins|buckets|intervals) anchored at zero|left-closed right-open intervals starting at zero)\.?",
        description,
        re.I,
    ):
        return False, False
    if re.fullmatch(
        r"nonnegative (?:integer )?(?:size|length|count) and positive (\w+) (?:size|width)\. "
        r"return (?:the )?number of \1s required including (?:any |a )?(?:partial|fractional) (?:final |last )?\1\.?",
        description,
        re.I,
    ):
        return True, True


def map_reduce(params, description, facts, protected, dependents, requested):
    """Recreate independent integer helper calls before summing or counting.

    The public example must distinguish the two rounding directions. Input
    guesses are bounded and checked for domain membership. Results never come
    from other guesses or from the candidate implementation.
    """
    kind = _division(params, description)
    if not kind or not facts:
        return {}
    up, nonnegative = kind

    def project(x, w):
        if not (_natural(w) and w and type(x) is int and abs(x) <= 10**8):
            return
        if nonnegative and x < 0:
            return
        return -(-x // w) if up else x // w

    for args, expect in [*facts, *protected]:
        if len(args) != 2 or type(expect) is not int or project(*args) != expect:
            return {}
    witness = next(((x, w) for (x, w), _ in facts if x % w), None)
    if not witness:
        return {}
    x, w = witness
    out = {}
    for name, fields, op in dependents:
        if len(fields) != 2 or fields[1] != params[1]:
            continue
        trials = [[[x, x, 0, w], w], [[w, w + 1], w], *requested(name)]
        cases = []
        for args in trials:
            if len(args) != 2 or not isinstance(args[0], list) or not 1 <= len(args[0]) <= 64:
                continue
            values = [project(n, args[1]) for n in args[0]]
            if None in values:
                continue
            if op == "histogram":
                from collections import Counter

                result = [[i, n] for i, n in sorted(Counter(values).items())]
            else:
                result = sum(values)
            cases.append((args, result))
        if cases:
            out[name] = cases
    return out


def reductions(catalog, helper):
    """Recognize pointwise sum and count operations, requiring a named dependency."""
    src = catalog[helper][0]
    for name, (path, fields, text) in catalog.items():
        if name == helper or path.endswith(".py") != src.endswith(".py") or len(text) > 480:
            continue
        dep = re.escape(helper)
        if re.fullmatch(
            rf"(?i:(?:return the )?sum(?: of)?(?: the results of)?) {dep} "
            r"(?i:for each (?:input|entry|value|size|length|item|request)(?: separately| independently)?\.?)",
            text,
        ):
            yield name, fields, "sum"
        if re.fullmatch(
            rf"(?i:use|call) {dep}(?i:(?: on each \w+)? to return \[index, ?count\] pairs "
            r"sorted by numeric index for nonempty (?:bins|buckets|intervals)\.?)",
            text,
        ):
            yield name, fields, "histogram"
