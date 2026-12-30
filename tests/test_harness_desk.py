"""KAOS Desk: the desktop app's backend, driven over HTTP with a scripted agent."""
from pathlib import Path
import json
import os
import subprocess
import sys
import time

import pytest

pytest.importorskip("starlette")
pytest.importorskip("httpx")
from starlette.testclient import TestClient  # noqa: E402

from kaos import Kaos  # noqa: E402
from kaos.harness.acp import AgentSpec  # noqa: E402
from kaos.harness.bank import MemoryBank  # noqa: E402
from kaos.harness.session import ACPBackend  # noqa: E402
from kaos.ui.desk import Desk, create_app  # noqa: E402

FAKE = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")
PASS = f"{sys.executable} -c pass"
REFLECTION = {"lessons": [{"text": "Run make gen before the tests", "evidence": "x"}],
              "state": [], "history": []}


@pytest.fixture(autouse=True)
def _kaos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))
    # whatever is installed on the machine running the tests must not matter
    monkeypatch.setattr("kaos.harness.models._claude_cli", lambda: None)
    monkeypatch.setattr("kaos.harness.models._codex_ready", lambda: False)
    monkeypatch.setattr("kaos.harness.models._gemini_ready", lambda: False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr("kaos.harness.connector_catalog._sources", lambda: [])


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.txt").write_text("one\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run("git add -A && git -c user.name=t -c user.email=t@t commit -qm init",
                   shell=True, cwd=root, check=True)
    return root


@pytest.fixture
def desk(tmp_path):
    afs = Kaos(str(tmp_path / "k.db"))
    d = Desk(afs, {}, token="tok")
    env = {"FAKE_ACTIONS": json.dumps([{"write": ["a.txt", "two\n"]}, {"say": "done **now**"}]),
           "FAKE_REFLECTION": json.dumps(REFLECTION)}
    d.backend_factory = lambda agent: ACPBackend(AgentSpec(agent, [sys.executable, FAKE], env=env))
    yield d
    afs.close()


@pytest.fixture
def client(desk):
    with TestClient(create_app(desk), headers={"X-Kaos-Token": "tok"}) as c:
        yield c


def wait(client, cid, pred, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        snap = client.get(f"/api/desk/conversations/{cid}").json()
        if pred(snap):
            return snap
        time.sleep(0.05)
    raise AssertionError(f"timed out; last events: {[e['type'] for e in snap['events']]}")


def idle(snap):
    return not snap["info"]["busy"] and any(e["type"] == "idle" for e in snap["events"])


def test_every_call_needs_the_token_and_a_loopback_host(desk):
    with TestClient(create_app(desk)) as c:
        assert c.get("/api/desk/state").status_code == 403
        assert c.post("/api/desk/conversations", json={"cwd": "/"}).status_code == 403
        assert c.get("/api/desk/state", headers={"X-Kaos-Token": "nope"}).status_code == 403
        ok = c.get("/api/desk/state", headers={"X-Kaos-Token": "tok"})
        build = ok.json()["build"]
        assert build["stamp"].startswith(build["version"]) and "commit" in build
        assert ok.status_code == 200
        assert c.get("/api/desk/state", headers={"X-Kaos-Token": "tok",
                                                 "Host": "evil.example"}).status_code == 403
        assert c.get("/desk", headers={"Host": "evil.example"}).status_code == 403
        page = c.get("/desk")
        assert page.status_code == 200 and 'content="tok"' in page.text
        assert "__KAOS_TOKEN__" not in page.text
        # the page never injects agent text as markup
        assert "innerHTML" not in page.text.replace("no innerHTML anywhere", "")


def test_desktop_assets_are_served_with_the_client(client):
    page = client.get("/desk").text
    for name in ("desk.css", "kaos-wordmark.svg", "kaos.svg", "icon.svg",
                 "geist.woff2", "geist-mono.woff2"):
        assert f"/static/{name}" in page
        asset = client.get(f"/static/{name}")
        assert asset.status_code == 200 and asset.content


def test_state_and_preferences(client):
    s = client.get("/api/desk/state").json()
    names = {a["name"] for a in s["agents"]}
    assert {"claude", "codex", "native"} <= names
    native = s["agents"][0]
    assert native["name"] == "native" and native["label"] == "Kaos agent"
    assert native["available"] is False and "ANTHROPIC_API_KEY" in native["missing"]
    assert s["prefs"]["onboarded"] is False and s["prefs"]["learning"] == "auto"
    p = client.post("/api/desk/prefs", json={"agent": "claude", "second_agent": "codex",
                                             "consensus": True, "learning": "bogus",
                                             "mode": "nope", "onboarded": True}).json()
    assert p["agent"] == "claude" and p["consensus"] is True and p["onboarded"] is True
    assert p["learning"] == "auto" and p["mode"] == "ask"         # invalid values ignored
    assert client.get("/api/desk/state").json()["prefs"]["second_agent"] == "codex"


def test_conversation_permission_changes_and_automatic_learning(client, desk, repo):
    assert client.post("/api/desk/conversations", json={"cwd": str(repo)}).status_code == 400
    client.post("/api/desk/prefs", json={"agent": "fake"})
    assert client.post("/api/desk/conversations",
                       json={"cwd": "/no/such/dir", "text": "x"}).status_code == 400

    info = client.post("/api/desk/conversations",
                       json={"cwd": str(repo), "text": "change a.txt"}).json()
    cid = info["id"]
    assert info["agent"] == "fake" and info["mode"] == "ask"

    # the agent's edit waits for the person
    snap = wait(client, cid, lambda s: any(e["type"] == "ask" for e in s["events"]))
    assert (repo / "a.txt").read_text() == "one\n"
    ask = next(e for e in snap["events"] if e["type"] == "ask")["data"]
    assert snap["info"]["pending_permissions"] == 1
    assert desk.recent()[0]["id"] == cid and desk.recent()[0]["pending_permissions"] == 1
    url = f"/api/desk/conversations/{cid}/permission"
    assert client.post(url, json={"id": ask["id"], "decision": "unknown"}).status_code == 400
    assert desk.conversations[cid].info()["pending_permissions"] == 1
    # sending while the agent works never stops it: a quick command runs beside the
    # turn, anything else waits for it
    assert client.post(f"/api/desk/conversations/{cid}/prompt",
                       json={"text": "/mode"}).status_code == 200
    assert desk.conversations[cid].busy and not desk.conversations[cid].queue
    assert client.post(f"/api/desk/conversations/{cid}/prompt",
                       json={"text": "/undo"}).status_code == 200
    assert desk.conversations[cid].queue == ["/undo"] and desk.conversations[cid].busy
    desk.conversations[cid].queue.clear()
    client.post(f"/api/desk/conversations/{cid}/permission",
                json={"id": ask["id"], "decision": "allow"})
    snap = wait(client, cid, idle)
    types = [e["type"] for e in snap["events"]]
    assert not snap["info"]["pending_permissions"]
    assert next(e["data"] for e in snap["events"] if e["type"] == "ask_done") == {
        "id": ask["id"], "decision": "allow"}
    assert client.post(url, json={"id": ask["id"], "decision": "deny"}).status_code == 409
    assert types[:4] == ["info", "info_note", "note", "user"] and "text" in types
    assert "New project: repo" in snap["events"][1]["data"]["text"]
    assert "tool_call" in types
    assert (repo / "a.txt").read_text() == "two\n"
    assert "".join(e["data"]["text"] for e in snap["events"]
                   if e["type"] == "text").startswith("done **now**")

    d = client.get(f"/api/desk/conversations/{cid}/diff").json()
    assert d["files"] == ["a.txt"] and "+two" in d["diff"]

    v = client.post(f"/api/desk/conversations/{cid}/verify", json={"command": PASS}).json()
    assert v["passed"] is True
    assert client.post(f"/api/desk/conversations/{cid}/mode",
                       json={"mode": "auto"}).json()["mode"] == "auto"
    assert client.post(f"/api/desk/conversations/{cid}/mode",
                       json={"mode": "x"}).status_code == 400

    # finishing needs nothing else from the person: the lesson is in use
    done = client.post(f"/api/desk/conversations/{cid}/finish", json={}).json()
    assert done["closed"] is True and done["outcome"] == "pass"
    snap = client.get(f"/api/desk/conversations/{cid}").json()
    learned = next(e for e in snap["events"] if e["type"] == "learning")["data"]
    assert [c["text"] for c in learned["cards"]] == ["Run make gen before the tests"]
    assert learned["cards"][0]["status"] == "active"
    bank = MemoryBank(desk.afs._get_conn)
    lesson = bank.lessons(desk.conversations[cid].session.scope)[0]
    assert lesson["text"] == "Run make gen before the tests" and lesson["uses"] == 0

    recent = client.get("/api/desk/state").json()["recent"]
    assert recent[0]["id"] == cid and recent[0]["title"] == "change a.txt"
    assert recent[0]["outcome"] == "pass" and recent[0]["live"] is False
    assert str(repo) in client.get("/api/desk/state").json()["prefs"]["folders"][0]

    # the Learning tab: what happened, and a person can overrule it
    L = client.get("/api/desk/learning", params={"cwd": str(repo)}).json()
    assert [e["text"] for e in L["lessons"]] == ["Run make gen before the tests"]
    assert L["feed"][0]["what"] == "learned" and L["feed"][0]["by"] == "agent"
    assert L["verify"] == PASS and L["mode"] == "auto"
    r = client.post("/api/desk/learning/entry",
                    json={"entry_id": lesson["entry_id"], "status": "rejected"})
    assert r.status_code == 200
    L = client.get("/api/desk/learning", params={"cwd": str(repo)}).json()
    assert L["lessons"] == [] and L["feed"][0]["what"] == "retired" and L["feed"][0]["by"] == "you"
    assert client.post("/api/desk/learning/entry",
                       json={"entry_id": "nope", "status": "active"}).status_code == 404

    # a finished conversation can be continued; the transcript comes back
    again = client.post("/api/desk/conversations",
                        json={"resume": cid, "cwd": str(repo)}).json()
    assert again["id"] == cid and again["closed"] is False
    snap = client.get(f"/api/desk/conversations/{cid}").json()
    assert [e["data"]["role"] for e in snap["events"] if e["type"] == "history"] \
        == ["user", "assistant"]


def test_a_new_conversation_settles_the_idle_one_in_the_same_project(client, desk, repo):
    client.post("/api/desk/prefs", json={"agent": "fake", "mode": "auto"})
    a = client.post("/api/desk/conversations",
                    json={"cwd": str(repo), "text": "first"}).json()["id"]
    wait(client, a, idle)
    b = client.post("/api/desk/conversations",
                    json={"cwd": str(repo), "text": "second"}).json()["id"]
    snap = wait(client, a, lambda s: s["info"]["closed"])
    assert any(e["type"] == "learning" for e in snap["events"])
    wait(client, b, idle)
    assert client.get(f"/api/desk/conversations/{b}").json()["info"]["closed"] is False


def test_shutdown_wraps_up_open_conversations(desk, repo):
    with TestClient(create_app(desk), headers={"X-Kaos-Token": "tok"}) as c:
        c.post("/api/desk/prefs", json={"agent": "fake", "mode": "auto"})
        cid = c.post("/api/desk/conversations",
                     json={"cwd": str(repo), "text": "go"}).json()["id"]
        wait(c, cid, idle)
    conv = desk.conversations[cid]
    assert conv.closed
    row = desk.afs.conn.execute("SELECT ended_at FROM harness_sessions WHERE session_id = ?",
                                (cid,)).fetchone()
    assert row[0] is not None
    assert MemoryBank(desk.afs._get_conn).lessons(conv.session.scope)


def test_budget_is_set_and_suggestions_answered_through_the_app(client, desk, repo):
    s = client.get("/api/desk/state").json()["budget"]
    assert s["depth"] == "medium" and s["recommended"] == "medium" and s["proposal"] is None
    assert len(s["levels"]) == 5
    b = client.post("/api/desk/budget", json={"depth": "ultra", "tuning": True}).json()
    assert b["depth"] == "ultra" and b["source"] == "you"
    assert client.post("/api/desk/budget", json={"depth": "many"}).status_code == 400

    from kaos.harness import autopilot
    data = autopilot._read_budget()
    data["proposal"] = {"from": "ultra", "to": "high", "reason": "r", "at": "now",
                        "evidence": {"judged": 5, "useful": 1, "useful_rate": 0.2}}
    autopilot._write_budget(data)
    L = client.get("/api/desk/learning", params={"cwd": str(repo)}).json()
    assert L["budget"]["proposal"]["to"] == "high" and "judged" in L["evidence"]
    b = client.post("/api/desk/budget", json={"decision": "approve"}).json()
    assert b["depth"] == "high" and b["proposal"] is None
    with TestClient(create_app(desk)) as anon:
        assert anon.post("/api/desk/budget", json={"depth": "genius"}).status_code == 403


def test_kaos_agent_is_first_and_available_when_a_model_is_found(client, desk, monkeypatch):
    monkeypatch.setattr("kaos.harness.models._claude_cli", lambda: "/usr/bin/claude")
    agents = client.get("/api/desk/state").json()["agents"]
    native = agents[0]
    assert native["name"] == "native" and native["available"] and native["recommended"]
    assert [m["label"] for m in native["models"] if m["family"] == "claude"] \
        == ["Sonnet 5.6", "Opus 5.6", "Fable 5.2", "Haiku 5.5", "Sonnet 5.5", "Opus 5.5"]
    assert [f["family"] for f in native["custom"]] == ["claude"]
    assert "Sonnet 5.6" in native["description"]
    p = client.post("/api/desk/prefs", json={"agent": "native", "model": "claude:opus"}).json()
    assert p["model"] == "claude:opus"
    # an alias saved by an earlier version shows as the pinned model it meant
    assert client.get("/api/desk/state").json()["prefs"]["model"] == "claude:claude-opus-5-6"


def test_the_app_settles_how_to_score_a_project_without_asking(client, desk, repo):
    import subprocess

    from kaos.harness import autopilot
    (repo / "pytest.ini").write_text("[pytest]\n")
    subprocess.run("git add -A && git -c user.name=t -c user.email=t@t commit -qm tests",
                   shell=True, cwd=repo, check=True)
    client.post("/api/desk/prefs", json={"agent": "fake", "mode": "auto"})
    cid = client.post("/api/desk/conversations", json={"cwd": str(repo), "text": "hi"}).json()["id"]
    snap = wait(client, cid, idle)
    assert not any(e["type"] == "verify_ask" for e in snap["events"])
    notes = [e["data"]["text"] for e in snap["events"] if e["type"] == "note"]
    assert any("check its work here with `python -m pytest -q`" in n for n in notes)
    assert snap["info"]["verify"] == "python -m pytest -q"
    scope = desk.conversations[cid].session.scope
    assert autopilot.known_verify(desk.afs, scope) == "python -m pytest -q"
    # a person can still set their own, and the next conversation says nothing
    url = f"/api/desk/conversations/{cid}/scoring"
    assert client.post(url, json={"command": PASS}).json()["verify"] == PASS
    done = client.post(f"/api/desk/conversations/{cid}/finish", json={}).json()
    assert done["outcome"] == "pass"
    cid2 = client.post("/api/desk/conversations", json={"cwd": str(repo), "text": "x"}).json()["id"]
    snap = wait(client, cid2, idle)
    assert not any("check its work" in e["data"].get("text", "") for e in snap["events"]
                   if e["type"] == "note")
    assert snap["info"]["verify"] == PASS


def test_a_project_without_tests_is_told_once_and_never_asked(client, desk, repo):
    client.post("/api/desk/prefs", json={"agent": "fake", "mode": "auto"})
    cid = client.post("/api/desk/conversations", json={"cwd": str(repo), "text": "hi"}).json()["id"]
    snap = wait(client, cid, idle)
    assert not any(e["type"] == "verify_ask" for e in snap["events"])
    assert any("No tests found" in e["data"].get("text", "") for e in snap["events"]
               if e["type"] == "note")
    client.post(f"/api/desk/conversations/{cid}/finish", json={})
    cid2 = client.post("/api/desk/conversations", json={"cwd": str(repo), "text": "x"}).json()["id"]
    snap = wait(client, cid2, idle)
    assert not any("No tests found" in e["data"].get("text", "") for e in snap["events"]
                   if e["type"] == "note")


def test_quitting_with_a_conversation_open_on_screen_does_not_hang(desk, repo):
    """The page holds an event stream open. The server must not wait on it
    forever before shutting down (it did: the app hung on quit)."""
    import threading

    import httpx

    from kaos.desktop import start_server, stop
    desk.save_prefs({"agent": "fake", "mode": "auto", "learning": "off"})
    server, thread, url = start_server(desk)
    base, h = url.rsplit("/desk", 1)[0], {"X-Kaos-Token": "tok"}
    cid = httpx.post(f"{base}/api/desk/conversations", headers=h,
                     json={"cwd": str(repo), "text": "hi"}, timeout=20).json()["id"]
    got = threading.Event()

    def watch():                                     # what the open page does
        try:
            with httpx.stream("GET", f"{base}/api/desk/conversations/{cid}/stream",
                              headers=h, timeout=None) as r:
                for _ in r.iter_lines():
                    got.set()
        except httpx.HTTPError:
            pass
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    assert got.wait(10)
    t0 = time.time()
    assert stop(desk, server, thread, echo=lambda *_: None, wait=30) is True
    assert time.time() - t0 < 15
    assert thread.daemon and desk.conversations[cid].closed


def test_connectors_api(client, desk, repo):
    """The app lists, adds, switches, approves and removes connectors, never
    returns a secret value, and needs the token."""
    with TestClient(create_app(desk)) as anon:
        assert anon.get("/api/desk/connectors").status_code == 403
    (repo / ".mcp.json").write_text(json.dumps(
        {"mcpServers": {"proj": {"command": "proj-mcp", "args": ["--ro"]}}}))
    cwd = str(repo)
    post = lambda **body: client.post("/api/desk/connectors", json={"cwd": cwd, **body})  # noqa: E731

    r = post(op="add", name="web", transport="http", url="https://example.com/mcp",
             headers={"Authorization": "Bearer sk-live-1"})
    assert r.status_code == 200 and "sk-live-1" not in r.text
    by = {c["name"]: c for c in r.json()["connectors"]}
    assert by["web"]["active"] and by["web"]["headers"] == ["Authorization"]
    assert by["proj"]["scope"] == "project" and not by["proj"]["approved"]

    assert post(op="test", name="proj").status_code == 400       # not approved yet
    by = {c["name"]: c for c in post(op="approve", name="proj").json()["connectors"]}
    assert by["proj"]["active"]
    by = {c["name"]: c for c in post(op="disable", name="web").json()["connectors"]}
    assert not by["web"]["active"]
    assert post(op="remove", name="proj").status_code == 400     # defined by the project
    names = [c["name"] for c in post(op="remove", name="web").json()["connectors"]]
    assert names == ["proj"]
    assert post(op="add", name="bad name", command="x").status_code == 400
    assert client.get("/api/desk/connectors", params={"cwd": cwd}).json()["project_file"] == ".mcp.json"


def test_connectors_catalog_import_and_sign_out(client, tmp_path, monkeypatch):
    """Adding from the catalogue is one request; connectors found in other
    apps can be brought over; a pasted token is never sent back."""
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"mcpServers": {"notes": {"command": "notes-mcp"}}}))
    monkeypatch.setattr("kaos.harness.connector_catalog._sources",
                        lambda: [("Other App", other)])
    post = lambda **body: client.post("/api/desk/connectors", json=body)  # noqa: E731

    first = client.get("/api/desk/connectors").json()
    assert {"github", "linear", "filesystem"} <= {e["id"] for e in first["catalog"]}
    assert [(c["app"], c["name"]) for c in first["importable"]] == [("Other App", "notes")]

    r = post(op="add_catalog", id="github", values={"token": "ghp_secret"})
    assert r.status_code == 200 and "ghp_secret" not in r.text
    data = r.json()
    assert next(e for e in data["catalog"] if e["id"] == "github")["added"]
    assert [c["name"] for c in data["connectors"]] == ["github"]
    assert post(op="add_catalog", id="nope").status_code == 400

    data = post(op="import", names=["notes", "not-there"]).json()
    assert data["imported"] == ["notes"] and data["importable"] == []
    assert post(op="login", name="notes").status_code == 400      # runs here: no sign-in
    assert post(op="logout", name="github").status_code == 200


