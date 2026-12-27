"""Slash commands, shared by every client.

The terminal client, the plain prompt and the desktop app all hand a line that
starts with ``/`` to one ``Commands`` object, so a command behaves the same
everywhere and is written once. A client gives it:

- ``say(text, style)``   how to show a line (style: "", "dim", "ok", "warn",
                         "error", "title", "diff")
- ``hooks``              optional callables for what only the client can do:
                         ``exit``, ``clear``, ``new``, ``mode_changed``

A command either finishes by itself (``/usage``) or, when it is ``long``, runs
agent turns (``/swarm``, ``/goal``): the client runs those the way it runs a
normal turn, so the stream, the busy state and stop all work.

Nothing here lets an agent run a command: only a line typed by the person
reaches ``run``.
"""

from __future__ import annotations

import asyncio
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from kaos.harness import permissions as _perms
from kaos.harness.session import NativeBackend, Session, transcript_markdown

Say = Callable[[str, str], None]

INIT_PROMPT = """\
Create (or update, if it exists) an AGENTS.md at the project root: the notes a \
coding agent needs before working here. Look at the project first. Include \
only what is true and useful: what the project is in one or two lines; how to \
install, run, test and lint it (exact commands you verified exist); the \
layout of the main directories; conventions visible in the code; anything \
that is easy to get wrong. Keep it under 80 lines. Do not invent commands."""

REVIEW_PROMPT = """\
Review the uncommitted changes in this project (run `git status` and `git \
diff`). Do NOT modify any files. Look for bugs, missed cases, regressions and \
anything that contradicts the project's instructions; ignore style. {focus}
Report each finding as: file:line — what is wrong — why it matters. Most \
serious first. If you find nothing that must change, say so plainly."""

COMMIT_PROMPT = """\
Commit the work of this conversation. Run `git status` and `git diff` first. \
Stage only the files that belong to this work (never secrets, never unrelated \
files), and commit with a clear message in the style of `git log`: a short \
summary line, then why. {message}Do not push. Report the commit hash."""

PUSH_PROMPT = """\
Push this conversation's work. Check `git status` first: if there are changes \
that belong to this work, commit them with a clear message (never secrets, never \
unrelated files). If the current branch is the repository's default branch, stop \
and ask me whether to push to it or to move the work to a new branch. Then push \
the branch (git_push if you have it) and report the branch and remote."""

PR_PROMPT = """\
Open a pull request for this conversation's work. \
1. Check `git status` and the current branch. If it is the default branch, \
create a branch named for the work first. \
2. Commit what belongs to this work (never secrets, never unrelated files). \
3. Push the branch (git_push if you have it). \
4. If a pull request for this branch already exists, report its URL and stop. \
Otherwise open one (the github tool: pr create) against the default branch. \
{title}The body says what changed, why, and how it was checked, in a few short \
paragraphs or bullets written for a reviewer. \
5. Report the pull request URL."""

ISSUE_PROMPT = """\
Work on this GitHub issue: {ref}
Read it first, with its comments (the github tool: issue view <number> \
--comments). Tell me in two or three sentences what it asks for and what you \
plan to do. If nobody is assigned, assign it to me so the team sees it is taken \
(the github tool: issue edit <number> --add-assignee @me). Then do the work on a \
new branch named for the issue. Check your work. \
Do not push or open a pull request until I ask (/pr does both)."""

SYNC_PROMPT = """\
Bring this branch up to date with the team's work.
{facts}
Do this: 1. Commit or stash nothing of mine without telling me; if there are \
uncommitted changes, commit the ones that belong to this work first. \
2. Replay this branch on {base} (git rebase {base}); if a rebase is not \
possible here, merge {base} instead. 3. Resolve each conflict by reading both \
sides and keeping what both intended; never drop a teammate's change to make \
it compile. 4. Run the project's checks. 5. Tell me what conflicted, how you \
resolved it, and anything I should raise with the teammate. Do not push."""

HANDOFF_PROMPT = """\
Write a handoff note so {to} can continue this work without asking me. Put it \
in the file {path} and nowhere else. Use these headings: Asked for; Done; \
Checked (what you ran and what it showed); Not done yet; Open questions; \
Where to start. Begin with a line "As of {now}, branch {branch}". Be specific: \
file paths, commands, exact error text. Say plainly what you did not verify. \
Then tell me the file is ready (/pr sends it with the branch)."""

PICKUP_PROMPT = """\
Continue someone else's work from their handoff note: {path}
Read it. It was true when it was written, which may not be now: before you \
rely on anything in it, check it (does the branch still look like that, do the \
checks still give that result). Then tell me in a few sentences where things \
stand and what you will do first, and start."""

GOAL_PROMPT = """\
Keep working until this is true, then stop:
{goal}

Work in steps and check your progress yourself. When it is true and you have \
verified it, end your reply with the line: GOAL MET. If you are blocked and \
need the person, end with: GOAL BLOCKED and say what you need."""

GOAL_AGAIN = """\
The goal is not met yet{why}. Keep going.

Goal: {goal}"""

MAX_GOAL_ROUNDS = 8


@dataclass
class Command:
    name: str
    usage: str                  # arguments shown after the name, "" for none
    help: str
    group: str
    aliases: tuple[str, ...] = ()
    long: bool = False          # runs agent turns: the client treats it as a turn
    native: bool = False        # only for the KAOS agent (not a vendor agent)


