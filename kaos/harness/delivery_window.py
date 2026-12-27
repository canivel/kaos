"""Opt-in context projection and one verified delivery decision per revision."""

from __future__ import annotations

import json

RESUME = {
    "type": "function",
    "function": {
        "name": "kaos_continue_work",
        "description": "Resume normal tools for a specific remaining requirement or failed check.",
        "parameters": {
            "type": "object",
            "properties": {"reason": {"type": "string", "description": "What is still missing?"}},
            "required": ["reason"],
        },
    },
}


def decision(check, prior):
    if not (
        check.policy.delivery_decision
        and check.policy.require_commit
        and check.ok
        and check.phase == "checked"
        and check.passing
        and check.passing == check.checked
        and check.initial
        and check.initial[1]
        and check.passing[1] != check.initial[1]
        and check.passing != prior
        and not check.blocked
        and not check.issue
        and not check.project_failed
        and not check.discovery_note
    ):
        return False
    if check.project_tests or check.review:
        return check.tested == check.passing and not (check.review and check.review.warning)
    return True


class Window:
    """Keep complete assistant batches stable until pressure requires a new window.

    Only the offset is cached. Always read live messages, including changed results.
    """

    def __init__(self):
        self.anchor = None
        self.task = None

    def view(self, messages, start, starts, limit):
        budget = min(42000, limit * 5 // 4)
        if budget < 6000:
            return None
        task = messages[start]
        if self.task is not task:
            self.anchor = None
            self.task = task
        anchor = self.anchor
        boundaries = []
        size = 0
        end = len(messages)
        for pos in reversed(starts):
            for j in range(pos, end):
                msg = messages[j]
                if len(str(msg.get("content", ""))) > budget:
                    size = budget + 1
                    break
                size += len(json.dumps(msg, ensure_ascii=False).encode()) + 24
            if size > budget:
                break
            boundaries.append((pos, size))
            if messages[pos] is anchor or pos == start + 1:
                break
            end = pos
        if not boundaries:
            return None
        first = boundaries[-1][0]
        if first == start + 1:
            self.anchor = None
            return messages
        if messages[first] is not anchor:
            # Leave space for more complete batches after a rollover.
            if len(boundaries) < 2:
                return None
            first = boundaries[1][0]
            for pos, total in boundaries[2:]:
                if total > budget * 0.56:
                    break
                first = pos
        self.anchor = messages[first]
        return [
            *messages[: start + 1],
            {
                "role": "assistant",
                "content": "Earlier tool exchanges omitted. Refer to the current files for details.",
            },
            *messages[first:],
        ]
