"""Usage accounting per agent and the budgets a person sets."""
import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from kaos.harness import budget as B
from kaos.harness import commands as C
from kaos.harness.permissions import Permissions
from kaos.harness.session import ACPBackend, NativeBackend, Session
from kaos.harness.workspace import Workspace
from tests.test_harness_consensus import _kaos_home, afs, repo, spec  # noqa: F401
from tests.test_harness_session import ScriptedRouter, reply


def call(text="", calls=(), model="m1", cost=None, tokens=(100, 20)):
    """One model reply that reports its tokens (and a cost, when given)."""
    r = reply(text, calls)
    r.usage = {"prompt_tokens": tokens[0], "completion_tokens": tokens[1],
               "total_tokens": sum(tokens)}
    if cost is not None:
        r.usage["cost_usd"] = cost
    r.model = model
    return r


def write(path, content="x\n"):
    return call(calls=[("write_file", {"path": path, "content": content})])


def session(afs, repo, script, budget=None, events=None, **kw):
    router = ScriptedRouter(script)
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router),
                permissions=Permissions("auto"), learning=False, budget=budget,
                on_event=events.append if events is not None else None, **kw)
    return s, router


def cmds(afs, s, router, said):
    return C.Commands(s, afs, {}, lambda text, style="": said.append(text), router=router)


def usage_events(afs):
    return [(r[0], json.loads(r[1])) for r in afs.conn.execute(
        "SELECT agent_id, payload FROM events WHERE event_type = 'model_usage' "
        "ORDER BY event_id").fetchall()]


# ── amounts ──────────────────────────────────────────────────────────


def test_amounts_are_read_the_way_a_person_types_them():
    assert B.parse("2m") == {"tokens": 2_000_000}
    assert B.parse("500k") == {"tokens": 500_000}
    assert B.parse("1.5M") == {"tokens": 1_500_000}
    assert B.parse("2_000_000") == {"tokens": 2_000_000}
    assert B.parse("$5") == {"usd": 5.0} and B.parse("$0.50") == {"usd": 0.5}
    assert B.parse("40 calls") == {"calls": 40} and B.parse("1 call") == {"calls": 1}
    assert B.parse("2m $5, 40 calls") == {"tokens": 2_000_000, "usd": 5.0, "calls": 40}
    assert B.parse("300k tokens") == {"tokens": 300_000}
    assert B.parse("off") is None and B.parse(" OFF ") is None
    for bad in ("", "lots", "-5", "0", "$", "2x", "$-1", "m"):
        with pytest.raises(B.BudgetError):
            B.parse(bad)
    assert B.fmt_amount("tokens", 2_000_000) == "2m" and B.fmt_amount("usd", 5) == "$5"
    assert B.fmt_amount("tokens", 1_500) == "1.5k" and B.fmt_amount("calls", 40) == "40 calls"
    assert B.parse(B.fmt_amount("tokens", 4_000_000)) == {"tokens": 4_000_000}


def test_kaos_yaml_budget_and_the_flag():
    cfg = {"harness": {"budget": {"conversation": {"tokens": 2_000_000}, "day": {"usd": 20}}}}
    assert B.from_config(cfg) == {"conversation": {"tokens": 2_000_000},
                                  "day": {"usd": 20.0}, "explicit": False}
    flagged = B.from_config(cfg, "$5")
    assert flagged["conversation"] == {"usd": 5.0} and flagged["explicit"] is True
    assert flagged["day"] == {"usd": 20.0}            # the flag is for the conversation
    assert B.from_config(cfg, "off")["conversation"] is None
    assert B.from_config({}) == {"conversation": None, "day": None, "explicit": False}
    assert B.from_config({"harness": {"budget": {"conversation": "500k", "day": 3_000_000}}}) \
        == {"conversation": {"tokens": 500_000}, "day": {"tokens": 3_000_000},
            "explicit": False}
    with pytest.raises(B.BudgetError):
        B.from_config({"harness": {"budget": {"day": {"minutes": 5}}}})


# ── accounting ───────────────────────────────────────────────────────


