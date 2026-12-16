"""Swarm, teamwork and boost over scripted agents."""
import json
import sys


from kaos.harness.session import NativeBackend, Permissions, Session
from kaos.harness.team import Team, Unit, _files_overlap
from kaos.harness.workspace import Workspace
from tests.test_harness_consensus import _kaos_home, afs, repo  # noqa: F401
from tests.test_harness_session import ScriptedRouter, reply

GOOD = "def add(a, b):\n    return a + b\n"
VERIFY = (f"{sys.executable} -c \"from calc import add; import os; assert add(2, 3) == 5; "
          "assert os.path.exists('docs.md')\"")


def team(afs, repo, scripts: list[list], events=None):
    """Each new backend takes the next script, in the order they are created."""
    queue = list(scripts)

    def factory(agent):
        return NativeBackend(ScriptedRouter(queue.pop(0)))
    return Team(afs, Workspace(repo, sandbox="none"), backend_factory=factory,
                on_event=(lambda label, ev: events.append((label, ev))) if events is not None
                else None)


def write(path, content):
    return reply(calls=[("write_file", {"path": path, "content": content})])


def test_units_on_the_same_file_are_not_a_split():
    assert _files_overlap([Unit("a", "x", ["calc.py"]), Unit("b", "y", ["./calc.py"])])
    assert not _files_overlap([Unit("a", "x", ["calc.py"]), Unit("b", "y", ["docs.md"])])


async def test_swarm_splits_builds_in_parallel_copies_and_lands_everything(afs, repo):
    events = []
    split = json.dumps({"units": [
        {"name": "fix-add", "brief": "fix add in calc.py", "files": ["calc.py"]},
        {"name": "docs", "brief": "write docs.md", "files": ["docs.md"]}]})
    t = team(afs, repo, [
        [reply(split)],                                   # the lead
        [write("calc.py", GOOD), reply("fixed add")],     # worker 1
        [write("docs.md", "# calc\n"), reply("wrote docs")],   # worker 2
    ], events)
    r = await t.swarm("fix add and document it", ["a", "b"], workers=3, verify_cmd=VERIFY)
    assert r.passed is True and r.rounds == 1
    assert [(u["name"], u["landed"]) for u in r.units] == [("fix-add", True), ("docs", True)]
    assert (repo / "calc.py").read_text() == GOOD and (repo / "docs.md").exists()
    assert "2 of 2 unit(s) landed; check passed" in r.reason
    row = afs.conn.execute("SELECT mode, reason FROM consensus_runs").fetchone()
    assert row[0] == "swarm" and "landed" in row[1]
    assert any(label == "lead" and "2 unit(s)" in ev.data.get("note", "") for label, ev in events)
    # undo is one step
    Workspace(repo, sandbox="none").restore(r.pre_snapshot)
    assert not (repo / "docs.md").exists()


async def test_swarm_repairs_once_when_the_check_fails(afs, repo):
    split = json.dumps({"units": [{"name": "fix", "brief": "fix add", "files": ["calc.py"]}]})
    t = team(afs, repo, [
        [reply(split)],
        [write("calc.py", GOOD), reply("done")],          # forgets docs.md
        [write("docs.md", "# calc\n"), reply("repaired")],     # the repair session
    ])
    r = await t.swarm("fix add and document it", ["a"], verify_cmd=VERIFY)
    assert r.passed is True and r.rounds == 2


async def test_swarm_with_a_lead_that_cannot_split_does_it_as_one_unit(afs, repo):
    t = team(afs, repo, [[reply("I am not sure how to split this.")],
                         [write("calc.py", GOOD), write("docs.md", "x"), reply("done")]])
    r = await t.swarm("fix add and document it", ["a"], verify_cmd=VERIFY)
    assert [u["name"] for u in r.units] == ["whole-task"] and r.passed is True


async def test_boost_revises_until_the_challenger_has_nothing_left(afs, repo):
    author = NativeBackend(ScriptedRouter([
        write("calc.py", "def add(a, b):\n    return a + b if a else b\n"), reply("first try"),
        write("calc.py", GOOD), reply("fixed the zero case"),
    ]))
    t = team(afs, repo, [
        [reply(json.dumps({"verdict": "revise", "issues": ["add(0, 3) is special-cased"]}))],
        [reply(json.dumps({"verdict": "approve", "issues": []}))],
    ])
    s = Session(afs, Workspace(repo, sandbox="none"), author, permissions=Permissions("auto"),
                learning=False)
    async with s:
        r = await t.boost(s, "fix add", "critic", rounds=3)
    assert r.rounds == 2 and "could not break it (round 2)" in r.reason
    assert r.units[0]["issues"] == ["add(0, 3) is special-cased"]
    assert (repo / "calc.py").read_text() == GOOD


