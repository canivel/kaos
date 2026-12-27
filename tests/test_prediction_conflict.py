"""A second answer can request manual review but cannot confer approval."""

from unittest.mock import AsyncMock
import json
import pytest
from kaos.harness import acceptance_examples, factory_review, factory_simple
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox
from tests import test_factory_review as fixture
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply

project = fixture.project


@pytest.mark.asyncio
@pytest.mark.skipif(detect_sandbox() == "none", reason="needs offline sandbox")
@pytest.mark.parametrize(
    "case", ["match", "uncertain", "wrong", "weak", "budget", "manual", "truncated", "existing"]
)
async def test_second_prediction_is_never_authority(project, case, monkeypatch):
    root, d = project
    policy = fixture.save(d.afs, root)
    ticket = factory_review.desktop(
        d,
        str(root),
        dict(business_review=True, allow_routine=True, review_revision=policy["revision"]),
    )
    if case == "weak":
        (root / "acceptance.py").write_text('from label import tidy\nassert tidy("x")=="x"\n')
    expected = " cat " if case == "existing" else "planner_guess"
    sample = dict(file="label.py", call="tidy", args=[" cat "], expect=expected)
    audit = dict(proposed=1, status="local", unchecked=1)
    jobs = [
        dict(
            task="Trim labels",
            examples=[sample],
            prediction_ids=[] if case == "manual" else [acceptance_examples.prediction_id(sample)],
        )
    ]
    answers = {"uncertain": "?", "wrong": "dog"}
    router = ScriptedRouter(
        [
            reply(
                json.dumps({"1": answers.get(case, "cat")}),
                stop="length" if case == "truncated" else "end_turn",
            ),
            reply(json.dumps(fixture.GOOD)),
        ]
    )
    router.models = {"m": object()}
    editor = Editor({"label.py": fixture.NEW})
    editor.router = router
    service = Factory(d.afs, lambda m: editor)
    monkeypatch.setattr(
        service, "plan", AsyncMock(return_value=dict(assignments=jobs, example_audit=audit))
    )
    if case == "budget":
        monkeypatch.setattr("kaos.harness.example_review._room", lambda *_: False)
    job = await factory_simple.start(
        service,
        str(root),
        "Remove outer spaces in label.py",
        "m",
        "review",
        approved=True,
        _review=ticket,
    )
    run = await service.wait(job["id"])
    assert (root / "label.py").read_text() == fixture.OLD
    assert not run.get("qualified_examples")
    if case != "match":
        assert run["state"] == "failed", run.get("error")
        assert not run.get("disputed_examples")
        return
    assert run["state"] == "review", run.get("error")
    assert run["disputed_examples"] == 1 and run["impact"]["action"] == "ask"
    assert run["blind_review"] == {"1": "cat"}
    assert len(router.seen) == 2
    assert not any(
        v in str(router.seen[0]) for v in ("planner_guess", "strip()", "Misread rate", "def tidy")
    )
    with pytest.raises(ValueError, match="disputed"):
        await service.apply(run["id"], "review")
    assert not acceptance_examples.library(d.afs, run["scope"], False)
