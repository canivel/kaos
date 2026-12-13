"""Detect repeated tool interactions within one native agent turn."""
from __future__ import annotations

from collections import deque
import hashlib
import json
import re

# The Harbor shell appends these notes to a completed command. Compare the
# command output itself, retaining exit codes and changing job identifiers.
_METER = re.compile(r"(?:\n\[you have run this exact command \d+ times with the same result\.[^\n]*\])?"
                    r"\n\[time: [^\n]*\]\Z")


class LoopGuard:
    """Warn after three matching cycles, stop only if the next cycle matches.

    Compare complete batches so every tool request has an answer. Tool IDs and
    assistant commentary are incidental. A change in results breaks the cycle.
    """
    MAX_PERIOD = 8

    def __init__(self):
        self.history = deque(maxlen=self.MAX_PERIOD * 3)
        self.expected = deque()

    def observe(self, calls, results, *, bench=False):
        batch = []
        for call, reply in zip(calls, results, strict=True):
            output = reply["content"]
            if bench and call.name == "bash":
                output = _METER.sub("", output)
            batch.append((call.name, call.input, output))
        digest = hashlib.sha256(json.dumps(batch, sort_keys=True).encode()).digest()
        self.history.append(digest)
        if self.expected:
            if self.expected.popleft() == digest:
                return "stop" if not self.expected else None
            self.expected.clear()
        history = list(self.history)
        for size in range(1, len(history) // 3 + 1):
            if history[-size:] * 3 == history[-3 * size:]:
                self.expected.extend(history[-size:])
                return "warn"
        return None
