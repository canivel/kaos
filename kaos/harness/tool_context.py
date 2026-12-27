"""Bound the cost of replaying observations without changing what actually ran."""

from __future__ import annotations

import re

from kaos.harness.permissions import is_readonly_command
from kaos.harness.tools import READ_TOOLS, WRITE_TOOLS

_OBSERVATIONS = READ_TOOLS | {"bash"}


def _excerpt(text: str, size: int, name: str) -> str:
    if len(text) <= size:
        return text
    # Keep line numbers and the terminal status, including a failing exit code.
    marker = (
        "[Kaos omitted part of this result. Use offset and limit for specific lines.]"
        if name == "read_file" and size >= 900
        else "[Kaos omitted part of this result]"
    )
    available = size - len(marker) - 2
    head = available * (2 if name == "read_file" else 1) // 3
    return text[:head] + "\n" + marker + "\n" + text[-(available - head) :]


def _batches(messages):
    """Find built-in observations that can be shortened.

    Only the request view changes. Match IDs within their own assistant batch
    because some providers reuse the same call ID on later turns.
    """
    batches = []
    tools = {}
    for i, msg in enumerate(messages):
        if msg.get("role") != "tool":
            tools = {
                c["id"]: c["function"].get("name")
                for c in msg.get("tool_calls") or []
                if isinstance(c, dict)
                and isinstance(c.get("id"), str)
                and isinstance(c.get("function"), dict)
            }
            if tools:
                batches.append([])
            continue
        name = tools.get(msg.get("tool_call_id"))
        text = msg.get("content")
        if name not in _OBSERVATIONS or not isinstance(text, str) or text.startswith("Error:"):
            continue
        if "\n[from the person's hook]" in text:
            continue
        batches[-1].append((i, name, text))

    return batches


