"""Redacted, bounded history for a single live review. No commands, titles or paths."""

from collections import deque


class Progress:
    def __init__(self):
        self.cursor = 0
        self.events = deque(maxlen=128)
        self.last = None

    def record(self, run):
        snapshot = dict(
            state=run["state"],
            workers=[w["state"] for w in run["workers"]],
            checks=[bool(g["passed"]) for g in run.get("gates", [])],
            browser=[bool(s["after"]["passed"]) for s in run.get("browser", [])],
            pausing=bool(run.get("pausing")),
        )
        if self.last == snapshot:
            return
        self.last = snapshot
        self.cursor += 1
        self.events.append(dict(snapshot, cursor=self.cursor, at=run["updated"]))

    def since(self, after, first):
        if type(after) is not int or not 0 <= after <= self.cursor:
            raise ValueError("Invalid event cursor")
        # A newly confirmed peer cannot ask for events from before its grant.
        floor = max(after, first)
        return dict(
            cursor=self.cursor,
            gap=bool(self.events and self.events[0]["cursor"] > floor + 1),
            events=[e for e in self.events if e["cursor"] > floor],
        )
