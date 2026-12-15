"""Compare all requested cases with a fixed baseline. Never discard unsuccessful runs."""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import random
from statistics import median, quantiles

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


def paired_interval(old, new):
    """Keep all tasks and seeds from each resampled project together."""
    clusters = collections.defaultdict(list)
    for case in old:
        clusters[case[0]].append(int(strict(new[case])) - int(strict(old[case])))
    groups = [(sum(rows), len(rows)) for _, rows in sorted(clusters.items())]
    rng = random.Random(390)
    differences = []
    for _ in range(10000):
        sample = rng.choices(groups, k=len(groups))
        differences.append(100 * sum(g[0] for g in sample) / sum(g[1] for g in sample))
    cut = quantiles(differences, n=40, method="inclusive")
    return [round(cut[0], 2), round(cut[-1], 2)]


def transfer(factory, rows):
    table = {key(row): row for row in rows}
    if set(table) != set(factory) or len(table) != len(rows):
        raise ValueError("Missing or duplicate transfer rows.")
    eligible = []
    for k, source in factory.items():
        row = table[k]
        allowed = strict(source) and bool(source.get("checks"))
        if row.get("eligible") is not allowed:
            raise ValueError(f"Incorrect transfer eligibility for {k}")
        if allowed:
            eligible.append(row)

    def score(arm):
        clean = [r[arm + "_clean"] for r in eligible]
        broken = [r[arm + "_returning"] for r in eligible]
        for result in clean + broken:
            if any(
                type(result.get(k)) is not int or result[k] < 0
                for k in ("errors", "hits", "checked")
            ):
                raise ValueError("Malformed replay outcome")
        caught = sum(
            a["checked"] > 0
            and not a["errors"]
            and not a["hits"]
            and b["checked"] > 0
            and not b["errors"]
            and b["hits"] > 0
            for a, b in zip(clean, broken)
        )
        return dict(
            clean_alerts=sum(bool(a["hits"]) for a in clean),
            replay_errors=sum(bool(a["errors"]) for a in clean + broken),
            caught_with_clean_control=caught,
            percent_of_all_attempts=round(100 * caught / len(factory), 2),
            percent_of_eligible=round(100 * caught / len(eligible), 2) if eligible else None,
        )

    return dict(
        eligible=len(eligible),
        attempts=len(factory),
        team=score("team"),
        personal=score("personal"),
    )


def summary(old, new):
    pairs = [(old[k], new[k]) for k in plan()]
    outcomes = collections.Counter((strict(a), strict(b)) for a, b in pairs)

    def measure(rows):
        successes = sum(map(strict, rows))
        missing = sum(
            "input" not in r
            or "output" not in r
            or bool(r.get("usage_incomplete"))
            or (r.get("calls", 0) > 0 and r.get("input") == 0)
            for r in rows
        )
        complete = missing == 0
        amount = sum(r.get("input", 0) + r.get("output", 0) for r in rows)
        return dict(
            runs=len(rows),
            strict=successes,
            percent=round(100 * successes / len(rows), 2),
            median_seconds=round(median(r["seconds"] for r in rows), 3),
            incomplete_usage_runs=missing,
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
        paired_change_percentage_points=round(
            100 * (outcomes[False, True] - outcomes[True, False]) / len(pairs), 2
        ),
        project_bootstrap_95_percent=paired_interval(old, new),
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
    parser.add_argument("--transfer", type=Path)
    parser.add_argument(
        "--followup", type=Path, help="Separate exploratory retest of all cases for three tasks"
    )
    parser.add_argument("--redraft", type=Path, help="Second diagnostic run with a fresh draft")
    args = parser.parse_args()
    raw = args.runs
    rows = (
        [json.loads(p.read_text()) for p in sorted(raw.glob("*.json"))]
        if raw.is_dir()
        else [json.loads(s) for s in raw.read_text().splitlines()]
    )
    old = [json.loads(s) for s in args.baseline.read_text().splitlines()]
    report = {arm: summary(index(old, arm), index(rows, arm)) for arm in ("swarm", "factory")}
    if args.transfer:
        report["transfer"] = transfer(
            index(rows, "factory"), [json.loads(s) for s in args.transfer.read_text().splitlines()]
        )
    for label, path in (("followup", args.followup), ("redraft", args.redraft)):
        if not path:
            continue
        cases = {k for k in plan() if k[1] in {"points", "wait", "skip"}}
        compare = [json.loads(s) for s in path.read_text().splitlines()]
        if len(compare) != 2 * len(cases):
            raise ValueError("Incomplete follow-up")
        report[label] = {}
        for arm in ("swarm", "factory"):
            first = index(rows, arm)
            second = {key(r): r for r in compare if r["arm"] == arm}
            if set(second) != cases:
                raise ValueError("Mismatched follow-up")
            report[label][arm] = dict(
                attempts=len(cases),
                original=sum(strict(first[k]) for k in cases),
                retest=sum(strict(second[k]) for k in cases),
                improvements=sum(not strict(first[k]) and strict(second[k]) for k in cases),
                regressions=sum(strict(first[k]) and not strict(second[k]) for k in cases),
            )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
