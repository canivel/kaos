"""An unresolved check must not overwrite a user's choice during a later task."""

import pytest

from kaos.harness import checks, regression
from kaos.harness.session import Permissions, Session
from tests.test_recovered_review import EDIT, teach
from tests.test_regression_checks import BAD, COMMAND, GOOD, Editor, configured, project as project


async def decision(project):
    await teach(project)
    async with configured(project, EDIT, {"report.json": GOOD}) as first:
        assert (await first.prompt("Include all items.")).stop_reason == "check_failed"
        assert first.outcome_source == "check_review"
        _, new = next(checks.entries(first.bank, first.scope, "pending"))
        return first.agent_id, new["entry_id"]


@pytest.mark.parametrize("resume", [False, True])
async def test_an_unrelated_turn_cannot_undo_a_pending_requirement(project, resume):
    agent, new = await decision(project)
    events = []
    edits = Editor({"notes.txt": "Second task"}, {"report.json": GOOD})
    async with Session(
        *project,
        edits,
        permissions=Permissions("auto"),
        session_id=agent if resume else None,
        config={"harness": {"verify": COMMAND}},
        on_event=events.append,
    ) as s:
        assert (await s.prompt("Update the notes.")).stop_reason == "check_failed"
        assert len(edits.prompts) == 1 and "only_visible_rows" not in edits.prompts[0]
        assert s.workspace.read_text("report.json") == BAD
        assert s.workspace.read_text("notes.txt") == "Second task"
        report = [e.data for e in events if e.type == "project_check"][-1]
        assert report["review_required"] == [new] and not report["repair"]
        assert s.outcome_source == "project_check"
        assert not s.verify(COMMAND) and s.outcome_source == "verify"


@pytest.mark.parametrize("scenario", ["rejected", "other_branch", "different_test"])
async def test_obsolete_pending_review_does_not_exempt_a_regression(project, scenario):
    _, new = await decision(project)
    ws = project[1]
    async with configured(project, {"report.json": BAD}, {"report.json": GOOD}) as s:
        if scenario == "rejected":
            assert s.bank.set_status(s.scope, new, "rejected").accepted
        smoke = "import unittest\nclass Smoke(unittest.TestCase):\n    def test_ok(self): pass\n"
        if scenario == "other_branch":
            (ws.root / "test_all.py").unlink()
            # Python 3.12 exits with code 5 on an empty live suite.
            ws.write_text("test_smoke.py", smoke)
        elif scenario == "different_test":
            ws.write_text("test_all.py", smoke)
        ws.write_text("report.json", GOOD)
        result = await s.prompt("Change the output.")
        assert len(s.backend.prompts) == 2 and ws.read_text("report.json") == GOOD
        # Rejection alone cannot disable a real test that still exists in the repository.
        if scenario == "rejected":
            assert result.stop_reason == "check_failed"
            assert not s.verify(COMMAND)
        else:
            assert result.stop_reason == "end_turn"
            assert s.verify(COMMAND)
        assert len(regression.active(s)) == 1


async def test_separate_failure_stays_visible_while_review_is_pending(project):
    await decision(project)
    error = "import unittest\nclass Other(unittest.TestCase):\n    def test_other(self): self.fail('broken')\n"
    async with configured(project, {"test_other.py": error}, {"report.json": GOOD}) as s:
        assert (await s.prompt("Add another test.")).stop_reason == "check_failed"
        assert s.outcome_source == "project_check"
        assert len(s.backend.prompts) == 1
        assert not s.verify(COMMAND) and s.outcome_source == "verify"
        assert "broken" in s.last_verify_output


async def test_a_different_assertion_is_not_covered_on_a_later_edit(project):
    _, new = await decision(project)
    async with configured(project) as s:
        rule, old = regression.active(s)[0]
        s.workspace.write_text("unrelated.txt", "changed")
        hit = dict(entry_id=old["entry_id"], path=rule.test, line=rule.line + 1)
        report = dict(hits=[hit], recovered=[rule.test], problems=["different failure"])
        assert not checks.flag_reviews(s, report) and "review_required" not in report
        hit["line"] = rule.line
        assert not checks.flag_reviews(s, report)
        assert report["review_required"] == [new]
