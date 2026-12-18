"""Reconstruct matched totals and keep selected follow-ups out of those scores."""

import json
from pathlib import Path

from independent_report import compare
from sequences import TASKS


def load(name):
    return json.loads((Path(__file__).parent / "sequence-results" / (name + ".json")).read_text())


def detected(audit):
    return {
        k for k, v in audit.items() if v.get("proposed") and v["proposed"]["distinguishes_fault"]
    }


def test_complete_attempts():
    rows, base = load("scores"), load("baseline")
    assert len(TASKS) == len(base["scores"]) == 42
    assert len(rows) == 126
    assert compare(rows, TASKS, limit=24) == load("results")
    assert compare(base["scores"], TASKS, limit=24, replay=True) == base["results"]
    for trials, audit, unassisted in [
        (rows, load("analysis"), 23),
        (base["scores"], load("prior"), 18),
    ]:
        assert set(audit) == set(TASKS)
        assert (
            sum(
                r["passed"] and not audit[r["task"]]["disputes"]
                for r in trials
                if r["arm"] == "adaptive"
            )
            == unassisted
        )


def test_detection_and_patch_replays():
    old, first, replay = load("prior"), load("analysis"), load("replay")
    assert len(detected(old)) == 23
    assert len(detected(first)) == 25
    assert len(detected(first | replay)) == 29
    assert detected(old) < detected(first) < detected(first | replay)
    held = load("held")
    assert set(held) == {k for k, v in first.items() if v.get("withheld")}
    assert len(held) == 8
    assert sum(all(r["project_tests"].values()) for r in held.values()) == 6
    for k, r in held.items():
        assert r["project_tests"] == first[k]["withheld"]
        assert "failed" in r["original"]
        assert all(r["project_tests"].values()) == all(x == "passed" for x in r["revised"])
    reruns = load("confirmation")
    assert set(reruns["audit"]) == set(replay) == {r["task"] for r in reruns["scores"]}
    compare(reruns["scores"], {k: TASKS[k] for k in replay}, limit=24, replay=True)
