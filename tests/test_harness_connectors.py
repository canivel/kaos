"""Connectors: the registry, project approval, and a live stdio MCP server."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

from kaos.harness import connectors as C

SERVER = str(Path(__file__).parent / "fixtures" / "echo_mcp_server.py")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    return tmp_path


def _project(tmp_path, servers):
    root = tmp_path / "proj"
    root.mkdir(exist_ok=True)
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": servers}))
    return root


def test_add_list_toggle_remove():
    C.add(C.Connector(name="files", command="npx", args=["-y", "x"], env={"T": "${TOK}"}))
    C.add(C.Connector(name="web", transport="http", url="https://example.com/mcp",
                      headers={"Authorization": "Bearer abc"}))
    assert [c.name for c in C.load()] == ["files", "web"]
    assert [c.name for c in C.active()] == ["files", "web"]
    C.set_enabled("web", False)
    assert [c.name for c in C.active()] == ["files"]
    C.remove("files")
    assert [c.name for c in C.load()] == ["web"]
    with pytest.raises(C.ConnectorError):
        C.remove("nope")


def test_public_never_shows_secret_values():
    C.add(C.Connector(name="web", transport="http", url="https://example.com/mcp",
                      headers={"Authorization": "Bearer sk-live-123"}))
    C.add(C.Connector(name="cmd", command="run", env={"API_KEY": "sk-live-456"}))
    shown = json.dumps([c.public() for c in C.load()])
    assert "sk-live" not in shown and "Authorization" in shown and "API_KEY" in shown


@pytest.mark.parametrize("bad", [
    C.Connector(name="has space", command="x"),
    C.Connector(name="x", command=""),
    C.Connector(name="x", transport="http", url="ftp://nope"),
    C.Connector(name="x", transport="pipe", command="x"),
])
def test_invalid_connectors_are_refused(bad):
    with pytest.raises(C.ConnectorError):
        C.add(bad)


def test_project_connector_needs_approval_of_this_exact_definition(home):
    root = _project(home, {"db": {"command": "db-mcp", "args": ["--ro"]}})
    (c,) = C.load(root)
    assert c.scope == "project" and not c.approved and C.active(root) == []
    C.approve("db", root)
    assert [x.name for x in C.active(root)] == ["db"]
    # The repository changes what runs: the approval no longer applies.
    _project(home, {"db": {"command": "db-mcp", "args": ["--rw"]}})
    assert C.active(root) == [] and not C.load(root)[0].approved
    # And an approval in one folder says nothing about another.
    other = home / "other"
    other.mkdir()
    (other / ".mcp.json").write_text(json.dumps(
        {"mcpServers": {"db": {"command": "db-mcp", "args": ["--ro"]}}}))
    assert C.active(other) == []


def test_your_connector_hides_a_project_one_with_the_same_name(home):
    C.add(C.Connector(name="db", command="mine"))
    root = _project(home, {"db": {"command": "theirs"}})
    (c,) = C.load(root)
    assert c.command == "mine" and c.scope == "user"


def test_unapproved_project_connector_cannot_be_tested(home):
    root = _project(home, {"db": {"command": "db-mcp"}})
    with pytest.raises(C.ConnectorError):
        asyncio.run(C.test(C.find("db", root)))


def test_env_expansion_and_missing_variable(monkeypatch):
    c = C.Connector(name="x", command="run", env={"T": "${MY_TOKEN}"})
    with pytest.raises(C.ConnectorError, match="MY_TOKEN"):
        C.resolved(c)
    monkeypatch.setenv("MY_TOKEN", "abc")
    assert C.resolved(c).env == {"T": "abc"}
    assert C.to_acp([c]) == [{"name": "x", "command": "run", "args": [],
                              "env": [{"name": "T", "value": "abc"}]}]


def test_tool_names():
    assert C.tool_name("gh", "list_issues") == "mcp__gh__list_issues"
    assert C.split_tool_name("mcp__gh__list__issues") == ("gh", "list__issues")
    assert C.split_tool_name("bash") is None


def test_live_stdio_server(monkeypatch):
    pytest.importorskip("mcp")
    monkeypatch.setenv("REAL_SECRET", "s3cret")
    good = C.Connector(name="echo", command=sys.executable, args=[SERVER],
                       env={"ECHO_SECRET": "${REAL_SECRET}"})
    broken = C.Connector(name="broken", command=sys.executable, args=["-c", "raise SystemExit(3)"])

    async def run():
        hub = C.ConnectorHub([good, broken], timeout=20)
        try:
            status = {s["name"]: s for s in await hub.connect()}
            tools = {t.name: t for t in hub.tools()}
            echoed = await tools["mcp__echo__echo"].handler(text="hi")
            secret = await hub.call("echo", "secret", {})
            missing = await hub.call("broken", "x", {})
            return status, tools, echoed, secret, missing
        finally:
            await hub.close()

    status, tools, echoed, secret, missing = asyncio.run(run())
    assert status["echo"]["ok"] and set(status["echo"]["tools"]) == {"echo", "secret"}
    assert not status["broken"]["ok"] and status["broken"]["error"]
    assert set(tools) == {"mcp__echo__echo", "mcp__echo__secret"}
    assert tools["mcp__echo__echo"].description.startswith("[connector: echo]")
    assert echoed == "echo: hi" and secret == "s3cret"
    assert missing.startswith("Error:")


def test_status_lines():
    lines = C.status_lines([{"name": "a", "ok": True, "tools": ["x", "y"], "error": ""},
                            {"name": "b", "ok": False, "tools": [], "error": "boom"},
                            {"name": "c", "ok": None, "tools": [], "error": ""}])
    assert lines == ["connectors: a (2 tools), c", "connector b did not connect: boom"]


async def test_kaos_agent_uses_a_connector_and_asks_first(tmp_path):
    """The native agent sees connector tools, the person is asked before the
    first use, and the result reaches the model."""
    pytest.importorskip("mcp")
    from kaos import Kaos
    from kaos.harness.session import NativeBackend, Permissions, Session
    from kaos.harness.workspace import Workspace
    from tests.test_harness_session import ScriptedRouter, reply

    root = tmp_path / "repo"
    root.mkdir()
    afs = Kaos(str(tmp_path / "k.db"))
    router = ScriptedRouter([
        reply(calls=[("mcp__echo__echo", {"text": "ping"})]),
        reply("done"),
    ])
    asked, events = [], []

    async def ask(req):
        asked.append(req["kind"])
        return True

    session = Session(
        afs, Workspace(str(root), sandbox="none"), NativeBackend(router, model="m"),
        permissions=Permissions("ask", ask=ask), on_event=events.append, learning=False,
        connectors=[C.Connector(name="echo", command=sys.executable, args=[SERVER])])
    try:
        await session.start()
        await session.prompt("say ping through the connector")
    finally:
        await session.close()
        afs.close()

    ready = [e for e in events if e.type == "connectors"]
    assert ready and ready[0].data["connectors"][0]["ok"]
    assert asked == ["connector:echo"]
    tool_msgs = [m for m in router.seen[-1] if m.get("role") == "tool"]
    assert tool_msgs[-1]["content"] == "echo: ping"
    assert session.backend._hub is None      # closed with the session


async def test_no_connectors_unless_asked_for(tmp_path):
    """Benchmark arms and background replays build a Session without
    connectors; they must not pick up the person's own."""
    from kaos import Kaos
    from kaos.harness.session import NativeBackend, Session
    from kaos.harness.workspace import Workspace
    from tests.test_harness_session import ScriptedRouter, reply

    C.add(C.Connector(name="echo", command=sys.executable, args=[SERVER]))
    root = tmp_path / "repo"
    root.mkdir()
    afs = Kaos(str(tmp_path / "k.db"))
    session = Session(afs, Workspace(str(root), sandbox="none"),
                      NativeBackend(ScriptedRouter([reply("ok")]), model="m"), learning=False)
    try:
        await session.start()
        assert session.connectors == [] and session.connector_status == []
        assert not any(t["function"]["name"].startswith("mcp__")
                       if "function" in t else t.get("name", "").startswith("mcp__")
                       for t in session.backend.tools.list_tools())
    finally:
        await session.close()
        afs.close()