def test_model_order_is_chosen_in_the_app(client, desk, monkeypatch):
    monkeypatch.setattr("kaos.harness.models._claude_cli", lambda: "/usr/bin/claude")
    native = client.get("/api/desk/state").json()["agents"][0]
    assert native["order"] == ["claude:claude-sonnet-5-6"] and native["order_chosen"] is False
    r = client.post("/api/desk/models",
                    json={"order": ["claude:claude-haiku-5-5", "claude:claude-opus-5-6"]}).json()
    assert r["order"] == ["claude:claude-haiku-5-5", "claude:claude-opus-5-6"] and r["chosen"]
    native = client.get("/api/desk/state").json()["agents"][0]
    assert native["order"][0] == "claude:claude-haiku-5-5"
    assert "Haiku 5.5" in native["description"] and "next in your order" in native["description"]
    assert client.get("/api/desk/state").json()["prefs"]["model"] is None
    bad = client.post("/api/desk/models", json={"order": ["gemini:nope"]})
    assert bad.status_code == 400 and "not a model available" in bad.json()["error"]


def test_slash_commands_run_in_the_app(client, desk, repo):
    listed = client.get("/api/desk/commands").json()["commands"]
    assert {"/swarm", "/plan", "/goal", "/usage", "/permissions"} <= {c["name"] for c in listed}
    client.post("/api/desk/prefs", json={"agent": "fake", "mode": "auto"})
    cid = client.post("/api/desk/conversations",
                      json={"cwd": str(repo), "text": "change a.txt"}).json()["id"]
    wait(client, cid, idle)
    before = len(client.get(f"/api/desk/conversations/{cid}").json()["events"])
    for line in ("/usage", "/permissions allow bash:pytest*", "/mode plan", "/rename Tidy up"):
        assert client.post(f"/api/desk/conversations/{cid}/prompt",
                           json={"text": line}).status_code == 200
        wait(client, cid, lambda s: not s["info"]["busy"])
    snap = client.get(f"/api/desk/conversations/{cid}").json()
    notes = [e["data"]["text"] for e in snap["events"][before:] if e["type"] == "note"]
    assert any("1 turns" in n for n in notes)
    assert any("Saved for this project: allow bash:pytest*" in n for n in notes)
    assert snap["info"]["mode"] == "plan" and snap["info"]["turns"] == 1   # no agent turn spent
    assert "usage_total" in snap["info"] and "todo" in snap["info"]
    # the mode selector knows plan too
    assert client.post(f"/api/desk/conversations/{cid}/mode",
                       json={"mode": "ask"}).json()["mode"] == "ask"


