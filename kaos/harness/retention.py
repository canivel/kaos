"""Deterministic projection of completed native tool exchanges within one user turn."""

from __future__ import annotations

from collections import Counter
import json
import re
from dataclasses import dataclass

from kaos.harness.tools import WRITE_TOOLS


POLICIES = (
    "recent",
    "guided",
    "focused",
    "compact",
    "short",
    "distinct",
    "recover",
    "focus",
    "balanced",
    "weighted",
)
RECOVERY = frozenset({"recover", "focus", "balanced", "weighted"})
LARGER_READS = frozenset({"balanced", "weighted"})


@dataclass(frozen=True)
class Observation:
    index: int
    batch: int
    tool: str
    path: str
    text: str


def observations(messages, starts):
    """Resolve IDs within each batch. Do not read disk or replay tools."""
    items = []
    for batch, start in enumerate(starts):
        stop = starts[batch + 1] if batch + 1 < len(starts) else len(messages)
        calls = messages[start].get("tool_calls") or []
        if len(calls) != stop - start - 1 or len(items) + len(calls) > 192:
            return None
        if not all(
            isinstance(c, dict)
            and isinstance(c.get("function"), dict)
            and isinstance(c.get("id"), str)
            for c in calls
        ):
            return None
        names = {c["id"]: c["function"] for c in calls}
        if len(names) != len(calls):
            return None
        for i in range(start + 1, stop):
            m = messages[i]
            fn = names.pop(m.get("tool_call_id"), None)
            text = m.get("content")
            if (
                not fn
                or not isinstance(fn.get("name"), str)
                or not isinstance(text, str)
                or "\n[from the person's hook]" in text
            ):
                return None
            path = ""
            if fn["name"] in WRITE_TOOLS | {"read_file"}:
                args = fn.get("arguments")
                try:
                    args = json.loads(args) if isinstance(args, str) else args
                except (ValueError, RecursionError):
                    args = None
                if isinstance(args, dict) and isinstance(args.get("path"), str):
                    path = args["path"]
            items.append(Observation(i, batch, fn["name"], path, text))
    return items


def distinct(items):
    """Only replace an earlier read if the entire observation repeats or was edited."""
    replaced = {}
    seen = set()
    writes = set()
    for item in reversed(items):
        if not item.path:
            continue
        if item.tool in WRITE_TOOLS and item.text.startswith(("edited ", "wrote ")):
            writes.add(item.path)
        if item.tool != "read_file" or not re.match(r"^ *[0-9]+\t", item.text):
            continue
        key = (item.path, item.text)
        if item.path in writes:
            replaced[item.index] = (
                "[Earlier file view superseded by an edit. Read again if needed.]"
            )
        elif key in seen and len(item.text) > 100:
            replaced[item.index] = "[Same file and identical read repeated below.]"
        seen.add(key)
    return replaced


def project(messages, starts, first):
    items = observations(messages, starts)
    if items is None:
        return messages[first:]
    replaced = distinct(items)
    return [
        dict(m, content=replaced[i]) if i in replaced else m
        for i, m in enumerate(messages[first:], first)
    ]


_SAFE = {"read_file", "glob", "grep", "todo_write"}
_WORD = re.compile(r"[A-Za-z_]\w{3,63}")
_ERROR = re.compile(r"(?i)\b(?:[\w.]*Error|Exception|FAILED|panic|fatal)\b")
_DEF = re.compile(r"\b(?:def|class|function|func|fn|interface|struct|trait|type)\s+([\w$]+)")
_SKIP = {
    "return",
    "from",
    "import",
    "file",
    "name",
    "this",
    "that",
    "with",
    "only",
    "keep",
    "read",
    "find",
    "exact",
    "when",
    "then",
    "into",
    "have",
    "test",
    "tests",
    "current",
    "using",
    "value",
    "line",
    "number",
    "first",
    "what",
    "where",
}


def _terms(text, focus=False):
    text = text[:12000]
    tokens = set(_WORD.findall(text.lower()))
    if focus:
        parts = re.sub(r"([a-z])([A-Z])", r"\1_\2", text).lower()
        tokens.update(
            part for part in re.split(r"[^a-z0-9]+", parts) if len(part) >= 3 and not part.isdigit()
        )
    return tokens - _SKIP