async def test_every_call_is_journaled_and_a_sub_agent_rolls_up_to_its_conversation(afs, repo):
    s, router = session(afs, repo, [
        call(calls=[("task", {"description": "find add", "prompt": "where is add defined?"})]),
        call("calc.py line 1", tokens=(50, 5)),           # the sub-agent's call
        call("it is in calc.py")])
    async with s:
        r = await s.prompt("where is add?")
    assert r.stop_reason == "end_turn" and not router.replies
    events = usage_events(afs)
    assert len(events) == 3
    child = [(a, p) for a, p in events if a != s.agent_id]
    assert len(child) == 1 and child[0][1]["root"] == s.agent_id
    assert child[0][1]["tokens"] == 55 and child[0][1]["model"] == "m1"
    assert all("root" not in p for a, p in events if a == s.agent_id)
    used = B.usage_of(afs, s.agent_id)
    assert used["own"]["calls"] == 2 and used["own"]["tokens"] == 240
    assert used["started"]["calls"] == 1 and used["started"]["tokens"] == 55
    assert used["total"]["calls"] == 3 and used["total"]["tokens"] == 295
    assert used["total"]["agents"] == 2 and used["total"]["usd"] is None
    listing = B.usage_by_agent(afs)
    assert listing[s.agent_id]["calls"] == 3              # the conversation, rolled up
    assert listing[child[0][0]]["calls"] == 1             # the sub-agent, its own
    assert s.ledger.spent["calls"] == 3


async def test_team_workers_are_counted_under_the_conversation_and_draw_from_its_budget(
        afs, repo):
    from kaos.harness.team import Team
    said: list[str] = []
    s, router = session(afs, repo, [call("never asked")],
                        budget={"conversation": {"calls": 2}, "day": None})
    split = json.dumps({"units": [{"name": "fix", "brief": "fix add", "files": ["calc.py"]}]})
    worker = ScriptedRouter([write("calc.py"), call("done")])
    queue = [ScriptedRouter([call(split)]), worker]
    c = cmds(afs, s, router, said)
    c._team_runner = lambda progress=True: Team(
        afs, s.workspace, backend_factory=lambda a: NativeBackend(queue.pop(0)))
    async with s:
        await c.run("/swarm 2 fix add")
        # lead (1 call) + worker (1 call): the ceiling of 2 is reached, so the
        # worker stopped before its second call
        assert len(worker.replies) == 1
        used = B.usage_of(afs, s.agent_id)
        assert used["own"]["calls"] == 0 and used["started"]["calls"] == 2
        assert used["started"]["agents"] == 2
        assert all(p["root"] == s.agent_id for _, p in usage_events(afs))
        assert any("Stopped before the next model call" in t and "/budget" in t for t in said)
        r = await s.prompt("carry on")
        assert r.stop_reason == "budget" and len(router.replies) == 1   # no call was made


async def test_a_sign_in_model_counts_tokens_and_calls_but_never_dollars(afs, repo):
    s, _ = session(afs, repo, [call("a", model="claude:claude-sonnet-5-5", cost=0.4),
                               call("b", model="claude-api", cost=0.25)],
                   budget={"conversation": {"usd": 1}, "day": None})
    async with s:
        await s.prompt("one")
        await s.prompt("two")
    plan, billed = [p for _, p in usage_events(afs)]
    assert plan["plan"] == 1 and "cost" not in plan and plan["list_usd"] == 0.4
    assert billed["cost"] == 0.25 and "plan" not in billed
    total = B.usage_of(afs, s.agent_id)["total"]
    assert total["usd"] == 0.25 and total["plan_calls"] == 1 and total["calls"] == 2
    assert "$0.25" in B.fmt_usage(total)
    only_plan = B._sum(afs.conn, " AND json_extract(e.payload,'$.plan') = 1")
    assert only_plan["usd"] is None and "$" not in B.fmt_usage(only_plan)
    assert "sign-in" in s.ledger.dollar_note("claude:claude-sonnet-5-5")
    assert s.ledger.dollar_note("claude-api") == ""


# ── budgets ──────────────────────────────────────────────────────────


