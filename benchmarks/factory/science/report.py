"""Recount a complete matrix, using task families as paired bootstrap units."""

import argparse
import json
import math
import random
from collections import Counter
from pathlib import Path
from statistics import median

from cases import cases

ARMS = ("general", "science/0", "science/1")
SEEDS = (43, 67, 97)


def index(rows, *, expected=None):
    if expected is None:
        expected = {(c.name, s, a): c.kind for s in SEEDS for c in cases(s) for a in ARMS}
    seen = {}
    contracts = {}
    for r in rows:
        key = r["family"], r["seed"], r["arm"]
        if key in seen or key not in expected or expected[key] != r["kind"]:
            raise ValueError(f"Unexpected or duplicate trial {key}")
        if not r["contract"] or contracts.setdefault(key[:2], r["contract"]) != r["contract"]:
            raise ValueError(f"Unmatched contract {key}")
        if (
            type(r["passed"]) is not bool
            or r["passed"]
            and (r["state"] != "review" or r.get("timeout") or r.get("error"))
        ):
            raise ValueError(f"Inconsistent verdict {key}")
        if any(not math.isfinite(r[k]) or r[k] < 0 for k in ("calls", "seconds", "tokens")):
            raise ValueError(f"Missing measurement {key}")
        seen[key] = r
    if seen.keys() != expected.keys() or len({r["model"] for r in rows}) != 1:
        raise ValueError("Require one model and the complete matched matrix")
    return seen


def reason(r):
    if r["passed"]:
        return "verified"
    if r.get("timeout"):
        return "timeout"
    error = r["error"].lower()
    for term in (
        "tool_loop",
        "modelcallerror",
        "budget",
        "acceptance",
        "no changes",
        "deliverable",
        "limit",
        "timeout",
    ):
        if term in error:
            return term
    return r["state"]


def report(rows):
    trials = index(rows)
    families = sorted({k[0] for k in trials})
    result = {"model": rows[0]["model"], "arms": {}, "paired": {}}
    for arm in ARMS:
        sample = [v for k, v in trials.items() if k[2] == arm]
        passes = sum(r["passed"] for r in sample)
        tokens = sum(r["tokens"] for r in sample)
        result["arms"][arm] = dict(
            verified=passes,
            attempts=len(sample),
            percent=round(100 * passes / len(sample), 2),
            tokens=tokens,
            tokens_per_verified=round(tokens / passes) if passes else None,
            median_seconds=round(median(r["seconds"] for r in sample), 2),
            outcomes=Counter(reason(r) for r in sample),
            passed_by_kind=Counter(r["kind"] for r in sample if r["passed"]),
            complete_families=sum(
                all(trials[f, s, arm]["passed"] for s in SEEDS) for f in families
            ),
        )
    for baseline in ARMS[:2]:

        def diff(f, s):
            return trials[f, s, ARMS[-1]]["passed"] - trials[f, s, baseline]["passed"]

        deltas = [sum(diff(f, s) for s in SEEDS) for f in families]
        pairs = [diff(f, s) for f in families for s in SEEDS]
        rng = random.Random(312)
        scale = 100 / len(pairs)
        draws = sorted(sum(rng.choices(deltas, k=len(families))) * scale for _ in range(20000))
        gain = sum(pairs) * scale
        result["paired"][baseline] = dict(
            candidate_only=pairs.count(1),
            baseline_only=pairs.count(-1),
            ties=pairs.count(0),
            gain_pp=round(gain, 2),
            family_ci95_pp=[round(draws[i], 2) for i in (499, 19499)],
            by_family=dict(zip(families, deltas)),
        )
        if baseline == "general":
            result["meets_primary_threshold"] = gain >= 5 and draws[499] > 0
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            report([json.loads(line) for line in args.rows.read_text().splitlines()]), indent=2
        )
    )
