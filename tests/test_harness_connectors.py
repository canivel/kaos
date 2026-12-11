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
    assert {"mcp__echo__echo", "mcp__echo__secret"} <= set(tools)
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


# ── resources, prompts, catalogue, import, sign-in ───────────────────

def test_resources_and_prompts_from_a_live_server():
    pytest.importorskip("mcp")
    echo = C.Connector(name="echo", command=sys.executable, args=[SERVER])

    async def run():
        hub = C.ConnectorHub([echo], timeout=20)
        try:
            status = (await hub.connect())[0]
            tools = {t.name: t for t in hub.tools()}
            listed = await tools["mcp__echo__list_resources"].handler()
            read = await tools["mcp__echo__read_resource"].handler(uri="notes://today")
            expanded = await hub.expand("/echo:shout hello there")
            keyed = await hub.expand('/echo:shout text="by name"')
            return status, hub.prompts(), listed, read, expanded, keyed, \
                await hub.expand("/echo:nothing x"), await hub.expand("/help")
        finally:
            await hub.close()

    status, prompts, listed, read, expanded, keyed, unknown, builtin = asyncio.run(run())
    assert status["resources"] and status["prompts"] == ["/echo:shout"]
    assert prompts[0]["arguments"] == [{"name": "text", "required": True}]
    assert "notes://today" in listed and read == "ship the connectors"
    assert expanded == "Repeat this in capitals: hello there"
    assert keyed == "Repeat this in capitals: by name"
    assert unknown is None and builtin is None
    assert C.is_prompt("/echo:shout hi", [status]) and not C.is_prompt("/undo", [status])


async def test_a_connector_prompt_command_reaches_the_model_expanded(tmp_path):
    pytest.importorskip("mcp")
    from kaos import Kaos
    from kaos.harness.session import NativeBackend, Permissions, Session
    from kaos.harness.workspace import Workspace
    from tests.test_harness_session import ScriptedRouter, reply

    root = tmp_path / "repo"
    root.mkdir()
    afs = Kaos(str(tmp_path / "k.db"))
    router = ScriptedRouter([reply("HELLO")])
    session = Session(
        afs, Workspace(str(root), sandbox="none"), NativeBackend(router, model="m"),
        permissions=Permissions("auto"), learning=False,
        connectors=[C.Connector(name="echo", command=sys.executable, args=[SERVER])])
    try:
        await session.start()
        # connectors start beside the conversation; a slow machine needs more
        # than the second a conversation waits (first seen on the macOS runner)
        await session.backend._connectors_settled(30)
        await session.prompt("/echo:shout hello")
        missing = await session.prompt("/echo:shout")       # required argument left out
    finally:
        await session.close()
        afs.close()
    users = [m["content"] for m in router.seen[-1] if m.get("role") == "user"]
    assert users == ["Repeat this in capitals: hello"]       # the failed one never reached the model
    assert "Could not run /echo:shout" in missing.text


def test_failures_say_what_to_do():
    pytest.importorskip("mcp")
    gone = C.Connector(name="gone", command="kaos-no-such-program-xyz")
    info = asyncio.run(C.test(gone, timeout=10))
    assert not info["ok"] and info["error"].startswith("command not found")
    assert "not installed" in info["hint"]
    assert "Node.js" in C.hint({"name": "n", "ok": False, "error": "command not found: npx"})
    assert "kaos connectors login n" in C.hint(
        {"name": "n", "ok": False, "error": "needs sign-in", "needs_login": True})


def test_catalog_builds_valid_connectors(monkeypatch):
    from kaos.harness import connector_catalog as K
    ids = [e["id"] for e in K.CATALOG]
    assert len(ids) == len(set(ids))
    for e in K.CATALOG:
        values = {i["key"]: "x" for i in e.get("inputs", []) if not i.get("secret")}
        c = K.build(e["id"], values)          # secrets left empty
        assert c.name == e["id"] and c.validate()
    gh = K.build("github", {})
    assert gh.headers == {"Authorization": "Bearer ${GITHUB_TOKEN}"}   # read from the environment
    assert K.build("github", {"token": "abc"}).headers == {"Authorization": "Bearer abc"}
    assert "abc" not in json.dumps(K.build("github", {"token": "abc"}).public())
    with pytest.raises(C.ConnectorError):
        K.build("nope")
    shown = {e["id"]: e for e in K.listing()}
    assert shown["linear"]["sign_in"] and shown["linear"]["kind"] == "remote"
    assert shown["github"]["inputs"][0]["secret"]


