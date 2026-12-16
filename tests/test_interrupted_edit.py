"""A failed request can leave edits without ever returning a TurnResult."""
import json

import pytest

from kaos.harness import mcp_tools
from kaos.harness.session import NativeBackend, Permissions, Session, _transcript_digest
from tests import test_harness_session as fixtures
from tests.test_harness_session import ScriptedRouter, reply, ws

_kaos_home, afs, repo = fixtures._kaos_home, fixtures.afs, fixtures.repo


class CappedRouter(ScriptedRouter):
    async def route(self, **kwargs):
        if not self.replies:
            raise RuntimeError("call limit reached (private gateway detail)")
        return await super().route(**kwargs)


def write(path, content):
    return reply(calls=[("write_file", {"path": path, "content": content})])


def chat(afs, repo, replies, **kwargs):
    return Session(afs, ws(repo), NativeBackend(CappedRouter(replies)),
                   permissions=Permissions("auto"), **kwargs)


@pytest.mark.parametrize("resume", [False, True])
async def test_failed_followup_has_its_own_undo_and_unscored_record(afs, repo, resume):
    events = []
    plan = [write("a.txt", "first"), reply("saved"), write("a.txt", "partial"),
            write("draft.txt", "unfinished")]
    async with chat(afs, repo, plan, on_event=events.append) as s:
        await s.prompt("first change")
        s.set_outcome("pass", "verify")
        events.clear()
        with pytest.raises(RuntimeError, match="call limit reached"):
            await s.prompt("follow up")
        assert (repo / "a.txt").read_text() == "partial"
        assert len(s.turn_snapshots) == s.turns == 2
        assert s.outcome is None and s.outcome_source == "interrupted"
        assert [e.type for e in events].count("error") == 1
        assert not any(e.type == "turn_end" for e in events)
        assert any(e.type == "info_note" and "/undo" in e.data["text"] for e in events)
        log = json.loads(mcp_tools.dispatch(afs, "harness_session_show", {"session_id": s.agent_id}))
        assert log["outcome"] is None
        last = log["turns"][-1]
        assert last["interrupted"] and last["changed_files"] == ["a.txt", "draft.txt"]
        assert "private gateway detail" not in str(log)
        digest = _transcript_digest(s.transcript)
        assert "interrupted" in digest and "/undo" not in digest
        if not resume:
            check_undo(s, repo)
    if resume:
        async with chat(afs, repo, [], session_id=s.agent_id) as reopened:
            check_undo(reopened, repo)


def check_undo(s, repo):
    assert s.undo()
    assert (repo / "a.txt").read_text() == "first"
    assert not (repo / "draft.txt").exists()
    assert s.undo()
    assert (repo / "a.txt").read_text() == "one\n"
    assert not s.undo()


@pytest.mark.parametrize("internal", [False, True])
async def test_no_edits_on_failure_leave_existing_evidence_untouched(afs, repo, internal):
    async with chat(afs, repo, [reply("ok")]) as s:
        await s.prompt("read only")
        s.set_outcome("pass", "verify")
        with pytest.raises(RuntimeError, match="call limit reached"):
            await s.prompt("no reply", internal=internal)
        assert len(s.turn_snapshots) == 1 and s.turns == 1
        assert s.outcome == "pass" and "no reply" not in str(s.transcript)


async def test_undo_restore_error_preserves_the_same_retry_target(afs, repo, monkeypatch):
    async with chat(afs, repo, [write("a.txt", "first"), reply("ok")]) as s:
        await s.prompt("first change")
        with monkeypatch.context() as m:
            def fail(snapshot):
                raise OSError("disk full")

            m.setattr(s.workspace, "restore", fail)
            with pytest.raises(OSError, match="disk full"):
                s.undo()
        assert s.undo()
        assert (repo / "a.txt").read_text() == "one\n"


async def test_iteration_cap_leaves_partial_edits_unscored(afs, repo):
    async with chat(afs, repo, [write("a.txt", "partial")]) as s:
        s.backend.max_iterations = 1
        s.set_outcome("pass", "verify")
        result = await s.prompt("edit")
        assert result.stop_reason == "max_turn_requests"
        assert s.transcript[-1]["interrupted"] and s.outcome is None
        assert s.undo() and (repo / "a.txt").read_text() == "one\n"


async def test_resume_invalidates_the_previous_saved_score_on_interruption(afs, repo):
    async with chat(afs, repo, [reply("tested")]) as s:
        await s.prompt("first")
        s.set_outcome("pass", "verify")
    async with chat(afs, repo, [write("a.txt", "partial")], session_id=s.agent_id) as second:
        with pytest.raises(RuntimeError, match="call limit reached"):
            await second.prompt("follow up")
        log = json.loads(mcp_tools.dispatch(afs, "harness_session_show", {"session_id": s.agent_id}))
        assert log["outcome"] is None
        assert second.undo() and (repo / "a.txt").read_text() == "one\n"


async def test_scanning_failure_keeps_undo_and_propagates_original_error(afs, repo, monkeypatch):
    def broken(_):
        raise OSError("could not read diff")

    async with chat(afs, repo, [write("a.txt", "partial")]) as s:
        monkeypatch.setattr(s.workspace, "changed_files", broken)
        with pytest.raises(RuntimeError, match="call limit reached"):
            await s.prompt("edit")
        assert "could not list" in s.transcript[-1]["text"]
        assert s.undo() and (repo / "a.txt").read_text() == "one\n"


async def test_internal_failure_adds_no_user_message_or_undo(afs, repo):
    async with chat(afs, repo, [write("a.txt", "partial")]) as s:
        with pytest.raises(RuntimeError, match="call limit reached"):
            await s.prompt("internal review", internal=True)
        assert not s.transcript and not s.turn_snapshots


async def test_interruption_skips_automatic_credit_until_new_evidence(afs, repo, monkeypatch):
    from kaos.harness import autopilot, learning
    from kaos.harness.session import resolve_session

    async with chat(afs, repo, [reply("ready"), write("a.txt", "partial")]) as s:
        await s.prompt("read the notes")
        with pytest.raises(RuntimeError, match="call limit reached"):
            await s.prompt("update notes")
        with monkeypatch.context() as patch:
            patch.setattr(autopilot, "known_verify", lambda *_: pytest.fail("stale auto-verify"))
            assert autopilot.auto_verify(s) is None
            assert (await autopilot.wrap_up(s, mode="auto"))["cards"] == []
            assert await learning.reflect(s) == []
        rows = json.loads(mcp_tools.dispatch(afs, "harness_sessions", {"all": True}))
        assert rows["sessions"][0]["unscored_reason"] == "interrupted"
    async with chat(afs, repo, [], session_id=s.agent_id) as reopened:
        assert reopened.outcome_source == "interrupted"
    assert resolve_session(afs, cwd=repo) == s.agent_id
    async with chat(afs, repo, [write("a.txt", "complete"), reply("ready")],
                    session_id=s.agent_id) as fixed:
        await fixed.prompt("finish notes")
        assert fixed.outcome_source is None
        assert fixed.verify("exit 1") is False and fixed.outcome == "fail"
    rows = json.loads(mcp_tools.dispatch(afs, "harness_sessions", {"all": True}))
    assert rows["sessions"][0]["turns"] == 3
    assert rows["sessions"][0]["unscored_reason"] is None