def project(messages: list[dict], context_limit: int) -> list[dict]:
    """Narrow request view for explicit delivery and investigation policies."""
    batches = _batches(messages)
    view = messages
    # Character limits leave room for exact requirements, edits and tool schemas.
    recent = max(1600, min(16000, context_limit // 7))
    for age, batch in enumerate(reversed(batches)):
        budget = recent if age == 0 else recent // 3 if age == 1 else 440 if age < 4 else 200
        # Charge small siblings first so a short status message doesn't take
        # half the allowance away from a file in the same parallel batch.
        for remaining, (index, name, text) in zip(
            range(len(batch), 0, -1), sorted(batch, key=lambda r: len(r[2])), strict=True
        ):
            clipped = _excerpt(text, max(160, budget // remaining), name)
            budget -= len(clipped)
            if clipped is not text:
                if view is messages:
                    view = list(messages)
                view[index] = dict(messages[index], content=clipped)
    return view


_FAILURE = re.compile(r"(?im)^.*?\b(?:failed|error|exception|assertionerror|panic|fatal)\b[^\n]*")


def _evidence(text, size, name):
    # Keep a diagnostic even when a long build log ends with a generic exit code.
    if name in {"bash", "bash_output", "diagnostics"} and len(text) > size:
        match = _FAILURE.search(text)
        if match and size // 3 < match.start() < len(text) - size // 2:
            detail = match.group()[: size // 3]
            middle = "\n[Kaos omitted output]\n" + detail + "\n[Kaos omitted output]\n"
            left = (size - len(middle)) // 2
            return text[:left] + middle + text[-left:]
    return _excerpt(text, size, name)


class AdaptiveContext:
    """Estimate prompt pressure using observed input counts, including tool overhead."""

    def __init__(self):
        self.ratio = 1.0
        self.limit = None

    @staticmethod
    def estimate(messages, tools):
        # Count tool arguments, schemas and message framing as well as content.
        # Message text reaches the tokenizer after JSON escapes are decoded.
        chars = len(str(tools))
        for message in messages:
            content = message.get("content")
            chars += len(content) if isinstance(content, str) else len(str(content))
            chars += 16 + len(str(message.get("tool_calls") or ""))
        return max(1, chars // 3)

    def observe(self, messages, tools, tokens, limit):
        if isinstance(tokens, (int, float)) and tokens > 0:
            self.limit = limit
            self.ratio = max(1.0, min(4.0, tokens / self.estimate(messages, tools)))

    def fit(self, messages, tools, limit, output=4096, *, rejected=False):
        ratio = self.ratio if self.limit == limit else 1.0
        estimate = self.estimate(messages, tools)
        target = min(int(limit * 0.65), limit - output - limit // 10)
        if not rejected and estimate * ratio <= target:
            return messages
        batches = _batches(messages)
        # Keep the latest observations first. Always preserve IDs and pairings.
        sizes = sum(len(text) for batch in batches for _, _, text in batch)
        allowance = 0 if rejected else max(0, sizes - int(3 * (estimate - target / ratio)))
        floor = 160
        allowance -= sum(min(floor, len(text)) for batch in batches for _, _, text in batch)
        view = messages
        for batch in reversed(batches):
            ordered = sorted(batch, key=lambda item: len(item[2]))
            for pos, (index, name, text) in enumerate(ordered):
                extra = max(0, allowance) // (len(batch) - pos)
                clipped = _evidence(text, floor + extra, name)
                allowance -= max(0, len(clipped) - floor)
                if clipped is not text:
                    if view is messages:
                        view = list(messages)
                    view[index] = dict(messages[index], content=clipped)
        return view


def delivery_view(messages):
    """Keep distinct observations while they fit. Reference exact repeats only."""
    view = messages
    seen = {}
    for batch in reversed(_batches(messages)):
        for index, name, text in reversed(batch):
            if len(text) < 256 or "[exit code " in text or "[interrupted]" in text:
                continue
            key = (name, text)
            if key in seen:
                if view is messages:
                    view = list(messages)
                view[index] = dict(
                    messages[index],
                    content=f"[Identical {name} output appears again below.]",
                )
            else:
                seen[key] = index
    return view


def _plain_lookup(call):
    if call.name in {"read_file", "grep", "glob"}:
        return True
    if call.name != "bash" or not isinstance(call.input, dict):
        return False
    command = call.input.get("command")
    return (
        isinstance(command, str)
        and not call.input.get("background")
        and is_readonly_command(command)
    )


class Progress:
    """Track successful lookups. Keep all effects and failures in the active request."""

    def __init__(self):
        self.rounds = 0
        self.observed = 0
        self.edited = False
        self.reminders = 0
        self.lookups = []
        self.paused = False

    def observe(self, calls, results, assistant):
        if self.paused or self.edited:
            return False
        self.rounds += 1
        simple = not assistant.get("content")
        for call, result in zip(calls, results, strict=True):
            text = result.get("content")
            if not isinstance(text, str) or text.startswith("Error:"):
                simple = False
                if isinstance(text, str) and text.startswith(
                    ("Error: not allowed:", "Error: blocked by")
                ):
                    self.paused = True
                continue
            if call.name in WRITE_TOOLS:
                self.edited = True
            if call.name in _OBSERVATIONS:
                self.observed += len(text)
            if not _plain_lookup(call) or any(
                marker in text
                for marker in (
                    "[exit code ",
                    "[command timed out]",
                    "[interrupted]",
                    "[Kaos]",
                    "[KAOS]",
                )
            ):
                simple = False
        if simple:
            self.lookups.append((assistant, *results))
        if self.paused or self.edited or self.reminders >= 3:
            return False
        return (
            self.rounds >= (4, 8, 13)[self.reminders]
            and self.observed >= (3000, 8000, 14000)[self.reminders]
        )

    def checkpoint(self, changed):
        self.reminders += 1
        self.edited = bool(changed)
        if self.edited:
            return ""
        return (
            f"[Kaos progress check after {self.rounds} tool rounds. No workspace files have changed.] "
            "For an implementation request, make the smallest working edit now, then test it and "
            "complete the requested delivery steps. For a read-only task, answer from the evidence. "
            "If blocked, identify the missing fact. Existing permissions and instructions still apply."
        )

    def working_set(self, messages):
        # Don't let a long trail of lookups crowd out the current task. Discard
        # only complete, successful read batches, matched by identity within this
        # turn. Restore the full sequence once an edit is detected.
        if not self.reminders or self.paused or self.edited or len(self.lookups) <= 3:
            return messages
        hidden = {id(m) for batch in self.lookups[:-3] for m in batch}
        return [m for m in messages if id(m) not in hidden]
