import pytest

from module_report import ARMS, TASKS, signature, summarize


def attempt(arm, i):
    return dict(
        task="quota", module="saas", arm=arm, position=i, calls=16,
        checks=dict(scope=True, smoke=True, owner=True, hidden=i != 2),
        exit=1 if i == 3 else 0, passed=i == 1, input=1500, output=100, seconds=5,
        contract=signature(TASKS["quota"]),
    )


def test_pairing_and_unsuccessful_exit():
    rows = [attempt(arm, i) for i, arm in enumerate(ARMS, 1)]
    result = summarize(rows, {"quota": TASKS["quota"]})
    assert result["paired"]["opencode"]["kaos_only"] == ["quota"]
    oh = result["summary"][2]
    assert oh["completed"] == 0 and oh["submitted_passing"] == 1 and oh["tokens"] == 1600
    for key, value in (("input", None), ("calls", 17), ("position", 1), ("passed", True)):
        with pytest.raises(ValueError):
            summarize([*rows[:2], dict(rows[2], **{key: value})], {"quota": TASKS["quota"]})
    with pytest.raises(ValueError):
        summarize([dict(r, contract="different") for r in rows], {"quota": TASKS["quota"]})
    with pytest.raises(ValueError):
        summarize(rows[:-1], {"quota": TASKS["quota"]})
