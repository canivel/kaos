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
    assert s2.preface == "" and s2.applied_entries == []         # chosen with the task
    await s2.prompt("run the tests")
    applied = [bank.get(i)["text"] for i in s2.applied_entries]
    assert "Run make gen before the tests" in applied and "pytest -q" in applied
    ev = json.loads(afs.conn.execute(
        "SELECT payload FROM events WHERE agent_id = ? AND event_type = 'memory_applied'",
        (s2.agent_id,)).fetchone()[0])
    assert (ev["lessons"], ev["total_lessons"], ev["ranked"]) == (1, 1, False)
    row = afs.conn.execute("SELECT applied_entries FROM harness_sessions WHERE session_id = ?",
                           (s2.agent_id,)).fetchone()
    assert json.loads(row[0]) == s2.applied_entries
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


async def weak_lesson(afs, repo, n=6, others=6):
    """A lesson whose conversations all fail, in a project whose ``others``
    earlier conversations (before the lesson existed) all passed."""
    scope = session(afs, repo).scope
    bank = MemoryBank(afs._get_conn)
    for _ in range(others):
        s = session(afs, repo)
        await s.start()
        await s.prompt("do the thing")
        s.set_outcome("pass")
        await s.close()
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


async def test_failures_about_something_else_do_not_retire_a_lesson(afs, repo):
    """Found by running it (2026-12-10): a lesson is handed to every
    conversation that matches it, so six failed conversations used to retire
    it whatever they were about. With nothing to compare against, the counts
    say nothing; and when the project's other conversations fail just as
    often, the lesson is not the reason."""
    scope, bank, eid = await weak_lesson(afs, repo, others=0)
    assert autopilot.cycle(afs, scope, "auto")["retired"] == []
    assert bank.get(eid)["status"] == "active"
    from kaos.harness.plasticity import lesson_pass_rates
    assert lesson_pass_rates(afs.conn, scope, eid) == {"with": (0.0, 6), "without": (None, 0)}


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
    often = {"harness": {"auto": {"credit_per_day": 9}}}
    r = await autopilot.credit_job(afs, ws, "fake", often)
    assert r["ran"] and calls == [(eid, "change a.txt", PASS)]
    # one with/without pair on pass or fail is mostly noise: no verdict yet,
    # and the same lesson is measured again until it has three runs
    assert r["cycle"]["retired"] == [] and bank.get(eid)["status"] == "active"
    r = await autopilot.credit_job(afs, ws, "fake", often)
    assert r["ran"] and r["cycle"]["retired"] == []
    r = await autopilot.credit_job(afs, ws, "fake", often)
    assert len(calls) == 3 and [c["entry_id"] for c in r["cycle"]["retired"]] == [eid]
    assert bank.get(eid)["status"] == "rejected"
    r = await autopilot.credit_job(afs, ws, "fake", often)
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


# ── how many lessons, and who decides ───────────────────────────────


def seed(afs, scope, n, *, useful, uses=4):
    """n judged lessons from a real session id; ``useful`` of them winning."""
    sid = afs.spawn("src")
    bank = MemoryBank(afs._get_conn)
    for i in range(n):
        eid = bank.add(scope, "record", f"lesson {scope} {i} {useful}", kind="lesson",
                       session_id=sid).entry_id
        wins = uses if i < useful else 0
        afs.conn.execute("UPDATE memory_bank SET uses = ?, wins = ? WHERE entry_id = ?",
                         (uses, wins, eid))
    afs.conn.commit()
    return sid


def reflections(afs, sid, n, *, offered, budget=3):
    for _ in range(n):
        afs.events.log(sid, "reflection", {"proposals": offered, "budget": budget,
                                           "lessons_offered": offered})


def test_depth_default_config_and_personal_choice():
    b = autopilot.load_budget()
    assert (b["depth"], b["source"], b["recommended"], b["tuning"]) \
        == ("medium", "default", "medium", True)
    assert [lv["name"] for lv in b["levels"]] \
        == ["conservative", "medium", "high", "ultra", "genius"]
    costs = [lv["cost"] for lv in b["levels"]]
    replays = [lv["replays_per_day"] for lv in b["levels"]]
    assert costs == sorted(costs) and replays == sorted(replays) and replays[0] == 0
    cfg = {"harness": {"auto": {"depth": "high"}}}
    assert autopilot.load_budget(cfg)["source"] == "kaos.yaml"
    assert autopilot.load_budget(cfg)["depth"] == "high"
    # the lesson count older versions stored still means something
    assert autopilot.load_budget({"harness": {"auto": {"lessons_per_session": 2}}})["depth"] \
        == "conservative"
    with pytest.raises(ValueError):
        autopilot.set_budget("enormous")
    autopilot.set_budget("genius")
    b = autopilot.set_budget("ultra")
    assert b["depth"] == "ultra" and b["source"] == "you"
    assert autopilot.load_budget(cfg)["depth"] == "ultra"               # a person's choice wins
    assert [h["to"] for h in b["history"]] == ["genius", "ultra"]
    assert autopilot.set_budget(tuning=False)["tuning"] is False


