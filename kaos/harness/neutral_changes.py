"""Bind explicit no-effect conditions to a project operation and its witnessed argument types."""

from __future__ import annotations

import re

_HEADER = re.compile(
    r"(?:(?P<file>[a-zA-Z_]\w*\.py)\s+)?(?P<name>[a-zA-Z_]\w*)\("
    r"\s*(?P<args>[a-zA-Z_]\w*(?:\s*,\s*[a-zA-Z_]\w*){1,2})\s*\)\s*:\s*"
)


def rules(goal):
    if re.search(
        r"\b(?:unless|except|override|sometimes|instead|audit|side effects?)\b", goal, re.I
    ):
        return {}
    matches = list(_HEADER.finditer(goal))
    result = {}
    for i, match in enumerate(matches):
        name = match["name"]
        if sum(m["name"] == name for m in matches) != 1:
            continue
        args = [a.strip() for a in match["args"].split(",")]
        if len(set(args)) != len(args):
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(goal)
        spec = goal[match.end() : end].partition("\n")[0].strip()
        if len(spec) > 360 or not spec.endswith("."):
            continue
        spec = " ".join(spec.split())
        # A statement that unrelated records stay untouched cannot enlarge the set of removals.
        spec = re.sub(r" No (?:impact|effect) on (?:other|future|unrelated) [a-zA-Z]+\.$", "", spec)
        param = args[1]
        condition = rf"{param} (?:is zero|is 0|== 0)"
        kind = "zero"
        if len(args) == 3:
            other = args[2]
            condition = rf"{param}\s*==\s*{other}"
            kind = "equal"
        stated = re.search(
            rf"(?:^|\. )[Ii]f {condition}, (?:do nothing|leave (?:the )?state unchanged)\.$",
            spec,
        )
        # The intersection with [p,p) has length zero. Only infer this when
        # equality is legal and the removal rule explicitly requires positive length.
        if not stated and len(args) == 3:
            kind = "interval"
            stated = re.fullmatch(
                r"(?:[Ii]n place, )?(?:[Dd]rop|[Dd]elete|[Rr]emove) (?:(?:all|only) )?[a-zA-Z]+ "
                rf"(?:overlapping|intersecting) \[{param},\s*{other}\) (?:by|with) positive length\. "
                rf"{param}\s*(?:<=|≤)\s*{other}\.",
                spec,
            )
        if stated:
            result[name] = match["file"], kind
    return result


def hint(goal, target):
    if not target:
        return ""
    for name, (file, kind) in rules(goal).items():
        if file == target:
            condition = "a zero argument" if kind == "zero" else "equal endpoints"
            return f"\nCheck {name} with {condition}. This must leave the result unchanged."
    return ""


def probes(goal, traces):
    """Try only calls already present in that trace. Never infer a new expected answer."""
    contracts = rules(goal)
    if not contracts:
        return []
    bindings = {(m, f) for trace in traces for m, f, _ in trace.changes}
    selected = []
    for trace in traces:
        extra = []
        for module, name, args in trace.changes:
            if name not in contracts or not all(type(x) is int for x in args):
                continue
            file, kind = contracts[name]
            if file and file != module + ".py":
                continue
            if sum(f == name for _, f in bindings) != 1:
                continue
            if kind == "zero" and len(args) == 1:
                extra.append((module, name, (0,)))
            elif kind in ("equal", "interval") and len(args) == 2:
                # Interior points reveal bugs where a zero-width interval is
                # treated as overlapping another range. Keep the replay bounded.
                points = [args[0]]
                if kind == "interval":
                    for _, _, values in trace.changes:
                        for left, right in zip(values, values[1:]):
                            if type(left) is int and type(right) is int and right - left > 1:
                                points.append((left + right) // 2)
                                break
                extra.extend((module, name, (p, p)) for p in dict.fromkeys(points))
        selected.append(list(dict.fromkeys(extra))[:4])
    return selected
