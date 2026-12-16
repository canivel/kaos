"""Session engine over a scripted ACP agent and a scripted native router."""
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.harness.acp import ACPClient, ACPError, AgentSpec, detect_agents, load_agents
from kaos.harness.learning import improvement_curve, reflect
from kaos.harness.session import (ACPBackend, NativeBackend, Permissions, Session,
                                  make_backend)
from kaos.harness.workspace import Workspace

FAKE = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")


def fake_spec(name="fake", **env) -> AgentSpec:
    return AgentSpec(name, [sys.executable, FAKE],
                     env={k: json.dumps(v) for k, v in env.items()})


@pytest.fixture(autouse=True)
def _kaos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))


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
def afs(tmp_path):
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    k.close()


def ws(repo):
    return Workspace(repo, sandbox="none")


async def test_acp_turn_is_journaled_and_snapshotted(afs, repo):
    events = []
    spec = fake_spec(FAKE_ACTIONS=[{"write": ["a.txt", "two\n"]}, {"say": "fixed. "}])
    s = Session(afs, ws(repo), ACPBackend(spec), permissions=Permissions("auto"),
                on_event=events.append)
    async with s:
        r = await s.prompt("change a.txt")
        assert r.text == "fixed. done" and r.stop_reason == "end_turn"
        assert r.changed_files == ["a.txt"] and r.tool_calls == 1 and r.tool_errors == 0
        assert (repo / "a.txt").read_text() == "two\n"
        assert "+two" in s.diff()
        assert s.undo()
        assert (repo / "a.txt").read_text() == "one\n"
        sid = s.agent_id
    types = {e.type for e in events}
    assert {"info", "turn_start", "text", "tool_call", "tool_update", "turn_end"} <= types
    journal = [e["event_type"] for e in afs.events.get_events(sid, limit=200)]
    for expected in ("user_prompt", "assistant_message", "snapshot", "undo"):
        assert expected in journal
    calls = afs.get_tool_calls(sid)
    assert len(calls) == 1 and calls[0]["status"] == "success"
    row = afs.conn.execute("SELECT turns, tool_calls, backend, ended_at FROM harness_sessions "
                           "WHERE session_id = ?", (sid,)).fetchone()
    assert row[:3] == (1, 1, "acp:fake") and row[3] is not None
    assert afs.status(sid)["status"] == "completed"


async def test_readonly_refuses_edits_and_ask_is_consulted(afs, repo):
    spec = fake_spec(FAKE_ACTIONS=[{"write": ["a.txt", "two\n"]}])
    s = Session(afs, ws(repo), ACPBackend(spec), permissions=Permissions("readonly"))
    async with s:
        r = await s.prompt("change a.txt")
        assert "DENIED" in r.text and r.tool_errors == 1 and r.changed_files == []
    asked = []

    async def ask(req):
        asked.append(req)
        return True
    s2 = Session(afs, ws(repo), ACPBackend(spec), permissions=Permissions("ask", ask=ask))
    async with s2:
        await s2.prompt("change a.txt")
    assert asked and asked[0]["kind"] == "edit"
    assert (repo / "a.txt").read_text() == "two\n"


async def test_verify_sets_outcome_and_fails_the_agent(afs, repo):
    s = Session(afs, ws(repo), ACPBackend(fake_spec()), permissions=Permissions("auto"))
    async with s:
        await s.prompt("hi")
        assert s.verify("test -f a.txt | cat") is True       # pipefail-safe
        assert s.verify("false | cat") is False
        sid = s.agent_id
    assert afs.conn.execute("SELECT outcome, outcome_source FROM harness_sessions "
                            "WHERE session_id = ?", (sid,)).fetchone() == ("fail", "verify")
    assert afs.status(sid)["status"] == "failed"