async def test_warning_at_80_stop_at_100_before_the_next_call_and_raising_continues(
        afs, repo):
    events: list = []
    said: list[str] = []
    script = [write(f"f{i}.txt") for i in range(5)] + [call("never reached")]
    s, router = session(afs, repo, script + [call("after the raise")],
                        budget={"conversation": {"tokens": 500}, "day": None}, events=events)
    c = cmds(afs, s, router, said)
    async with s:
        r = await s.prompt("write five files")
        # 5 calls of 120 tokens: 480 is 96% (one warning), 600 is over
        assert r.stop_reason == "budget"
        assert len(router.seen) == 5 and len(router.replies) == 2
        notes = [e for e in events if e.type == "budget"]
        assert [e.data["level"] for e in notes] == ["warn", "stop"]
        assert "480 of 500 tokens" in notes[0].data["text"] and "96%" in notes[0].data["text"]
        stop = notes[1].data["text"]
        assert "Stopped before the next model call" in stop
        assert "/budget 1k" in stop and "/budget off" in stop and "Nothing is lost" in stop
        assert stop in r.text
        # the tool call the model asked for last was run, not cut off
        assert (repo / "f4.txt").exists()
        convo = s.backend.conversation
        assert convo[-1]["role"] == "tool"
        asked = {tc["id"] for m in convo for tc in m.get("tool_calls") or []}
        assert len([m for m in convo if m.get("role") == "tool"]) == 5 and asked
        # still usable: the same ceiling stops again without a model call ...
        again = await s.prompt("continue")
        assert again.stop_reason == "budget" and len(router.seen) == 5
        # ... /usage and /budget work, and raising it lets the turn run
        await c.run("/budget")
        await c.run("/usage")
        assert any("budget (this conversation): 600 of 500 tokens" in t for t in said)
        await c.run("/budget nonsense")
        assert any("could not read 'nonsense'" in t for t in said)
        assert s.ledger.conversation == {"tokens": 500}
        await c.run("/budget 2k")
        assert s.ledger.conversation == {"tokens": 2000}
        assert B.stored(afs, s.agent_id) == (True, {"tokens": 2000})
        done = await s.prompt("continue")
        assert done.stop_reason == "end_turn" and done.text == "never reached"
        await c.run("/budget off")
        assert s.ledger.conversation is None and not s.ledger.limited
        assert (await s.prompt("more")).text == "after the raise"
    kinds = [r[0] for r in afs.conn.execute(
        "SELECT event_type FROM events WHERE event_type LIKE 'budget_%' ORDER BY event_id")]
    assert kinds.count("budget_warn") == 1 and kinds.count("budget_stop") == 2
    assert kinds.count("budget_set") == 3                 # at the start, 2k, off


async def test_a_resumed_conversation_keeps_the_ceiling_the_person_last_set(afs, repo):
    cfg = B.from_config({"harness": {"budget": {"conversation": "1k"}}})
    s, router = session(afs, repo, [call("hi")], budget=cfg)
    async with s:
        await s.prompt("hello")
        await cmds(afs, s, router, []).run("/budget 5k")
    again, _ = session(afs, repo, [call("back")], budget=dict(cfg), session_id=s.agent_id)
    async with again:
        assert again.ledger.conversation == {"tokens": 5000}
        assert again.ledger.spent["calls"] == 1           # what it used before counts
    flagged, _ = session(afs, repo, [], budget=B.from_config({}, "9k"), session_id=s.agent_id)
    async with flagged:
        assert flagged.ledger.conversation == {"tokens": 9000}


async def test_day_ceiling_counts_every_conversation_and_starts_again_the_next_day(afs, repo):
    day = {"conversation": None, "day": {"calls": 2}, "explicit": False}
    first, _ = session(afs, repo, [call("one"), call("two")], budget=dict(day))
    async with first:
        await first.prompt("a")
        await first.prompt("b")
    second, router = session(afs, repo, [call("a new day")], budget=dict(day))
    async with second:
        r = await second.prompt("c")
        assert r.stop_reason == "budget" and not router.seen
        assert "Today's conversations have used 2 of 2 model calls" in r.text.replace(
            "today's", "Today's")
        assert "harness.budget.day" in r.text and "/budget day off" in r.text
        second.ledger.clock = lambda: time.time() + 86_400      # tomorrow
        assert second.ledger.gate() is None
        r = await second.prompt("c")
        assert r.stop_reason == "end_turn" and r.text == "a new day"
    assert B.day_reached(afs, {"harness": {"budget": {"day": {"calls": 3}}}}) \
        == "today's budget is used (3 of 3 model calls)"
    assert B.day_reached(afs, {"harness": {"budget": {"day": {"calls": 4}}}}) is None
    assert B.day_reached(afs, {}) is None


async def test_no_budget_changes_nothing(afs, repo):
    events: list = []
    script = [write(f"f{i}.txt", "y" * 50) for i in range(6)] + [call("all six written")]
    s, router = session(afs, repo, script, events=events)
    async with s:
        r = await s.prompt("write six files")
        assert s.ledger.limited is False and s.ledger.gate() is None
    assert r.stop_reason == "end_turn" and r.text == "all six written" and not router.replies
    assert not [e for e in events if e.type == "budget"]
    assert "budget" not in afs.status(s.agent_id)["config"]
    assert not afs.conn.execute(
        "SELECT 1 FROM events WHERE event_type LIKE 'budget_%'").fetchone()
    # a benchmark arm is the same: counted, never limited
    arm, _ = session(afs, repo, [call("ok")], skills=False)
    async with arm:
        assert (await arm.prompt("x")).stop_reason == "end_turn" and not arm.ledger.limited
    assert len(usage_events(afs)) == 8


