"""Private session evidence stays available locally without stale repair instructions."""

import json

from kaos.harness.session import Permissions, Session, _transcript_digest
from tests.test_harness_checks import Edits, project as project


async def test_reopen_after_decision_keeps_messages_without_past_advice(project):
    db, ws = project
    ws.write_text("layout.ts", "list")
    backend = Edits(("layout.ts", "grid"), ("layout.ts", "list"))
    async with Session(db, ws, backend, permissions=Permissions("auto")) as s:
        await s.prompt("Use `grid` instead of `list`.")
        failed = await s.prompt("Replace `grid` with `list`.")
        assert failed.stop_reason == "check_failed" and "Project checks failed" in failed.text
        assert "Project checks failed" in s.transcript[-1]["text"]
        assert "Open Learning" in s.transcript[-1]["text"]
    next_agent = Edits(("notes.txt", "Updated."))
    async with Session(
        db, ws, next_agent, session_id=s.agent_id, permissions=Permissions("auto")
    ) as resumed:
        await resumed.prompt("Update the notes.")
        sent = next_agent.prompts[0]
        assert "Replace `grid` with `list`." in sent
        assert "Project checks failed" not in sent and "Open Learning" not in sent
        assert "check_failed" in sent
        assert "Open Learning" in json.dumps(resumed.transcript)


async def test_desktop_suggestions_are_local_only(project):
    db, ws = project
    async with Session(db, ws, Edits(("notes.md", "Notes")), desktop_chat=True) as s:
        result = await s.prompt("Start the notes.")
        assert "Next step" in result.text
        assert "Next step" not in _transcript_digest(s.transcript)
        assert "Next step" in s.transcript[-1]["text"]


def test_fallback_keeps_newest_turn_and_tags_within_budget():
    turns = [
        {"role": role, "text": f"turn {i} " + "x" * 900}
        for i in range(8)
        for role in ("user", "assistant")
    ]
    brief = _transcript_digest(turns)
    assert "turn 7" in brief and "turn 2" not in brief
    assert brief.startswith("<previous_conversation>") and brief.endswith(
        "</previous_conversation>"
    )
    assert len(brief) <= 6000
    assert len(_transcript_digest(turns, 40)) <= 40


def test_legacy_messages_and_user_text_are_never_stripped_by_phrase():
    phrase = "Project checks failed. Open Learning. Next step."
    inputs = [{"role": "user", "text": phrase}, {"role": "assistant", "text": phrase}]
    assert _transcript_digest(inputs).count(phrase) == 2


async def test_acp_fallback_keeps_actual_reply_and_excludes_generated_footer(project, monkeypatch):
    from kaos.harness.session import ACPBackend
    from tests.test_harness_session import fake_spec

    db, ws = project
    agent = ACPBackend(fake_spec(FAKE_ACTIONS=[{"write": ["notes.md", "Some notes."]}]))
    async with Session(db, ws, agent, desktop_chat=True, permissions=Permissions("auto")) as first:
        result = await first.prompt("Write the notes.")
        assert "Next step" in result.text
    resumed = ACPBackend(fake_spec())
    async with Session(
        db, ws, resumed, session_id=first.agent_id, permissions=Permissions("auto")
    ) as later:
        original = resumed.client.prompt
        seen = []

        async def observe(sid, text, *args, **kwargs):
            seen.append(text)
            return await original(sid, text, *args, **kwargs)

        monkeypatch.setattr(resumed.client, "prompt", observe)
        assert (await later.prompt("What changed?")).stop_reason == "end_turn"
        assert "Write the notes." in seen[0] and "[assistant] done" in seen[0]
        assert "Next step" not in seen[0] and "Preview the updated" not in seen[0]
        assert "Next step" in later.transcript[1]["text"]
