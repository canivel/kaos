"""Collect paired measurements. Refuse missing or ambiguous rows."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import statistics

from run import CASES

ARMS = ["native", "factory"]


def collect(directory):
    rows = []
    for name, specs in CASES.items():
        for arm in ARMS:
            base = directory / f"{arm}-{name}"
            result = json.loads(base.with_suffix(".json").read_text())
            probe = json.loads(base.with_suffix(".probe").read_text())
            if result["arm"] != arm or result["case"] != name:
                raise ValueError(f"Incorrect result identity: {base}")
            expected = {"clean", *(spec[0] for spec in specs)}
            if set(probe) != expected:
                raise ValueError(f"Missing probe results: {base}")
            result["replay"] = {}
            for key, report in probe.items():
                outcome = (
                    "hit" if report["hits"] else "unattributed" if report["errors"] else "clear"
                )
                result["replay"][key] = dict(checked=report["checked"], outcome=outcome)
            rows.append(result)
    return rows


def metrics(rows):
    builds = [r for r in rows if r["verified"] and r["oracle"]]
    faults = {
        f"{r['case']}/{key}": res["outcome"]
        for r in builds
        for key, res in r["replay"].items()
        if key != "clean"
    }
    hits = sorted(key for key, status in faults.items() if status == "hit")
    controls = [r["replay"]["clean"] for r in builds]
    return dict(
        **(
            {"correct_functions": sum(sum(r["functions"].values()) for r in rows)}
            if all("functions" in r for r in rows)
            else {}
        ),
        projects=len(rows),
        passed=len(builds),
        proven_checks=sum(r["checks"] for r in builds),
        matched_faults=len(hits),
        total_faults=sum(len(CASES[r["case"]]) for r in rows),
        hits=hits,
        unattributed=sum(s == "unattributed" for s in faults.values()),
        clean_passes=sum(r["outcome"] == "clear" and r["checked"] > 0 for r in controls),
        median_seconds=round(statistics.median(r["seconds"] for r in rows), 2),
        seconds=round(sum(r["seconds"] for r in rows), 2),
        calls=sum(r["calls"] for r in rows),
        input=sum(r["input"] for r in rows),
        output=sum(r["output"] for r in rows),
        tokens=sum(r["input"] + r["output"] for r in rows),
    )


def report(rows):
    stats = {a: metrics([r for r in rows if r["arm"] == a]) for a in ARMS}
    native, factory = (set(stats[a]["hits"]) for a in ARMS)
    return dict(
        arms=stats,
        native_only=sorted(native - factory),
        factory_only=sorted(factory - native),
        both=sorted(native & factory),
        rows=rows,
    )


if __name__ == "__main__":
    print(json.dumps(report(collect(Path(sys.argv[1]))), indent=2))