async def test_an_agent_cannot_raise_or_remove_its_budget(afs, repo):
    script = [
        call("/budget off\n/budget 100m", calls=[
            ("budget", {"amount": "off"}), ("set_budget", {"tokens": 10 ** 9})]),
        call(calls=[("bash", {"command": "echo '/budget off'"})]),
        call("never reached")]
    s, router = session(afs, repo, script,
                        budget={"conversation": {"calls": 2}, "day": None})
    async with s:
        offered = json.dumps(s.backend.tools.list_tools()).lower()
        assert "budget" not in offered                    # no tool for it
        r = await s.prompt("do it")
        assert r.stop_reason == "budget" and len(router.replies) == 1
        assert s.ledger.conversation == {"calls": 2}
        assert B.stored(afs, s.agent_id) == (True, {"calls": 2})
        tools = [m["content"] for m in s.backend.conversation if m.get("role") == "tool"]
        assert tools[0].startswith("Error") and tools[1].startswith("Error")
    # and nothing an MCP client can call changes one
    pytest.importorskip("mcp")
    from kaos.harness.mcp_tools import TOOLS
    from kaos.mcp.server import _builtin_tool_list
    names = [t.name for t in _builtin_tool_list()] + [t["name"] if isinstance(t, dict)
                                                      else t.name for t in TOOLS]
    assert not [n for n in names if "budget" in n]


async def test_a_vendor_agent_is_stopped_between_turns(afs, repo):
    other = B.Ledger(afs, afs.spawn("other"))
    other.record(other.owner, call("x"))
    s = Session(afs, Workspace(repo, sandbox="none"), ACPBackend(spec("a")),
                permissions=Permissions("auto"), learning=False,
                budget={"conversation": None, "day": {"calls": 1}})
    async with s:
        r = await s.prompt("fix add")
    assert r.stop_reason == "budget" and "Stopped before" in r.text


# ── core agents ──────────────────────────────────────────────────────


