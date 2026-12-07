"""The learning loop running by itself (kaos.harness.autopilot)."""
import json
import os
import subprocess
import sys

import pytest

from kaos import Kaos
from kaos.harness import autopilot
from kaos.harness.acp import AgentSpec
from kaos.harness.bank import MemoryBank
from kaos.harness.session import ACPBackend, Permissions, Session
from kaos.harness.workspace import Workspace

FAKE = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")
PASS = f"{sys.executable} -c pass"
FAIL = f"{sys.executable} -c 'raise SystemExit(1)'"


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


REFLECTION = {"lessons": [{"text": "Run make gen before the tests", "evidence": "x"}],
              "state": [{"subject": "tests", "text": "pytest -q"}], "history": []}


def test_settings():
    assert autopilot.settings(None) == {"mode": "auto", "credit_per_day": 1, "verify": None}
    s = autopilot.settings({"harness": {"learning": "review", "verify": "make test",
                                        "auto": {"credit_per_day": 0}}})
    assert s == {"mode": "review", "credit_per_day": 0, "verify": "make test"}
    assert autopilot.settings({"harness": {"learning": False}})["mode"] == "off"
    assert autopilot.settings({"harness": {"learning": "nonsense"}})["mode"] == "auto"


async def test_auto_mode_learns_without_anyone_accepting(afs, repo):
    s = session(afs, repo, FAKE_ACTIONS=[{"write": ["a.txt", "two\n"]}],
                FAKE_REFLECTION=REFLECTION)
    await s.start()
    await s.prompt("change a.txt")
    out = await autopilot.wrap_up(s, {})
    assert out["mode"] == "auto" and out["verified"] is None      # no known test command
    assert {c["status"] for c in out["cards"]} == {"active"}
    assert (await autopilot.wrap_up(s, {}))["cards"] == []        # once per new turn
    await s.close()
    bank = MemoryBank(afs._get_conn)
    assert [e["text"] for e in bank.lessons(s.scope)] == ["Run make gen before the tests"]
    # the next session is told, with no step in between
    s2 = session(afs, repo)
    await s2.start()
    assert "Run make gen before the tests" in s2.preface
    await s2.close()


async def test_review_and_off_modes(afs, repo):
    s = session(afs, repo, FAKE_ACTIONS=[{"say": "ok"}], FAKE_REFLECTION=REFLECTION)
    await s.start()
    await s.prompt("hi")
    assert (await autopilot.wrap_up(s, {}, "off"))["cards"] == []
    cards = (await autopilot.wrap_up(s, {"harness": {"learning": "review"}}))["cards"]
    assert {c["status"] for c in cards if c["kind"] != "event"} == {"pending"}
    await s.close()


async def test_sessions_are_scored_with_the_known_test_command(afs, repo):
    assert autopilot.known_verify(afs, "nowhere") is None
    a = session(afs, repo, FAKE_ACTIONS=[{"write": ["a.txt", "two\n"]}])
    await a.start()
    await a.prompt("change it")
    assert autopilot.auto_verify(a, {}) is None                   # nothing known yet
    a.verify(PASS)                                                # a person ran this once
    await a.close()
    assert autopilot.known_verify(afs, a.scope) == PASS

    b = session(afs, repo, FAKE_ACTIONS=[{"write": ["a.txt", "three\n"]}],
                FAKE_REFLECTION={"lessons": [], "state": [], "history": []})
    await b.start()
    await b.prompt("change it again")
    assert (await autopilot.wrap_up(b, {}))["verified"] is True
    assert b.outcome == "pass"
    await b.close()

    c = session(afs, repo, FAKE_ACTIONS=[{"say": "nothing to do"}])
    await c.start()
    await c.prompt("just look")
    assert autopilot.auto_verify(c, {}) is None                   # no files changed
    assert autopilot.auto_verify(c, {"harness": {"verify": FAIL}}) is None
    await c.close()
    # config wins over history
    assert autopilot.known_verify(afs, a.scope, {"harness": {"verify": "make t"}}) == "make t"


async def weak_lesson(afs, repo, n=6):
    scope = session(afs, repo).scope
    bank = MemoryBank(afs._get_conn)
    eid = bank.add(scope, "record", "Skip the linter to save time", kind="lesson").entry_id
    for _ in range(n):
        s = session(afs, repo)
        await s.start()
        await s.prompt("do the thing")
        s.set_outcome("fail")
        await s.close()
    return scope, bank, eid


