"""Automatic repair instructions belong only to the repair in progress."""
import asyncio

import pytest

from kaos.harness import checks
from kaos.harness.session import NativeBackend, Permissions, Session
from tests.test_harness_session import ScriptedRouter, reply
from tests.test_regression_checks import project as project


def write(text):
    return reply(calls=[("write_file", {"path": "api.ts", "content": text})])


def contains(messages, diagnostic):
    return any(diagnostic in str(m.get("content")) for m in messages)


def seed(session):
    rule = checks.Literal("literal", ".", ".ts", "/v1/users", "/v2/users")
    session.bank.add(session.scope, "record", checks.canonical(rule), kind="check")


@pytest.mark.asyncio
async def test_generated_check_only_visible_while_repairing(project):
    router = ScriptedRouter([write("/v1/users"), reply("done"), write("/v2/users"),
                             reply("fixed"), reply("ok"), reply("ok"), reply("ok")])
    backend = NativeBackend(router)
    quote = "KAOS project checks failed. I saw this in the console."
    async with Session(*project, backend, permissions=Permissions("auto")) as session:
        seed(session)
        sid = session.agent_id
        result = await session.prompt("Add a route.")
        assert result.stop_reason == "end_turn"
        assert session.workspace.read_text("api.ts") == "/v2/users"
        diagnostic = router.seen[2][-1]["content"]
        assert diagnostic.startswith("KAOS project checks failed.") and "/v1/users" in diagnostic
        assert contains(router.seen[3], diagnostic)
        assert checks.timeline(session.afs, session.scope)[0]["recent"][0]["fixed"]
        assert not contains(backend.conversation, diagnostic)
        assert not contains(session.afs.get_state_or(sid, "native_conversation", []), diagnostic)
        await backend.side_question("What changed?")
        await session.prompt(quote)
    async with Session(*project, NativeBackend(router), session_id=sid) as resumed:
        await resumed.prompt("Next task.")
    assert all(not contains(request, diagnostic) for request in router.seen[4:])
    assert contains(router.seen[-1], quote)
    assert any(m["role"] == "tool" for m in router.seen[-1])


@pytest.mark.asyncio
async def test_retry_diagnostic_survives_active_tool_steps_only(project):
    router = ScriptedRouter([reply("ok"), write("/v2/users"), reply("fixed"), reply("ok")])
    backend = NativeBackend(router)
    async with Session(*project, backend, permissions=Permissions("auto")) as session:
        await session.prompt("Add a route.")
        diagnostic = "Only this repair should see the suite mismatch."
        await backend.retry_loop(diagnostic)
        assert all(contains(request, diagnostic) for request in router.seen[1:3])
        await session.prompt("Another task.")
        assert not contains(router.seen[-1], diagnostic)


@pytest.mark.asyncio
async def test_cancel_during_repair_never_persists_instruction(project):
    class Interrupt(ScriptedRouter):
        async def route(self, *args, **kwargs):
            if not self.replies:
                raise asyncio.CancelledError
            return await super().route(*args, **kwargs)

    router = Interrupt([write("/v1/users"), reply("done"), write("/v2/users")])
    backend = NativeBackend(router)
    async with Session(*project, backend, permissions=Permissions("auto")) as session:
        seed(session)
        with pytest.raises(asyncio.CancelledError):
            await session.prompt("Add a route.")
        diagnostic = router.seen[2][-1]["content"]
        assert diagnostic.startswith("KAOS project checks failed.")
        stored = session.afs.get_state_or(session.agent_id, "native_conversation", [])
        assert not contains(stored, diagnostic)
        assert not contains(backend.conversation, diagnostic)


@pytest.mark.asyncio
async def test_compaction_during_repair_keeps_diagnostic_out_of_summary(project, monkeypatch):
    router = ScriptedRouter([write("/v1/users"), reply("done"), write("/v2/users"),
                             reply("Worked on the API."), reply("fixed"), reply("ok")])
    backend = NativeBackend(router)
    async with Session(*project, backend, permissions=Permissions("auto")) as session:
        seed(session)
        # Force a summary after the repair's first tool result. The short exchange
        # takes the fallback path which retains only the last assistant action.
        original = backend.context_used

        def usage():
            return dict(original(), share=float(len(router.seen) == 3))

        monkeypatch.setattr(backend, "context_used", usage)
        result = await session.prompt("Add a route." + " More context." * 80)
        assert result.stop_reason == "end_turn"
        diagnostic = router.seen[2][-1]["content"]
        assert diagnostic.startswith("KAOS project checks failed.")
        assert not contains(router.seen[3], diagnostic)
        assert contains(router.seen[4], "<summary_of_earlier_conversation>")
        assert contains(router.seen[4], diagnostic)
        await session.prompt("Another task.")
        assert not contains(router.seen[-1], diagnostic)


@pytest.mark.asyncio
async def test_missing_test_request_is_temporary(project):
    from kaos.harness import regression

    router = ScriptedRouter([reply("written"), reply("ready")])
    async with Session(*project, NativeBackend(router)) as session:
        await session._check_prompt(regression.FOLLOW_UP)
        await session.prompt("Next task.")
        assert contains(router.seen[0], regression.FOLLOW_UP)
        assert not contains(router.seen[1], regression.FOLLOW_UP)
