"""An older branch can have two independently proven but incompatible expectations."""
import pytest

from kaos.harness import checks, regression
from kaos.harness.session import Permissions, Session
from tests.test_regression_checks import (BAD, COMMAND, FIX, GOOD, TEST, Editor, configured,
                                          project as project)

REVERSED = TEST.replace("5, 'KAOS_EXPECT:only_visible_rows'", "14, 'KAOS_EXPECT:include_all_rows'")
EDIT = {"report.json": BAD, "test_all.py": REVERSED}


async def teach(project):
    ws = project[1]
    ws.write_text("report.json", BAD)
    async with configured(project, FIX) as first:
        await first.prompt("Fix the visible items.")
        _, old = next(checks.entries(first.bank, first.scope))
    (ws.root / "test_report.py").unlink()
    return old["entry_id"]


@pytest.mark.parametrize("mode", ["auto", "review"])
async def test_new_proof_and_failing_recovered_check_require_a_decision(project, mode):
    old = await teach(project)
    ws = project[1]
    async with configured(project, EDIT, {"report.json": GOOD}, mode=mode) as s:
        result = await s.prompt("Include all items in this report.")
        assert result.stop_reason == "check_failed"
        assert len(s.backend.prompts) == 1
        assert s.outcome_source == "check_review"
        assert ws.read_text("report.json") == BAD
        assert not (ws.root / "test_report.py").exists()
        assert len(regression.active(s)) == 1
        pending, = [t for t in checks.timeline(s.afs, s.scope) if t["status"] == "pending"]
        assert pending["review_required"] and pending["conflicts"] == [old]
        new = pending["entry_id"]
        assert not s.bank.set_status(s.scope, new, "active").accepted
        assert not s.verify(COMMAND)
        assert s.outcome_source == "check_review"
    async with Session(*project, Editor(), session_id=s.agent_id, permissions=Permissions("auto"),
                       config=s.config) as resumed:
        assert not resumed.verify(COMMAND)
        assert resumed.outcome_source == "check_review"
        assert resumed.bank.set_status(resumed.scope, old, "rejected").accepted
        assert resumed.bank.set_status(resumed.scope, new, "active").accepted
        assert resumed.verify(COMMAND)
        assert not resumed.bank.set_status(resumed.scope, old, "active").accepted


async def test_compatible_new_assertion_is_activated_after_successful_replay(project):
    ws = project[1]
    ws.write_text("discount.json", BAD)
    await teach(project)
    fix = {"test_discount.py": TEST.replace("report.json", "discount.json").replace(
        "only_visible_rows", "only_discount_rows"), "discount.json": GOOD}
    async with configured(project, fix) as s:
        result = await s.prompt("Fix the discounts.")
        assert result.stop_reason == "end_turn"
        assert len(regression.active(s)) == 2
        assert s.verify(COMMAND)
        assert not (ws.root / "test_report.py").exists()

async def test_decision_does_not_excuse_another_edit_or_command(project):
    await teach(project)
    ws = project[1]
    async with configured(project, EDIT, {"report.json": GOOD}) as s:
        await s.prompt("Show every item.")
        assert s.outcome_source == "check_review"
        assert not s.verify(COMMAND + " -v")
        assert s.outcome_source == "verify"
        ws.write_text("notes.txt", "New work")
        assert not s.verify(COMMAND)
        assert s.outcome_source == "verify"


async def test_failure_to_record_evidence_never_runs_a_repair(project, monkeypatch):
    await teach(project)
    async with configured(project, EDIT, {"report.json": GOOD}) as s:
        log = s._journal
        monkeypatch.setattr(s, "_journal", lambda t, d: None if t == "check_proof" else log(t, d))
        result = await s.prompt("Include all items.")
        assert result.stop_reason == "check_failed"
        assert len(s.backend.prompts) == 1 and len(regression.active(s)) == 1
        assert not list(checks.entries(s.bank, s.scope, "pending"))
        assert project[1].read_text("report.json") == BAD


async def test_passing_recovered_test_does_not_block_an_unrelated_repair(project):
    ws = project[1]
    ws.write_text("discount.json", BAD)
    ws.write_text("routes.ts", "/v1/users")
    async with Session(*project, Editor({"routes.ts": "/v2/users"})) as first:
        await first.prompt("Use `/v2/users` instead of `/v1/users`.")
        assert first.checked_correction
    await teach(project)
    fix = {"test_discount.py": TEST.replace("report.json", "discount.json").replace(
        "only_visible_rows", "only_discount_rows"), "discount.json": GOOD, "routes.ts": "/v1/users"}
    async with configured(project, fix, {"routes.ts": "/v2/users"}) as s:
        result = await s.prompt("Fix the discounts and update the routes.")
        assert result.stop_reason == "end_turn"
        assert len(s.backend.prompts) == 2 and len(regression.active(s)) == 2
        assert s.verify(COMMAND)