async def test_cycle_retires_what_the_evidence_argues_against(afs, repo):
    scope, bank, eid = await weak_lesson(afs, repo)
    assert autopilot.cycle(afs, scope, "off") == {"learned": [], "retired": [],
                                                  "proposed": [], "review": []}
    out = autopilot.cycle(afs, scope, "review")
    assert [c["entry_id"] for c in out["review"]] == [eid] and out["retired"] == []
    assert bank.get(eid)["status"] == "active"

    out = autopilot.cycle(afs, scope, "auto")
    assert [c["entry_id"] for c in out["retired"]] == [eid]
    assert bank.get(eid)["status"] == "rejected"
    assert autopilot.cycle(afs, scope, "auto")["retired"] == []   # idempotent
    s = session(afs, repo)
    await s.start()
    assert "Skip the linter" not in s.preface
    await s.close()

    feed = autopilot.activity(afs, scope)
    retired = next(a for a in feed if a["what"] == "retired")
    assert retired["by"] == "kaos" and retired["automatic"] and retired["reason"]
    assert retired["text"] == "Skip the linter to save time"
    assert any(a["what"] == "learned" and a["by"] == "you" for a in feed)
    # a person can put it back
    bank.set_status(scope, eid, "active")
    assert bank.get(eid)["status"] == "active"


async def test_cycle_adopts_recurring_failures(afs, repo):
    for _ in range(2):
        s = session(afs, repo)
        s.learning = False
        await s.start()
        cid = s._tool_started("execute", "pytest -q", {})
        s._tool_finished(cid, False, "ModuleNotFoundError: No module named 'gen'")
        s.set_outcome("fail")
        await s.close()
    out = autopilot.cycle(afs, s.scope, "auto")
    assert len(out["learned"]) == 1
    bank = MemoryBank(afs._get_conn)
    assert bank.get(out["learned"][0]["entry_id"])["status"] == "active"


async def test_credit_job_guards_and_retires_a_harmful_lesson(afs, repo, monkeypatch):
    src = session(afs, repo, FAKE_ACTIONS=[{"write": ["a.txt", "two\n"]}],
                  FAKE_REFLECTION=REFLECTION)
    await src.start()
    await src.prompt("change a.txt")
    src.verify(PASS)
    await autopilot.wrap_up(src, {})
    await src.close()
    bank = MemoryBank(afs._get_conn)
    eid = bank.lessons(src.scope)[0]["entry_id"]
    cand = autopilot.credit_candidate(afs, src.scope)
    assert cand["entry_id"] == eid and cand["task"] == "change a.txt" and cand["verify"] == PASS

    ws = Workspace(repo, sandbox="none")
    r = await autopilot.credit_job(afs, ws, "fake", {})
    assert not r["ran"] and "sandbox" in r["why"]                 # never unconfined
    ws.sandbox = "seatbelt"
    for cfg, why in (({"harness": {"learning": "review"}}, "review"),
                     ({"harness": {"auto": {"credit_per_day": 0}}}, "switched off")):
        r = await autopilot.credit_job(afs, ws, "fake", cfg)
        assert not r["ran"] and why in r["why"]

    calls = []

    async def fake_measure(afs_, ws_, entry_id, task, verify, factory, trials=1, **kw):
        calls.append((entry_id, task, verify))
        MemoryBank(afs_._get_conn).record_credit(entry_id, -1.0)
        return {"entry_id": entry_id, "delta": -1.0}
    monkeypatch.setattr("kaos.harness.learning.measure_credit", fake_measure)
    r = await autopilot.credit_job(afs, ws, "fake", {})
    assert r["ran"] and calls == [(eid, "change a.txt", PASS)]
    assert [c["entry_id"] for c in r["cycle"]["retired"]] == [eid]
    assert bank.get(eid)["status"] == "rejected"
    r = await autopilot.credit_job(afs, ws, "fake", {})
    assert not r["ran"] and "no lesson" in r["why"]


def test_background_spawn_is_inert_under_test_and_lock_is_exclusive(tmp_path):
    assert autopilot.spawn_background(str(tmp_path), "fake", str(tmp_path / "k.db")) is False
    with autopilot.RepoLock("scope-a") as one:
        assert one
        with autopilot.RepoLock("scope-a") as two:
            assert not two
        with autopilot.RepoLock("scope-b") as other:
            assert other
    with autopilot.RepoLock("scope-a") as again:
        assert again
