"""Derive counterexamples only from an explicit goal and a compatible owner assertion."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from kaos.harness import factory_review, state_contracts as state
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox
from tests import test_factory_review as fixture
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply

project = fixture.project
DEBIT = (
    "tidy(quotas,requests) Process each non-negative request atomically. "
    "Unknown quotas count as zero. No new keys. Do not modify the inputs."
)
AGE = (
    "tidy(pings,now,delay) Select the newest timestamp including future pings "
    "before filtering. Return keys at least delay old. Do not modify the inputs."
)


def debit():
    return dict(
        file="label.py", call="tidy", args=[{"m": 8, "n": 1}, [{"m": 2}]], expect={"m": 6, "n": 1}
    )


def age():
    return dict(file="label.py", call="tidy", args=[[["red", 14]], 20, 6], expect=["red"])


def test_transaction_neutrality_atomicity_and_no_contamination():
    case = debit()
    neutral, denied, recovery = state.variants(DEBIT, case, [])
    assert neutral.example["args"][1] == [{"m": 2, "a": 0}]
    assert neutral.example["expect"] == recovery.example["expect"] == case["expect"]
    assert denied.example["expect"] == case["args"][0]
    assert recovery.example["args"][1] == [{"m": 2, "a": 1}, {"m": 2}]
    assert case == debit()


@pytest.mark.parametrize(
    "suffix",
    [
        " Unless partial fulfillment is enabled.",
        " Apply a fee.",
        " Reject unknown keys.",
        " Remove empty keys.",
        " Minimum amount 4.",
        " Raise on missing entries.",
    ],
)
def test_extra_terms_abstain(suffix):
    assert not state.guidance(DEBIT + suffix)
    assert not state.variants(DEBIT + suffix, debit(), [])


def test_never_infer_from_incompatible_observations():
    for wrong in ({"m": 6}, {"m": 0, "n": 1}, {"m": 6, "n": True}):
        assert not state.variants(DEBIT, dict(debit(), expect=wrong), [])
    assert not state.variants(DEBIT.replace("atomically", "separately"), debit(), [])
    assert not state.variants(DEBIT, debit(), [[1]])
    assert not state.variants(AGE, dict(age(), expect=[]), [])
    assert not state.variants(AGE.replace("including future", "excluding future"), age(), [])
    assert not state.variants(AGE + " Fall back to a previous ping.", age(), [])
    assert not state.variants(AGE, dict(age(), args=[[["red", 18]], 20, 6]), [])


def test_latest_record_wins_regardless_of_arrival_order_preserving_types():
    a, b = state.variants(AGE, age(), [[0, 0]])
    assert a.example["args"][0] == [["red", 14], ["red", 26]]
    assert a.example["args"][0] == b.example["args"][0][::-1]
    assert a.tuples == b.tuples == [[0, 0], [0, 1]]
    assert a.example["expect"] == b.example["expect"] == []
    assert state.variants(AGE, age(), [])[0].tuples == []


@pytest.mark.asyncio
async def test_contradictory_owner_and_saved_examples_outweigh_probes(monkeypatch):
    session = SimpleNamespace(workspace=None, hooks=[], permissions=None)
    run = dict(goal=DEBIT, simple={"approved": True}, acceptance="python acceptance.py")
    test = "from label import tidy\n" + "".join(
        f"assert tidy({{'m':8}}, [{{'m':{i}}}]) == {{'m':{8 - i}}}\n" for i in [2, 3, 4]
    )
    read = AsyncMock(return_value=test)
    monkeypatch.setattr(state.factory_inputs, "_read", read)
    probes = await state.derive(session, run, ["label.py"])
    assert len(probes) == 3
    run["saved_examples"] = [dict(examples=[dict(probes[0].example, expect={})])]
    assert not await state.derive(session, run, ["label.py"])
    run.pop("saved_examples")
    read.return_value += "assert tidy({'m':8}, [{'m':2,'a':0}]) == {}\n"
    assert not await state.derive(session, run, ["label.py"])
    read.reset_mock()
    for override in (
        dict(issue=True),
        dict(simple=dict(generated_test=True)),
        dict(verify=run["acceptance"]),
    ):
        assert not await state.derive(session, dict(run, **override), ["label.py"])
    assert not await state.derive(session, run, ["label.py", "acceptance.py"])
    read.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.skipif(detect_sandbox() == "none", reason="needs offline sandbox")
@pytest.mark.parametrize("kind", ["age", "debit"])
@pytest.mark.parametrize("correct", [True, False])
async def test_final_check_runs_after_green_owner_tests(project, kind, correct):
    root, d = project
    if kind == "age":
        goal = AGE
        test = "assert tidy([('red',14)],20,6)==['red']"
        code = """def tidy(pings, now, delay):
    assert all(type(p) is tuple for p in pings)
    latest = {}
    for key, stamp in pings:
        latest[key] = max(stamp, latest.get(key, stamp))
    return [key for key, stamp in latest.items() if now - stamp >= delay]