def test_depth_sets_background_replays_unless_config_says_otherwise():
    assert autopilot.settings({})["credit_per_day"] == 1
    autopilot.set_budget("conservative")
    assert autopilot.settings({})["credit_per_day"] == 0
    autopilot.set_budget("genius")
    assert autopilot.settings({})["credit_per_day"] == 8
    assert autopilot.settings({"harness": {"auto": {"credit_per_day": 1}}})["credit_per_day"] == 1


async def test_the_agent_chooses_how_many_within_the_levels_ceiling(afs, repo):
    many = {"lessons": [{"text": f"Lesson number {i}"} for i in range(5)],
            "state": [], "history": []}
    autopilot.set_budget("conservative")
    s = session(afs, repo, FAKE_ACTIONS=[{"say": "ok"}], FAKE_REFLECTION=many)
    await s.start()
    await s.prompt("hi")
    cards = (await autopilot.wrap_up(s, {}))["cards"]
    await s.close()
    assert len([c for c in cards if c["kind"] == "lesson"]) == 2
    ev = json.loads(afs.conn.execute(
        "SELECT payload FROM events WHERE event_type = 'reflection'").fetchone()[0])
    assert ev["budget"] == 2 and ev["lessons_offered"] == 5
    asked = json.loads(afs.conn.execute(
        "SELECT payload FROM events WHERE event_type = 'user_prompt' "
        "ORDER BY event_id DESC").fetchone()[0])["text"]
    assert "When in doubt, keep nothing" in asked and "zero is a normal answer" in asked


def test_no_proposal_without_enough_evidence(afs):
    sid = seed(afs, "r", 4, useful=4)
    reflections(afs, sid, 4, offered=3)
    assert autopilot.tune(afs) is None
    assert autopilot.budget_evidence(afs)["judged"] == 4


def test_kaos_proposes_more_and_only_a_person_applies_it(afs):
    sid = seed(afs, "r", 6, useful=5)
    reflections(afs, sid, 4, offered=3)
    p = autopilot.tune(afs)
    assert (p["from"], p["to"]) == ("medium", "high")
    assert p["evidence"]["judged"] == 6 and p["evidence"]["useful"] == 5
    assert p["evidence"]["cap_hit_rate"] == 1.0 and "5 of the 6" in p["reason"]
    assert autopilot.load_budget()["depth"] == "medium"                 # nothing changed
    assert autopilot.tune(afs) == p                                     # one proposal at a time
    assert autopilot.cycle(afs, "r", "auto")["budget_proposal"] == p    # the loop cannot apply it
    assert autopilot.load_budget()["depth"] == "medium"

    b = autopilot.decide_proposal(True)
    assert b["depth"] == "high" and b["proposal"] is None
    assert b["history"][-1]["by"] == "kaos, approved by you"
    # evidence restarts under the new budget
    assert autopilot.tune(afs) is None


def test_useful_lessons_alone_do_not_raise_the_budget(afs):
    sid = seed(afs, "r", 6, useful=6)
    reflections(afs, sid, 4, offered=1)                # the agent never ran out of room
    assert autopilot.tune(afs) is None


def test_kaos_proposes_fewer_and_a_decline_is_remembered(afs):
    sid = seed(afs, "r", 5, useful=1)
    p = autopilot.tune(afs)
    assert (p["from"], p["to"]) == ("medium", "conservative") and "Only 1 of the 5" in p["reason"]
    b = autopilot.decide_proposal(False)
    assert b["depth"] == "medium" and b["proposal"] is None
    assert autopilot.tune(afs) is None                 # asked and answered
    seed(afs, "r2", 4, useful=0)
    assert autopilot.tune(afs) is None                 # not enough new evidence yet
    seed(afs, "r3", 1, useful=0)
    assert autopilot.tune(afs)["to"] == "conservative"              # five more verdicts: ask again
    autopilot.set_budget(tuning=False)
    assert autopilot.load_budget()["proposal"] is None and autopilot.tune(afs) is None
    del sid