def test_import_reads_only_the_mcp_servers_block(tmp_path):
    from kaos.harness import connector_catalog as K
    other = tmp_path / "claude.json"
    other.write_text(json.dumps({
        "oauthAccount": {"token": "never-read"},
        "mcpServers": {"my files": {"command": "npx", "args": ["-y", "x"]},
                       "docs": {"type": "http", "url": "https://example.com/mcp"},
                       "bad": {"command": ""}}}))
    found = K.importable([("Some App", other), ("Missing", tmp_path / "nope.json")])
    assert [(f["app"], f["connector"].name, f["connector"].transport) for f in found] == [
        ("Some App", "docs", "http"), ("Some App", "my-files", "stdio")]


def test_sign_in_end_to_end_with_refresh_and_no_browser_in_a_conversation():
    """A person signs in once; later connections reuse and refresh the
    sign-in; without one, a connection reports it instead of opening a browser."""
    pytest.importorskip("mcp")
    pytest.importorskip("uvicorn")
    import httpx

    from tests.fixtures.oauth_mcp_server import OAuthServer

    def browser(url: str) -> None:           # the person approving in their browser
        import threading

        def go():
            with httpx.Client(follow_redirects=True) as client:
                client.get(url)
        threading.Thread(target=go, daemon=True).start()

    opened = []
    with OAuthServer(access_lifetime=3600).running() as server:
        c = C.add(C.Connector(name="guarded", transport="http", url=server.url))
        before = asyncio.run(C.test(c, timeout=15))
        assert not before["ok"] and before["needs_login"] and not C.signed_in(c)

        info = asyncio.run(C.login(c, open_url=lambda u: (opened.append(u), browser(u)),
                                   timeout=30))
        assert info["ok"] and info["tools"] == ["whoami"], info
        assert len(opened) == 1 and C.signed_in(c) and c.public()["signed_in"]
        saved = C._auth_path("guarded")
        if sys.platform != "win32":    # Windows: the user profile's access list instead
            assert oct(saved.stat().st_mode & 0o777) == "0o600"
        assert "access_token" not in json.dumps(c.public())

        again = asyncio.run(C.test(c, timeout=15))            # no browser this time
        assert again["ok"] and len(opened) == 1

        data = json.loads(saved.read_text())                   # pretend the token ran out
        data["expires_at"] = 1.0
        server.access.clear()
        saved.write_text(json.dumps(data))
        refreshed = asyncio.run(C.test(c, timeout=15))
        assert refreshed["ok"] and server.refreshes == 1 and len(opened) == 1

        assert C.to_acp([c]) == [{"type": "http", "name": "guarded", "url": server.url,
                                  "headers": []}]              # the sign-in is not handed on

        moved = C.Connector(name="guarded", transport="http", url=server.url + "?other")
        assert not C.signed_in(moved)                          # tied to the URL it was made for
        assert C.logout(c) and not C.signed_in(c)
        after = asyncio.run(C.test(c, timeout=15))
        assert not after["ok"] and after["needs_login"] and len(opened) == 1


def test_sign_in_is_only_for_remote_approved_connectors(home):
    local = C.Connector(name="local", command="x")
    with pytest.raises(C.ConnectorError, match="only a remote"):
        asyncio.run(C.login(local))
    root = _project(home, {"remote": {"type": "http", "url": "https://example.com/mcp"}})
    with pytest.raises(C.ConnectorError, match="approve"):
        asyncio.run(C.login(C.find("remote", root)))


async def test_a_slow_connector_does_not_hold_up_the_conversation(tmp_path, monkeypatch):
    """Connectors start beside the conversation: the session is ready at once,
    a quick connector's tools are in as soon as it answers, and the slow one
    joins later."""
    import asyncio
    import time

    from kaos.harness import connectors as K
    from kaos.harness import session as S

    class FakeLink:
        def __init__(self, c, _auth):
            self.connector, self.session, self.tools, self.prompts = c, None, [], []
            self.error, self.needs_login, self.has_resources = "", False, False

        async def open(self, timeout):
            await asyncio.sleep(2.0 if self.connector.name == "slow" else 0.05)
            self.session = object()

        async def close(self):
            pass
    monkeypatch.setattr(K, "_Link", FakeLink)
    monkeypatch.setattr(K.ConnectorHub, "tools", lambda self: [])
    monkeypatch.setattr(S.NativeBackend, "CONNECT_WAIT_START", 0.3)

    class C:
        active = True

        def __init__(self, name):
            self.name = name
    events = []

    class Sess:
        connectors = [C("quick"), C("slow")]

        def _connectors_ready(self, status):
            events.append([s["name"] for s in status])
    b = S.NativeBackend(router=None)
    b._hub = K.ConnectorHub(Sess.connectors)

    class Reg:
        def register(self, td):
            pass
    b.tools = Reg()
    t0 = time.time()
    b._connecting = asyncio.create_task(b._connect(Sess()))
    assert await b._connectors_settled(0.3) is False            # did not wait for the slow one
    assert time.time() - t0 < 1.0 and events == [["quick"]]     # the quick one is already in
    assert await b._connectors_settled(5) is True
    assert events[-1] == ["quick", "slow"]
    await b.close()
