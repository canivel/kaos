"""Recompute the summary without executing the submitted code."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEV = ("original", "transfer", "independent")
GROUPS = DEV + ("confirmation",)
ARMS = {"kaos": "Kaos", "opencode": "OpenCode"}


def read(group, attempt="verified"):
    folder = ROOT / attempt / group
    blob = json.loads((folder / "paired.json").read_text())
    assert blob["cohort"] == group
    rows = blob["runs"]
    times = {
        (r["task"], r["harness"]): r for r in json.loads((folder / "inference.json").read_text())
    }
    assert len(rows) == len(times) == len(set(r["task"] for r in rows)) * 2
    for r in rows:
        assert [sum(col) for col in zip(*r["usage"])] == [r["input"], r["output"]]
        assert r["passed"] == (r["exit"] == 0 and r["grade"]["behavior"] and r["grade"]["suite"])
        r["inference"] = times[(r["task"], r["harness"])]["inference_seconds"]
        r["cents"] = (7 * r["input"] + 28 * r["output"]) / 1e6
        r["protected"] = r["passed"] and r["grade"]["protected"]
    return rows


def scores(rows, arm):
    trials = [r for r in rows if r["harness"] == arm]
    total = len(trials)
    fixed = sum(r["passed"] for r in trials)
    protected = sum(r["protected"] for r in trials)

    def per_fix(key):
        return sum(r[key] for r in trials) / fixed if fixed else float("nan")

    return dict(
        name=ARMS[arm],
        total=total,
        fixed=fixed,
        protected=protected,
        solve=fixed / total,
        cover=protected / total,
        time=per_fix("seconds"),
        cents=per_fix("cents"),
        calls=sum(r["calls"] for r in trials),
        inference=per_fix("inference"),
        after=per_fix("seconds") - per_fix("startup"),
        prompts=sum(r["input"] for r in trials),
        output=sum(r["output"] for r in trials),
    )


def table(rows):
    print(
        "| Harness | Fixed | Protected | Seconds per fix | Estimated cents per fix | Model calls |"
    )
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for key in ARMS:
        print(
            "| {name} | {solve:.1%} | {cover:.1%} | {time:.2f} | {cents:.4f} | {calls} |".format(
                **scores(rows, key)
            )
        )
    print()


def recall(groups):
    rows = [
        r
        for group in groups
        for r in json.loads((ROOT / "verified" / group / "recovery.json").read_text())
    ]
    print(
        "Active",
        sum(r["active"] for r in rows),
        "recovered",
        sum(bool(r["fault"]["recovered"]) for r in rows),
        "caught",
        sum(bool(r["fault"]["hits"]) for r in rows),
        "flagged correct references",
        sum(bool(r["control"]["problems"]) for r in rows),
    )


if __name__ == "__main__":
    for group in GROUPS:
        print(group)
        table(read(group))
    for label, groups in [("Development", DEV), ("All distinct tasks", GROUPS)]:
        print(label)
        table([r for g in groups for r in read(g)])
        recall(groups)
    print("First attempts after original 15")
    table([r for g, attempt in zip(GROUPS[1:], ("initial", "revised", "confirmed"))
           for r in read(g, attempt)])
    for key in ("passed", "protected"):
        rows = [r for g in GROUPS for r in read(g)]
        sets = [{r["task"] for r in rows if r["harness"] == h and r[key]} for h in ARMS]
        a, b = sets
        print(key, "Kaos only", len(a - b), "OpenCode only", len(b - a), "both", len(a & b))