def test_never_below_one_or_above_the_cap(afs):
    autopilot.set_budget("conservative")
    seed(afs, "r", 5, useful=0)
    time_travel = autopilot._read_budget()
    time_travel["history"] = []                        # count the seeded lessons
    autopilot._write_budget(time_travel)
    assert autopilot.tune(afs) is None


# ── scoring without a person typing a command every time ────────────


def test_test_command_is_guessed_from_the_project(tmp_path):
    def project(**files):
        root = tmp_path / f"p{len(list(tmp_path.iterdir()))}"
        root.mkdir()
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)
        return root
    assert autopilot.detect_verify(project(**{"README.md": "hi"})) is None
    assert autopilot.detect_verify(project(Makefile="build:\n\tx\ntest:\n\tpytest\n")) \
        == "make test"
    assert autopilot.detect_verify(project(**{
        "package.json": '{"scripts": {"test": "vitest run"}}', "pnpm-lock.yaml": ""})) \
        == "pnpm test"
    assert autopilot.detect_verify(project(**{
        "package.json": '{"scripts": {"test": "echo \\"Error: no test specified\\""}}'})) is None
    assert autopilot.detect_verify(project(**{
        "pyproject.toml": "[project]\nname='x'\n", "tests/test_a.py": "", "uv.lock": ""})) \
        == "uv run python -m pytest -q"
    assert autopilot.detect_verify(project(**{"pytest.ini": "[pytest]\n"})) \
        == "python -m pytest -q"
    assert autopilot.detect_verify(project(**{"Cargo.toml": ""})) == "cargo test"
    assert autopilot.detect_verify(project(**{"go.mod": ""})) == "go test ./..."
    assert autopilot.detect_verify(project(**{"package.json": "not json"})) is None


def test_the_check_is_settled_without_asking_from_the_last_commit(afs, repo):
    import subprocess
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True,  # noqa: E731
                                    capture_output=True)
    # nothing committed says how to test: reported once, looked for again later
    first = autopilot.settle_verify(afs, "r", repo)
    assert first == {"command": None} and "No tests found" in autopilot.verify_note(first)
    assert autopilot.settle_verify(afs, "r", repo) is None
    assert autopilot.known_verify(afs, "r") is None
    # an uncommitted file (what an agent could have just written) does not count
    (repo / "pytest.ini").write_text("[pytest]\n")
    assert autopilot.settle_verify(afs, "r", repo) is None
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "tests")
    settled = autopilot.settle_verify(afs, "r", repo)
    assert settled == {"command": "python -m pytest -q"}
    assert "`python -m pytest -q`" in autopilot.verify_note(settled)
    assert autopilot.known_verify(afs, "r") == "python -m pytest -q"
    # settled: a later change to the project's files does not move the check
    (repo / "Makefile").write_text("test:\n\ttrue\n")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "makefile")
    assert autopilot.settle_verify(afs, "r", repo) is None
    assert autopilot.known_verify(afs, "r") == "python -m pytest -q"
    # a person's own choice replaces it, and "do not score" is respected
    assert autopilot.set_project_verify("r", "  make check ")["command"] == "make check"
    assert autopilot.known_verify(afs, "r") == "make check"
    assert autopilot.known_verify(afs, "other") is None                 # per project
    assert autopilot.known_verify(afs, "r", {"harness": {"verify": "cfg"}}) == "cfg"
    assert autopilot.set_project_verify("r", declined=True) == {"command": None,
                                                                "declined": True}
    assert autopilot.settle_verify(afs, "r", repo) is None
    assert autopilot.known_verify(afs, "r") is None
    with pytest.raises(ValueError):
        autopilot.set_project_verify("r", "a\nb")


# ── procedures: successful work becomes a skill ─────────────────────

WITH_PROCEDURE = {"lessons": [], "state": [], "history": [], "procedure": [{
    "name": "Add a database migration", "when": "Use when a table or column has to change.",
    "steps": "1. alembic revision -m <name>\n2. edit db/versions/<file>\n3. alembic upgrade head"}]}


