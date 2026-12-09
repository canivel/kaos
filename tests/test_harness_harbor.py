"""KAOS-as-benchmark-agent: container-backed tools and the frozen memory arm.
Runs without Harbor: the 'environment' is a local directory."""
import asyncio
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.harness.bank import MemoryBank
from kaos.harness.harbor_agent import EnvironmentTools, frozen_preface, run_task


class LocalEnv:
    """Duck-types harbor's BaseEnvironment over a local directory."""

    def __init__(self, root):
        self.root = str(root)

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        import os
        p = await asyncio.create_subprocess_shell(
            command, cwd=cwd or self.root, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env={**os.environ, **(env or {})})
        out, err = await asyncio.wait_for(p.communicate(), timeout_sec)
        return SimpleNamespace(stdout=out.decode(), stderr=err.decode(),
                               return_code=p.returncode)

    async def upload_file(self, source_path, target_path):
        shutil.copy(source_path, target_path)


class ScriptedRouter:
    def __init__(self, replies):
        self.replies, self.seen, self.models = list(replies), [], {}

    async def route(self, agent_id, messages, tools, config):
        self.seen.append(json.loads(json.dumps(messages)))
        return self.replies.pop(0)


def reply(content="", calls=()):
    return SimpleNamespace(
        content=content, stop_reason="tool_use" if calls else "end_turn",
        usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
        tool_calls=[SimpleNamespace(id=f"c{i}", name=n, input=a)
                    for i, (n, a) in enumerate(calls)])


@pytest.fixture(autouse=True)
def _kaos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))


async def test_environment_tools_roundtrip(tmp_path):
    t = EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path))
    await t.write_file("src/app.py", "x = 1\ny = 2\n")
    assert "     2\ty = 2" in await t.read_file("src/app.py")
    await t.edit_file("src/app.py", "x = 1", "x = 41")
    assert (tmp_path / "src/app.py").read_text() == "x = 41\ny = 2\n"
    with pytest.raises(ValueError):
        await t.edit_file("src/app.py", "nope", "z")
    assert "src/app.py" in await t.glob("*.py")
    assert "app.py:1:x = 41" in await t.grep("x = 4")
    assert "[exit code 3]" in await t.bash("echo hi; exit 3")
    with pytest.raises(FileNotFoundError):
        await t.read_file("missing.txt")
    names = {x["function"]["name"] for x in t.registry(None).list_tools()}
    assert names == {"bash", "read_file", "write_file", "edit_file", "glob", "grep"}


async def test_run_task_executes_in_the_environment_and_journals(tmp_path):
    work = tmp_path / "container"
    work.mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply(calls=[("write_file", {"path": "hello.txt", "content": "Hello, world!\n"})]),
        reply(calls=[("bash", {"command": "cat hello.txt"})]),
        reply("Created hello.txt and verified its content."),
    ])
    out = await run_task(afs, router, LocalEnv(work), "Create hello.txt", cwd=str(work),
                         scratch=str(tmp_path / "scratch-a") if (tmp_path / "scratch-a").mkdir() is None else None)
    assert (work / "hello.txt").read_text() == "Hello, world!\n"
    assert out["tool_calls"] == 2 and out["arm"] == "off" and out["applied"] == 0
    assert out["usage"]["total_tokens"] == 10
    assert "Hello, world!" in [m for m in router.seen[-1] if m["role"] == "tool"][1]["content"]
    assert "<kaos_memory>" not in json.dumps(router.seen[0])
    row = afs.conn.execute("SELECT learning, metadata FROM harness_sessions").fetchone()
    assert row[0] == 0 and json.loads(row[1])["arm"] == "off"
    afs.close()


async def test_frozen_arm_injects_a_readonly_snapshot_and_learns_nothing(tmp_path):
    lib = str(tmp_path / "library.db")
    k = Kaos(lib)
    MemoryBank(k._get_conn).add("terminal-bench", "record",
                                "Check which package manager exists before installing",
                                kind="lesson")
    k.close()
    before = open(lib, "rb").read()
    text, ids, sha = frozen_preface(lib, "terminal-bench")
    assert "package manager" in text and len(ids) == 1 and len(sha) == 64

    work = tmp_path / "container"
    work.mkdir()
    (tmp_path / "scratch-b").mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([reply("done")])
    out = await run_task(afs, router, LocalEnv(work), "do the task", memory="frozen",
                         bank_db=lib, cwd=str(work), scratch=str(tmp_path / "scratch-b"))
    sent = json.dumps(router.seen[0])
    assert "package manager" in sent and "do the task" in sent
    assert out["library_sha256"] == sha and out["applied"] == 1
    # a scored run never writes to the library and proposes nothing
    assert open(lib, "rb").read() == before
    assert afs.conn.execute("SELECT COUNT(*) FROM memory_bank").fetchone()[0] == 0
    afs.close()
    with pytest.raises(ValueError):
        await run_task(None, router, LocalEnv(work), "x", memory="frozen")
    with pytest.raises(ValueError):
        await run_task(None, router, LocalEnv(work), "x", memory="learn-live")


