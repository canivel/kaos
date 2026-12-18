"""Validate scores against the frozen contracts and compare like-for-like completions."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile

from paired_modules import TASKS
from report import report

ARMS = ("adaptive", "opencode", "openhands")


def signature(case):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "project"
        case.seed(root)
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()}
        return hashlib.sha256(json.dumps([files, case.hidden], sort_keys=True).encode()).hexdigest()


def summarize(rows, cases=TASKS, *, arms=ARMS, limit=16):
    totals = list(report(rows, cases, arms=arms, limit=limit))
    contracts = {name: signature(case) for name, case in cases.items()}
    required = ("scope", "smoke", "owner", "hidden")
    for row in rows:
        if row["contract"] != contracts[row["task"]]:
            raise ValueError("A scored contract differs from the frozen task.")
        if any(type(row[k]) is not int or row[k] < 0 for k in ("input", "output")):
            raise ValueError("Incomplete token meter.")
        if row["checks"].get("scope") and any(
            type(row["checks"].get(k)) is not bool for k in required
        ):
            raise ValueError("Missing grading step.")
    for total in totals:
        scores = [r for r in rows if r["arm"] == total["harness"]]
        total.update(
            submitted_passing=sum(all(r["checks"].get(k) is True for k in required)
                                   for r in scores),
            completed=sum(r["passed"] for r in scores),
            seconds=round(sum(r["seconds"] for r in scores), 2),
            generated=sum(r["output"] for r in scores),
        )
    wins = {a: {r["task"] for r in rows if r["arm"] == a and r["passed"]} for a in arms}
    pairs = {}
    for arm in arms[1:]:
        pairs[arm] = dict(
            kaos_only=sorted(wins["adaptive"] - wins[arm]),
            other_only=sorted(wins[arm] - wins["adaptive"]),
            both=sorted(wins["adaptive"] & wins[arm]),
            neither=sorted(set(cases) - wins["adaptive"] - wins[arm]),
        )
    return dict(summary=totals, paired=pairs)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    records = ([json.loads(p.read_text()) for p in sorted(path.glob("*/*/score.json"))]
               if path.is_dir() else json.loads(path.read_text()))
    print(json.dumps(summarize(records), indent=2))