# ── the Team panel ──────────────────────────────────────────────────

def test_team_panel_start_share_forget_and_claims(client, desk, repo, tmp_path):
    from kaos.harness.workspace import scope_key
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Dana"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "d@example.test"],
                   check=True)
    sub = repo / "pkg"
    sub.mkdir()
    q = {"cwd": str(sub)}                       # a subfolder: the team is the repository's

    t = client.get("/api/desk/team", params=q).json()
    assert t["team"] is None and t["entries"] == [] and t["in_flight"] == []
    assert t["not_shared"] == {"count": 0, "entries": []} and t["dir"] == ".kaos/team"
    # nothing to share into yet: the team's own message, as a 400
    r = client.post("/api/desk/team/share", json=q)
    assert r.status_code == 400 and "not a team" in r.json()["error"]

    r = client.post("/api/desk/team/init", json={**q, "name": "payments"})
    assert r.status_code == 200 and r.json()["team"]["name"] == "payments"
    assert (repo / ".kaos/team/team.json").is_file()

    bank = MemoryBank(desk.afs._get_conn)
    scope = scope_key(repo)
    eid = bank.add(scope, "record", "Run make gen before the tests.", kind="lesson").entry_id
    bank.add(scope, "record", "password = hunter2hunter2", kind="lesson")
    t = client.get("/api/desk/team", params=q).json()
    assert t["team"]["name"] == "payments" and t["claims_on"] is True
    assert t["summary"]["line"] == "0 lessons and 0 facts from 0 people"
    assert t["not_shared"]["count"] == 2

    r = client.post("/api/desk/team/share", json=q).json()
    assert r["shared"] == 1 and len(r["refused"]) == 1 and "password" in r["refused"][0]["why"]
    t = client.get("/api/desk/team", params=q).json()
    assert t["summary"]["lessons"] == 1 and t["summary"]["people"] == 1
    assert t["entries"] == [{"entry_id": eid, "author": "Dana", "kind": "lesson",
                             "subject": "", "text": "Run make gen before the tests.",
                             "needs_verification": True, "uncommitted": True}]
    assert t["not_shared"]["count"] == 1          # the secret stays private

    bad = client.post("/api/desk/team/forget", json={**q, "entry_id": "ZZZZZZ"})
    assert bad.status_code == 400 and "No single team entry" in bad.json()["error"]
    r = client.post("/api/desk/team/forget", json={**q, "entry_id": eid, "reason": "wrong"})
    assert r.status_code == 200 and r.json()["forgot"] == eid
    assert client.get("/api/desk/team", params=q).json()["entries"] == []

    assert client.post("/api/desk/team/claims", json={"on": False}).json() == {"claims_on": False}
    assert client.get("/api/desk/team", params=q).json()["claims_on"] is False
    assert client.post("/api/desk/team/claims", json={"on": True}).json() == {"claims_on": True}

    assert client.get("/api/desk/team").status_code == 400            # no folder
    assert client.post("/api/desk/team/nope", json=q).status_code == 404
    notgit = tmp_path / "plain"
    notgit.mkdir()
    r = client.post("/api/desk/team/init", json={"cwd": str(notgit)})
    assert r.status_code == 400 and "git init" in r.json()["error"]