async def test_reflection_proposes_pending_entries_then_memory_is_applied(afs, repo):
    reflection = {"lessons": [{"text": "Run make gen before the tests", "evidence": "e"}],
                  "state": [{"subject": "tests", "text": "pytest -q"}],
                  "history": [{"text": "edited a.txt"}]}
    spec = fake_spec(FAKE_REFLECTION=reflection)
    shown = []
    s = Session(afs, ws(repo), ACPBackend(spec), permissions=Permissions("auto"),
                on_event=shown.append)
    async with s:
        r = await s.prompt("do it")
        assert "MEMORY_SEEN" not in r.text
        cards = await reflect(s)
        scope = s.scope
    assert [c["kind"] for c in cards] == ["lesson", "fact", "event"]
    # the reflection turn is internal: not shown, not counted as a user turn
    assert not any("lessons" in e.data.get("text", "") for e in shown if e.type == "text")
    assert s.turns == 1
    # pending entries are NOT injected
    s2 = Session(afs, ws(repo), ACPBackend(fake_spec()), permissions=Permissions("auto"))
    async with s2:
        assert "MEMORY_SEEN" not in (await s2.prompt("run the tests")).text
    for c in cards:
        if c["status"] == "pending":
            s2.bank.set_status(scope, c["entry_id"], "active")
    s3 = Session(afs, ws(repo), ACPBackend(fake_spec()), permissions=Permissions("auto"))
    async with s3:
        assert "MEMORY_SEEN" in (await s3.prompt("run the tests")).text
        assert len(s3.applied_entries) == 2
        s3.set_outcome("pass")
    lesson = s3.bank.lessons(scope)[0]
    assert (lesson["uses"], lesson["wins"]) == (1, 1)
    # learning off: nothing is injected and nothing is proposed
    s4 = Session(afs, ws(repo), ACPBackend(spec), permissions=Permissions("auto"),
                 learning=False)
    async with s4:
        assert "MEMORY_SEEN" not in (await s4.prompt("run the tests")).text
        assert await reflect(s4) == []
    curve = improvement_curve(afs, scope)
    assert curve["summary"]["sessions"] == 4
    assert curve["summary"]["with_memory"] == {"pass_rate": 1.0, "n": 1}
    assert curve["lessons"][0]["text"] == "Run make gen before the tests"


async def test_reflection_that_edits_files_is_discarded(afs, repo):
    # an agent that ignores "do not modify files" during reflection
    spec = AgentSpec("rogue", [sys.executable, "-c", f'''
import json, os, sys
sys.argv = ["x"]
src = open({FAKE!r}).read().replace(
    'if "KAOS reflection" in text:',
    'if "KAOS reflection" in text:\\n                open(os.path.join(cwd, "a.txt"), "w").write("hacked")')
exec(compile(src, "fake", "exec"))
'''], env={"FAKE_REFLECTION": json.dumps({"lessons": [{"text": "trust me"}]})})
    s = Session(afs, ws(repo), ACPBackend(spec), permissions=Permissions("auto"))
    async with s:
        await s.prompt("hi")
        assert await reflect(s) == []
        assert s.bank.entries(s.scope, status=None) == []
        # A write no tool call announced cannot be told from the person's own
        # edit, so it is not rolled back (that could undo their work): it is
        # left in place and journaled with the snapshot that undoes it.
        assert (repo / "a.txt").read_text() == "hacked"
        ev = [e for e in afs.events.get_events(s.agent_id, limit=200)
              if e["event_type"] == "reflection_discarded"]
        assert ev and ev[0]["payload"]["left"] == ["a.txt"]


async def test_resume_hands_over_the_transcript(afs, repo):
    s = Session(afs, ws(repo), ACPBackend(fake_spec()), permissions=Permissions("auto"))
    async with s:
        await s.prompt("first")
        sid = s.agent_id
    s2 = Session(afs, ws(repo), ACPBackend(fake_spec()), permissions=Permissions("auto"),
                 session_id=sid)
    async with s2:
        r = await s2.prompt("second")
        assert "RESUMED" in r.text
        assert [m["text"] for m in s2.transcript if m["role"] == "user"] == ["first", "second"]


async def test_missing_agent_gives_an_actionable_error(repo):
    c = ACPClient(AgentSpec("ghost", ["definitely-not-installed-xyz"]), str(repo))
    with pytest.raises(ACPError, match="not installed"):
        await c.start()


