"""Preconditions and invariants for the private December 17 comparison."""

import pytest
from blind_dec17 import CONTROLS, Maintenance, TASKS
from module_report import signature
from outcome_controls import OUTCOMES, score
from kaos.harness.workspace import detect_sandbox


def test_matrix():
    assert len(TASKS) == 6
    assert set(TASKS) == set(CONTROLS)
    assert len({signature(case) for case in TASKS.values()}) == 6
    assert sum(isinstance(case, Maintenance) for case in TASKS.values()) == 2
    assert sum(all(x.endswith(".mjs") for x in case.files) for case in TASKS.values()) == 3


@pytest.mark.parametrize("name", sorted(TASKS))
def test_held_out(name, tmp_path):
    root = tmp_path / "project"
    case = TASKS[name]
    case.seed(root)
    assert {p.name for p in root.iterdir()} == set(case.files) | {
        "README.md",
        "smoke.py",
        "acceptance.py",
    }
    assert case.hidden not in (root / "acceptance.py").read_text()
    good, fault = CONTROLS[name]
    assert good.keys() == fault.keys() == case.files.keys()
    assert sum(good[k] != fault[k] for k in good) == 1


@pytest.mark.skipif(detect_sandbox() == "none", reason="Needs an isolated workspace")
@pytest.mark.parametrize("name", sorted(TASKS))
def test_only_hidden_test_detects_fault(name, monkeypatch):
    monkeypatch.setitem(OUTCOMES, name, TASKS[name])
    good, bad = CONTROLS[name]
    assert all(score(name, good).values())
    assert score(name, bad) == dict(scope=True, smoke=True, owner=True, hidden=False)


@pytest.mark.skipif(detect_sandbox() == "none", reason="Needs an isolated workspace")
def test_withheld_diagnostic_never_changes_score_or_original(tmp_path):
    import json
    from blind_dec17_checks import inspect_blocked
    from kaos.harness.workspace import Workspace

    name = "sprite_spans"
    case = TASKS[name]
    original = tmp_path / "project"
    case.seed(original)
    with Workspace(original, strict=True, network=False) as ws:
        first = ws.snapshot("base")
        for file, code in CONTROLS[name][0].items():
            ws.write_text(file, code)
        patch = ws.diff(first, ws.snapshot("working"))
    score = {"exit": 1, "passed": False}
    (tmp_path / "factory.json").write_text(json.dumps(dict(patch=patch, example_review=True)))
    path = tmp_path / "planned.json"
    assert inspect_blocked(path, case, dict(exit=0)) is None
    assert all(inspect_blocked(path, case, score).values())
    assert score == dict(exit=1, passed=False)
    assert (original / "texture.mjs").read_text() == CONTROLS[name][0]["texture.mjs"]