class StepRouter:
    """``steps`` unfinished turns, then the answer; reports 10 tokens a call."""
    clients = {"m": object()}

    def __init__(self, steps):
        self.steps, self.calls = steps, 0

    async def route(self, agent_id, messages, tools, config):
        self.calls += 1
        done = self.calls > self.steps
        return SimpleNamespace(
            content="the answer" if done else f"thinking {self.calls}", tool_calls=[],
            stop_reason="end_turn" if done else "max_tokens", model="m1",
            usage={"prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10})


def test_a_core_agent_stops_at_its_budget_and_resumes_when_a_person_raises_it(afs):
    from kaos.ccr.runner import ClaudeCodeRunner
    router = StepRouter(steps=3)
    runner = ClaudeCodeRunner(afs, router)
    aid = afs.spawn("worker", config={"budget": {"calls": 2}})
    out = asyncio.run(runner.run_agent(aid, "think hard"))
    assert router.calls == 2 and "Stopped before the next model call" in out
    assert f"kaos budget {aid} 4 calls" in out
    assert afs.status(aid)["status"] == "failed"
    assert afs.status(aid)["config"]["budget"] == {"calls": 2}     # the run did not touch it
    # a child draws from the same budget, and is listed under its parent
    kid = afs.spawn("kid", parent_id=aid)
    assert "Stopped before" in asyncio.run(runner.run_agent(kid, "help")) and router.calls == 2
    B.set_agent_budget(afs, aid, B.parse("10 calls"))
    assert asyncio.run(runner.run_agent(aid, None, resume=True)) == "the answer"
    assert afs.status(aid)["status"] == "completed" and router.calls == 4
    assert asyncio.run(runner.run_agent(kid, "help")) == "the answer"
    used = B.usage_of(afs, aid)
    assert used["own"]["calls"] == 4 and used["started"]["calls"] == 1
    assert used["total"]["tokens"] == 50
    # no budget: counted, never stopped
    free = afs.spawn("free")
    assert asyncio.run(ClaudeCodeRunner(afs, StepRouter(5)).run_agent(free, "go")) \
        == "the answer"
    assert B.usage_of(afs, free)["total"]["calls"] == 6


# ── command line ─────────────────────────────────────────────────────


def test_kaos_usage_ls_spawn_and_budget(tmp_path, monkeypatch):
    from kaos import Kaos
    from kaos.cli.main import cli
    db = str(tmp_path / "k.db")
    monkeypatch.chdir(tmp_path)
    run = CliRunner()
    made = json.loads(run.invoke(cli, ["--json", "spawn", "core", "--db", db,
                                       "--budget", "2m"]).output)
    assert made["budget"] == {"tokens": 2_000_000}
    bad = run.invoke(cli, ["spawn", "x", "--db", db, "--budget", "plenty"])
    assert bad.exit_code != 0 and "could not read 'plenty'" in bad.output
    k = Kaos(db)
    conv = k.spawn("conversation", config={"harness": True, "cwd": "/work/shop"})
    ledger = B.Ledger(k, conv)
    ledger.record(conv, call("a", model="claude:claude-sonnet-5-5", cost=0.4))
    ledger.record(conv, call("b", model="claude-api", cost=0.25, tokens=(1000, 500)))
    worker = k.spawn("worker", config={"harness": True, "cwd": "/work/shop"})
    ledger.record(worker, call("c", model="claude-api", cost=0.05))
    B.Ledger(k, made["agent_id"]).record(made["agent_id"], call("d", model="local"))
    k.close()

    data = json.loads(run.invoke(cli, ["--json", "usage", "--db", db]).output)
    assert data["today"]["calls"] == 4 and data["today"]["usd"] == 0.3
    assert data["period"]["days"] == 7 and data["period"]["tokens"] == 1860
    assert len(data["by_day"]) == 1 and data["by_day"][0]["calls"] == 4
    projects = {p["project"]: p for p in data["by_project"]}
    assert projects["/work/shop"]["calls"] == 3 and projects["(core agents)"]["calls"] == 1
    models = {m["model"]: m for m in data["by_model"]}
    assert models["claude:claude-sonnet-5-5"]["usd"] is None       # a sign-in: no bill
    assert models["claude:claude-sonnet-5-5"]["plan_calls"] == 1
    assert models["claude-api"]["usd"] == 0.3 and models["local"]["usd"] is None
    from tests.test_cli_core_commands import _as_tty
    _as_tty(monkeypatch)                  # text output from here on
    text = run.invoke(cli, ["usage", "--db", db]).output
    assert "Today" in text and "By project" in text and "on your plan" in text
    assert "$0.40" not in text and "$0.70" not in text

    rows = {a["name"]: a for a in json.loads(run.invoke(cli, ["--json", "ls", "--db", db]).output)}
    assert rows["conversation"]["usage"]["calls"] == 3             # with its worker
    assert rows["conversation"]["usage"]["agents"] == 2
    assert rows["worker"]["usage"]["calls"] == 1
    assert rows["core"]["budget"] == {"tokens": 2_000_000}
    assert "2m tokens" in run.invoke(cli, ["ls", "--db", db]).output

    shown = json.loads(run.invoke(cli, ["--json", "budget", "core", "--db", db]).output)
    assert shown["budget"] == {"tokens": 2_000_000} and shown["usage"]["total"]["calls"] == 1
    assert "ceiling: $5" in run.invoke(cli, ["budget", "core", "$5", "--db", db]).output
    assert "no ceiling" in run.invoke(cli, ["budget", "core", "off", "--db", db]).output
    assert "--budget" in run.invoke(cli, ["chat", "--help"]).output
    assert "--budget" in run.invoke(cli, ["run", "--help"]).output


async def test_what_a_provider_said_about_a_call_is_journaled_and_nothing_else_changes(afs, repo):
    first = write("a.py")
    first.content = "I will write the file first."
    first.usage["detail"] = {"fresh_input": 2, "cache_write": 30, "cache_read": 68,
                             "served": ["m1"], "api_ms": 900, "wall_ms": 1200}
    s, router = session(afs, repo, [first, call("done")])
    async with s:
        await s.prompt("write a.py")
    (_, one), (_, two) = usage_events(afs)
    assert one["detail"]["cache_read"] == 68 and one["detail"]["served"] == ["m1"]
    assert one["input"] == 100 and one["tokens"] == 120 and "detail" not in two
    assert s.ledger.spent["tokens"] == 240
    steps = [json.loads(r[0]) for r in afs.conn.execute(
        "SELECT payload FROM events WHERE event_type = 'assistant_step'").fetchall()]
    assert steps == [{"text": "I will write the file first.", "tools": ["write_file"]}]