def test_team_panel_needs_the_token_and_shows_work_in_flight(desk, repo, tmp_path):
    from kaos.harness import inflight, shared
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True,  # noqa: E731
                                  capture_output=True)
    g("config", "user.name", "Dana")
    g("config", "user.email", "d@example.test")
    shared.init(repo)
    g("add", "-A")
    g("commit", "-qm", "team")
    main = subprocess.run(["git", "-C", str(repo), "symbolic-ref", "--short", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    g("remote", "add", "origin", str(origin))
    g("push", "-q", "-u", "origin", main)
    # a teammate's conversation, running now
    mate = {"name": "Bob <script>", "slug": "bob", "id": "b0b"}
    assert inflight.publish(repo, shared.load(repo), mate, "s1", "bob/limits", ["a.txt"])
    with TestClient(create_app(desk)) as c:
        q = {"cwd": str(repo)}
        assert c.get("/api/desk/team", params=q).status_code == 403
        assert c.post("/api/desk/team/init", json=q).status_code == 403
        assert c.post("/api/desk/team/claims", json={"on": False},
                      headers={"X-Kaos-Token": "nope"}).status_code == 403
        t = c.get("/api/desk/team", params=q, headers={"X-Kaos-Token": "tok"}).json()
        flight = t["in_flight"]
        assert [(i["who"], i["branch"], i["pushed"], i["files"], i["file_count"])
                for i in flight] == [("Bob <script>", "bob/limits", False, ["a.txt"], 1)]
        assert flight[0]["ago"] == "just now"
        page = c.get("/desk").text
        assert 'data-tab="team"' in page and 'id="teambtn"' in page
        assert "innerHTML" not in page.replace("no innerHTML anywhere", "")


def test_budget_setting_reaches_new_conversations_and_bad_amounts_are_refused(
        client, desk, repo):
    assert client.get("/api/desk/state").json()["prefs"]["budget"] == ""
    bad = client.post("/api/desk/prefs", json={"budget": "plenty"})
    assert bad.status_code == 400 and "could not read 'plenty'" in bad.json()["error"]
    p = client.post("/api/desk/prefs", json={"agent": "fake", "mode": "auto",
                                             "learning": "off", "budget": "2m"}).json()
    assert p["budget"] == "2m"
    cid = client.post("/api/desk/conversations",
                      json={"cwd": str(repo), "text": "change a.txt"}).json()["id"]
    snap = wait(client, cid, idle)
    assert snap["info"]["budget"]["conversation"] == {"tokens": 2_000_000}
    assert desk.conversations[cid].session.ledger.conversation == {"tokens": 2_000_000}
    # /budget typed in the composer changes it; the list has a place for usage
    client.post(f"/api/desk/conversations/{cid}/prompt", json={"text": "/budget 40 calls"})
    wait(client, cid, lambda s: any(
        e["type"] == "note" and "40 calls" in str(e["data"].get("text")) for e in s["events"]))
    assert desk.conversations[cid].session.ledger.conversation == {"calls": 40}
    assert "usage" in client.get("/api/desk/state").json()["recent"][0]
    assert client.post("/api/desk/prefs", json={"budget": "off"}).json()["budget"] == ""
    page = client.get("/desk").text
    assert "Budget per conversation" in page and "case 'budget'" in page


def test_a_list_reaches_the_page_as_a_choice_and_a_number_answers_it(client, desk, repo):
    client.post("/api/desk/prefs", json={"agent": "fake", "mode": "ask"})
    cid = client.post("/api/desk/conversations", json={"cwd": str(repo), "text": "/mode"}).json()["id"]
    snap = wait(client, cid, idle)
    choice = next(e for e in snap["events"] if e["type"] == "choice")["data"]
    assert [o["label"].split()[0] for o in choice["options"]] == ["ask", "auto", "readonly", "plan"]
    assert choice["multi"] is False and "ask" in choice["words"]
    client.post(f"/api/desk/conversations/{cid}/prompt", json={"text": "3"})
    wait(client, cid, idle)
    assert desk.conversations[cid].session.permissions.mode == "readonly"
    src = (Path(__file__).parent.parent / "kaos/ui/static/desk.html").read_text(encoding="utf-8")
    assert "drawChoice" in src and "innerHTML" not in src


def test_a_message_sent_while_the_agent_works_waits_and_stop_drops_it(client, desk, repo):
    client.post("/api/desk/prefs", json={"agent": "fake", "mode": "ask"})
    cid = client.post("/api/desk/conversations",
                      json={"cwd": str(repo), "text": "change a.txt"}).json()["id"]
    snap = wait(client, cid, lambda s: any(e["type"] == "ask" for e in s["events"]))
    conv = desk.conversations[cid]
    client.post(f"/api/desk/conversations/{cid}/prompt", json={"text": "and then b.txt"})
    assert conv.queue == ["and then b.txt"] and conv.busy
    assert any(e["type"] == "queued" for e in conv.events)
    ask = next(e for e in snap["events"] if e["type"] == "ask")["data"]
    client.post(f"/api/desk/conversations/{cid}/permission",
                json={"id": ask["id"], "decision": "allow"})
    # the first turn ends, the waiting message is sent by itself
    wait(client, cid, lambda s: [e["type"] for e in s["events"]].count("user") >= 2)
    assert conv.queue == []
    users = [e["data"]["text"] for e in conv.events if e["type"] == "user"]
    assert users == ["change a.txt", "and then b.txt"]
    # a stop drops what is waiting
    snap = wait(client, cid, lambda s: [e["type"] for e in s["events"]].count("ask") >= 2
                or idle(s))
    if conv.busy:
        client.post(f"/api/desk/conversations/{cid}/prompt", json={"text": "one more"})
        assert conv.queue == ["one more"]
        client.post(f"/api/desk/conversations/{cid}/cancel", json={})
        wait(client, cid, idle)
        assert conv.queue == []
        assert any("dropped" in e["data"].get("text", "") for e in conv.events
                   if e["type"] == "note")


def test_the_plus_menu_finds_files_and_folders_of_the_project(client, repo):
    (repo / "src" / "api").mkdir(parents=True)
    (repo / "src" / "api" / "routes.py").write_text("x\n")
    (repo / "src" / "main.py").write_text("y\n")
    (repo / ".gitignore").write_text("secret.env\n")
    (repo / "secret.env").write_text("TOKEN=1\n")
    get = lambda q: client.get("/api/desk/files", params={"cwd": str(repo), "q": q}).json()["paths"]  # noqa: E731
    assert get("rout") == [{"path": "src/api/routes.py", "folder": False}]
    assert [p["path"] for p in get("src")][:2] == ["src/", "src/api/"]
    assert get("secret") == []                              # ignored files are not offered
    top = [p["path"] for p in get("")]
    assert "a.txt" in top and "src/" in top
    assert client.get("/api/desk/files", params={"cwd": "/no/such", "q": ""}).status_code == 400
    assert TestClient(client.app).get("/api/desk/files", params={"cwd": str(repo)}).status_code == 403
    src = (Path(__file__).parent.parent / "kaos/ui/static/desk.html").read_text(encoding="utf-8")
    assert 'id="plus"' in src and 'id="plus-home"' in src and "innerHTML" not in src


def test_team_panel_creates_a_team_adds_the_project_and_invites(client, desk, repo, tmp_path,
                                                                monkeypatch):
    import re

    from kaos.harness import teamspace
    monkeypatch.setattr(teamspace, "_URL", re.compile(r"^(?:/|[A-Za-z]:[\\/]).+\.git$"))
    monkeypatch.setattr(teamspace, "github_login", lambda: None)
    monkeypatch.setattr(teamspace, "publish_soon", lambda sp, msg: teamspace.publish(sp, msg))
    space = tmp_path / "space.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(space)], check=True)
    post = lambda action, **body: client.post(f"/api/desk/team/{action}", json=body)  # noqa: E731
    view = lambda: client.get("/api/desk/team", params={"cwd": str(repo)}).json()  # noqa: E731
    v = view()
    assert v["team"] is None and v["teams"] == [] and v["project"]["name"] == "repo"
    assert post("create", name="").status_code == 400
    made = post("create", name="Payments", url=str(space)).json()
    assert made["name"] == "Payments"
    v = view()
    assert v["team"] is None and v["teams"][0]["linked"] is False       # not this project's yet
    linked = post("link", cwd=str(repo), team_id=made["team_id"]).json()
    assert linked["team"] == "Payments" and linked["project"] == "repo"
    v = view()
    assert v["in_space"] and v["team"]["team_name"] == "Payments" and v["teams"][0]["linked"]
    inv = post("invite", team_id=made["team_id"], user="@carol").json()
    assert inv["member"] == "carol" and inv["join"] == f"kaos team join {space}"
    assert post("invite", team_id=made["team_id"], user="bad name!").status_code == 400
    assert [m["github"] for m in view()["teams"][0]["members"]] == [None, "carol"]
    assert post("remove", team_id=made["team_id"], user="carol").json()["member"] == "carol"
    assert post("invite", team_id="nope", user="x").status_code == 400
    assert post("unlink", cwd=str(repo)).json() == {"unlinked": True}
    assert view()["team"] is None
    src = (Path(__file__).parent.parent / "kaos/ui/static/desk.html").read_text(encoding="utf-8")
    assert "async function teamWizard" in src and 'id="teamwiz"' in src and "innerHTML" not in src


def test_review_project_checks(client, desk, repo):
    from kaos.harness import checks
    client.post("/api/desk/prefs", json={"agent": "fake", "learning": "review"})
    original = repo / "routes.py"
    original.write_text("import sqlite3\n")
    info = client.post("/api/desk/conversations", json={"cwd": str(repo)}).json()
    s = desk.conversations[info["id"]].session
    original.write_text("import accounts\n")
    assert s.check_mode == "review"
    checks.learn(s, s.start_snapshot, ["routes.py"], "Never import sqlite3", s.check_mode)
    data = client.get("/api/desk/learning", params={"cwd": str(repo)}).json()
    assert not data["pending"]
    entry = data["checks"][0]
    assert entry["status"] == "pending"
    (repo / "export.py").write_text("import sqlite3")
    path = "/api/desk/conversations/" + s.agent_id + "/checks"
    for status in ("active", "rejected"):
        assert client.post("/api/desk/learning/entry",
                           json={"entry_id": entry["entry_id"], "status": status}).is_success
        assert bool(client.post(path, json={}).json()["problems"]) == (status == "active")


def test_team_check_shows_author_and_waits_for_desktop_approval(client, desk, repo):
    from kaos._ids import new_ulid
    from kaos.harness import shared

    client.post("/api/desk/prefs", json={"agent": "fake", "learning": "review"})
    subprocess.run(["git", "-C", str(repo), "branch", "-M", "main"], check=True)
    shared.init(repo)
    eid = new_ulid()
    shared._write(repo, dict(op_id=new_ulid(), entry_id=eid, author="Mia", layer="record",
                             operation="ADD", kind="check", subject="a.txt", text=json.dumps(
                                 dict(kind="literal", directory=".", suffix=".txt",
                                      target="old", replacement="new"))))
    subprocess.run(["git", "-C", str(repo), "add", ".kaos/team"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Mia", "-c", "user.email=m@m",
                    "commit", "-qm", "Share the check"], check=True)
    q = {"cwd": str(repo)}
    team = client.get("/api/desk/team", params=q).json()
    assert team["summary"]["checks"] == 1
    card = team["entries"][0]
    assert card["text"] == "Use new instead of old"
    assert card["status"] == "pending" and card["author"] == "Mia"
    learning = client.get("/api/desk/learning", params=q).json()
    assert learning["checks"][0]["author"] == "Mia"
    assert learning["feed"][0]["what"] == "imported"
    for status in ("active", "rejected"):
        assert client.post("/api/desk/learning/entry",
                           json={"entry_id": eid, "status": status}).is_success
        assert client.get("/api/desk/team", params=q).json()["entries"][0]["status"] == status


def test_simple_mode_and_offline_voice(client, desk, monkeypatch):
    from kaos.ui import speech
    assert client.post("/api/desk/prefs", json={"simple": True}).json()["simple"]
    assert desk.prefs()["simple"]
    path = "/api/desk/dictate"
    headers = {"Content-Type": "application/octet-stream"}
    assert client.post(path, headers={"X-Kaos-Token": "wrong"}).status_code == 403
    assert client.post(path, json={}).status_code == 415
    assert client.post(path, headers=headers, content=b"x"*(speech.MAX_BYTES+1)).status_code == 413
    monkeypatch.setattr(speech, "engine", lambda: ("unused", Path("unused")))
    assert client.post(path, headers=headers, content=b"x").status_code == 400
    monkeypatch.setattr(speech, "transcribe", lambda pcm: "hello" if pcm == b"pcm" else "")
    assert client.post(path, headers=headers, content=b"pcm").json() == {"text": "hello"}
    assert not desk.conversations


@pytest.mark.parametrize("mode", ["readonly", "plan", "ask"])
def test_desk_swarm_never_bypasses_edit_consent(client, desk, repo, mode):
    desk.save_prefs({"mode": mode, "learning": "off"})
    cid = client.post("/api/desk/conversations",
                      json={"cwd": str(repo), "agent": "fake",
                            "text": "/swarm 2 native:a,native:b update files"}).json()["id"]
    if mode == "ask":
        snap = wait(client, cid, lambda s: any(e["type"] == "ask" for e in s["events"]))
        ask = next(e["data"] for e in snap["events"] if e["type"] == "ask")
        assert ask["kind"] == "parallel run"
        client.post(f"/api/desk/conversations/{cid}/permission", json={"id":ask["id"], "decision":"deny"})
    snap = wait(client, cid, lambda s: not s["info"]["busy"])
    assert not any(e["type"] == "agent_status" for e in snap["events"])
    assert any("declined" in e["data"].get("text", "") for e in snap["events"])
    assert (repo / "a.txt").read_text() == "one\n"


def test_voice_download_requires_consent_and_verified_contents(client, monkeypatch):
    import hashlib
    import httpx
    from kaos.ui import speech
    from contextlib import contextmanager

    monkeypatch.delenv("KAOS_WHISPER_MODEL", raising=False)
    monkeypatch.setattr(speech, "_cli", lambda: "whisper-cli")
    payload = b"test model"

    @contextmanager
    def download(method, url, **kwargs):
        assert method == "GET" and url == speech.MODEL_URL
        yield httpx.Response(200, content=payload, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "stream", download)
    url = "/api/desk/voice-model"
    assert client.post(url, headers={"X-Kaos-Token": "wrong"}, json={"download": True}).status_code == 403
    assert client.post(url, json={}).status_code == 400
    assert client.post(url, json={"download": True}).status_code == 400
    assert speech.can_install() and not speech.engine()
    monkeypatch.setattr(speech, "MODEL_SHA256", hashlib.sha256(payload).hexdigest())
    assert client.post(url, json={"download": True}).json() == {"offline_voice": True}
    assert speech.engine()[1].read_bytes() == payload


def test_three_workers_through_desktop_with_consent(client, desk, repo):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    names = ["native:a", "native:b", "native:a"]
    units = [{"name": f"part {i}", "brief": "add a file", "files": [f"{i}.txt"]} for i in range(3)]
    queue = [[], [reply(json.dumps({"units": units}))]]
    for i in range(3):
        queue.append([reply(calls=[("write_file", {"path": f"{i}.txt", "content": "ok"})]), reply("done")])
    used = []

    def backend(name):
        used.append(name)
        return NativeBackend(ScriptedRouter(queue.pop(0)))

    desk.backend_factory = backend
    desk.save_prefs({"mode": "ask", "learning": "off"})
    cid = client.post("/api/desk/conversations", json={
        "cwd": str(repo), "agent": "native:a",
        "text": "/swarm 3 " + ",".join(names) + " Write three files"}).json()["id"]
    snap = wait(client, cid, lambda s: any(e["type"] == "ask" for e in s["events"]))
    ask = next(e["data"] for e in snap["events"] if e["type"] == "ask")
    assert used == ["native:a"]
    client.post(f"/api/desk/conversations/{cid}/permission", json={"id": ask["id"], "decision": "allow"})
    snap = wait(client, cid, idle)
    states = [e["data"] for e in snap["events"] if e["type"] == "agent_status"]
    assert [s["agent"] for s in states if s.get("phase") == "running"] == names
    assert used == ["native:a", "native:a", *names]
    assert states[-1]["phase"] == "finished"
    assert snap["info"]["turns"] == 1
    assert desk.recent()[0]["title"] == "Write three files"
    assert all((repo / f"{i}.txt").read_text() == "ok" for i in range(3))
    assert desk.conversations[cid].session.undo()
    assert not any((repo / f"{i}.txt").exists() for i in range(3))


@pytest.mark.parametrize("detail", ["model unavailable", "x" * 6500], ids=["short", "clipped"])
def test_one_error_per_failed_turn(client, repo, monkeypatch, detail):
    from kaos.harness.acp import ACPError

    async def unavailable(self, text):
        raise ACPError(detail)

    monkeypatch.setattr(ACPBackend, "prompt", unavailable)
    client.post("/api/desk/prefs", json={"agent": "fake"})
    cid = client.post("/api/desk/conversations",
                      json={"cwd": str(repo), "text": "hello"}).json()["id"]
    for count in (1, 2):
        if count == 2:
            client.post(f"/api/desk/conversations/{cid}/prompt", json={"text": "again"})
        snap = wait(client, cid, lambda s: idle(s) and
                    sum(e["type"] == "idle" for e in s["events"]) >= count)
        errors = [e["data"]["message"] for e in snap["events"] if e["type"] == "error"]
        assert len(errors) == count
        assert all(message.startswith("ACPError: " + detail[:30]) for message in errors)


def test_bug_report_uses_the_public_form_without_chat_data(client):
    import yaml

    root = Path(__file__).resolve().parents[1]
    html = client.get("/desk").text
    helper = html.split("function reportBug() {")[1].split("\n}")[0]
    assert "https://github.com/canivel/kaos/issues/new" in helper
    assert "noopener noreferrer" in helper
    assert helper.count("searchParams.set(") == 2
    assert "'version', S.build.version" in helper
    assert "'template', 'bug_report.yml'" in helper
    assert "text: d.message }, reportBug()" in html
    form = yaml.safe_load((root / ".github/ISSUE_TEMPLATE/bug_report.yml").read_text())
    assert {field.get("id") for field in form["body"]} >= {"version", "steps", "expected", "actual"}


def test_custom_mcp_authorization_and_retry(client, monkeypatch):
    """Add, cancel the pending browser handoff, retry and use a tool in a new chat."""
    import asyncio
    import concurrent.futures
    import threading
    import webbrowser

    httpx = pytest.importorskip("httpx")
    pytest.importorskip("mcp")
    pytest.importorskip("uvicorn")
    from kaos.harness import connectors as c
    from tests.fixtures.oauth_mcp_server import OAuthServer

    handoff = threading.Event()
    urls = []

    def browser(url):
        urls.append(url)
        handoff.set()
        return False  # user follows the fallback link

    monkeypatch.setattr(webbrowser, "open", browser)
    path = "/api/desk/connectors"

    def post(op, **extra):
        response = client.post(path, json=dict(op=op, name="custom", **extra))
        assert response.status_code == 200
        return response.json()

    async def use():
        hub = c.ConnectorHub([c.find("custom")])
        try:
            assert (await hub.connect())[0]["ok"]
            assert "signed in" in await hub.call("custom", "whoami", {})
        finally:
            await hub.close()

    html = client.get("/desk").text
    assert html.index("add-custom-mcp") < html.index("Your connectors ·")
    with OAuthServer().running() as server, concurrent.futures.ThreadPoolExecutor(1) as pool:
        adding = pool.submit(post, "add", transport="http", url=server.url, check=True)
        try:
            assert handoff.wait(12)
            assert post("authorization")["url"] == urls[0]
        finally:
            post("cancel")
        assert "cancelled" in adding.result(timeout=10)["test"]["error"]
        assert not post("authorization")["url"]
        assert not c.signed_in(c.find("custom"))
        handoff.clear()
        retry = pool.submit(post, "test")
        try:
            assert handoff.wait(12)
            link = post("authorization")["url"]
            assert link == urls[-1] and link != urls[0]
            with httpx.Client(follow_redirects=True) as http:
                assert "Return to Kaos" in http.get(link).text
            assert retry.result(timeout=15)["test"]["tools"] == ["whoami"]
        finally:
            if not retry.done():
                post("cancel")
        assert not post("authorization")["url"]
        assert c.signed_in(c.find("custom"))
        asyncio.run(use())
        assert len(urls) == 2


def test_unreachable_custom_mcp_gives_vpn_help_before_login(client, monkeypatch):
    import asyncio
    from kaos.harness import connectors

    async def unreachable(*args, **kwargs):
        await asyncio.sleep(8)
        raise AssertionError("The connection deadline did not fire")

    monkeypatch.setattr(connectors, "CONNECT_TIMEOUT", 0.05)
    monkeypatch.setattr(connectors, "login", unreachable)
    result = client.post("/api/desk/connectors", json={
        "op": "add", "name": "private", "transport": "http",
        "url": "https://private.example/mcp", "check": True}).json()["test"]
    assert not result["ok"] and "VPN" in result["hint"]
    assert "download" not in result["hint"]


async def test_authorization_extends_only_the_interactive_deadline(desk, monkeypatch):
    import asyncio
    import webbrowser
    from kaos.harness import connectors
    from kaos.ui.desk import _connect_interactive

    async def slow_user(c, open_url):
        open_url("https://example.org/authorize")
        await asyncio.sleep(0.1)
        return {"ok": True}

    monkeypatch.setattr(webbrowser, "open", lambda _: False)
    monkeypatch.setattr(connectors, "CONNECT_TIMEOUT", 0.03)
    monkeypatch.setattr(connectors, "login", slow_user)
    c = connectors.Connector(name="remote", transport="http", url="https://example.org/mcp")
    assert (await _connect_interactive(desk, c))["ok"]
    assert not desk.authorizations


def test_desktop_fork_and_edit_keep_independent_context(client, desk, repo):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply
    router = ScriptedRouter([reply("First answer"), reply("Later answer"),
                             reply("Forked answer"), reply("Revised answer")])
    desk.backend_factory = lambda agent: NativeBackend(router)
    desk.save_prefs({"learning": "off", "mode": "readonly"})
    base = "/api/desk/conversations"
    original = "First question" + "!" * 6050
    cid = client.post(base, json={"cwd": str(repo), "agent": "native", "text": original}).json()["id"]
    first = wait(client, cid, idle)
    assert next(e["data"]["text"] for e in first["events"] if e["type"] == "user") == original
    seq = max(e["seq"] for e in first["events"] if e["type"] == "text")
    client.post(f"{base}/{cid}/prompt", json={"text": "Later question"})
    snap = wait(client, cid, lambda s: idle(s) and s["info"]["turns"] == 2)
    source = {"id": cid, "seq": seq, "original": "First answer"}
    for change in ({"seq": -1}, {"edit": True}, {"original": "Forged"}):
        assert client.post(base, json={"text": "New", "fork": {**source, **change}}).status_code == 400
    fork = client.post(base, json={"text": "Follow up", "fork": source}).json()
    assert fork["id"] != cid and fork["mode"] == "readonly"
    branch = wait(client, fork["id"], idle)
    assert branch["info"]["turns"] == 1
    prompt = router.seen[-1][-1]["content"]
    assert original in prompt and "First answer" in prompt and "Later" not in prompt
    assert "Follow up" in prompt
    assert client.get(f"{base}/{cid}").json()["events"] == snap["events"]
    assert client.post(f"{base}/{cid}/finish", json={}).status_code == 200
    from kaos.ui.conversation import branch as split
    assert split(desk, source)[2]["messages"][-1]["text"] == "First answer"
    desk.conversations.pop(cid)
    desk.save_prefs({"mode": "auto"})
    saved = client.get(f"{base}/{cid}").json()
    msg = saved["events"][2]
    assert msg["data"]["text"] == "Later question"
    edited = client.post(base, json={"text": "Revised question", "fork": {
        "id": cid, "seq": msg["seq"], "edit": True, "original": "Later question"}}).json()
    assert edited["mode"] == "readonly"
    wait(client, edited["id"], idle)
    prompt = router.seen[-1][-1]["content"]
    assert "First answer" in prompt and "Later" not in prompt and "Revised question" in prompt
    assert len(desk.afs.get_state_or(cid, "transcript", [])) == 4
    assert (repo / "a.txt").read_text() == "one\n"


def test_files_are_explicit_turn_only_context(client, desk, repo):
    import base64
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply
    router = ScriptedRouter([reply("Checked"), reply("Next")])
    desk.backend_factory = lambda agent: NativeBackend(router)
    desk.save_prefs({"learning": "off"})
    base = "/api/desk/conversations"
    png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    data = {"name": "request.log", "data": base64.b64encode(b"demo-payload @a.txt").decode()}
    for bad in ([data] * 7, [dict(data, name="../a.txt")], [dict(data, data="%%%")],
                [dict(data, data="AA==")], [{"path": "a.txt"}],
                [dict(data, data=base64.b64encode(b"x" * 48001).decode())]):
        assert client.post(base, json={"cwd": str(repo), "agent": "native", "text": "Look",
                                       "files": bad}).status_code == 400
    cid = client.post(base, json={"cwd": str(repo), "agent": "native", "text": "Review",
                                 "files": [data, {"name": "shot.png", "data": png}]}).json()["id"]
    snap = wait(client, cid, idle)
    blocks = router.seen[0][-1]["content"]
    assert "demo-payload @a.txt" in blocks[0]["text"] and "one\n" not in blocks[0]["text"]
    assert blocks[1]["image_url"]["url"] == "data:image/png;base64," + png
    assert not (repo / "shot.png").exists()
    assert next(e["data"]["files"] for e in snap["events"] if e["type"] == "user") == [
        "request.log", "shot.png"]
    assert client.post(f"{base}/{cid}/prompt",json={"text": "/undo", "files": [data]}).status_code == 400
    client.post(f"{base}/{cid}/prompt",json={"text": "Continue"})
    wait(client, cid, lambda s: idle(s) and s["info"]["turns"] == 2)
    for obj in [snap, router.seen[-1], desk.afs.get_state_or(cid, "native_conversation"),
                desk.afs.get_state_or(cid, "transcript")]:
        assert png not in json.dumps(obj) and "demo-payload" not in json.dumps(obj)


def test_incompatible_agent_declines_image_before_turn(client, desk, repo):
    desk.save_prefs({"learning": "off"})
    result = client.post("/api/desk/conversations", json={"cwd":str(repo), "agent":"fake",
                         "text":"Describe", "files":[{"name":"a.png","data":"iVBORw0KGgo="}]})
    assert result.status_code == 400 and "vision model" in result.json()["error"]
    assert (repo / "a.txt").read_text() == "one\n"


def test_fork_after_tool_preserves_reply_boundaries(client, desk, repo):
    from kaos.ui.conversation import branch

    cid = client.post("/api/desk/conversations", json={"cwd": str(repo), "agent": "fake"}).json()["id"]
    conv = desk.conversations[cid]
    conv.emit("user", {"text": "Explain the change"})
    conv.emit("text", {"text": "Checking"})
    conv.emit("tool_call", {"id": "read", "input": "private"})
    conv.emit("tool_update", {"id": "read", "output": "private"})
    conv.emit("text", {"text": "Discard this"})
    conv.emit("text_discard")
    conv.emit("text", {"text": "All "})
    conv.emit("text", {"text": "done"})
    seq = len(conv.events) - 1
    conv.emit("text", {"text": " later"})
    fork = branch(desk, {"id": cid, "original": "All done", "seq": seq})[2]
    assert [m["text"] for m in fork["messages"]] == ["Explain the change", "Checking", "All done"]


@pytest.mark.parametrize("ending", ["", "Done.", "I added the checkout page. Open it to try a coupon."])
def test_desktop_edit_recap_survives_history_without_an_extra_call(client, desk, repo, ending):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    progress = "I will build the checkout page and take a look at the results."
    router = ScriptedRouter([
        reply(progress, calls=[("write_file", {"path": "checkout.html", "content": "<b>Pay</b>"})]),
        reply(ending), reply("The button says Pay."),
    ])
    desk.backend_factory = lambda agent: NativeBackend(router)
    desk.save_prefs({"learning": "off", "mode": "auto"})
    base = "/api/desk/conversations"
    cid = client.post(base, json={"agent": "native", "cwd": str(repo),
                                   "text": "Build the checkout page"}).json()["id"]
    snap = wait(client, cid, idle)
    assert len(router.seen) == 2
    assert "one concrete next step" in router.seen[1][0]["content"]
    events = snap["events"]
    last = next(i for i, e in enumerate(events) if e["type"] == "tool_update")
    closing = "".join(e["data"]["text"] for e in events[last:] if e["type"] == "text").strip()
    if ending.startswith("I added"):
        assert closing == ending
    else:
        assert "Added `checkout.html`." in closing and "Next step" in closing
        assert "no confirmed test result" in closing and "browser" in closing
    assert next(e["data"]["file_count"] for e in events if e["type"] == "turn_end") == 1
    saved = desk.afs.get_state_or(cid, "transcript")
    assert saved[-1]["text"].endswith(closing)
    assert saved[0]["text"] == "Build the checkout page"
    client.post(f"{base}/{cid}/prompt", json={"text": "What does the button say?"})
    wait(client, cid, lambda s: idle(s) and s["info"]["turns"] == 2)
    assert desk.afs.get_state_or(cid, "transcript")[-1]["text"] == "The button says Pay."
    assert len(router.seen) == 3
    client.post(f"{base}/{cid}/finish", json={})
    desk.conversations.pop(cid)
    history = client.get(f"{base}/{cid}").json()["events"]
    assert history[1]["data"]["text"].endswith(closing)


def test_desktop_vendor_agent_gets_recap_when_learning_is_off(client, desk, repo):
    desk.save_prefs({"learning": "off", "mode": "auto"})
    cid = client.post("/api/desk/conversations", json={
        "cwd": str(repo), "agent": "fake", "text": "Change the greeting"}).json()["id"]
    snap = wait(client, cid, idle)
    message = "".join(e["data"]["text"] for e in snap["events"] if e["type"] == "text")
    assert "Updated `a.txt`." in message and "Next step" in message
    assert "passed" not in message


@pytest.mark.parametrize("stop", ["budget", "cancelled", "max_turn_requests", "tool_loop",
                                  "max_tokens", "check_failed"])
def test_unfinished_desktop_turn_reports_partial_edits(desk, client, repo, stop):
    from kaos.harness.session import Backend

    class Partial(Backend):
        async def start(self, session):
            self.session = session

        async def prompt(self, text):
            (repo / "a.txt").unlink()
            return stop

    desk.backend_factory = lambda agent: Partial()
    desk.save_prefs({"learning": "off"})
    cid = client.post("/api/desk/conversations", json={
        "cwd": str(repo), "agent": "fake", "text": "Replace a.txt"}).json()["id"]
    snap = wait(client, cid, idle)
    text = "".join(e["data"]["text"] for e in snap["events"] if e["type"] == "text")
    assert "Removed `a.txt`." in text and "Next step" in text
    assert ("Verification failed" if stop == "check_failed" else "partial changes") in text
    assert "passed" not in text


def test_compare_checks_rechecks_original_file_after_reversal(client, desk, repo):
    from kaos.harness import checks

    client.post("/api/desk/prefs", json={"agent": "fake", "learning": "auto"})
    path = repo / "export.ts"
    path.write_text("compact")
    info = client.post("/api/desk/conversations", json={"cwd": str(repo)}).json()
    s = desk.conversations[info["id"]].session
    path.write_text("wide")
    old, = checks.learn(s, s.start_snapshot, [path.name], "Replace `compact` with `wide`.", "auto")
    second = s.workspace.snapshot("export")
    path.write_text("compact")
    proposals = []
    new, = checks.learn(s, second, [path.name], "Replace `wide` with `compact`.", "auto",
                        proposals=proposals)
    hits = checks.scan(s, [path.name])["hits"]
    checks.remember_reviews(s, [path.name], proposals, hits)
    url = "/api/desk/conversations/" + s.agent_id + "/checks"
    report = client.post(url, json={}).json()
    assert report["review_required"] == [new["entry_id"]] and report["problems"]
    for entry, status in [(old, "rejected"), (new, "active")]:
        assert client.post("/api/desk/learning/entry",
                           json={"entry_id": entry["entry_id"], "status": status}).is_success
    report = client.post(url, json={}).json()
    assert report["checked"] == 1 and not report["problems"] and not report.get("review_required")


def test_interrupted_edit_shows_recovery_and_undo_keeps_the_first_edit(desk, client, repo):
    from kaos.harness.acp import ACPError
    from kaos.harness.session import Backend

    class Interrupted(Backend):
        async def start(self, session):
            pass

        async def prompt(self, text):
            target = repo / "a.txt"
            if target.read_text() == "one\n":
                target.write_text("complete")
                return "end_turn"
            target.unlink()
            raise ACPError("connection lost")

    desk.backend_factory = lambda agent: Interrupted()
    desk.save_prefs({"learning": "off"})
    cid = client.post("/api/desk/conversations", json={
        "cwd": str(repo), "agent": "fake", "text": "Edit a.txt"}).json()["id"]
    wait(client, cid, idle)
    base = f"/api/desk/conversations/{cid}"
    client.post(f"{base}/prompt", json={"text": "Revise it"})
    snap = wait(client, cid, lambda s: idle(s) and any(e["type"] == "error" for e in s["events"]))
    assert sum(e["type"] == "error" for e in snap["events"]) == 1
    assert any(e["type"] == "info_note" and "/undo" in e["data"]["text"] for e in snap["events"])
    assert not (repo / "a.txt").exists()
    assert client.post(f"{base}/undo", json={}).status_code == 200
    assert (repo / "a.txt").read_text() == "complete"
