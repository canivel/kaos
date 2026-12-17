"""Audit all four arms before computing paired, task-level summaries."""

import json
import math
import statistics
import sys
from pathlib import Path

from cases import CASES

ARMS = ("adaptive", "general", "opencode", "openhands")


def report(rows, cases=None, *, arms=ARMS, limit=24):
    cases = CASES if cases is None else cases
    expected = {(name, arm) for name in cases for arm in arms}
    if (
        not isinstance(rows, list)
        or len(rows) != len(expected)
        or {(r["task"], r["arm"]) for r in rows} != expected
    ):
        raise ValueError("Expected one attempt per task and harness.")
    for name in cases:
        group = [r for r in rows if r["task"] == name]
        if len({r["contract"] for r in group}) != 1 or {
            r["position"] for r in group
        } != set(range(1, len(arms) + 1)):
            raise ValueError(f"Inconsistent assignment or order for {name}")
        for r in group:
            if (
                r["module"] != cases[name].module
                or not 1 <= r["calls"] <= limit
                or not math.isfinite(r["seconds"])
                or r["seconds"] <= 0
            ):
                raise ValueError(f"Invalid measurement on {name}")
            required = {"scope", "smoke", "owner", "hidden"}
            if name == "costs":
                required.add("browser")
            passed = r["exit"] == 0 and all(r["checks"].get(k) is True for k in required)
            if r["passed"] is not passed:
                raise ValueError(f"Inconsistent verdict on {name}")
    metered = all(type(r[k]) is int and r[k] >= 0 for r in rows for k in ("input", "output"))
    for arm in arms:
        records = [r for r in rows if r["arm"] == arm]
        wins = sum(r["passed"] for r in records)
        totals = dict(
            harness=arm,
            passed_percent=round(wins * 100 / len(records), 1),
            median_seconds=round(statistics.median(r["seconds"] for r in records), 2),
            calls=sum(r["calls"] for r in records),
            timeouts=sum(r["exit"] == 124 for r in records),
        )
        if wins:
            totals["seconds_per_success"] = round(sum(r["seconds"] for r in records) / wins, 2)
        if metered:
            tokens = sum(r["input"] + r["output"] for r in records)
            totals["tokens"] = tokens
            if wins:
                totals["tokens_per_success"] = round(tokens / wins)
        yield totals


if __name__ == "__main__":
    path = Path(sys.argv[1])
    rows = (
        [json.loads(p.read_text()) for p in sorted(path.glob("*/*/score.json"))]
        if path.is_dir()
        else json.loads(path.read_text())
    )
    print(json.dumps(list(report(rows)), indent=2))