def test_module_imports_without_harbor():
    import kaos.harness.harbor_agent as m
    assert hasattr(m, "run_task")
    subprocess.run(["true"], check=True)


# ── what a task provides: MCP servers and skills ─────────────────────

def _mcp_app(transport, seen_headers):
    """A stateful MCP server (a counter) over the given HTTP transport."""
    from mcp.server.fastmcp import FastMCP
    app = FastMCP("counter")
    state = {"n": 0}

    @app.tool()
    def bump(by: int = 1) -> str:
        """Add to the counter and return it."""
        state["n"] += by
        return f"count={state['n']}"

    inner = app.sse_app() if transport == "sse" else app.streamable_http_app()

    async def spy(scope, receive, send):
        if scope["type"] == "http":
            seen_headers.append(dict(scope["headers"]).get(b"x-task-key", b"").decode())
        return await inner(scope, receive, send)
    return spy


@pytest.mark.parametrize("transport", ["sse", "streamable-http"])
async def test_task_mcp_server_reaches_the_agent_through_the_relay(tmp_path, transport, monkeypatch):
    """The relay holds one MCP session inside the environment, so state
    survives between one-shot calls; credentials travel in the exec env."""
    pytest.importorskip("mcp")
    uvicorn = pytest.importorskip("uvicorn")
    import socket
    import threading
    import time

    from kaos.harness import harbor_agent as H

    monkeypatch.setattr(H, "BRIDGE_TARGET", str(tmp_path / "bridge.py"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    seen = []
    server = uvicorn.Server(uvicorn.Config(_mcp_app(transport, seen), host="127.0.0.1",
                                           port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)

    env = LocalEnv(tmp_path)
    commands = []
    real_exec = env.exec

    async def recording_exec(command, **kw):
        commands.append(command)
        return await real_exec(command, **kw)
    env.exec = recording_exec
    url = f"http://127.0.0.1:{port}/" + ("sse" if transport == "sse" else "mcp")
    (tmp_path / "scratch").mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply(calls=[("mcp__counter__bump", {"by": 2})]),
        reply(calls=[("mcp__counter__bump", {"by": 3})]),
        reply("done"),
    ])
    try:
        out = await run_task(
            afs, router, env, "count", scratch=str(tmp_path / "scratch"),
            mcp_servers=[SimpleNamespace(name="counter", transport=transport, url=url,
                                         command=None, args=[]),
                         {"name": "dead", "transport": "sse", "url": "http://127.0.0.1:9/sse"}],
            mcp_headers={"counter": {"X-Task-Key": "s3cret-value"}})
    finally:
        afs.close()
        await real_exec("pkill -f " + str(tmp_path / "bridge.py"))
        server.should_exit = True
        thread.join(5)

    status = {c["name"]: c for c in out["connectors"]}
    assert status["counter"]["ok"] and status["counter"]["tools"] == ["bump"]
    assert not status["dead"]["ok"] and status["dead"]["error"]     # reported, not fatal
    results = [m["content"] for m in router.seen[-1] if m.get("role") == "tool"]
    assert results == ["count=2", "count=5"]                        # one session, state kept
    assert "s3cret-value" in seen                                   # the header arrived
    assert not any("s3cret-value" in c for c in commands)           # but never on a command line


async def test_task_skills_are_named_in_the_instruction(tmp_path):
    skills = tmp_path / "skills"
    (skills / "perf").mkdir(parents=True)
    (skills / "perf" / "SKILL.md").write_text(
        "---\nname: web-perf\ndescription: Measure and fix layout shift.\n---\n\nSteps...\n")
    (skills / "empty").mkdir()
    (tmp_path / "scratch").mkdir()
    (tmp_path / "scratch2").mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([reply("done")])
    try:
        await run_task(afs, router, LocalEnv(tmp_path), "fix the page",
                       scratch=str(tmp_path / "scratch"), skills_dir=str(skills))
        plain = ScriptedRouter([reply("done")])
        await run_task(afs, plain, LocalEnv(tmp_path), "fix the page",
                       scratch=str(tmp_path / "scratch2"))
    finally:
        afs.close()
    sent = [m["content"] for m in router.seen[0] if m.get("role") == "user"][0]
    assert sent.startswith("fix the page")
    assert "web-perf: Measure and fix layout shift." in sent
    assert str(skills / "perf" / "SKILL.md") in sent
    assert [m["content"] for m in plain.seen[0] if m.get("role") == "user"] == ["fix the page"]
