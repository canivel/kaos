"""Require complete, matching cells. Report errors separately and count them as failures."""

import json
from pathlib import Path
import statistics
import sys
from matrix import ARMS, plan


def score(root):
    results = {}
    for arm in ARMS:
        rows = []
        for group, task, seed in plan():
            row = json.loads((root / f"{group}-{task}-{seed}-{arm}.json").read_text())
            assert [row[k] for k in ("project", "task", "seed", "arm")] == [group, task, seed, arm]
            rows.append(row)
        passed = [r for r in rows if all(r.get(k) for k in ("verified", "oracle", "scoped"))]
        errors = sum(r["status"] in ("timeout", "error") for r in rows)
        results[arm] = dict(
            total=len(rows),
            passed=len(passed),
            errors=errors,
            percentage=round(100 * len(passed) / len(rows), 1),
            seconds=statistics.median(r["seconds"] for r in passed) if passed else None,
            tokens=statistics.median(r["input"] + r["output"] for r in passed) if passed else None,
            learned=sum(bool(r["checks"]) for r in passed),
        )
    return results


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1])), indent=2))
