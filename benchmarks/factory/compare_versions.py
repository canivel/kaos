"""Compare two factory runs without treating either one as a single agent."""

import json
from pathlib import Path
import sys

from report import CASES, metrics


def score(directory):
    rows = []
    for case, tasks in CASES.items():
        base = directory / f"factory-{case}"
        row = json.loads(base.with_suffix(".json").read_text())
        probes = json.loads(base.with_suffix(".probe").read_text())
        expected = {task[0] for task in tasks}
        if (
            row["case"] != case
            or row["arm"] != "factory"
            or set(row["functions"]) != expected
            or set(probes) != expected | {"clean"}
        ):
            raise ValueError(f"Incorrect or incomplete results at {base}")
        row["replay"] = {
            key: dict(
                checked=result["checked"],
                outcome="hit"
                if result["hits"]
                else "unattributed"
                if result["errors"]
                else "clear",
            )
            for key, result in probes.items()
        }
        rows.append(row)
    return dict(metrics=metrics(rows), rows=rows)


if __name__ == "__main__":
    older, newer = map(Path, sys.argv[1:])
    print(json.dumps({"3.6.0": score(older), "3.7.0": score(newer)}, indent=2))
