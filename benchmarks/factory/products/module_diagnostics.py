"""Regrade the requested modules alone without revising the original verdict."""
import argparse
import json
from pathlib import Path

from module_report import summarize
from outcome_controls import OUTCOMES, score
from paired_modules import TASKS


def diagnose(folder):
    paths = sorted(folder.glob("*/*/score.json"))
    rows = [json.loads(path.read_text()) for path in paths]
    summarize(rows)
    OUTCOMES.update(TASKS)
    results = []
    for path, row in zip(paths, rows, strict=True):
        name = row["task"]
        submission = json.loads(path.with_name("submission.json").read_text())
        # Build a new, offline scratch copy. Ignore any extra files. Do not
        # recover internal Kaos drafts or rewrite tests or submitted modules.
        checks = score(name, submission)
        if row["checks"]["scope"] and row["checks"] != checks:
            raise ValueError(f"Unstable regrade on {name} for {row['arm']}")
        results.append(dict(
            task=name,
            arm=row["arm"],
            modules_passed=all(checks.values()),
            completed=row["passed"],
            clean_exit=row["exit"] == 0,
            scope=row["checks"]["scope"],
        ))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    print(json.dumps(diagnose(parser.parse_args().folder), indent=2))
