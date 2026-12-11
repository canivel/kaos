"""ccr: shell_exec is sandboxed when it says so, tools do not block the event
loop, and a paused agent neither spends steps nor times out."""

from __future__ import annotations

import asyncio
import pathlib
import threading
import time
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.ccr.runner import ClaudeCodeRunner
from kaos.ccr.tools import ToolDefinition, ToolRegistry
from kaos.harness.workspace import detect_sandbox

HAVE_SANDBOX = detect_sandbox() != "none"


@pytest.fixture
def afs(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_DREAM_AUTO", "0")
    monkeypatch.delenv("KAOS_SHELL_SANDBOX", raising=False)
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    k.close()


def _desc(reg):
    return reg.get("shell_exec").description


# ── 4. shell_exec ────────────────────────────────────────────────────


def test_description_matches_what_really_happens(afs, tmp_path):
    auto = ToolRegistry(afs, shell_cwd=str(tmp_path))
    assert auto.shell_sandbox == detect_sandbox()
    if HAVE_SANDBOX:
        assert "sandbox" in _desc(auto) and "NOT sandboxed" not in _desc(auto)
    else:
        assert "NOT sandboxed" in _desc(auto)
    plain = ToolRegistry(afs, shell_sandbox="none")
    assert plain.shell_sandbox == "none"
    assert "NOT sandboxed" in _desc(plain)
    assert "(sandboxed)" not in _desc(plain)


def test_env_var_turns_the_sandbox_off(afs, monkeypatch):
    monkeypatch.setenv("KAOS_SHELL_SANDBOX", "none")
    assert ToolRegistry(afs).shell_sandbox == "none"


@pytest.mark.skipif(not HAVE_SANDBOX, reason="no OS sandbox on this machine")
def test_sandboxed_shell_cannot_write_outside_its_directory(afs, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    # tmp dirs are writable inside the sandbox by design; $HOME is not
    home_target = pathlib.Path.home() / f".kaos-sandbox-probe-{time.time_ns()}"
    reg = ToolRegistry(afs, shell_cwd=str(work))
    out = asyncio.run(reg.execute("a", "shell_exec", {
        "command": f"echo inside > ok.txt && echo x > '{home_target}'; echo rc=$?"}))
    try:
        assert (work / "ok.txt").read_text().strip() == "inside"
        assert not home_target.exists(), out
        assert "rc=1" in out or "Operation not permitted" in out or "Read-only" in out
    finally:
        home_target.unlink(missing_ok=True)


@pytest.mark.parametrize("mode", ["auto", "none"])
def test_output_exit_code_and_timeout(afs, tmp_path, mode):
    reg = ToolRegistry(afs, shell_sandbox=mode, shell_cwd=str(tmp_path))
    out = reg._shell_exec("echo hello; echo oops 1>&2; exit 3")
    assert "hello" in out and "oops" in out and "Exit code: 3" in out
    assert reg._shell_exec("echo fine").strip() == "fine"
    assert "timed out after 1s" in reg._shell_exec("sleep 5", timeout=1)


def test_strict_refuses_without_a_sandbox(afs, monkeypatch):
    import kaos.harness.workspace as ws
    monkeypatch.setattr(ws, "detect_sandbox", lambda: "none")
    reg = ToolRegistry(afs, shell_sandbox="strict")
    assert "UNAVAILABLE" in _desc(reg)
    with pytest.raises(PermissionError, match="no sandbox"):
        reg._shell_exec("echo hi")


# ── 9a. tools do not block the event loop ────────────────────────────


def test_a_slow_sync_tool_does_not_freeze_other_agents(afs):
    reg = ToolRegistry(afs, shell_sandbox="none")
    seen_threads = []

    def slow(**_):
        seen_threads.append(threading.current_thread())
        time.sleep(0.5)
        return "done"

    reg.register(ToolDefinition("slow", "sleeps", {"type": "object"}, slow))

    async def main():
        ticks = 0

        async def ticker():
            nonlocal ticks
            while True:
                await asyncio.sleep(0.02)
                ticks += 1

        t = asyncio.create_task(ticker())
        t0 = time.perf_counter()
        results = await asyncio.gather(*[reg.execute("a", "slow", {}) for _ in range(4)])
        elapsed = time.perf_counter() - t0
        t.cancel()
        return results, elapsed, ticks

    results, elapsed, ticks = asyncio.run(main())
    assert results == ["done"] * 4
    assert elapsed < 1.5, "four 0.5s tools ran one after another"
    assert ticks >= 10, "the event loop was frozen while a tool ran"
    assert all(t is not threading.main_thread() for t in seen_threads)


def test_parallel_shell_commands_overlap(afs, tmp_path):
    reg = ToolRegistry(afs, shell_cwd=str(tmp_path))

    async def main():
        t0 = time.perf_counter()
        await asyncio.gather(*[
            reg.execute("a", "shell_exec", {"command": "sleep 1"}) for _ in range(3)])
        return time.perf_counter() - t0

    assert asyncio.run(main()) < 2.5


def test_fs_tools_still_work_from_the_worker_thread(afs):
    reg = ToolRegistry(afs)
    a = afs.spawn("a")

    async def main():
        await reg.execute(a, "fs_write", {"path": "/n.txt", "content": "hi"})
        return await reg.execute(a, "fs_read", {"path": "/n.txt"})

    assert asyncio.run(main()) == "hi"
    assert afs.read(a, "/n.txt") == b"hi"


def test_sync_tool_timeout_is_enforced(afs):
    reg = ToolRegistry(afs)
    reg.register(ToolDefinition("hang", "sleeps", {"type": "object"},
                                lambda **_: time.sleep(1.5), timeout_seconds=0.2))
    with pytest.raises(TimeoutError, match="timed out"):
        asyncio.run(reg.execute("a", "hang", {}))


# ── 9b. a paused agent ───────────────────────────────────────────────


class _Router:
    """Answers 'done' immediately; counts how often it was asked."""
    clients = {"m": object()}

    def __init__(self):
        self.calls = 0

    async def route(self, **_):
        self.calls += 1
        return SimpleNamespace(content="done", tool_calls=[], stop_reason="end_turn",
                               usage=None)


def test_a_paused_agent_spends_no_steps_and_no_time_budget(afs):
    router = _Router()
    # 3 steps and a 0.3s budget: the old loop burned one step per poll and
    # counted the pause as running time
    runner = ClaudeCodeRunner(afs, router, max_iterations=3, timeout_seconds=0.3)
    runner.pause_poll_seconds = 0.02
    agent = afs.spawn("sleeper")

    async def scenario():
        real_set_status = afs.set_status

        def pause_on_start(agent_id, status, pid=None):
            real_set_status(agent_id, status, pid=pid)
            if status == "running" and pid is not None:
                afs.pause(agent_id)

        afs.set_status = pause_on_start
        task = asyncio.create_task(runner.run_agent(agent, "say done"))
        await asyncio.sleep(0.6)       # 30 polls, twice the time budget
        assert not task.done(), "the paused agent ended while paused"
        assert router.calls == 0
        assert afs.status(agent)["status"] == "paused"
        afs.resume(agent)
        return await asyncio.wait_for(task, timeout=5)

    assert asyncio.run(scenario()) == "done"
    assert router.calls == 1
    assert afs.status(agent)["status"] == "completed"


def test_a_paused_agent_can_still_be_killed(afs):
    router = _Router()
    runner = ClaudeCodeRunner(afs, router, max_iterations=3)
    runner.pause_poll_seconds = 0.02
    agent = afs.spawn("sleeper")

    async def scenario():
        real_set_status = afs.set_status

        def pause_on_start(agent_id, status, pid=None):
            real_set_status(agent_id, status, pid=pid)
            if status == "running" and pid is not None:
                afs.pause(agent_id)

        afs.set_status = pause_on_start
        task = asyncio.create_task(runner.run_agent(agent, "say done"))
        await asyncio.sleep(0.1)
        afs.kill(agent)
        return await asyncio.wait_for(task, timeout=5)

    assert asyncio.run(scenario()) == "Agent was killed"
    assert router.calls == 0