COMMANDS: list[Command] = [
    # conversation
    Command("help", "", "show the commands", "Conversation", ("?",)),
    Command("new", "", "start a fresh conversation in this project", "Conversation", ("clear",)),
    Command("resume", "", "how to come back to this or an earlier conversation", "Conversation",
            ("continue", "sessions")),
    Command("rename", "<name>", "name this conversation", "Conversation"),
    Command("export", "[file]", "save the conversation as Markdown", "Conversation"),
    Command("btw", "<question>", "ask a side question without adding it to the conversation",
            "Conversation", ("side",), long=True, native=True),
    Command("compact", "[what to keep]", "summarise older turns to free room", "Conversation",
            ("compress", "condense"), long=True, native=True),
    Command("context", "", "how full the model's memory is", "Conversation"),
    Command("usage", "", "tokens, cost and model for this conversation", "Conversation",
            ("cost", "status", "stats")),
    Command("budget", "[amount|off]", "see or set the ceiling: /budget 2m, $5, 40 calls",
            "Conversation", ("limit", "ceiling")),
    Command("exit", "", "finish the conversation", "Conversation", ("quit",)),
    # model
    Command("model", "[numbers or names]", "see or change the models and their order", "Model",
            ("models",)),
    Command("agents", "", "the agents on this machine you can use or race", "Model"),
    # work
    Command("plan", "[task]", "look first and propose a plan; nothing changes until /go",
            "Work", long=True),
    Command("go", "[note]", "approve the plan and let the agent build it", "Work",
            ("approve",), long=True),
    Command("mode", "ask|auto|readonly|plan", "who approves the agent's actions", "Work"),
    Command("permissions", "[allow|deny|remove <rule>]", "saved rules for this project", "Work",
            ("rules",)),
    Command("undo", "", "restore files to before the last turn, including interrupted edits", "Work", ("rewind",)),
    Command("diff", "", "everything this conversation changed", "Work"),
    Command("verify", "<command>", "run the tests; the result is the outcome", "Work",
            long=True),
    Command("good", "", "mark the outcome as passed", "Work"),
    Command("bad", "", "mark the outcome as failed", "Work"),
    Command("goal", "<what must be true> | clear", "keep working until it is true", "Work",
            long=True),
    Command("init", "", "write AGENTS.md: what an agent should know about this project",
            "Work", long=True),
    Command("memory", "", "the instruction files and lessons this conversation uses", "Work"),
    Command("review", "[agent] [focus]", "review the uncommitted changes", "Work", long=True),
    Command("commit", "[message]", "commit this conversation's work (no push)", "Work",
            long=True),
    Command("push", "", "commit what is left and push this branch", "Work", long=True),
    Command("pr", "[title]", "push this branch and open a pull request on GitHub", "Work",
            ("pull-request",), long=True),
    Command("issue", "<number or URL>", "read a GitHub issue and work on it", "Work",
            long=True),
    Command("tasks", "", "background commands the agent started", "Work", ("bashes", "ps")),
    Command("todo", "", "the agent's task list", "Work"),
    # team
    Command("second", "<agent>", "next prompt: <agent> reviews the change, then it is revised",
            "Team"),
    Command("race", "<a,b> <task>", "agents build it separately; the best one is applied",
            "Team", long=True),
    Command("converge", "<a,b> <task>", "like /race, with rounds where they learn from each "
            "other", "Team", long=True),
    Command("swarm", "[n] [agents] <task>", "split the task; workers build the parts at the "
            "same time", "Team", long=True),
    Command("teamwork", "[reviewer] <task>", "milestones, each built, reviewed and checked",
            "Team", long=True),
    Command("boost", "[rounds] [challenger] <task>", "build it, then a challenger tries to "
            "break it", "Team", long=True),
    # the people on the project
    Command("team", "", "your team: shared memory and who is changing what", "Your team",
            ("who",), long=True),
    Command("share", "[id or all]", "share what KAOS learned here with your team", "Your team"),
    Command("sync", "", "get the team's latest and check for conflicts with work in flight",
            "Your team", long=True),
    Command("handoff", "[to whom]", "write a handoff note so someone else can continue",
            "Your team", long=True),
    Command("pickup", "", "continue from the newest handoff note on this branch", "Your team",
            long=True),
    # learning and connectors
    Command("lessons", "", "what KAOS has learned for this project", "Learning"),
    Command("dream", "", "review recurring failures and weak lessons", "Learning"),
    Command("accept", "<id|all>", "accept pending lessons", "Learning"),
    Command("reject", "<id>", "reject a lesson", "Learning"),
    Command("learn", "on|off", "switch learning for this conversation", "Learning"),
    Command("connectors", "", "what this conversation is connected to", "Connectors", ("mcp",)),
]

_BY_NAME: dict[str, Command] = {}
for _c in COMMANDS:
    _BY_NAME[_c.name] = _c
    for _a in _c.aliases:
        _BY_NAME[_a] = _c


def find(name: str) -> Command | None:
    return _BY_NAME.get(name.lstrip("/").lower())


def parse(line: str) -> tuple[Command | None, str]:
    """``(command, argument text)`` for a line that starts with ``/``."""
    head, _, rest = line.strip().partition(" ")
    return find(head), rest.strip()


def menu(native: bool = True) -> list[tuple[str, str]]:
    """``[("/name", "usage and help")]`` for a client's completion menu."""
    return [("/" + c.name, (c.usage + " " if c.usage else "") + c.help)
            for c in COMMANDS if native or not c.native]


def help_text(native: bool = True) -> list[tuple[str, str]]:
    """``[(style, line)]``: the commands grouped the way a person looks for them."""
    out: list[tuple[str, str]] = []
    group = None
    for c in COMMANDS:
        if c.native and not native:
            continue
        if c.group != group:
            group = c.group
            out.append(("title", group))
        left = f"/{c.name} {c.usage}".strip()
        out.append(("", f"  {left:<34} {c.help}"))
    out.append(("dim", "  @path attaches a file · /connector:prompt runs a connector's prompt"))
    return out


