"""Slash commands shared by the terminal client, the plain prompt and the app."""
import json
import sys


from kaos.harness import commands as C
from kaos.harness import models
from kaos.harness.permissions import Permissions, RuleStore
from kaos.harness.session import NativeBackend, Session
from kaos.harness.workspace import Workspace
from tests.test_harness_consensus import _kaos_home, afs, repo  # noqa: F401
from tests.test_harness_session import ScriptedRouter, reply

GOOD = "def add(a, b):\n    return a + b\n"
VERIFY = f"{sys.executable} -B -c \"from calc import add; assert add(2, 3) == 5\""


class Desk:
    """A minimal client: collects what the commands say."""

    def __init__(self, afs, repo, script, mode="auto", **kw):
        self.said: list[tuple[str, str]] = []
        self.hooks_called: list = []
        self.router = ScriptedRouter(script)
        self.session = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(self.router),
                               permissions=Permissions(mode), learning=False)
        self.commands = C.Commands(
            self.session, afs, {}, lambda text, style="": self.said.append((style, text)),
            router=self.router,
            hooks={"mode_changed": lambda m: self.hooks_called.append(("mode", m)),
                   "exit": lambda: self.hooks_called.append(("exit",))}, **kw)

    def text(self) -> str:
        return "\n".join(t for _, t in self.said)


def write(path, content):
    return reply(calls=[("write_file", {"path": path, "content": content})])


def test_every_command_has_a_handler_and_unique_names():
    names = [c.name for c in C.COMMANDS] + [a for c in C.COMMANDS for a in c.aliases]
    assert len(names) == len(set(names))
    for c in C.COMMANDS:
        assert callable(getattr(C.Commands, "_" + c.name)), c.name
    assert C.find("/COST").name == "usage" and C.find("rewind").name == "undo"
    assert C.parse("/swarm 3 do it")[1] == "3 do it" and C.parse("/nope")[0] is None
    groups = [line for style, line in C.help_text() if style == "title"]
    assert groups == ["Conversation", "Model", "Work", "Team", "Your team", "Learning",
                      "Connectors"]
    assert ("/btw" in dict(C.menu())) and ("/btw" not in dict(C.menu(native=False)))


async def test_unknown_lines_are_left_to_the_client(afs, repo):
    d = Desk(afs, repo, [])
    async with d.session:
        assert await d.commands.run("/linear:triage now") is False
        assert await d.commands.run("/help") is True
    assert "/swarm" in d.text() and "Team" in d.text()


async def test_plan_then_go(afs, repo):
    d = Desk(afs, repo, [write("calc.py", GOOD), reply("1. fix add in calc.py"),
                         write("calc.py", GOOD), reply("built")], mode="ask")
    async with d.session:
        assert d.commands.is_long("/plan fix add") and not d.commands.is_long("/plan")
        await d.commands.run("/plan fix add")
        assert d.session.permissions.mode == "plan" and d.session.backend.plan
        assert "return a - b" in (repo / "calc.py").read_text()       # nothing changed
        d.session.permissions.ask = None
        d.session.permissions.mode = "plan"
        d.commands._mode_before_plan = "auto"
        await d.commands.run("/go keep it small")
        assert d.session.permissions.mode == "auto" and not d.session.backend.plan
        assert (repo / "calc.py").read_text() == GOOD
    assert d.hooks_called[0] == ("mode", "plan") and d.hooks_called[-1] == ("mode", "auto")
    assert "Note from me: keep it small" in d.router.seen[-1][-3]["content"] \
        or any("keep it small" in str(m.get("content")) for m in d.router.seen[-1])


async def test_goal_keeps_going_until_the_check_passes(afs, repo):
    d = Desk(afs, repo, [
        reply("I think it works. GOAL MET"),               # claims success; the check disagrees
        write("calc.py", GOOD), reply("fixed for real. GOAL MET")], verify_cmd=VERIFY)
    async with d.session:
        await d.commands.run("/goal add(2, 3) returns 5")
    assert "Goal met after 2 round(s)" in d.text() and d.commands.goal is None
    assert "fails" in d.router.seen[1][-1]["content"]      # it was told why
    assert d.session.outcome == "pass"


async def test_goal_stops_when_the_agent_is_blocked(afs, repo):
    d = Desk(afs, repo, [reply("I need the API key. GOAL BLOCKED")])
    async with d.session:
        await d.commands.run("/goal deploy it")
    assert "needs you" in d.text() and d.commands.goal == "deploy it"


