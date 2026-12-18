"""Check planner proposals against declared signatures and corroborated result shapes."""

import re

from kaos.harness.acceptance_examples import equal
from kaos.harness.factory_inputs import _contract

_CONDITIONS = re.compile(
    r"\b(?:if|unless|except|otherwise|conditionally|sometimes|when|may|optional|optionally|variadic)\b",
    re.I,
)


def _small_group(body, rows, outputs):
    # Only length is a necessary condition. Do not infer the missing members.
    rules = re.findall(
        r"(?:^|\) |\.\s+)returns? only (?:groups|lists|arrays|batches) (?:containing|with|of) at least "
        r"([1-9]\d{0,3}|two|three|four|five) (?:distinct |unique )?(?:original )?"
        r"(?:strings|numbers|values|items|elements|entries|records)(?=$|\.(?:\s|$))",
        body,
        re.I,
    )
    if len(rules) != 1 or _CONDITIONS.search(body):
        return False
    word = rules[0].lower()
    minimum = int(word) if word.isdigit() else {"two": 2, "three": 3, "four": 4, "five": 5}[word]

    def lists(value):
        return isinstance(value, list) and value and all(isinstance(v, list) for v in value)

    return (
        all(lists(out) and all(len(v) >= minimum for v in out) for out in outputs)
        and lists(rows)
        and any(len(v) < minimum for v in rows)
    )


def _ordered(body, rows, outputs):
    """Require a named column for every sort key and a nontrivial project witness."""
    if _CONDITIONS.search(body) or body.lower().count("order by") != 1:
        return
    specs = re.findall(
        r"\breturns? \[([^\[\].;]+)\](?: pairs| rows)?\. order by ([^.]+)\.?$", body, re.I
    )
    if len(specs) != 1 or not isinstance(rows, list) or len(rows) < 2:
        return
    columns = [s.strip().lower() for s in specs[0][0].split(",")]
    if not 2 <= len(columns) <= 8 or any(
        not re.fullmatch(r"[a-z_]\w*(?: [a-z_]\w*)*", s) for s in columns
    ):
        return
    keys = []
    for term in re.split(" then ", specs[0][1].lower()):
        match = re.fullmatch(r"(ascii )?([a-z_]\w*) (ascending|descending)", term)
        if not match:
            return
        indices = [i for i, name in enumerate(columns) if name.split()[0] == match[2]]
        if len(indices) != 1 or indices[0] in [k[0] for k in keys]:
            return
        keys.append((indices[0], bool(match[1]), match[3] == "descending"))
    if not keys or not all(isinstance(data, list) and len(data) >= 2 for data in [rows, *outputs]):
        return
    for data in [rows, *outputs]:
        if any(not isinstance(row, list) or len(row) != len(columns) for row in data):
            return
        for index, ascii_key, _ in keys:
            if not all(
                (isinstance(r[index], str) and r[index].isascii())
                if ascii_key
                else type(r[index]) is int
                for r in data
            ):
                return

    def ordered(data):
        from operator import itemgetter

        for i, _, descending in reversed(keys):
            data = sorted(data, key=itemgetter(i), reverse=descending)
        return data

    if not all(equal(out, ordered(out)) for out in outputs):
        return
    primary = keys[0][0]
    if not any(len({row[primary] for row in out}) > 1 for out in outputs):
        return
    corrected = ordered(rows)
    if not equal(corrected, rows):
        return corrected


def reconcile(case, request, signature, visible):
    """Return an audit reason, modifying only a planner suggestion before execution."""
    facts = [(args, e) for name, args, e in visible if name == case["call"]]
    if not signature or not facts or any(len(a) != len(signature) for a, _ in facts):
        return
    lines = [s for line in request.splitlines() if (s := _contract(line, case["file"]))]
    if len(lines) != 1:
        return
    body = " ".join(lines[0].split())
    if len(case["args"]) != len(signature):
        if not re.search(
            r"\b(?:optional|optionally|variadic|overload(?:ed)?|defaults?)\b", body, re.I
        ):
            return "arity"
        return
    if any(equal(a, case["args"]) for a, _ in facts):
        return
    outputs = [e for _, e in facts]
    if _small_group(body, case["expect"], outputs):
        return "cardinality"
    corrected = _ordered(body, case["expect"], outputs)
    if corrected is not None:
        case["expect"] = corrected
        return "ordering"
