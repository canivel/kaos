"""MCP: agent_spawn without blocking the client (background + agent_result +
resume), and an optional per-agent access scope."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("mcp")

from kaos import Kaos  # noqa: E402
from kaos.ccr.runner import ClaudeCodeRunner  # noqa: E402
from kaos.mcp import server as mcp_server  # noqa: E402
from kaos.mcp.server import call_tool, init_server  # noqa: E402


class _Router:
    """Each step waits for `gate`, then answers. `steps` tool-less turns
    before the final answer."""
    clients = {"m": object()}

    def __init__(self, answer="the answer", steps=0, fail_at=None):
        self.answer, self.steps, self.fail_at = answer, steps, fail_at
        self.calls = 0
        self.gate = asyncio.Event()
        self.seen_messages: list[int] = []

    async def route(self, agent_id, messages, tools, config):
        await self.gate.wait()
        self.calls += 1
        self.seen_messages.append(len(messages))
        if self.fail_at is not None and self.calls == self.fail_at:
            raise RuntimeError("provider went away")
        if self.calls <= self.steps:
            return SimpleNamespace(content=f"thinking {self.calls}", tool_calls=[],
                                   stop_reason="max_tokens", usage=None)
        return SimpleNamespace(content=self.answer, tool_calls=[],
                               stop_reason="end_turn", usage=None)


@pytest.fixture
def afs(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_DREAM_AUTO", "0")
    monkeypatch.delenv("KAOS_MCP_AGENT_SCOPE", raising=False)
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    init_server(k, None)  # type: ignore[arg-type]  # reset module state
    k.close()


async def _call(name, args):
    out = await call_tool(name, args)
    text = out[0].text
    try:
        return json.loads(text)
    except ValueError:
        return text


# ── 16. non-blocking agent_spawn ─────────────────────────────────────


def test_background_spawn_returns_at_once_and_result_follows(afs):
    async def scenario():
        router = _Router()
        init_server(afs, ClaudeCodeRunner(afs, router))
        started = await asyncio.wait_for(
            _call("agent_spawn", {"name": "bg", "task": "do it", "background": True}),
            timeout=2)                       # the model has not answered yet
        aid = started["agent_id"]
        assert started["status"] == "running" and "agent_result" in started["next"]

        pending = await _call("agent_result", {"agent_id": aid})
        assert pending["done"] is False and pending["status"] == "running"
        assert "interrupted" not in pending

        # a short wait returns without the result rather than hanging
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        still = await _call("agent_result", {"agent_id": aid, "wait_seconds": 0.2})
        assert still["done"] is False and 0.15 < loop.time() - t0 < 2

        # other tools answer while the run is in flight
        assert isinstance(await _call("agent_status", {}), list)

        router.gate.set()
        done = await _call("agent_result", {"agent_id": aid, "wait_seconds": 10})
        assert done["done"] is True and done["status"] == "completed"
        assert done["result"] == "the answer"
        again = await _call("agent_result", {"agent_id": aid})
        assert again["result"] == "the answer"
        assert mcp_server._live_runs == {}

    asyncio.run(scenario())


def test_blocking_spawn_is_unchanged(afs):
    async def scenario():
        router = _Router()
        router.gate.set()
        init_server(afs, ClaudeCodeRunner(afs, router))
        out = await _call("agent_spawn", {"name": "fg", "task": "do it"})
        assert out["result"] == "the answer" and set(out) == {"agent_id", "result"}

    asyncio.run(scenario())


def test_failed_background_run_reports_the_error(afs):
    async def scenario():
        router = _Router(fail_at=1)
        router.gate.set()
        init_server(afs, ClaudeCodeRunner(afs, router))
        aid = (await _call("agent_spawn", {"name": "bad", "task": "t",
                                           "background": True}))["agent_id"]
        out = await _call("agent_result", {"agent_id": aid, "wait_seconds": 10})
        assert out["done"] is True and out["status"] == "failed"
        assert "provider went away" in out["error"]
        assert "resume_agent_id" in out["next"]

    asyncio.run(scenario())


def test_friendly_errors(afs):
    async def scenario():
        init_server(afs, ClaudeCodeRunner(afs, _Router()))
        assert "needs name and task" in await _call("agent_spawn", {"name": "x"})
        assert "Agent not found" in await _call("agent_result", {"agent_id": "nope"})
        fresh = afs.spawn("never-run")
        msg = await _call("agent_spawn", {"resume_agent_id": fresh})
        assert "no saved run to resume" in msg

    asyncio.run(scenario())


def test_interrupted_run_is_detected_and_resumed_from_its_saved_step(afs):
    async def first_server():
        router = _Router(steps=5)
        runner = ClaudeCodeRunner(afs, router)
        init_server(afs, runner)
        aid = (await _call("agent_spawn", {"name": "long", "task": "big job",
                                           "background": True}))["agent_id"]
        router.gate.set()
        while (afs.get_state_or(aid, "iteration", 0) or 0) < 2:
            await asyncio.sleep(0.005)
        router.gate.clear()
        # the server process dies here: the task is dropped mid-run
        task = mcp_server._live_runs[aid]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return aid, router.calls

    aid, calls_before = asyncio.run(first_server())
    saved_iteration = afs.get_state(aid, "iteration")
    assert saved_iteration >= 2
    # what a crash leaves behind: still marked running, nobody running it
    afs.conn.execute("UPDATE agents SET status = 'running', pid = 999999 "
                     "WHERE agent_id = ?", (aid,))
    afs.conn.commit()

    async def second_server():
        router = _Router(answer="finished after resume", steps=0)
        init_server(afs, ClaudeCodeRunner(afs, router))
        seen = await _call("agent_result", {"agent_id": aid})
        assert seen["interrupted"] is True and seen["done"] is False
        assert f"resume_agent_id='{aid}'" in seen["next"]

        started = await _call("agent_spawn", {"resume_agent_id": aid, "background": True})
        assert started["resumed"] is True and started["agent_id"] == aid
        busy = await _call("agent_spawn", {"resume_agent_id": aid})
        assert "still running" in busy
        router.gate.set()
        done = await _call("agent_result", {"agent_id": aid, "wait_seconds": 10})
        assert done["status"] == "completed" and done["result"] == "finished after resume"
        # it carried on with the saved conversation, not a fresh two-message one
        assert router.seen_messages[0] > 2
        over = await _call("agent_spawn", {"resume_agent_id": aid})
        assert "already finished" in over

    asyncio.run(second_server())
    assert len(afs.list_agents()) == 1          # resumed in place, no new agent
    types = [e["event_type"] for e in afs.query(
        "SELECT event_type FROM events WHERE agent_id = ?", (aid,))]
    assert "agent_resume_run" in types


def test_a_run_owned_by_another_live_process_is_not_called_interrupted(afs):
    import os
    aid = afs.spawn("elsewhere")
    afs.set_state(aid, "conversation", [{"role": "user", "content": "x"}])
    afs.set_status(aid, "running", pid=os.getppid())

    async def scenario():
        init_server(afs, ClaudeCodeRunner(afs, _Router()))
        out = await _call("agent_result", {"agent_id": aid})
        assert out["status"] == "running" and "interrupted" not in out
        assert "still running" in await _call("agent_spawn", {"resume_agent_id": aid})

    asyncio.run(scenario())


# ── 17. per-agent scope ──────────────────────────────────────────────


@pytest.fixture
def family(afs):
    root = afs.spawn("team-a")
    child = afs.spawn("team-a-worker", parent_id=root)
    grandchild = afs.spawn("team-a-helper", parent_id=child)
    other = afs.spawn("team-b")
    for a, text in ((root, "root"), (child, "child"), (grandchild, "grandchild"),
                    (other, "SECRET of team b")):
        afs.write(a, "/notes.txt", text.encode())
    return SimpleNamespace(root=root, child=child, grandchild=grandchild, other=other)


def test_default_is_unscoped(afs, family):
    async def scenario():
        init_server(afs, None)  # type: ignore[arg-type]
        assert await _call("agent_read", {"agent_id": family.other,
                                          "path": "/notes.txt"}) == "SECRET of team b"
        assert len(await _call("agent_status", {})) == 4
        assert isinstance(await _call("agent_query", {"sql": "SELECT 1 AS x"}), list)

    asyncio.run(scenario())


def test_scope_allows_the_agent_and_its_descendants_only(afs, family):
    async def scenario():
        init_server(afs, ClaudeCodeRunner(afs, _Router()), agent_scope="team-a")
        for a, text in ((family.root, "root"), (family.child, "child"),
                        (family.grandchild, "grandchild")):
            assert await _call("agent_read", {"agent_id": a, "path": "/notes.txt"}) == text
        await _call("agent_write", {"agent_id": family.child, "path": "/w.txt",
                                    "content": "ok"})

        denied = [
            ("agent_read", {"agent_id": family.other, "path": "/notes.txt"}),
            ("agent_write", {"agent_id": family.other, "path": "/x", "content": "x"}),
            ("agent_ls", {"agent_id": family.other}),
            ("agent_status", {"agent_id": family.other}),
            ("agent_kill", {"agent_id": family.other}),
            ("agent_pause", {"agent_id": family.other}),
            ("agent_checkpoint", {"agent_id": family.other}),
            ("agent_checkpoints", {"agent_id": family.other}),
            ("agent_result", {"agent_id": family.other}),
            ("agent_memory_write", {"agent_id": family.other, "content": "x"}),
            ("agent_spawn", {"resume_agent_id": family.other}),
            ("agent_query", {"sql": "SELECT * FROM files"}),
            ("mh_frontier", {"search_agent_id": family.other}),
        ]
        for name, args in denied:
            out = await _call(name, args)
            assert isinstance(out, str) and "PermissionError" in out, (name, out)
            assert "SECRET" not in out
        assert afs.status(family.other)["status"] != "killed"
        assert not afs.exists(family.other, "/x")

        listed = {a["agent_id"] for a in await _call("agent_status", {})}
        assert listed == {family.root, family.child, family.grandchild}

    asyncio.run(scenario())


def test_agents_spawned_through_a_scoped_server_stay_inside_it(afs, family):
    async def scenario():
        router = _Router()
        router.gate.set()
        init_server(afs, ClaudeCodeRunner(afs, router), agent_scope=family.root)
        made = await _call("agent_spawn_only", {"name": "new-one"})
        assert afs.status(made["agent_id"])["parent_id"] == family.root
        assert await _call("agent_ls", {"agent_id": made["agent_id"]}) == []
        ran = await _call("agent_spawn", {"name": "runner", "task": "t"})
        assert afs.status(ran["agent_id"])["parent_id"] == family.root
        par = await _call("agent_parallel", {"tasks": [
            {"name": "p1", "prompt": "t", "parent_id": family.other}]})
        assert par[0]["result"] == "the answer"
        p1 = afs.resolve_agent("p1")
        assert afs.status(p1)["parent_id"] == family.root

    asyncio.run(scenario())


def test_scope_from_env_and_unknown_scope_fails_at_startup(afs, family, monkeypatch):
    monkeypatch.setenv("KAOS_MCP_AGENT_SCOPE", family.child)
    init_server(afs, None)  # type: ignore[arg-type]
    assert mcp_server._scope_root == family.child

    async def scenario():
        out = await _call("agent_read", {"agent_id": family.root, "path": "/notes.txt"})
        assert "PermissionError" in out            # the parent is not a child
        ok = await _call("agent_read", {"agent_id": family.grandchild, "path": "/notes.txt"})
        assert ok == "grandchild"

    asyncio.run(scenario())
    monkeypatch.setenv("KAOS_MCP_AGENT_SCOPE", "no-such-agent")
    with pytest.raises(ValueError, match="kaos spawn no-such-agent"):
        init_server(afs, None)  # type: ignore[arg-type]
    monkeypatch.delenv("KAOS_MCP_AGENT_SCOPE")
    init_server(afs, None)  # type: ignore[arg-type]
    assert mcp_server._scope_root is None