async def learn_procedure(afs, repo, *, passed=True, depth=None, mode="auto"):
    if depth:
        autopilot.set_budget(depth)
    s = session(afs, repo, FAKE_ACTIONS=[{"write": ["a.txt", "two\n"]}],
                FAKE_REFLECTION=WITH_PROCEDURE)
    await s.start()
    await s.prompt("add a migration")
    s.verify("true" if passed else "false")
    cards = (await autopilot.wrap_up(s, {}, mode))["cards"]
    await s.close()
    autopilot.cycle(afs, s.scope, mode)
    return s, cards


async def test_a_passing_conversation_can_leave_a_procedure_that_later_ones_are_shown(afs, repo):
    from kaos.harness.plasticity import PROCEDURE_TAG, find_skills, procedures
    s, cards = await learn_procedure(afs, repo)
    assert [(c["kind"], c["subject"], c["status"]) for c in cards] \
        == [("procedure", "Add a database migration", "active")]
    asked = [json.loads(r[0])["text"] for r in afs.conn.execute(
        "SELECT payload FROM events WHERE event_type = 'user_prompt'").fetchall()][-1]
    assert '"procedure"' in asked
    found = find_skills(afs.conn, "write a database migration for users", scope=s.scope)
    assert len(found) == 1 and "alembic upgrade head" in found[0]["template"]
    assert find_skills(afs.conn, "write a database migration", scope="another-repo") == []
    tags = json.loads(afs.conn.execute("SELECT tags FROM agent_skills WHERE skill_id = ?",
                                       (found[0]["skill_id"],)).fetchone()[0])
    assert PROCEDURE_TAG in tags and f"scope:{s.scope}" in tags
    # it is not part of the memory block; it travels as a skill
    from kaos.harness.learning import build_preface
    assert "alembic" not in build_preface(MemoryBank(afs._get_conn), s.scope, "migration",
                                          select=True)[0]

    s2 = session(afs, repo, FAKE_ACTIONS=[{"say": "ok"}])
    await s2.start()
    await s2.prompt("add a database migration for orders")
    assert s2.applied_skills == [found[0]["skill_id"]]
    s2.verify("true")
    await s2.close()
    assert [(p["uses"], p["wins"]) for p in procedures(afs.conn, s.scope)] == [(1, 1)]

    # the same name is not learned twice
    _, again = await learn_procedure(afs, repo)
    assert again == [] or all(c["kind"] != "procedure" for c in again)
    # retiring it in the bank takes the skill away
    bank = MemoryBank(afs._get_conn)
    bank.set_status(s.scope, procedures(afs.conn, s.scope)[0]["entry_id"], "rejected")
    autopilot.cycle(afs, s.scope, "auto")
    assert find_skills(afs.conn, "write a database migration", scope=s.scope) == []


async def test_no_procedure_from_unproven_work_or_at_the_lightest_depth(afs, repo):
    from kaos.harness.plasticity import procedures
    s, cards = await learn_procedure(afs, repo, passed=False)
    assert cards == [] and procedures(afs.conn, s.scope) == []
    s, cards = await learn_procedure(afs, repo, depth="conservative")
    assert cards == [] and procedures(afs.conn, s.scope) == []


async def test_review_mode_holds_a_procedure_until_accepted(afs, repo):
    from kaos.harness.plasticity import find_skills
    s, cards = await learn_procedure(afs, repo, mode="review")
    assert cards[0]["status"] == "pending"
    assert find_skills(afs.conn, "database migration", scope=s.scope) == []
    MemoryBank(afs._get_conn).set_status(s.scope, cards[0]["entry_id"], "active")
    autopilot.cycle(afs, s.scope, "review")
    assert len(find_skills(afs.conn, "database migration", scope=s.scope)) == 1


async def test_unrelated_session_neither_injects_nor_scores_memory(afs, repo, monkeypatch):
    from kaos.harness import learning
    s = session(afs, repo)
    await s.start()
    lesson = s.bank.add(s.scope, "record", "Run migrations for the database",
                        kind="lesson", session_id="previous").entry_id
    original = learning.select_memory
    queries = []

    def select(bank, scope, query, **kwargs):
        queries.append(query)
        return original(bank, scope, query, **kwargs)

    monkeypatch.setattr(learning, "select_memory", select)
    await s.prompt("Update the portrait")
    assert not s.applied_entries and "<kaos_memory>" not in s.preface
    assert queries == ["Update the portrait"]
    s.set_outcome("fail")
    await s.close()
    assert s.bank.get(lesson)["uses"] == 0
