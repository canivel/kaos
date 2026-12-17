import pytest

from independent_report import compare
from test_module_report import ARMS, TASKS, attempt


def test_unfinished_work_is_not_a_completion():
    rows = [
        dict(attempt(arm, i), source_passed=i != 2) for i, arm in enumerate(ARMS, 1)
    ]
    cases = {"quota": TASKS["quota"]}
    totals = compare(rows, cases)["summary"]
    assert totals[2]["completed"] == 0 and totals[2]["source_percent"] == 100
    assert totals[2]["calls_exhausted"] == 1
    for bad in [dict(seconds=181), dict(source_passed=False), dict(source_passed=None)]:
        with pytest.raises(ValueError):
            compare([{**rows[0], **bad}, *rows[1:]], cases)


def test_replay_cannot_replace_the_matched_trial():
    cases = {"quota": TASKS["quota"]}
    row = dict(attempt("adaptive", 1), source_passed=True)
    result = compare([row], cases, replay=True)
    assert result["series"] == "development replay"
    assert result["paired"] == {}
    assert result["summary"][0]["completed"] == 1
    with pytest.raises(ValueError):
        compare([row], cases)
    with pytest.raises(ValueError):
        compare([dict(row, contract="new task")], cases, replay=True)


def test_audits_preserve_earlier_contracts():
    import audit_examples as audit

    current = set(audit.I_TASKS) | set(audit.E_TASKS)
    assert len(current) == len(audit.I_TASKS) + len(audit.E_TASKS)
    assert current.isdisjoint(audit.TASKS | audit.EXTRA | audit.TRANSFER | audit.OUTCOMES)


def test_separate_inventory_contracts(tmp_path):
    import json
    import audit_examples as audit
    from module_report import signature

    assert signature(audit.EXTRA["inventory"]) != signature(audit.U_TASKS["inventory"])
    assert set(audit.U_TASKS) == set(audit.CONTROLS) == set(audit.U_REF)

    path = tmp_path / "planned.json"
    contract = signature(audit.U_TASKS["inventory"])
    (tmp_path / "score.json").write_text(json.dumps({"contract": contract}))
    audit.check_contract(path, audit.U_TASKS["inventory"])
    with pytest.raises(ValueError, match="Different contract"):
        audit.check_contract(path, audit.EXTRA["inventory"])
