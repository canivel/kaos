"""Compare all requested cases with a fixed baseline. Never discard unsuccessful runs."""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
from statistics import median

from matrix import plan


def key(row):
    return tuple(row[k] for k in ("project", "task", "seed"))


def strict(row):
    return all(row.get(k) is True for k in ("verified", "oracle", "scoped"))


def index(rows, arm):
    table = {}
    for row in rows:
        if row["arm"] != arm:
            continue
        if key(row) in table:
            raise ValueError(f"Duplicate {arm} case {key(row)}")
        table[key(row)] = row
    if set(table) != set(plan()):
        raise ValueError(f"Incomplete {arm} matrix, expected {len(plan())} cases, got {len(table)}")
    return table


def summary(old, new):
    pairs = [(old[k], new[k]) for k in plan()]
    outcomes = collections.Counter((strict(a), strict(b)) for a, b in pairs)

    def measure(rows):
        successes = sum(map(strict, rows))
        complete = all("input" in r and "output" in r for r in rows)
        amount = sum(r.get("input", 0) + r.get("output", 0) for r in rows)
        return dict(
            runs=len(rows),
            strict=successes,
            percent=round(100 * successes / len(rows), 2),
            median_seconds=round(median(r["seconds"] for r in rows), 3),
            total_tokens=amount if complete else None,
            tokens_per_strict_success=round(amount / successes, 1)
            if complete and successes
            else None,
            verified_without_scope_or_oracle=sum(
                bool(r.get("verified")) and not strict(r) for r in rows
            ),
            checks_on_strict_success=sum(r.get("checks", 0) for r in rows if strict(r)),
            statuses=dict(collections.Counter(r["status"] for r in rows)),
        )

    return dict(
        baseline=measure(list(old.values())),
        candidate=measure(list(new.values())),
        newly_passing=outcomes[False, True],
        regressed=outcomes[True, False],
        passed_both=outcomes[True, True],
        failed_both=outcomes[False, False],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, help="Folder of matrix cells or a JSONL file")
    parser.add_argument(
        "--baseline", type=Path, default=Path(__file__).with_name("feature-results.jsonl")
    )
    args = parser.parse_args()
    raw = args.runs
    rows = (
        [json.loads(p.read_text()) for p in sorted(raw.glob("*.json"))]
        if raw.is_dir()
        else [json.loads(s) for s in raw.read_text().splitlines()]
    )
    old = [json.loads(s) for s in args.baseline.read_text().splitlines()]
    report = {arm: summary(index(old, arm), index(rows, arm)) for arm in ("swarm", "factory")}
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