"""
        if not correct:
            code = code.replace(
                "        latest[key]", "        if stamp > now: continue\n        latest[key]"
            )
    else:
        goal = DEBIT
        test = "assert tidy({'m':8}, [{'m':2}])=={'m':6}"
        code = """def tidy(quotas, requests):
    out = quotas.copy()
    for event in requests:
        if all(out.get(k,0)>=n for k,n in event.items()):
            for k,n in event.items():
                if k in out: out[k] -= n
    return out
"""
        if not correct:
            code = code.replace("if k in out: ", "")
    (root / "acceptance.py").write_text("from label import tidy\n" + test + "\n")
    (root / "smoke.py").write_text("from label import tidy\nassert callable(tidy)\n")
    editor = Editor({"label.py": code})
    editor.router = ScriptedRouter([reply(json.dumps(fixture.GOOD))])
    service = Factory(d.afs, lambda _: editor)
    job = service.start(
        str(root),
        goal,
        [dict(model="m", task="Update label.py")],
        "python smoke.py",
        "review",
        acceptance="python acceptance.py",
        _simple=dict(approved=True),
        _review=factory_review.desktop(d, str(root), dict(business_review=True)),
    )
    run = await service.wait(job["id"])
    assert run["state"] == ("review" if correct else "failed"), run.get("error")
    assert run["gates"][-1]["passed"]
    assert all(c["status"] == "passed" for c in run["state_checks"]) == correct
    assert all("args" not in c and "expect" not in c for c in run["state_checks"])
    assert (root / "label.py").read_text() == fixture.OLD


@pytest.mark.asyncio
@pytest.mark.parametrize("refused", [True, False])
async def test_one_bounded_feedback_does_not_override_submission_or_permissions(
    monkeypatch, refused
):
    probe = state.variants(DEBIT, debit(), [])[0]
    derive = AsyncMock(return_value=[probe])
    exercise = AsyncMock(return_value=[dict(status="failed", reason="", relation=probe.relation)])
    monkeypatch.setattr(state, "derive", derive)
    monkeypatch.setattr(state, "exercise", exercise)
    ws = SimpleNamespace(
        changed_files=lambda ref: ["label.py"] if ref == "before" else [],
        snapshot=lambda _: "after",
    )
    session = SimpleNamespace(
        hooks=[],
        start_snapshot="before",
        run=dict(goal=DEBIT),
        factory=SimpleNamespace(_checkpoint=lambda: None),
        workspace=ws,
        permissions=SimpleNamespace(last_refusal=refused),
    )
    backend = SimpleNamespace(_session=session, _cancelled=False)
    delegate = SimpleNamespace(ready=AsyncMock(return_value=not refused))
    check = state.CheckSubmission(delegate)
    results = [{"content": "wrote label.py"}]
    calls = [SimpleNamespace(name="write_file", input={"path": "label.py"})]
    assert not await check.ready(backend, calls, results)
    if refused:
        exercise.assert_not_awaited()
        assert results[0]["content"] == "wrote label.py"
        return
    delegate.ready.assert_not_awaited()
    assert "absent key" in results[0]["content"]
    assert await check.ready(backend, calls, results)
    exercise.assert_awaited_once()
    delegate.ready.assert_awaited_once()