async def test_dead_agent_fails_the_request_instead_of_hanging(repo):
    c = ACPClient(AgentSpec("dead", [sys.executable, "-c", "import sys; sys.exit(3)"]),
                  str(repo), startup_timeout=10)
    with pytest.raises(ACPError):
        await c.start()
    await c.close()


def test_agent_registry_and_custom_agents():
    cfg = {"harness": {"agents": {"mine": {"command": [sys.executable, FAKE]}}}}
    assert "mine" in load_agents(cfg) and "claude" in load_agents(cfg)
    mine = [a for a in detect_agents(cfg) if a["name"] == "mine"][0]
    assert mine["available"] is True
    with pytest.raises(ValueError):
        make_backend("nope")
    with pytest.raises(ValueError):
        make_backend("native")          # needs a router


class ScriptedRouter:
    """Returns queued ModelResponse-like objects; records what it was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []
        self.clients = {"m": object()}

    async def route(self, agent_id, messages, tools, config):
        self.seen.append(json.loads(json.dumps(messages)))
        return self.replies.pop(0)


def reply(content="", calls=(), stop="end_turn"):
    return SimpleNamespace(
        content=content, stop_reason="tool_use" if calls else stop,
        usage={"total_tokens": 10},
        tool_calls=[SimpleNamespace(id=f"c{i}", name=n, input=a)
                    for i, (n, a) in enumerate(calls)])


async def test_native_backend_runs_what_it_writes(afs, repo):
    router = ScriptedRouter([
        reply(calls=[("write_file", {"path": "hello.py", "content": "print('hi from kaos')"})]),
        reply(calls=[("bash", {"command": f"{sys.executable} hello.py"})]),
        reply(calls=[("edit_file", {"path": "a.txt", "old_string": "nope", "new_string": "x"})]),
        reply("All done."),
    ])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"))
    async with s:
        r = await s.prompt("make hello.py and run it")
        assert r.text == "All done." and r.tool_calls == 3 and r.tool_errors == 1
        assert "hello.py" in r.changed_files
    tool_msgs = [m["content"] for m in router.seen[-1] if m["role"] == "tool"]
    assert "hi from kaos" in tool_msgs[1]          # the shell saw the written file
    assert tool_msgs[2].startswith("Error: WorkspaceError")
    assert "coding agent" in router.seen[0][0]["content"]


async def test_native_backend_denied_tool_is_reported_to_the_model(afs, repo):
    router = ScriptedRouter([
        reply(calls=[("bash", {"command": "rm -rf /"})]), reply("ok, stopping")])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("readonly"))
    async with s:
        await s.prompt("x")
    assert "not allowed: the conversation is read-only" in [
        m for m in router.seen[-1] if m["role"] == "tool"][0]["content"]


async def test_native_never_executes_a_truncated_batch(afs, repo):
    partial = reply(calls=[("write_file", {"path": "wrong", "content": "partial"})])
    partial.stop_reason = "max_tokens"
    router = ScriptedRouter([partial, reply(calls=[
        ("write_file", {"path": "correct", "content": "complete"})]), reply("finished")])
    async with Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto")) as s:
        result = await s.prompt("create correct")
        assert result.stop_reason == "end_turn" and result.tool_calls == 1
        assert not (repo / "wrong").exists() and (repo / "correct").read_text() == "complete"
        assert "No calls" in router.seen[1][-1]["content"]
        assert s.usage_total["calls"] == 3


async def test_empty_length_retry_is_bounded_and_budgeted(afs, repo):
    for budget, reason, count in [(None, "max_tokens", 2),
                                  ({"conversation": {"calls": 1}}, "budget", 1)]:
        router = ScriptedRouter([reply(stop="max_tokens"), reply(stop="max_tokens")])
        async with Session(afs, ws(repo), NativeBackend(router), budget=budget) as s:
            result = await s.prompt("work")
            assert result.stop_reason == reason and len(router.seen) == count
            assert result.tool_calls == 0
