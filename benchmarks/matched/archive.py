"""Collect measured submissions or replay the public grades in fresh directories."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from run import ARMS, HERE, TASKS, trial

ARCHIVE = HERE / "results.json"


def check(row):
    name = row["task"]
    assert row["prompt"] == trial.request(name, "correction")
    assert row["seconds"] > 0 and row["calls"] == len(row["usage"]) > 0
    assert [row["input"], row["output"]] == [sum(col) for col in zip(*row["usage"], strict=True)]
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        for filename, text in row["files"].items():
            path = project / filename
            if not path.resolve().is_relative_to(project.resolve()):
                raise ValueError(filename)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        grade = trial.grade(project, name)
        assert grade == row["grade"], (name, row["harness"], grade)
        assert row["passed"] == (row["exit"] == 0 and grade["suite"] and grade["behavior"])


def check_fixtures():
    for name in TASKS:
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / name
            trial.start(project, name)
            case = trial.CASES[name]
            for index in (4, 6):
                (project / case[2]).write_text(case[index])
                grade = trial.grade(project, name)
                assert grade["suite"] and grade["behavior"] == (index == 6), (name, index)


if __name__ == "__main__":
    check_fixtures()
    if "--fixtures" in sys.argv:
        print("Checked 15 starting implementations and reference solutions.")
        sys.exit()
    collect = "--collect" in sys.argv
    if collect:
        root = Path(os.environ["RUN"])
        rows = [json.loads((root / task / arm / "record.json").read_text())
                for task in TASKS for arm in ARMS]
    else:
        rows = json.loads(ARCHIVE.read_text())
    assert len(rows) == 75
    for i, name in enumerate(TASKS):
        group = sorted([r for r in rows if r["task"] == name], key=lambda r: r["order"])
        pos = i % len(ARMS)
        assert [r["harness"] for r in group] == ARMS[pos:] + ARMS[:pos]
        for r in group:
            check(r)
        print(name, "verified", flush=True)
    if collect:
        ARCHIVE.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
    else:
        followup = json.loads((HERE / "followup.json").read_text())
        assert len(followup) == 30
        assert {(r["harness"], r["task"]) for r in followup} == {
            (arm, task) for arm in ("kaos", "openhands") for task in TASKS}
        for row in followup:
            check(row)
        print("Verified 30 follow-up submissions.")