def _extract(text, rank, room):
    """Select intact rows and immediate neighbours. Never splice an edit string."""
    if len(text) <= room:
        return text
    rows = text.split("\n")
    top = sorted(rank, reverse=True)[:8]
    chosen = set()
    left = room - 100
    for _, i in top:
        if len(rows[i]) + 2 <= left:
            chosen.add(i)
            left -= len(rows[i]) + 2
    if not chosen:
        return ""
    for offset in (1, -1, 2, -2, 3, -3):
        for _, i in top:
            j = i + offset
            if i in chosen and 0 <= j < len(rows) and j not in chosen and len(rows[j]) + 2 <= left:
                chosen.add(j)
                left -= len(rows[j]) + 2
    out = []
    last = -1
    for j in sorted(chosen):
        if j != last + 1:
            out.append("[…]")
        out.append(rows[j])
        last = j
    if last < len(rows) - 1:
        out.append("[…]")
    return "\n".join(out)


def _rank(item, terms, focus=False, weighted=False):
    rank = []
    named = bool(_terms(item.path, focus) & terms)
    lines = item.text.split("\n")
    matches = [_terms(line, focus) & terms if len(line) <= 1600 else set() for line in lines]
    if weighted:
        frequency = Counter(word for group in matches for word in group)
        # Integer log weighting makes repeated boilerplate cheaper than a rare identifier.
        weights = {
            word: min(8, (len(lines) // count).bit_length()) for word, count in frequency.items()
        }
    for i, line in enumerate(lines):
        if len(line) > 1600:
            continue
        hits = sum(weights[word] for word in matches[i]) if weighted else len(matches[i])
        definition = _DEF.search(line)
        diagnostic = item.tool == "bash" and _ERROR.search(line)
        if hits or diagnostic or (named and definition):
            score = hits * 3 + int(named) + 5 * bool(diagnostic) + 3 * bool(definition)
            rank.append((score, i))
    return rank


def _restore(messages, starts, items, candidates, focus, budget):
    """Keep complete exchanges in chronological order, even when IDs repeat."""

    def priority(batch):
        return (max(score for score, _ in candidates[batch].values()), batch)

    items_by_index = {item.index: item for item in items}
    saved = []
    for batch in sorted(candidates, key=priority, reverse=True):
        start, end = starts[batch], starts[batch + 1]
        if any(
            c["function"]["name"] not in {"read_file", "bash"}
            for c in messages[start]["tool_calls"]
        ):
            continue
        excerpt = [messages[start]]
        useful = False
        for i in range(start + 1, end):
            text = candidates[batch].get(i, (0, ""))[1]
            useful |= bool(text)
            marker = "[Earlier observation, may be stale]"
            if focus and text:
                observed = items_by_index[i]
                marker = (
                    "[Last observed file excerpt " + json.dumps(observed.path[:120]) + "]"
                    if observed.tool == "read_file"
                    else "[Earlier diagnostic]"
                )
            content = marker + "\n" + text if text else "[Other result omitted]"
            excerpt.append(dict(messages[i], content=content))
        cost = len(str(excerpt))
        if useful and cost <= budget:
            budget -= cost
            saved.append((batch, excerpt))
        if len(saved) == 2:
            break
    return [m for _, part in sorted(saved) for m in part]


def _priority_rows(item, terms, query, focus, weighted, related):
    ranked = _rank(item, terms, focus, weighted)
    if focus and item.tool == "read_file" and item.path.rsplit("/", 1)[-1] in query:
        if not ranked:
            # When only the file matches, prefer uncommon line structures.
            # Drop numbers before counting so generated rows do not dominate.

            shapes = [
                re.sub(r"\d+", "#", line.partition("\t")[2][:240]).strip()
                for line in item.text.split("\n")
            ]
            counts = Counter(shapes)
            ranked = [(1, i) for i, shape in enumerate(shapes) if shape and counts[shape] == 1][:4]
            ranked = ranked or [(1, 0)]
        ranked = [(score + 8, i) for score, i in ranked]
    if related:
        ranked = [(score + 5, i) for score, i in ranked] or [(1, 0)]
    return ranked


def _annotate_locations(newest_read, first, conflicts, pinned, recent):
    # A location index is descriptive. Multiple matches may be valid overloads
    # or methods of different classes. Do not classify them as bugs.
    for path, index in newest_read.items():
        if index < first or path in conflicts:
            continue
        matches = [
            (name, sorted(locations)[:6])
            for (source, name), locations in pinned.items()
            if path == source and len(locations) > 1
        ]
        if matches:
            i = index - first
            recent[i] = dict(
                recent[i],
                content=recent[i]["content"]
                + "\n[Observed declarations at multiple lines; check scope before editing] "
                + json.dumps(matches[:3]),
            )
            break


def recover(messages, starts, first, query, limit, *, focus=False, balanced=False, weighted=False):
    """Select at most two older batches. Earlier source is invalid after unknown effects."""
    starts = starts[-32:]
    items = observations(messages, starts)
    if items is None:
        return [], messages[first:]
    replaced = distinct(items)
    candidates = {}
    terms = _terms(query, focus)
    budget = min(6800 if balanced else 2400, max(0, limit // 4 if balanced else limit // 6))
    active_paths = {o.path for o in items if o.index >= first and o.tool == "read_file" and o.path}
    scanned = 0
    barrier = False
    newest = {}
    conflicts = set()
    pinned = {}
    newest_read = {}
    for item in reversed(items):
        if item.text.startswith(("Error: not allowed:", "Error: blocked by")):
            break
        if item.tool not in _SAFE:
            barrier = True
        if item.index in replaced or item.tool not in {"read_file", "bash"}:
            continue
        if item.tool == "read_file":
            if item.text.startswith(("Error:", "[empty file]")):
                conflicts.add(item.path)
                continue
            if barrier or not item.path or not re.match(r"^ *\d+\t", item.text):
                continue
        elif "[exit code " not in item.text or "[exit code 0" in item.text:
            continue
        scanned += len(item.text)
        if scanned > 192000:
            break
        if item.tool == "read_file":
            # The newest observed value of each line wins, even without a write event.
            if item.path in conflicts:
                replaced[item.index] = "[Earlier view omitted after a newer observation.]"
                continue
            newest_read.setdefault(item.path, item.index)
            prior = newest.setdefault(item.path, {})
            rows = {}
            for line in item.text.split("\n"):
                n, sep, code = line.partition("\t")
                if sep and n.strip().isascii() and n.strip().isdigit():
                    rows[n.strip()] = code
            if any(n in prior and prior[n] != code for n, code in rows.items()):
                conflicts.add(item.path)
                replaced[item.index] = (
                    "[Conflicting earlier file view omitted. Use the latest read.]"
                )
                continue
            if (
                focus
                and item.index < first
                and rows
                and all(prior.get(k) == v for k, v in rows.items())
            ):
                continue
            prior.update(rows)
            if focus:
                for num, code in rows.items():
                    if len(code) > 1000 or len(num) > 8:
                        continue
                    match = _DEF.match(code.lstrip())
                    if match is not None:
                        key = (item.path, match[1][:80])
                        pinned.setdefault(key, set()).add(int(num))
        if item.index >= first:
            continue
        related = balanced and item.path in active_paths
        ranked = _priority_rows(item, terms, query, focus, weighted, related)
        if not ranked:
            continue
        start = starts[item.batch]
        assistant = messages[start]
        if assistant.get("content") or len(str(assistant)) > 900:
            continue
        batch = candidates.setdefault(item.batch, {})
        # Allocate extra space for exact code when the agent keeps working in a file.
        room = 5600 if related else 860
        batch[item.index] = (max(ranked)[0], _extract(item.text, ranked, room))

    history = _restore(messages, starts, items, candidates, focus, budget)
    recent = [
        dict(m, content=replaced[i]) if i in replaced else m
        for i, m in enumerate(messages[first:], first)
    ]
    if focus:
        _annotate_locations(newest_read, first, conflicts, pinned, recent)
    return history, recent


def omit_replaced_plans(messages):
    """Hide superseded successful plan writes, keeping the newest batch intact."""
    starts = [i for i, m in enumerate(messages) if m.get("role") == "assistant"]
    end = len(messages)
    omit = set()
    seen = False
    for i in reversed(starts):
        calls = messages[i].get("tool_calls") or []
        if (
            end == i + 2
            and len(calls) == 1
            and not messages[i].get("content")
            and calls[0]["function"]["name"] == "todo_write"
        ):
            result = messages[i + 1]
            text = result.get("content")
            if (
                result.get("role") == "tool"
                and result.get("tool_call_id") == calls[0]["id"]
                and isinstance(text, str)
                and text
                and not result.get("is_error")
                and not text.startswith("Error:")
                and "[from the person's hook]" not in text
                and re.search(r"\(\d+ of \d+ done\)$", text)
            ):
                if seen:
                    omit.update((i, i + 1))
                seen = True
        end = i
    return [m for i, m in enumerate(messages) if i not in omit] if omit else messages
