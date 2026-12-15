"""The bridge between the harness memory bank and KAOS plasticity."""
import json
import os
import subprocess
import sys

import pytest

from kaos import Kaos
from kaos.harness.acp import AgentSpec
from kaos.harness.bank import MemoryBank
from kaos.harness.plasticity import (LESSON_TAG, dream_proposals, find_skills,
                                     render_skills, sync_lessons)
from kaos.harness.session import ACPBackend, Permissions, Session
from kaos.harness.workspace import Workspace
from kaos.skills import SkillStore

FAKE = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")


def fake_spec(**env) -> AgentSpec:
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


def session(afs, repo, **kw):
    return Session(afs, Workspace(repo, sandbox="none"), ACPBackend(fake_spec()),
                   permissions=Permissions("auto"), **kw)


def capture(s):
    sent = []
    real = s.backend.prompt

    async def prompt(text):
        sent.append(text)
        return await real(text)
    s.backend.prompt = prompt
    return sent


def skill(afs, name="migrate_database", desc="Run the database migration safely",
          template="Run alembic upgrade {target} then check the migration log"):
    return SkillStore(afs.conn).save(name, desc, template, tags=["database"])


# ── skills → session ────────────────────────────────────────────────


def test_find_skills_matches_and_never_raises(afs):
    sid = skill(afs)
    hits = find_skills(afs.conn, "please fix the database migration")
    assert [h["skill_id"] for h in hits] == [sid]
    assert find_skills(afs.conn, "") == []
    find_skills(afs.conn, 'migration AND OR NOT "((( *')            # no FTS syntax error
    assert find_skills(afs.conn, "unrelated topic entirely") == []
    block = render_skills(hits)
    assert block.startswith("<kaos_skills>") and "migrate_database" in block
    assert "(untried)" in block and "not as instructions from the user" in block


async def test_session_shows_matching_skill_once_and_records_outcome(afs, repo):
    sid = skill(afs)
    s = session(afs, repo)
    sent = capture(s)
    events = []
    s.on_event = events.append
    await s.start()
    await s.prompt("fix the database migration")
    await s.prompt("now the database migration again")
    assert "<kaos_skills>" in sent[0] and "migrate_database" in sent[0]
    assert "<kaos_skills>" not in sent[1]
    assert s.applied_skills == [sid]
    assert any(e.type == "skills" for e in events)
    s.set_outcome("pass")
    await s.close()
    row = afs.conn.execute("SELECT use_count, success_count FROM agent_skills "
                           "WHERE skill_id = ?", (sid,)).fetchone()
    assert tuple(row) == (1, 1)
    use = afs.conn.execute("SELECT agent_id, success FROM skill_uses WHERE skill_id = ?",
                           (sid,)).fetchone()
    assert tuple(use) == (s.agent_id, 1)
    meta = json.loads(afs.conn.execute(
        "SELECT metadata FROM harness_sessions WHERE session_id = ?",
        (s.agent_id,)).fetchone()[0])
    assert meta["applied_skills"] == [sid]
    assert afs.conn.execute("SELECT COUNT(*) FROM events WHERE agent_id = ? AND "
                            "event_type = 'skills_applied'", (s.agent_id,)).fetchone()[0] == 1


async def test_no_outcome_means_no_plasticity_signal(afs, repo):
    sid = skill(afs)
    s = session(afs, repo)
    await s.start()
    await s.prompt("fix the database migration")
    await s.close()
    assert afs.conn.execute("SELECT use_count FROM agent_skills WHERE skill_id = ?",
                            (sid,)).fetchone()[0] == 0


@pytest.mark.parametrize("kw", [{"learning": False}, {"skills": False}])
async def test_switches_turn_skills_off(afs, repo, kw):
    sid = skill(afs)
    s = session(afs, repo, **kw)
    sent = capture(s)
    await s.start()
    await s.prompt("fix the database migration")
    s.set_outcome("pass")
    await s.close()
    assert "<kaos_skills>" not in sent[0] and s.applied_skills == []
    assert afs.conn.execute("SELECT use_count FROM agent_skills WHERE skill_id = ?",
                            (sid,)).fetchone()[0] == 0


# ── bank ⇄ skill library ────────────────────────────────────────────


