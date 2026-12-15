"""Recompute pipeline totals. Reject incomplete sets and mixed models or contracts."""

import json
import sys
from pathlib import Path
from pipelines import pipelines


def report(path):
    data = [json.loads(line) for line in path.read_text().splitlines()]
    arms = ["general", "science/2", "science/3"]
    cases = {p.name for p in pipelines()}
    assert len(data) == len(arms) * len(cases)
    assert len({r["model"] for r in data}) == 1
    for case in cases:
        rows = [r for r in data if r["family"] == case]
        assert sorted(r["arm"] for r in rows) == arms
        assert len({(r["seed"], r["contract"]) for r in rows}) == 1
        assert all(
            r["workers"] == 4 and r["passed"] == (r["owner_pass"] and r["holdout"]) for r in rows
        )
    print("arm | passed | calls | tokens | aggregate seconds")
    for arm in arms:
        rows = [r for r in data if r["arm"] == arm]
        print(
            arm,
            f"{sum(r['passed'] for r in rows) / len(rows):.1%}",
            *[round(sum(r[k] for r in rows), 2) for k in ["calls", "tokens", "seconds"]],
            sep=" | ",
        )


if __name__ == "__main__":
    report(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("pipelines.jsonl"))
