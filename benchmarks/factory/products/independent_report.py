"""Compare complete matched trials. Recheck only the submitted source files in clean copies."""

import argparse
import json
from pathlib import Path

from independent_products import TASKS
from module_report import ARMS, summarize
from outcome_controls import OUTCOMES, score


def compare(rows, cases=TASKS, *, replay=False, limit=16):
    """Require the full frozen matrix. Never convert a failed exit into a completion."""
    report = summarize(rows, cases, arms=("adaptive",) if replay else ARMS, limit=limit)
    report["series"] = "development replay" if replay else "matched"
    for row in rows:
        if type(row.get("source_passed")) is not bool:
            raise ValueError("Missing source-only regrade")
        if row["checks"]["scope"] and row["source_passed"] != all(
            row["checks"].values()
        ):
            raise ValueError("Unstable submission")
        if row["passed"] and row["seconds"] > 180:
            raise ValueError("Completion outside time limit")
    for summary in report["summary"]:
        arm = summary["harness"]
        trials = [row for row in rows if row["arm"] == arm]
        summary["source_only"] = sum(r["source_passed"] for r in trials)
        summary["source_percent"] = round(100 * summary["source_only"] / len(trials), 1)
        summary["calls_exhausted"] = sum(
            r["calls"] == limit and r["exit"] != 0 for r in trials
        )
    return report


def read(folder, cases=TASKS, *, replay=False, limit=16):
    paths = sorted(folder.glob("*/*/score.json"))
    rows = [json.loads(path.read_text()) for path in paths]
    summarize(rows, cases, arms=("adaptive",) if replay else ARMS, limit=limit)
    OUTCOMES.update(cases)
    for path, row in zip(paths, rows, strict=True):
        name, arm = row["task"], row["arm"]
        if path != folder / name / arm / "score.json" or arm not in ARMS:
            raise ValueError("Mismatched task identity")
        submission = json.loads(path.with_name("submission.json").read_text())
        checks = score(name, submission)
        if row["checks"]["scope"] and checks != row["checks"]:
            raise ValueError(f"Inconsistent result on {name} for {arm}")
        row["source_passed"] = all(checks.values())
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--save", type=Path)
    parser.add_argument(
        "--replay", action="store_true", help="Require just one Kaos run per task."
    )
    parser.add_argument(
        "--extended", action="store_true", help="Use the separate 24-call replication."
    )
    args = parser.parse_args()
    if args.extended:
        from extended_products import TASKS as cases
    else:
        cases = TASKS
    options = dict(replay=args.replay, limit=24 if args.extended else 16)
    rows = (
        read(args.source, cases, **options)
        if args.source.is_dir()
        else json.loads(args.source.read_text())
    )
    report = compare(rows, cases, **options)
    report["limit"] = options["limit"]
    if args.save:
        args.save.write_text(json.dumps(rows, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