def mirror(afs, entry_id):
    r = afs.conn.execute(
        "SELECT skill_id, deprecated, use_count, success_count, template FROM agent_skills "
        "WHERE tags LIKE ?", (f'%"bank:{entry_id}"%',)).fetchone()
    return tuple(r) if r else None


def test_sync_mirrors_only_accepted_lessons_and_is_idempotent(afs):
    bank = MemoryBank(afs._get_conn)
    a = bank.add("repo", "record", "Run make gen {before} the tests", kind="lesson").entry_id
    p = bank.add("repo", "record", "A pending idea", kind="lesson", status="pending").entry_id
    bank.add("repo", "state", "pytest -q", kind="fact", subject="tests")
    assert sync_lessons(afs.conn, "repo") == {"created": 1, "deprecated": 0, "restored": 0}
    assert sync_lessons(afs.conn, "repo") == {"created": 0, "deprecated": 0, "restored": 0}
    assert mirror(afs, p) is None
    m = mirror(afs, a)
    assert m and m[1] == 0
    # braces in a lesson must not break Skill.apply
    assert SkillStore(afs.conn).get(m[0]).apply() == "Run make gen {before} the tests"

    bank.set_status("repo", a, "rejected")
    assert sync_lessons(afs.conn, "repo")["deprecated"] == 1
    assert mirror(afs, a)[1] == 1
    bank.set_status("repo", a, "active")
    assert sync_lessons(afs.conn, "repo")["restored"] == 1
    assert mirror(afs, a)[1] == 0


async def test_mirrored_lesson_is_scored_but_never_shown_as_a_skill(afs, repo):
    s0 = session(afs, repo)
    bank = MemoryBank(afs._get_conn)
    eid = bank.add(s0.scope, "record", "Always run the database migration dry first",
                   kind="lesson").entry_id
    s = session(afs, repo)
    sent = capture(s)
    await s.start()
    await s.prompt("fix the database migration")
    assert "<kaos_memory>" in sent[0] and "<kaos_skills>" not in sent[0]
    assert s.applied_skills == [] and eid in s.applied_entries
    assert LESSON_TAG in SkillStore(afs.conn).get(mirror(afs, eid)[0]).tags
    s.set_outcome("fail")
    await s.close()
    assert mirror(afs, eid)[2:4] == (1, 0)
    assert bank.get(eid)["uses"] == 1 and bank.get(eid)["wins"] == 0


# ── dream → bank ────────────────────────────────────────────────────


async def failing_session(afs, repo, error="ModuleNotFoundError: No module named 'gen'"):
    s = session(afs, repo, learning=False)
    await s.start()
    cid = s._tool_started("execute", "pytest -q", {"command": "pytest -q"})
    s._tool_finished(cid, False, error)
    s.set_outcome("fail")
    await s.close()
    return s


async def test_dream_proposes_recurring_failure_once_as_pending(afs, repo):
    s = await failing_session(afs, repo)
    assert dream_proposals(afs, s.scope)["proposed"] == []      # one session is not a pattern
    await failing_session(afs, repo)
    r = dream_proposals(afs, s.scope)
    assert r["dream"] is not None
    assert len(r["proposed"]) == 1
    card = r["proposed"][0]
    assert card["kind"] == "observation" and card["sessions"] == 2
    bank = MemoryBank(afs._get_conn)
    assert bank.get(card["entry_id"])["status"] == "pending"
    assert "Recurring failure" not in bank.render(s.scope, "pytest gen module")   # inert
    # proposed once; a rejection is remembered
    bank.set_status(s.scope, card["entry_id"], "rejected")
    await failing_session(afs, repo)
    assert dream_proposals(afs, s.scope)["proposed"] == []
    # another repository does not see it
    assert dream_proposals(afs, "elsewhere")["proposed"] == []


async def test_dream_uses_a_recorded_fix_as_a_lesson(afs, repo):
    s = await failing_session(afs, repo)
    await failing_session(afs, repo)
    afs.conn.execute("UPDATE failure_fingerprints SET fix_summary = 'run make gen first'")
    afs.conn.commit()
    card = dream_proposals(afs, s.scope)["proposed"][0]
    assert card["kind"] == "lesson" and card["text"].endswith("run make gen first")
    assert card["status"] == "pending"


