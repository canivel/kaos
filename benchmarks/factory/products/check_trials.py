"""Recount the saved trials without executing model-generated code or calling a model."""

from collections import Counter
import hashlib
import json
from pathlib import Path

from independent_inputs import COUNT, batch, inputs
from independent_products import TASKS
from extended_products import TASKS as EXTENDED
from independent_report import compare
from module_report import ARMS
from unseen_inputs import inputs as new_inputs
from unseen_products import TASKS as UNSEEN
from confirmation_products import TASKS as CONFIRMATION

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name).read_text())


def recount(data, cases, *, repeated=False, generate=inputs):
    totals = Counter()
    if set(cases) != set(data):
        raise ValueError("Expected one entry per project")
    for name in cases:
        record = data[name]
        digest = hashlib.sha256(json.dumps(batch(name, generate)).encode()).hexdigest()
        if record["inputs_sha256"] != digest or record["pairs"] != COUNT:
            raise ValueError(f"Wrong inputs for {name}")
        scores = record["matched"]
        expected = set(ARMS)
        if repeated:
            expected.add("adaptive_replay")
        if set(scores) != expected or not all(
            type(n) is int and 0 <= n <= COUNT for n in scores.values()
        ):
            raise ValueError(f"Invalid scores for {name}")
        totals.update(scores)
    return dict(pairs=COUNT * len(cases), matched=dict(totals))


def summary():
    output = {}
    latest = read("final-replay.json")
    if len(latest) != len(set(TASKS) | set(EXTENDED) | set(UNSEEN) | set(CONFIRMATION)):
        raise ValueError("Expected one final replay of every project")
    attempts = []
    for label, cases, limit in (
        ("independent", TASKS, 16),
        ("extended", EXTENDED, 24),
        ("unseen", UNSEEN, 24),
        ("confirmation", CONFIRMATION, 24),
    ):
        suffixes = ("scores", "final") if label == "confirmation" else ("scores", "retest", "final")
        for suffix in suffixes:
            records = (
                [row for row in latest if row["task"] in cases]
                if suffix == "final"
                else read(f"{label}-{suffix}.json")
            )
            result = compare(records, cases, replay=suffix != "scores", limit=limit)
            if suffix == "scores":
                attempts.extend(records)
            output[f"{label}-{suffix}"] = {
                "type": result["series"],
                "projects": len(cases),
                "calls_per_project": limit,
                "results": [
                    {
                        key: r[key]
                        for key in (
                            "harness",
                            "completed",
                            "source_only",
                            "calls",
                            "seconds",
                            "tokens",
                        )
                    }
                    for r in result["summary"]
                ],
            }
    for group, records, arms in (
        ("first_attempts_multiple_revisions", attempts, ARMS),
        ("development_replay", latest, ("adaptive",)),
    ):
        output[group] = {}
        for arm in arms:
            sample = [row for row in records if row["arm"] == arm]
            output[group][arm] = dict(
                projects=len(sample),
                completed=sum(row["passed"] for row in sample),
                submitted=sum(row["source_passed"] for row in sample),
                calls=sum(row["calls"] for row in sample),
                seconds=round(sum(row["seconds"] for row in sample), 2),
                tokens=sum(row["input"] + row["output"] for row in sample),
            )
    output["first_and_replay_inputs"] = recount(
        read("independent-randomized.json"), TASKS | EXTENDED, repeated=True
    )
    output["unseen_inputs"] = recount(
        read("unseen-randomized.json"), UNSEEN, repeated=True, generate=new_inputs
    )
    return output


if __name__ == "__main__":
    print(json.dumps(summary(), indent=2))
