"""Recompute the matched 4.0 development comparison from per-attempt records."""

import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent
SERIES = {"frontier": 24, "interaction": 30, "prose": 36, "sequence": 42}
ARMS = ("adaptive", "openhands", "opencode")


def load():
    seen = set()
    rows = []
    for name, size in SERIES.items():
        folder = ROOT / (name + "-results")
        results = json.loads((folder / "scores.json").read_text())
        audit = json.loads((folder / "analysis.json").read_text())
        grouped = {}
        for r in results:
            contract = r["contract"]
            if contract in seen or r["arm"] not in ARMS or r["calls"] > 24:
                raise ValueError("Overlapping contracts or unexpected budget")
            if r["passed"] != (
                r["exit"] == 0
                and all(r["checks"].get(k) is True for k in ("scope", "smoke", "owner", "hidden"))
            ):
                raise ValueError("Inconsistent completion")
            if r["passed"] and (not r["source_passed"] or r["seconds"] > 180):
                raise ValueError("Invalid pass")
            grouped.setdefault(contract, []).append(r)
            if r["arm"] == "adaptive":
                r["dispute"] = bool(audit[r["task"]]["disputes"])
            rows.append(r)
        if len(grouped) != size or any(
            sorted(r["arm"] for r in group) != sorted(ARMS) or len({r["task"] for r in group}) != 1
            for group in grouped.values()
        ):
            raise ValueError("Incomplete trial")
        seen.update(grouped)
    return rows


def report():
    rows = load()
    totals = {}
    for arm in ARMS:
        sample = [r for r in rows if r["arm"] == arm]
        summary = {
            key: sum(r[key] for r in sample)
            for key in ("passed", "source_passed", "input", "output", "calls")
        }
        summary["projects"] = len(sample)
        summary["median_seconds"] = median(r["seconds"] for r in sample)
        summary["tokens"] = summary["input"] + summary["output"]
        if arm == "adaptive":
            summary["without_dispute"] = sum(r["passed"] and not r["dispute"] for r in sample)
        totals[arm] = summary
    return totals


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