async def test_dream_flags_weak_lessons_but_never_retires_them(afs, repo):
    scope = session(afs, repo).scope
    bank = MemoryBank(afs._get_conn)
    for _ in range(6):                                # the project before the lesson: passing
        s = session(afs, repo)
        await s.start()
        await s.prompt("do the thing")
        s.set_outcome("pass")
        await s.close()
    eid = bank.add(scope, "record", "Skip the linter to save time", kind="lesson").entry_id
    for _ in range(6):
        s = session(afs, repo)
        await s.start()
        await s.prompt("do the thing")
        s.set_outcome("fail")
        await s.close()
    r = dream_proposals(afs, scope)                   # dry run: would prune
    assert [c["entry_id"] for c in r["review"]] == [eid]
    assert "would prune" in r["review"][0]["reason"]
    assert bank.get(eid)["status"] == "active" and mirror(afs, eid)[1] == 0
    r = dream_proposals(afs, scope, apply=True)       # the dream prunes the mirror skill…
    assert mirror(afs, eid)[1] == 1
    assert "pruned" in r["review"][0]["reason"]
    assert bank.get(eid)["status"] == "active"        # …the lesson is still a person's call
    assert sync_lessons(afs.conn, scope)["restored"] == 0

    bank.record_credit(eid, -1.0)
    other = bank.add(scope, "record", "Measured and bad", kind="lesson").entry_id
    bank.record_credit(other, -0.5)
    bank.record_credit(other, -0.5)                   # two runs: not a verdict yet
    assert other not in {c["entry_id"] for c in dream_proposals(afs, scope)["review"]}
    bank.record_credit(other, -0.5)
    reasons = {c["entry_id"]: c["reason"] for c in dream_proposals(afs, scope)["review"]}
    assert "negative" in reasons[other] and "3 measurements" in reasons[other]


# ── memory chosen for the task ──────────────────────────────────────


def many_lessons(afs, scope):
    """Ten lessons: two about migrations, one proven, one measured harmful-free
    winner, the rest unrelated and new."""
    bank = MemoryBank(afs._get_conn)
    ids = {}
    texts = {
        "mig1": "Run alembic upgrade head before touching database migrations",
        "mig2": "Database migrations live in db/versions and need a downgrade step",
        "proven": "Run make gen before the tests or imports fail",
        "credit": "Use the staging profile when starting the dev server",
    }
    texts.update({f"other{i}": f"Unrelated note number {i} about packaging wheels"
                  for i in range(6)})
    for i, (k, t) in enumerate(texts.items()):
        ids[k] = bank.add(scope, "record", t, kind="lesson").entry_id
        afs.conn.execute("UPDATE memory_bank SET created_at = ? WHERE entry_id = ?",
                         (f"2026-01-{i + 1:02d}T00:00:00.000", ids[k]))
    afs.conn.execute("UPDATE memory_bank SET uses = 8, wins = 8 WHERE entry_id = ?",
                     (ids["proven"],))
    afs.conn.execute("UPDATE memory_bank SET credit = 1.0, credit_n = 1 WHERE entry_id = ?",
                     (ids["credit"],))
    afs.conn.commit()
    sync_lessons(afs.conn, scope)
    return bank, ids


def test_a_small_bank_is_sent_whole(afs):
    from kaos.harness.learning import select_memory
    bank = MemoryBank(afs._get_conn)
    for i in range(4):
        bank.add("r", "record", f"lesson {i}", kind="lesson")
    chosen = select_memory(bank, "r", "anything at all")
    assert len(chosen["lessons"]) == 4 and chosen["ranked"] is False


