"""Recount paired attempts without pooling the new tasks and the regression suite."""

import json
from pathlib import Path
from statistics import median

from cases import cases
from fresh import fresh
from report import SEEDS, index, reason
from collections import Counter

HERE = Path(__file__).resolve().parent


def read(file):
    return [json.loads(line) for line in (HERE / file).read_text().splitlines()]


def summary(rows, expected):
    trials = index(rows, expected=expected)
    result = {}
    for arm in sorted({r["arm"] for r in rows}):
        sample = [r for r in rows if r["arm"] == arm]
        passed = sum(r["passed"] for r in sample)
        calls = sum(r["calls"] for r in sample)
        tokens = sum(r["tokens"] for r in sample)
        result[arm] = dict(
            verified=passed,
            attempts=len(sample),
            percent=round(100 * passed / len(sample), 1),
            calls=calls,
            calls_per_verified=round(calls / passed, 2) if passed else None,
            median_calls=median(r["calls"] for r in sample),
            tokens=tokens,
            tokens_per_verified=round(tokens / passed) if passed else None,
            outcomes=Counter(reason(r) for r in sample),
        )
    pairs = [
        (r, trials[name, seed, "science/2"])
        for (name, seed, arm), r in trials.items()
        if arm == "general"
    ]
    result["paired_vs_general"] = dict(
        specialist_only=[a["family"] for a, b in pairs if b["passed"] and not a["passed"]],
        general_only=[a["family"] for a, b in pairs if a["passed"] and not b["passed"]],
        fewer_calls=sum(b["calls"] < a["calls"] for a, b in pairs),
        same_calls=sum(b["calls"] == a["calls"] for a, b in pairs),
        more_calls=sum(b["calls"] > a["calls"] for a, b in pairs),
        direct_files=sum(r["direct"] for _, r in pairs),
        assigned_files=sum(r["workers"] for _, r in pairs),
        call_reduction_pct=round(
            100 * (1 - result["science/2"]["calls"] / result["general"]["calls"]), 1
        ),
        token_reduction_pct=round(
            100 * (1 - result["science/2"]["tokens"] / result["general"]["tokens"]), 1
        ),
    )
    return result


def main():
    original = read("rows.jsonl")
    index(original)
    repeat = read("regression.jsonl")
    new = read("fresh.jsonl")
    diagnostic = read("diagnosis.jsonl")
    if len({r["model"] for r in original + repeat + new + diagnostic}) != 1:
        raise ValueError("Mixed model revisions.")
    index(
        diagnostic,
        expected={
            (name, seed, arm): c.kind
            for name, seed in [("invalid", 67), ("asof", 97), ("invalid", 43), ("quality", 67)]
            for c in cases(seed)
            if c.name == name
            for arm in ["general", "science/0", "science/1"]
        },
    )
    report = {
        "regression": summary(
            original + repeat,
            {
                (c.name, s, a): c.kind
                for s in SEEDS
                for c in cases(s)
                for a in ("general", "science/0", "science/1", "science/2")
            },
        ),
        "fresh": summary(
            new, {(c.name, 131, a): c.kind for c in fresh() for a in ("general", "science/2")}
        ),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
