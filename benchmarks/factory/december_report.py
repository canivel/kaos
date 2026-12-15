"""Recompute the December Factory comparison from complete paired observations."""

from __future__ import annotations

import argparse
import collections
import json
import os
from pathlib import Path

os.environ["KAOS_FEATURE_SUITE"] = "december"

from paired import index, strict, summary, transfer  # noqa: E402


def read(root, arm, suffix=""):
    path = root / f"december-{arm}{suffix}.jsonl"
    return [json.loads(s) for s in path.read_text().splitlines()]


def compare(root):
    arms = {}
    replay = {}
    costs = {}
    for arm in ("base38", "candidate39"):
        records = read(root, arm)
        if any(row["arm"] != "factory" for row in records):
            raise ValueError("Unexpected non-Factory attempt")
        attempts = index(records, "factory")
        arms[arm] = attempts
        replay[arm] = transfer(attempts, read(root, arm, "-transfer"))
        grouped = collections.defaultdict(list)
        for row in records:
            grouped[str(row.get("calls", "unknown"))].append(row)
        costs[arm] = {}
        for calls, rows in grouped.items():
            complete = all(
                not row.get("usage_incomplete")
                and row.get("input")
                and type(row.get("output")) is int
                for row in rows
            )
            costs[arm][calls] = dict(
                attempts=len(rows),
                successful=sum(map(strict, rows)),
                tokens=sum(row["input"] + row["output"] for row in rows) if complete else None,
            )

    results = summary(arms["base38"], arms["candidate39"])
    base, new = results["baseline"], results["candidate"]
    previous, current = [replay[arm]["team"] for arm in arms]
    complete = all(row["tokens_per_strict_success"] is not None for row in (base, new))
    gates = {
        "higher_success": new["strict"] > base["strict"],
        "lower_tokens_per_success": complete
        and new["tokens_per_strict_success"] < base["tokens_per_strict_success"],
        "preserved_coverage": current["caught_with_clean_control"]
        >= previous["caught_with_clean_control"],
        "no_false_alarms": current["clean_alerts"] == 0,
        "replay_complete": not any(
            score[control]["replay_errors"]
            for score in replay.values()
            for control in ("team", "personal")
        ),
    }
    return dict(
        factory=results,
        transfer=replay,
        by_model_calls=costs,
        gates=gates,
        passed=all(gates.values()),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, default=Path(__file__).parent, nargs="?")
    print(json.dumps(compare(parser.parse_args().root), sort_keys=True, indent=2))
