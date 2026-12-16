"""The harness tools on KAOS's own MCP server."""
import json

import pytest

from kaos.harness import mcp_tools
from kaos.harness.bank import MemoryBank
from kaos.harness.permissions import Permissions
from kaos.harness.session import NativeBackend, Session
from kaos.harness.workspace import scope_key
from tests.test_harness_session import ScriptedRouter, _kaos_home, afs, repo, reply, ws  # noqa: F401


def call(afs, name, **args):
    return json.loads(mcp_tools.dispatch(afs, name, args))


def test_tools_are_declared_plainly():
    assert {t["name"] for t in mcp_tools.TOOLS} == mcp_tools.NAMES
    assert all(t["name"].startswith("harness_") and t["description"]
               and t["input_schema"]["type"] == "object" for t in mcp_tools.TOOLS)


def test_a_proposed_lesson_is_pending_until_a_person_accepts(afs, repo):
    bank = MemoryBank(afs._get_conn)
    bank.add(scope_key(str(repo)), "record", "Run make gen before the tests", kind="lesson")
    out = call(afs, "harness_lesson_propose", cwd=str(repo),
               text="The API tests need the local database started first")
    assert out["stored"] and out["status"] == "pending" and "accept" in out["note"]
    active = call(afs, "harness_lessons", cwd=str(repo))["entries"]
    assert [e["text"] for e in active] == ["Run make gen before the tests"]
    pending = call(afs, "harness_lessons", cwd=str(repo), status="pending")["entries"]
    assert pending[0]["text"].startswith("The API tests need") and pending[0]["status"] == "pending"
    # what a conversation is handed does not include it
    assert "local database" not in bank.render(scope_key(str(repo)))
    with pytest.raises(ValueError, match="too short"):
        call(afs, "harness_lesson_propose", cwd=str(repo), text="short")


async def test_sessions_and_a_transcript_can_be_read(afs, repo):
    s = Session(afs, ws(repo), NativeBackend(ScriptedRouter([reply("All done.")])),
                permissions=Permissions("auto"), learning=False)
    async with s:
        await s.prompt("tidy the readme")
    listed = call(afs, "harness_sessions", cwd=str(repo))
    assert listed["sessions"][0]["id"] == s.agent_id[-8:] and listed["sessions"][0]["turns"] == 1
    shown = call(afs, "harness_session_show", session_id=s.agent_id[-8:])
    assert [t["text"] for t in shown["turns"]] == ["tidy the readme", "All done."]
    with pytest.raises(ValueError, match="no such session"):
        call(afs, "harness_session_show", session_id="zzzz")


def test_models_connectors_and_commands_are_read_only_views(afs, repo, monkeypatch):
    from kaos.harness import models
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    monkeypatch.setattr(models, "_codex_ready", lambda: False)
    monkeypatch.setattr(models, "_gemini_ready", lambda: False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    m = call(afs, "harness_models")
    assert m["order"] == ["claude:claude-sonnet-5-5"] and not m["chosen_by_a_person"]
    assert call(afs, "harness_connectors", cwd=str(repo)) == {"connectors": []}
    names = {c["name"] for c in call(afs, "harness_commands")["commands"]}
    assert {"/swarm", "/plan", "/goal"} <= names
    with pytest.raises(ValueError, match="unknown harness tool"):
        mcp_tools.dispatch(afs, "harness_set_order", {})


def test_task_preview_is_read_only_and_matches_cli(afs, repo):
    from click.testing import CliRunner
    from kaos.cli.harness import lessons
    scope = scope_key(str(repo))
    bank = MemoryBank(afs._get_conn)
    for name in ("authentication", "database"):
        bank.add(scope, "record", name + " convention", kind="lesson", session_id="s")
    db = afs.conn.execute("pragma database_list").fetchone()[2]
    before = bank.entries(scope)
    result = call(afs, "harness_lessons", cwd=str(repo), preview_task="Fix login")
    assert [e["text"] for e in result["entries"]] == ["authentication convention"]
    cli = CliRunner().invoke(lessons, ["--db", db, "--cwd", str(repo), "preview", "Fix login"])
    assert cli.exit_code == 0, cli.exception
    assert json.loads(cli.output) == result
    assert bank.entries(scope) == before


def test_lessons_show_unmeasured_and_neutral_credit_separately(afs, repo):
    bank = MemoryBank(afs._get_conn)
    item = bank.add(scope_key(str(repo)), "record", "Keep image metadata intact", kind="lesson")
    [entry] = call(afs, "harness_lessons", cwd=str(repo))["entries"]
    assert entry["credit"] is None and entry["credit_n"] == 0
    bank.record_credit(item.entry_id, 0)
    [entry] = call(afs, "harness_lessons", cwd=str(repo))["entries"]
    assert entry["credit"] == 0 and entry["credit_n"] == 1


def test_cli_shows_inconclusive_evaluations_without_scoring(afs, repo, monkeypatch):
    from click.testing import CliRunner
    from kaos.cli.harness import lessons
    from kaos.harness import learning

    async def no_result(*args, **kwargs):
        return {"trials": 0, "delta": None, "skipped": 1}

    monkeypatch.setattr(learning, "measure_credit", no_result)
    db = afs.conn.execute("pragma database_list").fetchone()[2]
    bank = MemoryBank(afs._get_conn)
    item = bank.add(scope_key(str(repo)), "record", "Keep image metadata intact", kind="lesson")
    options = ["--db", db, "--cwd", str(repo)]
    runner = CliRunner()
    show = runner.invoke(lessons, [*options, "show", item.entry_id])
    assert show.exit_code == 0 and "unmeasured" in show.output
    action = [*options, "credit", item.entry_id, "--agent", "fake", "--task", "Resize",
              "--verify", "score"]
    result = runner.invoke(lessons, action)
    assert result.exit_code == 0 and "Inconclusive" in result.output
    assert runner.invoke(lessons, [*action, "--trials", "0"]).exit_code == 2