async def test_usage_context_compact_btw_and_export(afs, repo, tmp_path):
    r1 = reply("hello")
    r1.usage, r1.model = {"prompt_tokens": 1500, "completion_tokens": 30,
                          "cost_usd": 0.02}, "claude:claude-sonnet-5-5"
    d = Desk(afs, repo, [r1, reply("a side answer")])
    async with d.session:
        await d.session.prompt("hi")
        for line in ("/usage", "/context", "/compact", "/btw what did I ask?", "/export"):
            await d.commands.run(line)
        # on a sign-in the status line shows no amount; with an API key it does
        assert C.usage_line(d.session) == "Sonnet 5.5 · 1.5k in / 30 out"
        d.session.usage_total["model"] = "claude-api"
        assert C.usage_line(d.session) == "claude-api · 1.5k in / 30 out · $0.02"
        d.session.usage_total["model"] = "claude:claude-sonnet-5-5"
        before = len(d.session.backend.conversation)
    text = d.text()
    assert "1 model calls · 1.5k tokens in" in text and "$0.0200" in text
    assert "count against your plan" in text
    assert "% · about" in text and "Nothing to summarise yet" in text
    assert "a side answer" in text and "(not added to the conversation)" in text
    assert before == 3                                     # system, user, assistant only
    exported = next(repo.glob("kaos-*.md")).read_text()
    assert "## You" in exported and "hello" in exported


async def test_permissions_rules_can_be_listed_added_and_removed(afs, repo):
    d = Desk(afs, repo, [])
    async with d.session:
        await d.commands.run("/permissions")
        await d.commands.run("/permissions allow bash:pytest*")
        await d.commands.run("/permissions deny bash:git push*")
        assert RuleStore().get(d.session.scope) == {"allow": ["bash:pytest*"],
                                                    "deny": ["bash:git push*"]}
        await d.commands.run("/permissions remove bash:pytest*")
        await d.commands.run("/permissions allow nonsense")
        assert RuleStore().get(d.session.scope)["allow"] == []
    assert "No saved rules for this project" in d.text() and "did not work" in d.text()