def _fmt_tokens(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def usage_line(session: Session) -> str:
    """One line for a status bar: model · tokens · cost."""
    t = session.usage_total
    parts = []
    if t.get("model"):
        from kaos.harness.models import label
        parts.append(label(t["model"]))
    if t.get("input") or t.get("output"):
        parts.append(f"{_fmt_tokens(t['input'])} in / {_fmt_tokens(t['output'])} out")
    # On a sign-in the calls count against the plan, not a bill: no amount there.
    if t.get("cost") is not None and not str(t.get("model") or "").startswith(
            ("claude:", "codex:", "gemini:")):
        parts.append(f"${t['cost']:.2f}")
    return " · ".join(parts)


@dataclass
class Commands:
    session: Session
    afs: Any
    config: dict
    say: Say
    router: Any = None
    hooks: dict = field(default_factory=dict)
    sandbox_agent: bool = False
    verify_cmd: str | None = None
    reviewer: str | None = None       # set by /second for the next prompt
    goal: str | None = None
    _mode_before_plan: str | None = None

    # ── plumbing ─────────────────────────────────────────────────────

    @property
    def native(self) -> bool:
        return isinstance(self.session.backend, NativeBackend)

    def _hook(self, name: str, *args) -> Any:
        fn = self.hooks.get(name)
        return fn(*args) if fn is not None else None

    # Commands that act on the work in progress: they wait for the turn to end.
    WAITS = frozenset({"undo", "verify", "good", "bad", "new", "commit", "push", "pr"})

    def runs_now(self, line: str) -> bool:
        """True for a command that is safe to run while the agent is working
        (looking something up, changing a setting): the turn carries on.
        Anything that is itself a turn, or that touches the work in progress,
        waits its turn instead."""
        cmd, _ = parse(line)
        return cmd is not None and cmd.name not in self.WAITS and not self.is_long(line)

    def is_long(self, line: str) -> bool:
        cmd, arg = parse(line)
        if cmd is None:
            return False
        if cmd.name == "goal" and arg in ("", "clear"):
            return False
        if cmd.name in ("plan", "issue") and not arg:
            return False
        if cmd.name == "verify" and not (arg or self.verify_cmd):
            return False
        return cmd.long

    def answer(self, line: str) -> str | None:
        """A list that asked for a number (``/model``) is answered by typing
        just the number. Returns the full command for such a line, else None.
        Anything else typed first withdraws the question. Clients call this
        on every line a person sends, before deciding it is a prompt."""
        pending, self._pending = getattr(self, "_pending", None), None
        toks = line.strip().replace(",", " ").split()
        if not pending or not toks:
            return None
        prefix, values, words, multi = pending
        if len(toks) == 1 and toks[0].lower() in words:
            return f"{prefix} {toks[0].lower()}"
        if not all(t.isdigit() for t in toks):
            return None                          # an ordinary prompt: the question lapses
        picks = [int(t) for t in toks]
        if not all(1 <= n <= len(values) for n in picks) or (len(picks) > 1 and not multi):
            self.say(f"Pick {'a' if multi else 'one'} number from 1 to {len(values)}.", "warn")
            return prefix                        # show the list again
        return prefix + " " + " ".join(values[n - 1] for n in picks)

    def _choose(self, prefix: str, rows: list[tuple], hint: str, *,
                words: tuple[str, ...] = (), multi: bool = False, title: str = "") -> None:
        """Offer a list to pick from. ``rows`` are ``(value, label)`` or
        ``(value, label, style)``. The person answers with the number (several
        when ``multi``) or one of ``words``, and ``prefix`` runs with the
        chosen values. A client that registered the ``choice`` hook draws the
        list itself, so up/down and enter work; any other client gets a
        numbered list as text. Typing the number works in both."""
        rows = [(r[0], r[1], r[2] if len(r) > 2 else "") for r in rows]
        self._pending = (prefix, [str(r[0]) for r in rows], tuple(words), multi)
        hook = self.hooks.get("choice")
        if hook is not None:
            hook({"title": title, "hint": hint, "multi": multi, "words": list(words),
                  "options": [{"label": label, "style": style} for _, label, style in rows]})
            return
        if title:
            self.say(title, "title")
        for i, (_, label, style) in enumerate(rows, 1):
            self.say(f"  {i:>2}  {label}", style)
        self.say(hint, "dim")

    async def run(self, line: str) -> bool:
        """Run a slash command. False when the line is not one of ours (a
        client may then try a connector prompt or say "unknown command")."""
        cmd, arg = parse(line)
        if cmd is None:
            return False
        if cmd.native and not self.native:
            self.say(f"/{cmd.name} works with the KAOS agent; "
                     f"{self.session.backend.name.partition(':')[2] or 'this agent'} "
                     "handles that by itself.", "dim")
            return True
        handler: Callable[[str], Awaitable[None]] = getattr(self, "_" + cmd.name.replace("-", "_"))
        try:
            if cmd.long:
                # agents this command starts (workers, reviewers) draw from the
                # conversation's budget and are counted under it
                from kaos.harness import budget as _budget
                with _budget.within(self.session.ledger):
                    await handler(arg)
                note = self.session.ledger.gate() if self.session.ledger else None
                if note and cmd.name in ("race", "converge", "swarm"):
                    self.say(note, "warn")
            else:
                await handler(arg)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — a command must never end the conversation
            self.say(f"/{cmd.name} did not work: {e}", "error")
        return True

    async def _turn(self, text: str):
        """One agent turn, honouring a pending /second."""
        if self.reviewer:
            reviewer, self.reviewer = self.reviewer, None
            from kaos.harness.consensus import ConsensusBuilder
            cb = ConsensusBuilder(self.afs, self.session.workspace, config=self.config,
                                  router=self.router, sandbox_agent=self.sandbox_agent)
            from kaos.harness import budget as _budget
            with _budget.within(self.session.ledger):
                res = await cb.second_opinion(self.session, text, reviewer,
                                              verify_cmd=self.verify_cmd)
            self.say(f"second opinion ({reviewer}): {res.reason}", "title")
            for issue in res.review.get("issues", []):
                self.say(f"  - {issue}", "")
            return None
        return await self.session.prompt(text)

    def _team_runner(self, progress: bool = True):
        from kaos.harness.team import Team

        def on_event(label: str, ev) -> None:
            if ev.type == "agent_status":
                self._hook("agent_event", ev)
            if ev.type == "info" and ev.data.get("note"):
                self.say(f"{label}: {ev.data['note']}", "dim")
            elif ev.type == "tool_call" and not ev.data.get("retitle"):
                self.say(f"{label} · {str(ev.data.get('title') or '')[:110]}", "dim")
        return Team(self.afs, self.session.workspace, config=self.config, router=self.router,
                    backend_factory=self.hooks.get("worker_backend"),
                    sandbox_agent=self.sandbox_agent, on_event=on_event if progress else None)

    def _available(self) -> list[str]:
        from kaos.harness.acp import detect_agents
        names = [a["name"] for a in detect_agents(self.config) if a["available"]]
        try:
            from kaos.harness.models import describe
            if describe(self.config):
                names.insert(0, "native")
        except Exception:  # noqa: BLE001
            pass
        return names

    def _me(self) -> str:
        """The agent name that recreates this conversation's backend."""
        name = self.session.backend.name
        return name.split(":", 1)[1] if name.startswith("acp:") else name

    def _split_agents(self, arg: str) -> tuple[list[str], str]:
        """Leading ``a,b`` agent list (if the first word names agents) and the rest."""
        first, _, rest = arg.partition(" ")
        known = set(self._available())
        names = [n for n in first.split(",") if n]
        if names and all(n in known or n.startswith("native") for n in names):
            return names, rest.strip()
        return [], arg

    # ── conversation ─────────────────────────────────────────────────

    async def _help(self, arg: str) -> None:
        for style, line in help_text(self.native):
            self.say(line, style)

    async def _new(self, arg: str) -> None:
        if self._hook("new") is None and "new" not in self.hooks:
            self.say("Finish this conversation with /exit, then run `kaos chat` again "
                     "for a fresh one.", "dim")

    async def _resume(self, arg: str) -> None:
        if self.hooks.get("desktop_ui"):
            self.say("Select a conversation in the sidebar to resume it.", "dim")
            return
        sid = self.session.agent_id or ""
        self.say(f"This conversation: kaos chat --resume {sid[-8:]}", "")
        self.say("The most recent one here: kaos chat --continue   ·   all of them: "
                 "kaos sessions", "dim")

    async def _rename(self, arg: str) -> None:
        if not arg:
            self.say("usage: /rename <name>", "dim")
            return
        name = arg[:80]
        self.session.name = name
        self.session.metadata["title"] = name
        self.afs.conn.execute("UPDATE agents SET name = ? WHERE agent_id = ?",
                              (name, self.session.agent_id))
        self.session._sync_row()
        self.say(f"Conversation named “{name}”.", "ok")
        self._hook("renamed", name)

    async def _export(self, arg: str) -> None:
        sid = self.session.agent_id or "conversation"
        target = Path(arg).expanduser() if arg else \
            self.session.workspace.root / f"kaos-{sid[-8:]}.md"
        if not target.is_absolute():
            target = self.session.workspace.root / target
        target.write_text(transcript_markdown(self.session), encoding="utf-8")
        self.say(f"Saved to {target}", "ok")

    async def _btw(self, arg: str) -> None:
        if not arg:
            self.say("usage: /btw <question>", "dim")
            return
        answer = await self.session.backend.side_question(arg)
        self.say(answer or "(no answer)", "")
        self.say("(not added to the conversation)", "dim")

    async def _compact(self, arg: str) -> None:
        info = await self.session.backend.compact(arg)
        if info["compacted"]:
            self.say(f"Summarised older turns: about {_fmt_tokens(info['before'])} → "
                     f"{_fmt_tokens(info['after'])} tokens.", "ok")
        else:
            self.say("Nothing to summarise yet: the conversation is still short.", "dim")

    async def _context(self, arg: str) -> None:
        backend = self.session.backend
        if not self.native:
            u = self.session._usage
            if u.get("used") and u.get("size"):
                self.say(f"{_fmt_tokens(int(u['used']))} of {_fmt_tokens(int(u['size']))} "
                         f"tokens used ({int(u['used']) / int(u['size']):.0%}).", "")
            else:
                self.say("This agent has not reported its context use.", "dim")
            return
        c = backend.context_used()
        bar = "█" * round(c["share"] * 20) + "░" * (20 - round(c["share"] * 20))
        self.say(f"{bar} {c['share']:.0%} · about {_fmt_tokens(c['tokens'])} of "
                 f"{_fmt_tokens(c['limit'])} tokens · {c['messages']} messages", "")
        self.say(f"Older turns are summarised by themselves at {backend.COMPACT_AT:.0%}; "
                 "/compact does it now.", "dim")

    async def _usage(self, arg: str) -> None:
        s, t = self.session, self.session.usage_total
        self.say(f"Conversation {s.agent_id[-8:]} · {s.backend.name} · {s.turns} turns · "
                 f"{s.tool_calls} tool calls ({s.tool_errors} failed)", "")
        if t["calls"]:
            cost = f" · ${t['cost']:.4f}" if t.get("cost") is not None else ""
            self.say(f"{t['calls']} model calls · {_fmt_tokens(t['input'])} tokens in · "
                     f"{_fmt_tokens(t['output'])} out{cost}", "")
            if t.get("cost") is not None and str(t.get("model", "")).startswith(
                    ("claude:", "codex:", "gemini:")):
                self.say("The amount is what the calls would cost at list price; on a "
                         "subscription they count against your plan instead.", "dim")
        elif s._usage:
            u = s._usage
            if u.get("used"):
                self.say(f"context: {_fmt_tokens(int(u['used']))} tokens"
                         + (f" · cost {u['cost']}" if u.get("cost") else ""), "")
        if s.ledger is not None:
            from kaos.harness import budget as _budget
            used = _budget.usage_of(self.afs, s.ledger.owner)
            if used["started"]["calls"]:
                n = used["started"]["agents"]
                self.say(f"with the {n} agent{'s' if n != 1 else ''} it started "
                         f"(sub-agents, team workers): {_budget.fmt_usage(used['total'])}", "")
            for line in s.ledger.status_lines():
                self.say(line, "")
        self.say(f"permissions: {s.permissions.mode} · sandbox: {s.workspace.sandbox} · "
                 f"learning: {'on' if s.learning else 'off'}"
                 + (f" · outcome: {s.outcome}" if s.outcome else ""), "dim")

    async def _budget(self, arg: str) -> None:
        """See or set the ceiling. Only a line a person typed gets here."""
        from kaos.harness import budget as B
        s, ledger = self.session, self.session.ledger
        if ledger is None:
            self.say("This conversation has not started yet.", "dim")
            return
        words = arg.split(None, 1)
        scope = "conversation"
        if words and words[0].lower() in ("day", "daily", "today"):
            scope, arg = "day", (words[1] if len(words) > 1 else "")
        if not arg.strip():
            self.say("This conversation and the agents it started: "
                     + B.fmt_usage(ledger.spent), "")
            self.say("Today, every conversation: " + B.fmt_usage(ledger.day_spent()), "")
            lines = ledger.status_lines()
            for line in lines:
                self.say(line, "")
            if not ledger.conversation:
                self.say("No ceiling on this conversation. /budget 2m sets one in tokens, "
                         "/budget $5 in dollars, /budget 40 calls in model calls.", "dim")
            else:
                self.say("/budget <amount> changes it · /budget off removes it · "
                         "/budget day <amount|off> is the ceiling per day.", "dim")
            return
        try:
            limits = B.parse(arg)
        except B.BudgetError as e:
            self.say(str(e), "warn")
            return
        if scope == "day":
            ledger.day = limits
            self.say(f"Ceiling per day, for this conversation: {B.describe(limits)}. "
                     "To keep it, set harness.budget.day in kaos.yaml.", "ok")
        else:
            ledger.conversation = limits
            B.set_agent_budget(self.afs, ledger.owner, limits, by="you")
            self.say(f"Ceiling for this conversation: {B.describe(limits)}."
                     + (" One warning at 80%; at 100% the turn stops before the next "
                        "model call." if limits else ""), "ok")
        if limits and ledger.gate():
            self.say("That is not above what is already used, so the next turn will stop "
                     "at once.", "warn")
        note = ledger.dollar_note(s.usage_total.get("model") or getattr(s.backend, "model", "")
                                  or "")
        if note:
            self.say(note, "warn")

    async def _exit(self, arg: str) -> None:
        self._hook("exit")

    # ── model ────────────────────────────────────────────────────────

    async def _model(self, arg: str) -> None:
        from kaos.harness import models
        if not self.native:
            backend = self.session.backend
            client = getattr(backend, "client", None)
            sid = getattr(backend, "session_id", None)
            if client and sid and hasattr(client, "model_choices"):
                _, current, choices = client.model_choices(sid)
                if choices:
                    if not arg:
                        self.say(f"Current model: {current}. Use /model ID to switch this chat.\n"
                                 + "\n".join(choices))
                    elif arg not in choices:
                        self.say("Use /model to see the available model IDs.", "warn")
                    else:
                        await client.select_model(sid, arg)
                        self.say(f"Current model: {client.model_choices(sid)[1]}", "ok")
                    return
            if self.hooks.get("desktop_ui"):
                self.say("Choose Kaos in Settings to set the model order for your next conversation.", "dim")
                return
            self.say(f"This conversation runs {self._me()}, which chooses its own model. "
                     "Start `kaos chat -a native` to use the KAOS agent with your order "
                     "of models.", "dim")
            return
        data = models.choices(self.config)
        rows = data["models"]
        if arg:
            if not data["editable"]:
                self.say("kaos.yaml lists the models here; set `router.order` in it.", "warn")
                return
            picked = []
            for tok in arg.replace(",", " ").split():
                if tok.isdigit() and 1 <= int(tok) <= len(rows):
                    picked.append(rows[int(tok) - 1]["name"])
                else:
                    picked.append(tok if ":" in tok else next(
                        (m["name"] for m in rows if tok.lower() in m["label"].lower()
                         or tok.lower() in m["name"].lower()), tok))
            saved = models.set_order(picked)
            router = getattr(self.session.backend, "router", None)
            if router is not None and hasattr(router, "order"):
                for name in saved:                      # a model not loaded yet
                    if name not in router.models:
                        fresh = models.router_for(self.config, name)
                        router.models[name] = fresh.models[name]
                        router.clients[name] = fresh.clients[name]
                router.order = [n for n in saved if n in router.models]
                self.session.backend.model = None       # the order decides from now on
            self.say("Order: " + " → ".join(models.label(n) for n in saved)
                     + ". Used from the next step.", "ok")
            self._hook("model_changed")
            return
        current = self.session.usage_total.get("model")
        ordinal = {1: "1st choice", 2: "2nd choice", 3: "3rd choice"}
        listing = []
        for m in rows:
            pos = ("  · " + ordinal.get(m["position"], f"{m['position']}th choice")) \
                if m["position"] else ""
            mark = "  ← answering now" if m["name"] == current else ""
            listing.append((m["name"], f"{m['label']:<18} {m['source']}{pos}{mark}",
                            "ok" if m["position"] == 1 else ""))
        if data["editable"]:
            self._choose("/model", listing,
                         "Pick a model, or several in the order you want (for example: "
                         "3 1). The next one takes over when one hits a limit.", multi=True)
        else:
            for i, (_, label, style) in enumerate(listing, 1):
                self.say(f"  {i:>2}  {label}", style)

    async def _agents(self, arg: str) -> None:
        from kaos.harness.acp import detect_agents
        for a in detect_agents(self.config):
            self.say(f"  {a['name']:<12} " + ("ready" if a["available"]
                                               else f"missing {a['missing']}"),
                     "" if a["available"] else "dim")
        if self.hooks.get("desktop_ui"):
            self.say("Select an agent in Settings. Use /race, /swarm or /second for multiple agents.", "dim")
            return
        self.say("Use one with `kaos chat -a <name>`; put several to work with /race, "
                 "/swarm, /second.", "dim")

    # ── work ─────────────────────────────────────────────────────────

    def _set_mode(self, mode: str) -> None:
        perms = self.session.permissions
        perms.mode = mode
        backend = self.session.backend
        if hasattr(backend, "plan"):
            backend.plan = mode == "plan"
        self._hook("mode_changed", mode)

    async def _plan(self, arg: str) -> None:
        perms = self.session.permissions
        if perms.mode != "plan":
            self._mode_before_plan = perms.mode
            self._set_mode("plan")
        self.say("Plan mode: the agent looks and proposes; nothing changes until /go.", "ok")
        if arg:
            text = arg if self.native else (
                "Do not change anything yet. Look at the project, then reply with a short "
                "numbered plan for the task below: files to change, what changes, how you "
                "will verify it. I will approve it before you start.\n\n" + arg)
            await self._turn(text)
            self.say("Approve with /go, or reply to adjust the plan.", "dim")

    async def _go(self, arg: str) -> None:
        if self.session.permissions.mode == "plan":
            self._set_mode(self._mode_before_plan or "ask")
            self._mode_before_plan = None
        await self._turn("The plan is approved. Build it now, step by step, and verify "
                         "your work." + (f" Note from me: {arg}" if arg else ""))

    async def _mode(self, arg: str) -> None:
        if arg in _perms.MODES:
            if arg != "plan":
                self._mode_before_plan = None
            self._set_mode(arg)
            self.say({"ask": "ask: you approve each change and command",
                      "auto": "auto: the agent acts without asking",
                      "readonly": "readonly: the agent can look, not change",
                      "plan": "plan: the agent looks and proposes; /go to build"}[arg], "ok")
        else:
            if arg:
                self.say(f"'{arg}' is not a mode.", "warn")
            now = self.session.permissions.mode
            about = {"ask": "you approve each change and command",
                     "auto": "the agent acts without asking",
                     "readonly": "the agent can look, not change",
                     "plan": "the agent looks and proposes; /go to build"}
            self._choose("/mode", [(m, f"{m:<9} {about[m]}" + ("  ← now" if m == now else ""),
                                    "ok" if m == now else "") for m in _perms.MODES],
                         "Pick one, by number or by name.", words=tuple(_perms.MODES))

    async def _permissions(self, arg: str) -> None:
        perms = self.session.permissions
        perms.bind(self.session.scope)
        word, _, rule = arg.partition(" ")
        rule = rule.strip()
        if word in ("allow", "deny") and rule:
            perms.store.add(perms.scope, word, rule)
            self.say(f"Saved for this project: {word} {rule}", "ok")
        elif word in ("remove", "rm", "delete") and rule:
            have = perms.rules()
            if rule not in have["allow"] + have["deny"] or rule in getattr(perms, "extra_deny", []):
                self.say(f"There is no rule of yours '{rule}'.", "warn")
            else:
                perms.store.remove(perms.scope, rule)
                perms._session_rules = [r for r in perms._session_rules if r != rule]
                self.say(f"Removed: {rule}", "ok")
        elif arg and word not in ("remove", "rm", "delete"):
            self.say("usage: /permissions allow bash:npm test*  ·  deny bash:git push*  ·  "
                     "remove", "dim")
            return
        rules = perms.rules()
        self.say(f"mode: {perms.mode}", "")
        fixed = set(getattr(perms, "extra_deny", []))      # from the team file: not yours to remove
        mine = [(r, f"{effect:<6} {r}", "ok" if effect == "allow" else "warn")
                for effect in ("allow", "deny") for r in rules[effect] if r not in fixed]
        for effect in ("allow", "deny"):
            for r in rules[effect]:
                if r in fixed:
                    self.say(f"      {effect:<6} {r}  (from the team file)", "dim")
        if not rules["allow"] and not rules["deny"]:
            self.say("No saved rules for this project. Answer “always” when asked, or add "
                     "one: /permissions allow bash:pytest*", "dim")
        elif mine:
            self._choose("/permissions remove", mine,
                         "Pick a rule to remove it. Add one with /permissions allow <rule> "
                         "or deny <rule>.")

    async def _undo(self, arg: str) -> None:
        self.say("Rolled the project back to before the last turn."
                 if self.session.undo() else "Nothing to undo.", "ok")
        self._hook("changed")

    async def _diff(self, arg: str) -> None:
        diff = self.session.diff()
        self.say(diff if diff.strip() else "No changes in this conversation.",
                 "diff" if diff.strip() else "dim")

    async def _verify(self, arg: str) -> None:
        command = arg or self.verify_cmd
        if not command:
            self.say("usage: /verify <test command>   e.g. /verify pytest -q", "dim")
            return
        self.verify_cmd = command
        ok = await asyncio.to_thread(self.session.verify, command)
        tail = "\n".join(self.session.last_verify_output.strip().splitlines()[-12:])
        self.say(f"$ {command}", "dim")
        if tail:
            self.say(tail, "")
        self.say("PASS" if ok else "FAIL", "ok" if ok else "error")
        self._hook("changed")

    async def _good(self, arg: str) -> None:
        self.session.set_outcome("pass", "user")
        self.say("Outcome recorded: pass", "ok")
        self._hook("changed")

    async def _bad(self, arg: str) -> None:
        self.session.set_outcome("fail", "user")
        self.say("Outcome recorded: fail", "ok")
        self._hook("changed")

    async def _goal(self, arg: str) -> None:
        if arg == "clear" or not arg:
            if arg == "clear":
                self.goal = None
                self.say("Goal cleared.", "ok")
            else:
                self.say(f"goal: {self.goal}" if self.goal else
                         "usage: /goal <what must be true when the agent stops>", "dim")
            return
        self.goal = arg
        started = time.time()
        text = GOAL_PROMPT.format(goal=arg)
        for rnd in range(1, MAX_GOAL_ROUNDS + 1):
            result = await self._turn(text)
            reply = (result.text if result else "") or ""
            if result is not None and result.stop_reason == "cancelled":
                self.say("Stopped. The goal is kept; /goal clear removes it.", "dim")
                return
            if "GOAL BLOCKED" in reply:
                self.say("The agent needs you before it can go on.", "warn")
                return
            why = ""
            if self.verify_cmd:
                # the tests decide, not the agent's word
                if await asyncio.to_thread(self.session.verify, self.verify_cmd):
                    if "GOAL MET" in reply:
                        break
                    why = ": the check passes but you have not confirmed the goal"
                else:
                    tail = "\n".join(
                        self.session.last_verify_output.strip().splitlines()[-15:])
                    why = f": `{self.verify_cmd}` fails\n{tail}\n"
            elif "GOAL MET" in reply:
                break
            if rnd == MAX_GOAL_ROUNDS:
                self.say(f"Stopped after {MAX_GOAL_ROUNDS} rounds without reaching the "
                         "goal. Say how to continue, or /goal again.", "warn")
                return
            text = GOAL_AGAIN.format(goal=arg, why=why)
        self.goal = None
        self.say(f"Goal met after {rnd} round(s), {int(time.time() - started)}s"
                 + (f" · `{self.verify_cmd}` passes" if self.verify_cmd else ""), "ok")
        self._hook("changed")

    async def _init(self, arg: str) -> None:
        await self._turn(INIT_PROMPT)

    async def _memory(self, arg: str) -> None:
        s = self.session
        files = getattr(s.backend, "instruction_files", None)
        if files is None:
            self.say(f"{self._me()} reads its own instruction files (AGENTS.md, CLAUDE.md).",
                     "dim")
        elif files:
            self.say("Instruction files in use: " + ", ".join(files), "")
        else:
            self.say("No AGENTS.md or CLAUDE.md here yet. /init writes one.", "dim")
        self.say(f"{len(s.applied_entries)} lessons and facts applied to this conversation · "
                 "/lessons lists what KAOS knows for this project", "dim")

    async def _review(self, arg: str) -> None:
        agents, focus = self._split_agents(arg)
        prompt = REVIEW_PROMPT.format(focus=f"Pay particular attention to: {focus}"
                                      if focus else "")
        if not agents:
            mode = self.session.permissions.mode
            self.session.permissions.mode = "readonly" if mode != "plan" else mode
            try:
                await self.session.prompt(prompt)
            finally:
                self.session.permissions.mode = mode
            return
        # another agent reviews in an isolated copy of the project as it is now
        from kaos.harness.session import Permissions, make_backend
        wt = self.session.workspace.worktree(f"review-{int(time.time())}")
        try:
            rs = Session(self.afs, wt,
                         make_backend(agents[0], config=self.config, router=self.router),
                         name="review", permissions=Permissions("readonly"), learning=False,
                         on_event=self.session.on_event, metadata={"role": "reviewer"})
            rs.scope = self.session.scope
            self.say(f"{agents[0]} is reviewing the uncommitted changes…", "dim")
            async with rs:
                await rs.prompt(prompt)
        finally:
            self.session.workspace.remove_worktree(wt)

    async def _commit(self, arg: str) -> None:
        if not self.session.workspace.is_git_repo():
            self.say("This folder is not a git repository, so there is nothing to commit "
                     "to. `git init` makes it one.", "warn")
            return
        await self._turn(COMMIT_PROMPT.format(
            message=f'Use this message: "{arg}". ' if arg else ""))

    def _needs_repo(self, what: str) -> bool:
        if self.session.workspace.is_git_repo():
            return False
        self.say(f"This folder is not a git repository, so there is nothing to {what}. "
                 "`git init` makes it one.", "warn")
        return True

    async def _push(self, arg: str) -> None:
        if not self._needs_repo("push"):
            await self._turn(PUSH_PROMPT)

    async def _pr(self, arg: str) -> None:
        if not self._needs_repo("open a pull request from"):
            await self._turn(PR_PROMPT.format(
                title=f'Use this title: "{arg}". ' if arg else ""))

    async def _issue(self, arg: str) -> None:
        if not arg:
            self.say("Which issue? For example: /issue 42, or paste the issue's URL.", "warn")
            return
        if not self._needs_repo("work on an issue in"):
            await self._turn(ISSUE_PROMPT.format(ref=arg.strip()))

    # ── the people on the project ─────────────────────────────────────

    def _no_team(self) -> bool:
        from kaos.harness import shared
        if shared.load(shared.home(self.session.workspace.root)) is not None:
            return False
        if self.hooks.get("desktop_ui"):
            self.say("Open Team to create a team or join one and link this project.", "dim")
            return True
        self.say("This project is not a team's yet. `kaos team create <name>` starts a team "
                 "and `kaos team link` adds this project to it (or use Team in the app).",
                 "dim")
        return True

    async def _team(self, arg: str) -> None:
        from kaos.harness import inflight
        s = self.session
        root = s.workspace.root
        await asyncio.to_thread(inflight.fetch, root)
        for style, line in await asyncio.to_thread(inflight.report, root, s.bank, s.scope):
            self.say(line, style)

    async def _share(self, arg: str) -> None:
        from kaos.harness import shared
        s = self.session
        root = shared.home(s.workspace.root)
        if self._no_team():
            return
        everything = arg.strip() in ("everything", "project")
        here = shared.shareable(s.bank, s.scope, root, s.agent_id)
        rest = [e for e in shared.shareable(s.bank, s.scope, root) if e not in here]
        if not arg or everything:
            mine = here + rest if everything or not here else here
            if not mine:
                self.say("Everything KAOS learned in this project is already shared with "
                         "the team.", "dim")
                return
            title = "Learned in this conversation, not shared yet:" if mine is here else \
                "Learned in this project, not shared yet:"
            more = f" {len(rest)} more from earlier conversations: /share everything." \
                if mine is here and rest else ""
            self._choose("/share", [(e["entry_id"], shared.display_text(e)[:150]) for e in mine[:30]],
                         "Pick what to share: one or several, or type all (the ones "
                         "listed)." + more, words=("all",), multi=True, title=title)
            self._share_listed = [e["entry_id"] for e in mine[:30]]
            return
        listed = getattr(self, "_share_listed", None) or [e["entry_id"] for e in here]
        res = shared.share(s.bank, s.scope, root,
                           listed if arg.strip() == "all" else arg.split())
        for e, why in res["refused"]:
            self.say(f"  kept private ({why}): {e['text'][:90]}", "warn")
        if res["shared"]:
            self.say(f"Shared {len(res['shared'])} with the team. The files are in "
                     f"{shared.TEAM_DIR}/memory and reach everyone when your branch is "
                     f"merged (/pr).", "")
        elif not res["refused"]:
            self.say(f"Nothing matches '{arg}'. /share lists what can be shared.", "warn")
        self._hook("changed")

    async def _sync(self, arg: str) -> None:
        from kaos.harness import inflight, shared
        s = self.session
        root = s.workspace.root
        if self._needs_repo("sync"):
            return
        reached = await asyncio.to_thread(inflight.fetch, root)
        if not reached:
            self.say("Could not reach the remote (or there is none); checking against what "
                     "this machine already has.", "dim")
        mem = shared.home(root)
        if shared.in_space(mem):                 # the team space: get what teammates shared
            from kaos.harness import teamspace
            sp = teamspace.space_of(mem)
            if sp is not None:
                await asyncio.to_thread(teamspace.pull, sp)
        got = shared.sync(s.bank, s.scope, mem, check_mode=s.check_mode)
        if got.get("review_incomplete"):
            self.say(shared.REVIEW_NOTICE, "warn")
        if got["imported"] or got["activated"] or got["removed"]:
            self.say(f"Team memory: {got['imported'] + got['activated']} new, "
                     f"{got['removed']} removed.", "")
        base = shared.default_ref(root)
        default = shared.default_branch(root)
        if not base:
            self.say("This repository has no main branch to sync with yet.", "dim")
            return
        behind = inflight._git(root, "rev-list", "--count", f"HEAD..{base}")[1]
        behind = int(behind) if behind.isdigit() else 0
        me = shared.me(root)
        branch = inflight._git(root, "symbolic-ref", "--short", "-q", "HEAD")[1]
        items = await asyncio.to_thread(inflight.in_flight, root, branch, me["id"])
        mine = set(inflight._git(root, "diff", "--name-only", f"{base}...HEAD")[1].splitlines())
        mine |= set(s.workspace.changed_files(s.start_snapshot)) if s.start_snapshot else set()
        facts = []
        if behind:
            facts.append(f"- {default} has {behind} commit(s) this branch does not have.")
        clash = await asyncio.to_thread(inflight.conflicts, root, items)
        for c in clash:
            facts.append(f"- It would conflict with {c['who']}'s branch {c['branch']} in: "
                         f"{', '.join(c['conflicts'][:8]) or 'some files'}. That branch is "
                         f"not merged yet: do not merge it, but shape your change so the "
                         f"two fit, and tell me.")
        for it in items:
            both = sorted(mine & set(it["files"]))
            if both and it not in clash and not any(c["branch"] == it["branch"] for c in clash):
                facts.append(f"- {it['who']} ({it['branch']}"
                             f"{'' if it['pushed'] else ', not pushed yet'}) is also changing: "
                             f"{', '.join(both[:8])}. No textual conflict so far.")
        for f in facts:
            self.say(f, "warn" if "conflict with" in f else "")
        if not behind:
            self.say(f"Up to date with {default}."
                     + ("" if facts else " Nobody else's work in flight overlaps yours."), "")
            return
        await self._turn(SYNC_PROMPT.format(facts="\n".join(facts), base=f"origin/{default}"
                                            if base.startswith("refs/remotes/") else default))

    async def _handoff(self, arg: str) -> None:
        import time as _time

        from kaos.harness import inflight, shared
        root = self.session.workspace.root
        if self._needs_repo("hand off"):
            return
        branch = inflight._git(root, "symbolic-ref", "--short", "-q", "HEAD")[1] or "detached"
        slug = "".join(c if c.isalnum() else "-" for c in branch).strip("-")[:50]
        path = f"{shared.TEAM_DIR}/handoffs/{_time.strftime('%Y%m%d-%H%M%S')}-{slug}.md"
        await self._turn(HANDOFF_PROMPT.format(
            to=arg.strip() or "a teammate", path=path, branch=branch,
            now=_time.strftime("%Y-%m-%d %H:%M %Z").strip()))

    async def _pickup(self, arg: str) -> None:
        from kaos.harness import shared
        root = self.session.workspace.root
        notes = sorted((Path(root) / shared.TEAM_DIR / "handoffs").glob("*.md"))
        if not notes:
            self.say("There is no handoff note on this branch. Someone writes one with "
                     "/handoff; check out their branch (or git_pull) and try again.", "warn")
            return
        rels = [n.relative_to(root).as_posix() for n in reversed(notes)]      # newest first
        if arg and arg.strip() not in rels:
            self.say("That is not one of the handoff notes here.", "warn")
            arg = ""
        if not arg and len(rels) > 1:
            self._choose("/pickup", [(r, r.rsplit("/", 1)[-1] + ("  (newest)" if i == 0 else ""))
                                     for i, r in enumerate(rels[:20])],
                         "Pick the note to continue from.")
            return
        await self._turn(PICKUP_PROMPT.format(path=arg.strip() or rels[0]))

    async def _tasks(self, arg: str) -> None:
        listing = getattr(self.session.workspace, "background", None)
        rows = listing() if callable(listing) else []
        if not rows:
            self.say("No background commands are running.", "dim")
            return
        for r in rows:
            state = "running" if r.get("running") else f"exited {r.get('returncode')}"
            self.say(f"  {r.get('id')}  {state:<10} {str(r.get('command') or '')[:90]}", "")

    async def _todo(self, arg: str) -> None:
        items = self.session.todo
        if not items:
            self.say("The agent has not written a task list in this conversation.", "dim")
            return
        for it in items:
            box = {"done": "[x]", "in_progress": "[~]"}.get(it["status"], "[ ]")
            self.say(f"  {box} {it['text']}", "dim" if it["status"] == "done" else "")

    # ── team ─────────────────────────────────────────────────────────

    async def _second(self, arg: str) -> None:
        names = list(self._available())
        if not arg or arg.split()[0] not in names:
            if arg:
                self.say(f"There is no agent called '{arg.split()[0]}' here.", "warn")
            if not names:
                if self.hooks.get("desktop_ui"):
                    self.say("Connect a second agent in Settings.", "dim")
                    return
                self.say("No other agent is set up on this computer. `kaos up` shows what "
                         "is missing.", "dim")
                return
            self._choose("/second", [(n, n) for n in names],
                         "Pick the agent that reviews the next change.",
                         words=tuple(n.lower() for n in names))
            return
        self.reviewer = arg.split()[0]
        self.say(f"The next prompt gets a second opinion from {self.reviewer}.", "ok")

    async def _race(self, arg: str, mode: str = "race") -> None:
        names, task = self._split_agents(arg)
        if len(names) == 1:
            names = names * 2                       # one agent sampled twice
        if len(names) < 2 or not task:
            self.say(f"usage: /{mode} claude,codex <task>   (repeat an agent to sample it "
                     "twice). Agents here: " + ", ".join(self._available()), "dim")
            return
        team = self._team_runner()
        fn = team.converge if mode == "converge" else team.race
        res = await fn(task, names, verify_cmd=self.verify_cmd)
        for c in res.candidates:
            verdict = "error" if c.error else (
                "passed" if c.passed else "failed" if c.passed is False else "not checked")
            self.say(f"  {c.label} {c.agent:<10} {verdict:<12} {len(c.diff)} chars changed"
                     + (f" · {c.error[:80]}" if c.error else ""), "")
        if res.winner is not None:
            self.say(f"Applied {res.winner.label} ({res.winner.agent}): {res.reason}", "ok")
        else:
            self.say(f"Nothing applied: {res.reason}", "warn")
        self._hook("changed")

    async def _converge(self, arg: str) -> None:
        await self._race(arg, "converge")

    async def _swarm(self, arg: str) -> None:
        words = arg.split(" ", 1)
        workers = 3
        if words and words[0].isdigit():
            workers, arg = int(words[0]), (words[1] if len(words) > 1 else "")
        names, task = self._split_agents(arg)
        if not task:
            self.say("usage: /swarm [workers] [agents] <task>   e.g. /swarm 3 add type hints "
                     "to every module in src/", "dim")
            return
        names = names or [self._me()]
        if "confirm_swarm" in self.hooks and not await self.hooks["confirm_swarm"](names, workers):
            self.say("Parallel run declined. Editing requires Ask or Auto mode.", "warn")
            return
        self.say(f"Swarm: up to {workers} workers ({', '.join(names)}), each in its own copy "
                 "of the project.", "title")
        res = await self._team_runner().swarm(task, names, workers=workers,
                                       verify_cmd=self.verify_cmd)
        if res.pre_snapshot:
            report = [res.reason]
            for unit in res.units:
                files = ", ".join(unit["files"]) or unit["name"]
                report.append(f"{unit['agent']} · {files} · " +
                              ("applied" if unit["landed"] else "not applied"))
            self.session.record_parallel(task, "\n".join(report), res.pre_snapshot)
        for u in res.units:
            state = {True: "landed", False: "NOT landed", None: "no changes"}[u["landed"]]
            self.say(f"  {u['name']:<22} {u['agent']:<10} {state}"
                     + (f" · {u['note']}" if u["note"] and u["landed"] is not True else ""),
                     "" if u["landed"] is not False else "warn")
        self.say(res.reason, "error" if res.passed is False else
                 "warn" if not all(u["landed"] for u in res.units) or res.passed is None else "ok")
        if not self.verify_cmd:
            self.say("No test command is known, so the result was not checked. "
                     "/verify <command> sets one.", "dim")
        self._hook("changed")

    async def _teamwork(self, arg: str) -> None:
        names, task = self._split_agents(arg)
        if not task:
            self.say("usage: /teamwork [reviewer] <task>", "dim")
            return
        reviewer = names[0] if names else self._me()
        self.say(f"Teamwork: milestones built here, each reviewed by {reviewer}.", "title")
        res = await self._team_runner().teamwork(self.session, task, reviewer,
                                          verify_cmd=self.verify_cmd)
        for m in res.units:
            state = "failed its check" if m["passed"] is False else "done"
            self.say(f"  {m['name']:<22} {state}"
                     + (f" · {len(m['issues'])} review point(s) addressed"
                        if m["issues"] else ""), "" if m["passed"] is not False else "warn")
        self.say(res.reason, "ok" if res.passed is not False else "error")
        self._hook("changed")

    async def _boost(self, arg: str) -> None:
        words = arg.split(" ", 1)
        rounds = 2
        if words and words[0].isdigit():
            rounds, arg = int(words[0]), (words[1] if len(words) > 1 else "")
        names, task = self._split_agents(arg)
        if not task:
            self.say("usage: /boost [rounds] [challenger] <task>", "dim")
            return
        challenger = names[0] if names else self._me()
        self.say(f"Boost: build it, then {challenger} tries to break it "
                 f"(up to {rounds} rounds).", "title")
        res = await self._team_runner().boost(self.session, task, challenger, rounds=rounds,
                                       verify_cmd=self.verify_cmd)
        for issue in res.units[0]["issues"]:
            self.say(f"  raised: {issue}", "")
        self.say(res.reason + (" · check passed" if res.passed else
                               " · check FAILED" if res.passed is False else ""),
                 "ok" if res.passed is not False else "error")
        self._hook("changed")

    # ── learning and connectors ──────────────────────────────────────

    async def _lessons(self, arg: str) -> None:
        s = self.session
        entries = s.bank.entries(s.scope, status=("active", "pending"))
        if not entries:
            self.say("Nothing learned yet for this project.", "dim")
            return
        for e in entries[:30]:
            used = f"  used {e['uses']}× won {e['wins']}×" if e["uses"] else ""
            wait = "  (waiting for you)" if e["status"] == "pending" else ""
            self.say(f"  {e['entry_id'][-6:]} {e['layer']:<8} {e['text'][:150]}{used}{wait}",
                     "warn" if e["status"] == "pending" else "")
        if any(e["status"] == "pending" for e in entries):
            self.say("/accept or /reject lets you choose among the ones waiting.", "dim")
        else:
            self.say("/reject lets you remove one.", "dim")

    async def _dream(self, arg: str) -> None:
        from kaos.harness.plasticity import dream_proposals
        r = dream_proposals(self.afs, self.session.scope)
        for c in r["proposed"]:
            self.say(f"  {c['entry_id'][-6:]} proposed {c['kind']} ({c['sessions']} "
                     f"sessions): {c['text'][:150]}", "warn")
        for c in r["review"]:
            self.say(f"  {c['entry_id'][-6:]} consider /reject: {c['text'][:90]} — "
                     f"{c['reason']}", "")
        if not r["proposed"] and not r["review"]:
            self.say("Nothing to propose or review.", "dim")
        self._hook("changed")

    def _decide_entries(self, arg: str, status: str) -> None:
        s = self.session
        pool = s.bank.entries(s.scope, status=("pending", "active"), limit=2000)
        verb = "accept" if status == "active" else "reject"
        if not arg:
            # accepting is about what waits; rejecting may also remove one in use
            choose = [e for e in pool if e["status"] == "pending"] or \
                ([] if status == "active" else pool)
            choose = choose[:30]
            if not choose:
                self.say("Nothing is waiting for you." if status == "active"
                         else "Nothing learned yet for this project.", "dim")
                return
            waiting = any(e["status"] == "pending" for e in choose)
            self._choose(
                "/" + verb,
                [(e["entry_id"], e["text"][:150]
                  + ("  (waiting)" if e["status"] == "pending" else "")) for e in choose],
                f"Pick what to {verb}: one or several"
                + (", or type all (everything waiting)." if waiting else "."),
                words=("all",) if waiting else (), multi=True)
            return
        ids = [a.upper() for a in arg.split()]
        targets = [e for e in pool if e["status"] == "pending"] if arg == "all" else \
            [e for e in pool if any(e["entry_id"].endswith(i) for i in ids)]
        if not targets:
            self.say(f"No matching entry. /{verb} lists them.", "dim")
            return
        for e in targets:
            s.bank.set_status(s.scope, e["entry_id"], status, s.agent_id)
        self.say(f"{len(targets)} entr{'y' if len(targets) == 1 else 'ies'} "
                 f"{'accepted' if status == 'active' else 'rejected'}.", "ok")
        self._hook("changed")

    async def _accept(self, arg: str) -> None:
        self._decide_entries(arg, "active")

    async def _reject(self, arg: str) -> None:
        self._decide_entries(arg, "rejected")

    async def _learn(self, arg: str) -> None:
        if arg in ("on", "off"):
            self.session.learning = arg == "on"
        self.say(f"Learning is {'on' if self.session.learning else 'off'} for this "
                 "conversation.", "ok")
        self._hook("changed")

    async def _connectors(self, arg: str) -> None:
        from kaos.harness import connectors
        lines = connectors.status_lines(self.session.connector_status)
        if not lines and self.hooks.get("desktop_ui"):
            self.say("Open Connectors to add a connection.", "dim")
            return
        for line in lines or ["No connectors in this conversation. Add one with "
                              "`kaos connectors add` or in the app."]:
            self.say(line, "" if lines else "dim")


def split_args(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()
