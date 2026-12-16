"""The learning loop must not cheat, clobber a person's edits, or run unconfined."""
import json
import os
import subprocess
import sys

import pytest

from kaos import Kaos
from kaos.harness import autopilot
from kaos.harness.acp import AgentSpec
from kaos.harness.learning import measure_credit, reflect
from kaos.harness.session import ACPBackend, Permissions, Session
from kaos.harness.workspace import Workspace, WorkspaceError

FAKE = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")
PASS = f"{sys.executable} -c pass"
REFLECTION = {"lessons": [{"text": "Run make gen before the tests", "evidence": "x"}],
              "state": [], "history": []}
FAKE_AGENT = {"harness": {"agents": {"fake": {"command": [sys.executable, FAKE]}}}}


def spec(**env) -> AgentSpec:
    return AgentSpec("fake", [sys.executable, FAKE],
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


def session(afs, repo, **env):
    return Session(afs, Workspace(repo, sandbox="none"), ACPBackend(spec(**env)),
                   permissions=Permissions("auto"))


async def learned_session(afs, repo):
    """A conversation that fixed a.txt and left one lesson behind."""
    src = session(afs, repo, FAKE_ACTIONS=[{"write": ["a.txt", "two\n"]}],
                  FAKE_REFLECTION=REFLECTION)
    await src.start()
    await src.prompt("change a.txt")
    src.verify(PASS)
    await autopilot.wrap_up(src, {})
    await src.close()
    return src


# ── 1a: a replay starts from the tree before the turn ───────────────


def test_worktree_at_a_snapshot_holds_the_earlier_tree(repo):
    ws = Workspace(repo, sandbox="none")
    before = ws.snapshot("before")
    (repo / "a.txt").write_text("two\n")
    (repo / "new.txt").write_text("added later\n")
    wt = ws.worktree("replay", snapshot=before)
    try:
        assert (wt.root / "a.txt").read_text() == "one\n"
        assert not (wt.root / "new.txt").exists()
        assert wt.run("git status --short").returncode == 0      # still a checkout
    finally:
        ws.remove_worktree(wt)
    assert (repo / "a.txt").read_text() == "two\n"               # the real tree is untouched
    with pytest.raises(WorkspaceError):
        ws.worktree("replay", snapshot="0" * 40)


async def test_credit_replay_starts_before_the_fix(afs, repo):
    src = await learned_session(afs, repo)
    assert (repo / "a.txt").read_text() == "two\n"
    cand = autopilot.credit_candidate(afs, src.scope)
    assert cand["snapshot"] == src.turn_snapshots[0]
    # the replaying agent does nothing, so this check passes only on the
    # tree the conversation started from
    out = await measure_credit(
        afs, Workspace(repo, sandbox="none"), cand["entry_id"], cand["task"],
        "grep -qx one a.txt", lambda: ACPBackend(spec(FAKE_ACTIONS=[{"say": "ok"}])),
        snapshot=cand["snapshot"])
    assert (out["with_pass"], out["without_pass"]) == (1, 1)
    assert (repo / "a.txt").read_text() == "two\n"


async def test_credit_job_replays_from_the_snapshot_or_not_at_all(afs, repo, monkeypatch):
    src = await learned_session(afs, repo)
    ws = Workspace(repo, sandbox="none")
    ws.sandbox = "seatbelt"
    seen = []

    async def fake_measure(afs_, ws_, entry_id, task, verify, factory, **kw):
        seen.append(kw.get("snapshot"))
        return {"entry_id": entry_id, "delta": 0.0}
    monkeypatch.setattr("kaos.harness.learning.measure_credit", fake_measure)
    # a starting point this machine no longer holds is not replaced by today's tree
    other = Workspace(repo, sandbox="none")
    other.sandbox = "seatbelt"
    monkeypatch.setattr(other, "has_snapshot", lambda s: False)
    r = await autopilot.credit_job(afs, other, "native", {})
    assert not r["ran"] and seen == []
    r = await autopilot.credit_job(afs, ws, "native", {})
    assert r["ran"] and seen == [src.turn_snapshots[0]]


# ── 1b: reflection never reverts what a person edited meanwhile ─────


async def test_reflection_keeps_edits_a_person_made_meanwhile(afs, repo):
    s = session(afs, repo, FAKE_ACTIONS=[{"say": "ok"}], FAKE_REFLECTION=REFLECTION)
    await s.start()
    await s.prompt("look around")
    real = s.backend.prompt

    async def prompt_while_the_person_types(text):
        (repo / "a.txt").write_text("edited by me\n")
        (repo / "notes.txt").write_text("mine\n")
        return await real(text)
    s.backend.prompt = prompt_while_the_person_types
    cards = await reflect(s)
    assert (repo / "a.txt").read_text() == "edited by me\n"
    assert (repo / "notes.txt").read_text() == "mine\n"
    # whose edits they were cannot be known, so nothing is learned from this step
    assert cards == [] and s.bank.entries(s.scope, status=None) == []
    ev = [e for e in afs.events.get_events(s.agent_id, limit=200)
          if e["event_type"] == "reflection_discarded"]
    assert sorted(ev[0]["payload"]["left"]) == ["a.txt", "notes.txt"]
    assert ev[0]["payload"]["restored"] == []
    await s.close()


async def test_reflection_that_writes_is_discarded_without_touching_other_edits(afs, repo):
    s = session(afs, repo, FAKE_ACTIONS=[{"say": "ok"}], FAKE_REFLECTION=REFLECTION)
    await s.start()
    await s.prompt("look around")
    real = s.backend.prompt

    async def agent_writes_and_person_types(text):
        (repo / "notes.txt").write_text("mine\n")                # the person
        call = s._tool_started("edit", "Write a.txt", {"path": "a.txt"})
        (repo / "a.txt").write_text("agent was here\n")          # the agent, against the rules
        s._tool_finished(call, True, "written")
        call = s._tool_started("edit", "Write b.txt", {"file_path": str(repo / "b.txt")})
        (repo / "b.txt").write_text("agent file\n")
        s._tool_finished(call, True, "written")
        return await real(text)
    s.backend.prompt = agent_writes_and_person_types
    assert await reflect(s) == []
    assert (repo / "a.txt").read_text() == "one\n"               # the agent's write is undone
    assert not (repo / "b.txt").exists()
    assert (repo / "notes.txt").read_text() == "mine\n"          # the person's file is not
    await s.close()


def test_restore_paths_leaves_everything_else_alone(repo):
    ws = Workspace(repo, sandbox="none")
    snap = ws.snapshot("s")
    (repo / "a.txt").write_text("changed\n")
    (repo / "b.txt").write_text("new\n")
    (repo / "c.txt").write_text("also new\n")
    assert ws.restore_paths(snap, ["a.txt", "b.txt"]) == ["a.txt", "b.txt"]
    assert (repo / "a.txt").read_text() == "one\n"
    assert not (repo / "b.txt").exists()
    assert (repo / "c.txt").read_text() == "also new\n"
    with pytest.raises(WorkspaceError):
        ws.restore_paths(snap, ["../outside.txt"])


# ── 1c: unattended runs only where the agent itself is confined ─────


async def test_background_replay_is_skipped_when_the_agent_is_not_confined(
        afs, repo, monkeypatch, caplog):
    await learned_session(afs, repo)
    calls = []

    async def fake_measure(afs_, ws_, entry_id, task, verify, factory, **kw):
        calls.append(entry_id)
        return {"entry_id": entry_id, "delta": 0.0}
    monkeypatch.setattr("kaos.harness.learning.measure_credit", fake_measure)
    ws = Workspace(repo, sandbox="none")
    ws.sandbox = "bwrap"       # commands are confined, a vendor agent's own process is not
    with caplog.at_level("WARNING", logger="kaos.harness.autopilot"):
        r = await autopilot.credit_job(afs, ws, "fake", FAKE_AGENT)
    assert not r["ran"] and "confine" in r["why"] and calls == []
    assert "fake" in caplog.text and "confine" in caplog.text
    assert autopilot.unconfined_reason("native", ws, FAKE_AGENT) is None
    ws.sandbox = "none"
    assert "no sandbox" in autopilot.unconfined_reason("native", ws, FAKE_AGENT)
    r = await autopilot.credit_job(afs, ws, "native", FAKE_AGENT)
    assert not r["ran"] and "sandbox" in r["why"] and calls == []
    ws.sandbox = "seatbelt"
    assert autopilot.unconfined_reason("fake", ws, FAKE_AGENT) is None
    r = await autopilot.credit_job(afs, ws, "fake", FAKE_AGENT)
    assert r["ran"] and len(calls) == 1


# ── a credit replay is not handed the account of the fix ────────────


async def test_credit_replay_leaves_out_what_the_replayed_conversation_taught(
        afs, repo, monkeypatch):
    """Found by running it (2026-12-10): both arms of a replay were handed the
    other entries learned from the very conversation being replayed, including
    the line describing what it changed. They are left out of both arms now,
    and each arm's cost and model are recorded beside the outcome."""
    from kaos.harness import learning
    from kaos.harness.bank import MemoryBank
    src = await learned_session(afs, repo)
    bank = MemoryBank(afs._get_conn)
    lesson = bank.lessons(src.scope)[0]
    # what else that conversation taught: a fact and the line describing its change
    bank.add(src.scope, "state", "pytest -q runs the tests", subject="tests",
             session_id=src.agent_id)
    bank.add(src.scope, "history", "Changed a.txt from one to two", kind="event",
             session_id=src.agent_id)
    taught = [e for e in bank.entries(src.scope, status=None)
              if e["source_session"] == src.agent_id and e["entry_id"] != lesson["entry_id"]]
    assert len(taught) == 2
    bank.add(src.scope, "state", "uv is the package manager here", subject="packages")
    seen, real = [], learning.build_preface

    def spy(*a, **kw):
        text, ids = real(*a, **kw)
        seen.append(text)
        return text, ids
    monkeypatch.setattr(learning, "build_preface", spy)
    cand = autopilot.credit_candidate(afs, src.scope)
    out = await measure_credit(
        afs, Workspace(repo, sandbox="none"), cand["entry_id"], cand["task"],
        "grep -qx one a.txt", lambda: ACPBackend(spec(FAKE_ACTIONS=[{"say": "ok"}])),
        snapshot=cand["snapshot"], source_session=cand["source_session"])
    with_arm, without_arm = seen
    assert lesson["text"] in with_arm and lesson["text"] not in without_arm
    for e in taught:
        assert e["text"] not in with_arm and e["text"] not in without_arm
    assert "uv is the package manager here" in with_arm          # learned elsewhere: stays
    assert "uv is the package manager here" in without_arm
    assert out["left_out"] == len(taught) and set(out["cost"]) == {"with", "without"}
    assert all("tokens" in r and "model" in r for r in out["runs"])
    row = afs.conn.execute(
        "SELECT payload FROM events WHERE event_type = 'credit_measurement'").fetchone()
    assert json.loads(row[0])["entry_id"] == lesson["entry_id"]
    # a task that is not the source's (no source_session): nothing is left out
    seen.clear()
    await measure_credit(
        afs, Workspace(repo, sandbox="none"), cand["entry_id"], "run tests for another task",
        "grep -qx one a.txt", lambda: ACPBackend(spec(FAKE_ACTIONS=[{"say": "ok"}])),
        snapshot=cand["snapshot"])
    assert all(e["text"] in seen[0] for e in taught if e["layer"] == "state")


async def test_each_use_of_memory_is_recorded_with_its_model_and_cost(afs, repo):
    await learned_session(afs, repo)
    nxt = Session(afs, Workspace(repo, sandbox="none"),
                  ACPBackend(spec(FAKE_ACTIONS=[{"say": "ok"}])), permissions=Permissions("auto"))
    await nxt.start()
    await nxt.prompt("run the tests")
    nxt.set_outcome("pass")
    await nxt.close()
    row = afs.conn.execute("SELECT payload FROM events WHERE agent_id = ? AND event_type = "
                           "'memory_outcome'", (nxt.agent_id,)).fetchone()
    data = json.loads(row[0])
    assert data["outcome"] == "pass" and data["entries"] == nxt.applied_entries
    assert {"model", "input", "output", "tool_calls", "turns"} <= set(data)


async def test_no_credit_if_the_comparison_skipped_all_tests(afs, repo):
    from tests._test_command import python_command

    src = await learned_session(afs, repo)
    cand = autopilot.credit_candidate(afs, src.scope)
    out = await measure_credit(
        afs, Workspace(repo, sandbox="none"), cand["entry_id"], cand["task"],
        f'{python_command()} -m unittest discover', lambda: ACPBackend(spec(FAKE_ACTIONS=[{"say": "ok"}])),
        snapshot=cand["snapshot"])
    assert out["delta"] is None and out["trials"] == 0
    assert out["skipped"] == 1 and len(out["runs"]) == 2
    assert src.bank.get(cand["entry_id"])["credit_n"] == 0
    assert autopilot._credit_runs_today(afs) == 1
    assert not autopilot.credit_candidate(afs, src.scope)
    afs.conn.execute("UPDATE events SET timestamp='2000-01-01' WHERE event_type='lesson_credit_skipped'")
    assert autopilot.credit_candidate(afs, src.scope)["entry_id"] == cand["entry_id"]


async def test_only_complete_pairs_change_lesson_credit(afs, repo, monkeypatch):
    from kaos.harness.workspace import CommandResult
    src = await learned_session(afs, repo)
    cand = autopilot.credit_candidate(afs, src.scope)
    outcomes = iter([CommandResult(0, "1 skipped in 0.01s"), CommandResult(0, "1 passed"),
                     CommandResult(0, "1 passed"), CommandResult(1, "AssertionError")])
    run = Workspace.run

    def runner(ws, command, *args, **kwargs):
        if command == "score":
            return next(outcomes)
        return run(ws, command, *args, **kwargs)

    monkeypatch.setattr(Workspace, "run", runner)
    result = await measure_credit(
        afs, Workspace(repo, sandbox="none"), cand["entry_id"], cand["task"],
        "score", lambda: ACPBackend(spec(FAKE_ACTIONS=[{"say": "ok"}])),
        snapshot=cand["snapshot"], trials=2)
    assert result["delta"] == 1 and result["trials"] == result["skipped"] == 1
    assert result["with_pass"] == 1 and result["without_pass"] == 0
    assert [r["passed"] for r in result["runs"]] == [None, True, True, False]
    assert src.bank.get(cand["entry_id"])["credit_n"] == 1
    assert autopilot._credit_runs_today(afs) == 2
