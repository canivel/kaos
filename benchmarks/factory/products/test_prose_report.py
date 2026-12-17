"""Keep the full frozen comparison separate from the selected reruns."""

import json
from pathlib import Path

from independent_report import compare
from prose import TASKS


def load(name):
    return json.loads((Path(__file__).parent / "prose-results" / (name + ".json")).read_text())


def detections(audit):
    return {
        key for key, row in audit.items()
        if row.get("proposed") and row["proposed"]["distinguishes_fault"]
    }


def test_first_attempt_scores_match_the_frozen_projects():
    rows = load("scores")
    prior = load("baseline")
    assert len(TASKS) == len(prior["scores"]) == 36
    assert len(rows) == 3 * len(TASKS)
    assert compare(rows, TASKS, limit=24) == load("results")
    assert compare(prior["scores"], TASKS, replay=True, limit=24) == prior["results"]
    contracts = {row["task"]: row["contract"] for row in prior["scores"]}
    assert all(contracts[row["task"]] == row["contract"] for row in rows)


def test_changed_plans_have_independent_confirmations():
    before, frozen, changes = load("prior"), load("analysis"), load("replay")
    assert set(before) == set(frozen) == set(TASKS)
    assert len(detections(before)) == 19
    assert len(detections(frozen)) == 18
    replay = detections(frozen | changes)
    assert len(replay) == 26
    assert detections(before) <= replay
    rerun = load("confirmation")
    assert set(changes) == set(rerun["audit"]) - {"packetbits"}
    assert set(rerun["audit"]) == {row["task"] for row in rerun["scores"]}
    assert detections(frozen | rerun["audit"]) == replay
    assert sum(row["passed"] for row in rerun["scores"]) == 8
