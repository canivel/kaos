"""What done means and the real limits, told to the model as facts.

Second pass over the sources (2026-12-10): KAOS settled a check command and
showed it to the person only, and hid the step limit. A model cannot plan
around a limit it cannot see.
"""

from __future__ import annotations

import subprocess

import pytest

from kaos.harness import autopilot
from kaos.harness.session import NativeBackend, Permissions, Session
from kaos.harness.workspace import Workspace
from tests.test_harness_session import ScriptedRouter, reply


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    for args in (["init", "-q"], ["config", "user.email", "t@example.com"],
                 ["config", "user.name", "T"]):
        subprocess.run(["git", *args], cwd=root, check=True)
    (root / "a.txt").write_text("one\n")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=root, check=True)
    return root


@pytest.fixture
def afs(tmp_path):
    from kaos import Kaos
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    k.close()


def first_user_message(router) -> str:
    return [m["content"] for m in router.seen[0] if m["role"] == "user"][0]


async def test_a_conversation_is_told_how_work_is_checked_and_its_limits(afs, repo):
    router = ScriptedRouter([reply("ok"), reply("ok")])
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router, max_iterations=40),
                permissions=Permissions("auto"), learning=False, remote=True,
                budget={"conversation": {"calls": 30}},
                config={"harness": {"verify": "uv run python -m pytest -q"}})
    async with s:
        await s.prompt("add a test")
        await s.prompt("and another")
    first = first_user_message(router)
    assert first.endswith("add a test") and first.startswith("<kaos_project>")
    assert "Done here means this passes: `uv run python -m pytest -q`." in first
    assert "KAOS runs it" not in first                       # learning is off here
    assert "One turn can take up to 40 tool steps" in first
    assert "Budget: 30 calls of 30 calls left in this conversation" in first
    assert "a ceiling the person set, not a target" in first
    # once, with the first prompt; the journal keeps what was said
    later = [m["content"] for m in router.seen[1] if m["role"] == "user"]
    assert later[-1] == "and another" and sum("<kaos_project>" in m for m in later) == 1
    row = afs.conn.execute("SELECT COUNT(*) FROM events WHERE agent_id = ? AND event_type = "
                           "'project_facts'", (s.agent_id,)).fetchone()
    assert row[0] == 1


async def test_the_check_a_project_settled_reaches_the_model_and_nothing_is_invented(afs, repo):
    # nothing known, no ceiling: only the step limit is a fact
    router = ScriptedRouter([reply("ok")])
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router),
                permissions=Permissions("auto"), remote=True)
    async with s:
        await s.prompt("hello")
    first = first_user_message(router)
    assert "Done here means" not in first and "Budget" not in first
    assert "One turn can take up to 60 tool steps" in first
    # the command a person confirmed for the project (never one from agent output)
    autopilot.set_project_verify(s.scope, "make test", source="person")
    router = ScriptedRouter([reply("ok")])
    s2 = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router),
                 permissions=Permissions("auto"), remote=True)
    async with s2:
        await s2.prompt("hello")
    assert "Done here means this passes: `make test`. KAOS runs it when the conversation " \
           "ends." in first_user_message(router)


async def test_runs_nobody_is_in_get_no_facts_block(afs, repo):
    """Benchmark arms, credit replays, reviewers and workers are not
    ``remote``: what they are handed does not change."""
    router = ScriptedRouter([reply("ok")])
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router),
                permissions=Permissions("auto"), learning=False,
                config={"harness": {"verify": "make test"}})
    async with s:
        await s.prompt("hello")
    assert first_user_message(router) == "hello"


async def test_an_unattended_worker_can_report_a_problem(afs, repo):
    router = ScriptedRouter([
        reply("", [("report_problem", {"summary": "The fixtures folder the task names does "
                                                  "not exist in this checkout.",
                                       "kind": "missing_file"})]),
        reply("Carried on.")])
    seen = []
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router),
                permissions=Permissions("readonly"), learning=False, unattended=True,
                on_event=seen.append)
    async with s:
        await s.prompt("run the fixtures")
    row = afs.conn.execute("SELECT payload FROM events WHERE agent_id = ? AND event_type = "
                           "'problem_report'", (s.agent_id,)).fetchone()
    assert "fixtures folder" in row[0] and "missing_file" in row[0]
    assert any(e.type == "info_note" and "reported a problem" in e.data["text"] for e in seen)
    # a conversation a person is in has no such tool: the agent tells the person
    router = ScriptedRouter([reply("ok")])
    attended = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router),
                       permissions=Permissions("auto"), learning=False)
    async with attended:
        await attended.prompt("hi")
        names = [t["function"]["name"] for t in attended.backend.tools.list_tools()]
    assert "report_problem" not in names