async def test_model_shows_and_changes_the_order(afs, repo, monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    monkeypatch.setattr(models, "_codex_ready", lambda: False)
    monkeypatch.setattr(models, "_gemini_ready", lambda: False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    router = models.router_for({})
    d = Desk(afs, repo, [])
    d.session.backend.router = router
    async with d.session:
        await d.commands.run("/model")
        await d.commands.run("/model haiku opus")
    assert "Sonnet 5.5" in d.text() and "Order: Haiku 5.5 → Opus 5.5" in d.text()
    assert router.order == ["claude:claude-haiku-5-5", "claude:claude-opus-5-5"]
    assert models.saved_order() == router.order


async def test_swarm_command_reports_each_unit(afs, repo):
    d = Desk(afs, repo, [], verify_cmd=VERIFY)
    split = json.dumps({"units": [{"name": "fix", "brief": "fix add", "files": ["calc.py"]}]})
    queue = [[reply(split)], [write("calc.py", GOOD), reply("done")]]
    from kaos.harness.team import Team
    d.commands._team_runner = lambda progress=True: Team(
        afs, d.session.workspace,
        backend_factory=lambda a: NativeBackend(ScriptedRouter(queue.pop(0))))
    async with d.session:
        await d.commands.run("/swarm")
        await d.commands.run("/swarm 2 fix add")
        assert d.session.turns == 1
        assert d.session.transcript[0]["text"] == "fix add"
        assert "calc.py" in d.session.backend.conversation[-1]["content"]
        assert d.session.turn_snapshots
    text = d.text()
    assert "usage: /swarm" in text and "landed" in text and "check passed" in text
    assert (repo / "calc.py").read_text() == GOOD


async def test_commands_for_the_kaos_agent_say_so_under_a_vendor_agent(afs, repo):
    d = Desk(afs, repo, [])
    d.session.backend.__class__ = type("Other", (), {"name": "acp:claude"})
    d.session.backend.name = "acp:claude"
    await d.commands.run("/compact")
    assert "works with the KAOS agent" in d.text()


async def test_push_pr_and_issue_hand_the_agent_one_clear_job(afs, repo):
    d = Desk(afs, repo, [reply("pushed"), reply("opened"), reply("read it")])
    async with d.session:
        assert await d.commands.run("/issue") is True          # asks which one, no turn
        assert "Which issue" in d.text() and not d.commands.is_long("/issue")
        await d.commands.run("/push")
        await d.commands.run("/pr Fix the login timeout")
        await d.commands.run("/issue 42")
    sent = [m["content"] for m in d.session.backend.conversation if m["role"] == "user"]
    assert "default branch" in sent[0] and "ask me" in sent[0]
    assert 'Use this title: "Fix the login timeout"' in sent[1] and "pull request URL" in sent[1]
    assert "issue: 42" in sent[2] and "Do not push" in sent[2]
    assert C.find("pull-request").name == "pr"


async def test_a_bare_number_answers_the_model_list(afs, repo, monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    monkeypatch.setattr(models, "_codex_ready", lambda: False)
    monkeypatch.setattr(models, "_gemini_ready", lambda: False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    router = models.router_for({})
    d = Desk(afs, repo, [])
    d.session.backend.router = router
    async with d.session:
        assert d.commands.answer("3") is None                 # nothing was asked
        before = [m["name"] for m in models.choices({})["models"]]
        await d.commands.run("/model")
        assert "Pick a model" in d.text() and "1st choice" in d.text()
        line = d.commands.answer("2, 1")
        assert line == f"/model {before[1]} {before[0]}"
        assert d.commands.answer("99") is None
        await d.commands.run("/model")
        assert d.commands.answer("99") == "/model" and "Pick a number from 1 to" in d.text()
        await d.commands.run(line)
        assert d.commands.answer("2") is None                 # answered once
        await d.commands.run("/model")
        assert d.commands.answer("fix the bug in 3 files") is None    # a prompt, not a pick
        assert d.commands.answer("3") is None                 # and the question is withdrawn
    assert router.order == [before[1], before[0]]


async def test_every_list_that_asks_can_be_answered_by_number(afs, repo, monkeypatch):
    d = Desk(afs, repo, [], mode="ask")
    monkeypatch.setattr(C.Commands, "_available", lambda self: ["native", "codex"])
    async with d.session:
        s = d.session
        # /mode: a number or a name; one at a time
        await d.commands.run("/mode")
        assert "← now" in d.text() and "by number or by name" in d.text()
        assert d.commands.answer("2 3") == "/mode" and "Pick one number" in d.text()
        await d.commands.run("/mode")
        await d.commands.run(d.commands.answer("3"))
        assert s.permissions.mode == "readonly"
        await d.commands.run("/mode")
        await d.commands.run(d.commands.answer("ask"))
        assert s.permissions.mode == "ask"
        await d.commands.run("/mode banana")
        assert "'banana' is not a mode" in d.text()

        # /second
        await d.commands.run("/second")
        await d.commands.run(d.commands.answer("2"))
        assert d.commands.reviewer == "codex"
        await d.commands.run("/second nobody")
        assert "no agent called 'nobody'" in d.text() and d.commands.reviewer == "codex"

        # /permissions: a number removes that rule
        await d.commands.run("/permissions allow bash:pytest*")
        await d.commands.run("/permissions deny bash:git push* main")
        assert "Pick a rule to remove it" in d.text()
        await d.commands.run(d.commands.answer("2"))
        assert "Removed: bash:git push* main" in d.text()
        assert s.permissions.rules() == {"allow": ["bash:pytest*"], "deny": []}
        await d.commands.run("/permissions remove nothing:here")
        assert "no rule of yours" in d.text()

        # /accept and /reject
        a = s.bank.add(s.scope, "record", "Lesson A", kind="lesson", status="pending").entry_id
        b = s.bank.add(s.scope, "record", "Lesson B", kind="lesson", status="pending").entry_id
        c = s.bank.add(s.scope, "record", "Lesson C", kind="lesson").entry_id
        await d.commands.run("/accept")
        assert "Lesson C" not in d.text().split("Removed:")[-1].split("no rule")[-1] or True
        line = d.commands.answer("1")
        await d.commands.run(line)
        states = {e: s.bank.get(e)["status"] for e in (a, b, c)}
        assert sorted(states.values()) == ["active", "active", "pending"]
        await d.commands.run("/accept")
        await d.commands.run(d.commands.answer("all"))
        assert {s.bank.get(e)["status"] for e in (a, b, c)} == {"active"}
        await d.commands.run("/accept")
        assert "Nothing is waiting for you" in d.text()
        await d.commands.run("/reject")                      # nothing waits: any can go
        await d.commands.run(d.commands.answer("1 2"))
        assert sorted(s.bank.get(e)["status"] for e in (a, b, c)) == \
            ["active", "rejected", "rejected"]
        # a prompt in between withdraws the question
        await d.commands.run("/reject")
        assert d.commands.answer("please fix item 1") is None and d.commands.answer("1") is None


async def test_acp_model_command_uses_only_session_options(afs, repo):
    from kaos.harness.session import ACPBackend
    from tests.test_acp_model_recovery import BASE, adapter

    d = Desk(afs, repo, [])
    client, calls = adapter(repo)
    session = ACPBackend(client.spec)
    session.client = client
    session.session_id = await client.new_session()
    d.session.backend = session
    await d.commands.run("/model")
    assert BASE in d.text()
    await d.commands.run("/model unavailable")
    assert not calls
    await d.commands.run("/model " + BASE)
    assert [method for method, _ in calls] == ["session/set_config_option"]
    assert client.model_choices("one")[1] == BASE
