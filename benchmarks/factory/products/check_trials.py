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
    for label, cases, limit in (
        ("independent", TASKS, 16),
        ("extended", EXTENDED, 24),
        ("unseen", UNSEEN, 24),
    ):
        for suffix in ("scores",) if label == "unseen" else ("scores", "retest"):
            records = read(f"{label}-{suffix}.json")
            result = compare(records, cases, replay=suffix == "retest", limit=limit)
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
    output["first_and_replay_inputs"] = recount(
        read("independent-randomized.json"), TASKS | EXTENDED, repeated=True
    )
    output["unseen_inputs"] = recount(read("unseen-randomized.json"), UNSEEN, generate=new_inputs)
    return output


if __name__ == "__main__":
    print(json.dumps(summary(), indent=2))