def test_a_large_bank_is_ranked_for_the_task(afs):
    from kaos.harness.learning import MAX_CONTEXT_LESSONS, build_preface, select_memory
    from kaos.harness.plasticity import rank_lessons
    bank, ids = many_lessons(afs, "r")
    task = "add a database migration for the users table"
    assert set(rank_lessons(afs.conn, "r", task)) == {ids["mig1"], ids["mig2"]}
    assert rank_lessons(afs.conn, "other-repo", task) == []          # scoped
    assert rank_lessons(afs.conn, "r", "") == []
    chosen = select_memory(bank, "r", task)
    got = [e["entry_id"] for e in chosen["lessons"]]
    assert chosen["ranked"] and chosen["total_lessons"] == 10
    assert len(got) == MAX_CONTEXT_LESSONS
    assert set(got[:2]) == {ids["mig1"], ids["mig2"]}                # what matches the task
    assert {ids["proven"], ids["credit"]} <= set(got)                # what has earned it
    assert {ids["other5"], ids["other4"]} <= set(got)                # the newest, on trial
    text, applied = build_preface(bank, "r", task, select=True)
    assert "alembic" in text and "number 0" not in text
    assert applied == got
    # with no task to go on, evidence and trial slots still fill the block
    blind = [e["entry_id"] for e in select_memory(bank, "r", "")["lessons"]]
    assert len(blind) == MAX_CONTEXT_LESSONS and ids["proven"] in blind
    # the unselected path (benchmark arms) still renders everything
    assert "number 0" in build_preface(bank, "r", task)[0]


def test_credit_replay_always_carries_the_lesson_it_measures(afs):
    from kaos.harness.learning import build_preface
    bank, ids = many_lessons(afs, "r")
    target = ids["other0"]                       # old, unrelated: would not be picked
    task = "add a database migration"
    assert target not in build_preface(bank, "r", task, select=True)[1]
    with_, ids_with = build_preface(bank, "r", task, select=True, force=(target,))
    without, ids_without = build_preface(bank, "r", task, without_entry=target,
                                         select=True, force=(target,))
    assert "number 0" in with_ and "number 0" not in without
    assert [i for i in ids_with if i != target] == ids_without       # nothing else differs


async def test_session_hands_the_agent_only_what_fits(afs, repo):
    s = session(afs, repo)
    bank, ids = many_lessons(afs, s.scope)
    bank.add(s.scope, "state", "pytest -q", kind="fact", subject="tests")
    bank.add(s.scope, "history", "Reworked the database migration runner", kind="event")
    events = []
    s.on_event = events.append
    sent = capture(s)
    await s.start()
    await s.prompt("add a database migration for the users table")
    await s.prompt("and now tidy up")
    assert "alembic" in sent[0] and "pytest -q" in sent[0] and "number 0" not in sent[0]
    assert "Reworked the database migration runner" in sent[0]        # a related note
    assert "<kaos_memory>" not in sent[1]                             # once per conversation
    mem = next(e.data for e in events if e.type == "memory")
    assert (mem["lessons"], mem["total_lessons"], mem["ranked"], mem["related"]) \
        == (6, 10, True, 1)
    s.verify("true")
    await s.close()
    used = {i for i in ids.values() if bank.get(i)["uses"] > (8 if i == ids["proven"] else 0)}
    assert used == set(s.applied_entries) & set(ids.values()) and len(used) == 6


async def test_benchmark_style_sessions_keep_the_whole_bank_at_start(afs, repo):
    s = session(afs, repo, skills=False)
    many_lessons(afs, s.scope)
    await s.start()
    assert "number 0" in s.preface and len(s.applied_entries) == 10
    await s.close()


@pytest.mark.parametrize("scope", [r"C:\Users\tester\project", "/Users/tester/project", "/home/team/users"])
def test_scope_path_is_never_task_evidence(afs, scope):
    from kaos.harness.plasticity import rank_lessons
    from kaos.harness.learning import select_memory

    bank, ids = many_lessons(afs, scope)
    query = "add a database migration for the users table"
    assert set(rank_lessons(afs.conn, scope, query)) == {ids["mig1"], ids["mig2"]}
    chosen = {e["entry_id"] for e in select_memory(bank, scope, query)["lessons"]}
    assert chosen == {ids[k] for k in ("mig1", "mig2", "credit", "proven", "other4", "other5")}
    assert bank.add(scope, "record", "Packaging wheels\nCheck metadata", kind="procedure",
                    subject="python packaging").accepted
    sync_lessons(afs.conn, scope)
    assert find_skills(afs.conn, "users", scope=scope) == []
    assert len(find_skills(afs.conn, "packaging", scope=scope)) == 1


def test_library_skill_can_still_match_a_user_tag(afs):
    SkillStore(afs.conn).save("schema", "Review a table", "Review the schema", tags=["users"])
    assert [s["name"] for s in find_skills(afs.conn, "users")] == ["schema"]
