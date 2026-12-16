"""A new requirement is a pending decision, even when Git shows no net edit."""
import json
from unittest.mock import Mock

import pytest

from kaos.harness import autopilot, checks, learning, mcp_tools, plasticity
from kaos.harness.session import Permissions, Session
from kaos.harness.workspace import CommandResult
from tests.test_harness_checks import Edits, project as project


def chat(project, *edits, **kw):
    return Session(*project, Edits(*edits), permissions=Permissions("auto"), **kw)


async def reverse(s):
    assert (await s.prompt("Use `card` instead of `table`.")).stop_reason == "end_turn"
    assert (await s.prompt("Replace `card` with `table`.")).stop_reason == "check_failed"


async def test_no_net_change_is_not_an_automatic_pass_on_recheck_or_resume(project, monkeypatch):
    db, ws = project
    ws.write_text("layout.ts", "table")
    monkeypatch.setattr(ws, "run", lambda *a, **kw: CommandResult(0, "1 passed in 0.03s"))
    async with chat(project, ("layout.ts", "card"), ("layout.ts", "table")) as s:
        await reverse(s)
        assert ws.changed_files(s.start_snapshot) == []
        assert not s.verify("suite")
        assert s.outcome_source == "check_review"
    events = []
    async with chat(project, session_id=s.agent_id, on_event=events.append) as resumed:
        assert not resumed.verify("suite")
        assert resumed.outcome_source == "check_review"
        _, active = next(checks.entries(resumed.bank, resumed.scope))
        _, pending = next(checks.entries(resumed.bank, resumed.scope, "pending"))
        report = [e.data for e in events if e.type == "project_check"][-1]
        assert report["review_required"] == [pending["entry_id"]]
        assert resumed.bank.set_status(resumed.scope, active["entry_id"], "rejected").accepted
        assert resumed.bank.set_status(resumed.scope, pending["entry_id"], "active").accepted
        assert resumed.verify("suite")
        assert resumed.outcome_source == "verify"
        assert len(resumed.backend.prompts) == 0
    assert learning.improvement_curve(db, s.scope)["sessions"][0]["outcome"] == "pass"


async def test_unresolved_reversal_cannot_penalize_memory_or_ask_for_more_prose(project, monkeypatch):
    db, ws = project
    ws.write_text("layout.ts", "table")
    skill = Mock()
    use = Mock()
    monkeypatch.setattr(plasticity, "record_session_outcome", skill)
    monkeypatch.setattr(learning, "reflect", lambda *a, **kw: pytest.fail("requested reflection"))
    async with chat(project, ("layout.ts", "card"), ("layout.ts", "table")) as s:
        monkeypatch.setattr(s.bank, "record_use", use)
        await reverse(s)
        s.applied_entries = ["existing-lesson"]
        assert s.outcome == "fail" and s.outcome_source == "check_review"
        assert not (await autopilot.wrap_up(s, mode="auto"))["cards"]
    use.assert_not_called()
    skill.assert_not_called()
    curve = learning.improvement_curve(db, s.scope)
    assert curve["sessions"][0]["outcome"] is None
    assert curve["sessions"][0]["outcome_source"] == "check_review"
    rows = json.loads(mcp_tools.dispatch(db, "harness_sessions", {"cwd": str(ws.root)}))
    row, = rows["sessions"]
    assert row["unscored_reason"] == "check_review" and row["outcome"] is None
    rates = plasticity.lesson_pass_rates(db.conn, s.scope, "existing-lesson")
    assert rates == {"with": (None, 0), "without": (None, 0)}


@pytest.mark.parametrize("code,output,source", [
    (1, "failed", "verify"), (0, "2 skipped in 0.03s", "empty_suite"),
])
async def test_review_never_hides_independent_test_evidence(project, monkeypatch, code, output, source):
    _, ws = project
    ws.write_text("layout.ts", "table")
    async with chat(project, ("layout.ts", "card"), ("layout.ts", "table")) as s:
        await reverse(s)
        monkeypatch.setattr(ws, "run", lambda *a, **kw: CommandResult(code, output))
        assert not s.verify("suite")
        assert s.outcome_source == source
        assert "layout.ts" in s.last_verify_output


async def test_other_violations_are_still_failures_and_rejected_proposal_stays_disabled(project, monkeypatch):
    _, ws = project
    ws.write_text("layout.ts", "table")
    ws.write_text("other.ts", "card")
    monkeypatch.setattr(ws, "run", lambda *a, **kw: CommandResult(0, "1 passed in 0.03s"))
    async with chat(project, ("layout.ts", "card"), ("layout.ts", "table")) as s:
        await reverse(s)
        ws.write_text("other.ts", "table")
        assert not s.verify("suite")
        assert s.outcome_source == "verify"
        assert "layout.ts" in s.last_verify_output and "other.ts" in s.last_verify_output
        _, pending = next(checks.entries(s.bank, s.scope, "pending"))
        assert s.bank.set_status(s.scope, pending["entry_id"], "rejected").accepted
        ws.write_text("other.ts", "card")
        assert not s.verify("suite")
        ws.write_text("layout.ts", "card")
        assert s.verify("suite")
        assert s.bank.get(pending["entry_id"])["status"] == "rejected"


async def test_ordinary_failed_repair_cannot_pass_when_it_restores_session_start(project, monkeypatch):
    _, ws = project
    ws.write_text("layout.ts", "table")
    monkeypatch.setattr(ws, "run", lambda *a, **kw: CommandResult(0, "1 passed in 0.03s"))
    async with chat(project, ("layout.ts", "card"), ("layout.ts", "table"), ("layout.ts", "table")) as s:
        await s.prompt("Use `card` instead of `table`.")
        assert (await s.prompt("Simplify the layout.")).stop_reason == "check_failed"
        assert s.outcome_source == "project_check"
        assert ws.changed_files(s.start_snapshot) == []
        assert not s.verify("suite")
        assert s.outcome_source == "verify"


async def test_a_resolved_decision_cannot_excuse_an_unrelated_future_regression(project, monkeypatch):
    _, ws = project
    ws.write_text("layout.ts", "table")
    monkeypatch.setattr(ws, "run", lambda *a, **kw: CommandResult(0, "1 passed in 0.03s"))
    async with chat(project, ("layout.ts", "card"), ("layout.ts", "table")) as s:
        await reverse(s)
        ws.write_text("layout.ts", "card")
        assert s.verify("suite")
        ws.write_text("layout.ts", "table")
        assert not s.verify("suite")
        assert s.outcome_source == "verify"