async def test_teamwork_builds_milestones_in_order_and_stops_on_a_failed_check(afs, repo):
    plan = json.dumps({"milestones": [{"name": "fix", "goal": "add works"},
                                      {"name": "docs", "goal": "docs.md exists"}]})
    author = NativeBackend(ScriptedRouter([
        write("calc.py", GOOD), reply("milestone 1 built"),
        write("docs.md", "# calc\n"), reply("milestone 2 built"),
    ]))
    verify = f"{sys.executable} -c \"from calc import add; assert add(2, 3) == 5\""
    t = team(afs, repo, [
        [reply(plan)],
        [reply(json.dumps({"verdict": "approve", "issues": []}))],
        [reply(json.dumps({"verdict": "approve", "issues": []}))],
    ])
    s = Session(afs, Workspace(repo, sandbox="none"), author, permissions=Permissions("auto"),
                learning=False)
    async with s:
        r = await t.teamwork(s, "fix add and document it", "critic", verify_cmd=verify)
    assert [m["name"] for m in r.units] == ["fix", "docs"] and r.passed is True
    assert "2 of 2 milestone(s) built; check passed" in r.reason

    # a milestone that fails its check stops the run
    author2 = NativeBackend(ScriptedRouter([write("notes.txt", "x"), reply("built")]))
    t2 = team(afs, repo, [[reply(plan)], [reply(json.dumps({"verdict": "approve"}))]])
    s2 = Session(afs, Workspace(repo, sandbox="none"), author2,
                 permissions=Permissions("auto"), learning=False)
    async with s2:
        r2 = await t2.teamwork(s2, "x", "critic", verify_cmd="false")
    assert len(r2.units) == 1 and r2.passed is False and "FAILED at fix" in r2.reason


async def test_swarm_attributes_duplicate_models_and_rejects_out_of_scope_patch(afs, repo):
    events = []
    split = json.dumps({"units": [
        {"name": "lead", "brief": "fix", "files": ["calc.py"]},
        {"name": "lead", "brief": "docs", "files": ["docs.md"]}]})
    t = team(afs, repo, [[reply(split)], [write("calc.py", GOOD), reply("done")],
                         [write("other.md", "wrong file"), reply("done")]], events)
    result = await t.swarm("do both", ["a", "a"])
    assert [u["landed"] for u in result.units] == [True, False]
    assert "Outside assignment" in result.units[1]["note"]
    assert not (repo / "other.md").exists()
    states = [ev.data for _, ev in events if ev.type == "agent_status"]
    assert {s["run"] for s in states} == {result.run_id}
    assert [s["slot"] for s in states if s.get("phase") == "running"] == ["worker-1", "worker-2"]
    assert states[-2]["phase"] == "skipped"
    assert states[-1]["phase"] == "incomplete"


async def test_swarm_stop_finishes_lifecycle(afs, repo, monkeypatch):
    import asyncio
    import pytest
    events = []
    t = team(afs, repo, [[reply("no split")]], events)
    started = asyncio.Event()

    async def block(*args):
        started.set()
        await asyncio.Future()

    monkeypatch.setattr(t, "_implement", block)
    task = asyncio.create_task(t.swarm("do work", ["a"]))
    await asyncio.wait_for(started.wait(), timeout=10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert events[-1][1].data["phase"] == "stopped"


async def test_unusable_plan_tries_another_selected_model_before_work(afs, repo):
    events = []
    valid = json.dumps({"units": [
        {"name": "fix", "brief": "fix", "files": ["calc.py"]},
        {"name": "docs", "brief": "docs", "files": ["docs.md"]}]})
    t = team(afs, repo, [[reply('{"units":[]}')], [reply(valid)],
                         [write("calc.py", GOOD), reply("done")],
                         [write("docs.md", "docs"), reply("done")]], events)
    r = await t.swarm("fix and document", ["a", "b"], verify_cmd=VERIFY)
    assert r.passed is True
    assert [ev.data["agent"] for _, ev in events if ev.data.get("phase") == "planning"] == ["a", "b"]
    assert [u["agent"] for u in r.units] == ["a", "b"]


async def test_swarm_does_not_launch_repair_when_no_tests_ran(afs, repo):
    from tests._test_command import python_command

    split = json.dumps({"units": [{"name": "fix", "brief": "fix add", "files": ["calc.py"]}]})
    t = team(afs, repo, [[reply(split)], [write("calc.py", GOOD), reply("done")]])
    command = f'{python_command()} -c "print(\'1 skipped in 0.01s\')"'
    result = await t.swarm("fix add", ["a"], verify_cmd=command)
    assert result.passed is False and "no tests" in result.reason.lower()
    assert result.rounds == 1
