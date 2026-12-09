"""The interactive terminal client for ``kaos chat``.

A full-screen session in the style people already know from Claude Code,
opencode and OpenHands: a scrolling transcript with streamed markdown, one
line per tool call, inline permission prompts, a slash-command menu, a mode
switch, and a status line — plus what is specific to KAOS: a side panel that
shows which memory was applied, what changed, and what the session learned.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from kaos._extras import require

require("textual", "ui", "The interactive chat client")
from rich.markup import escape  # noqa: E402
from rich.syntax import Syntax  # noqa: E402
from rich.text import Text  # noqa: E402
from textual import events  # noqa: E402
from textual.app import App, ComposeResult  # noqa: E402
from textual.binding import Binding  # noqa: E402
from textual.containers import Horizontal, Vertical, VerticalScroll  # noqa: E402
from textual.screen import ModalScreen  # noqa: E402
from textual.widgets import Input, Markdown, OptionList, SelectionList, Static  # noqa: E402
from textual.widgets.option_list import Option  # noqa: E402

from kaos.harness.session import Event, Permissions, Session  # noqa: E402
from kaos.router.resilience import retry_note  # noqa: E402
from kaos.harness import connectors as _connectors  # noqa: E402

SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
MODES = ["ask", "auto", "readonly"]
MODE_HINT = {"ask": "asks before edits and commands", "auto": "allows everything",
             "readonly": "refuses edits and commands"}

COMMANDS: list[tuple[str, str]] = [
    ("/help", "show commands and keys"),
    ("/undo", "roll the workspace back to before the last turn"),
    ("/diff", "show everything this session changed"),
    ("/verify", "<cmd> run tests; the exit code becomes the outcome"),
    ("/good", "mark the outcome as passed"),
    ("/bad", "mark the outcome as failed"),
    ("/second", "<agent> next prompt gets a second opinion, then a revision"),
    ("/race", "<a,b> <task> run agents in isolated worktrees; best one is applied"),
    ("/lessons", "what KAOS has learned for this repository"),
    ("/dream", "review what plasticity found: recurring failures, weak lessons"),
    ("/accept", "<id|all> accept pending lessons"),
    ("/reject", "<id> reject a lesson"),
    ("/learn", "on|off switch learning for this session"),
    ("/mode", "ask|auto|readonly permission mode (or shift+tab)"),
    ("/connectors", "what this conversation is connected to, and its ready-made prompts"),
    ("/side", "show or hide the session panel (ctrl+b)"),
    ("/clear", "clear the transcript (the journal keeps everything)"),
    ("/exit", "finish the session"),
]

KIND_ICON = {"read": "read", "search": "search", "edit": "edit", "delete": "delete",
             "move": "move", "execute": "run", "fetch": "fetch", "think": "think"}


class PromptInput(Input):
    """Single-line prompt with history on up/down."""

    def __init__(self, **kw: Any):
        super().__init__(**kw)
        self.history: list[str] = []
        self._cursor = 0

    def remember(self, text: str) -> None:
        if text and (not self.history or self.history[-1] != text):
            self.history.append(text)
        self._cursor = len(self.history)

    def on_key(self, event: events.Key) -> None:
        if event.key == "up" and self.history:
            self._cursor = max(0, self._cursor - 1)
            self.value = self.history[self._cursor]
            self.cursor_position = len(self.value)
            event.stop()
        elif event.key == "down" and self.history:
            self._cursor = min(len(self.history), self._cursor + 1)
            self.value = self.history[self._cursor] if self._cursor < len(self.history) else ""
            self.cursor_position = len(self.value)
            event.stop()


class ToolLine(Static):
    """One tool call: spinner while running, ✓ or ✗ when done."""

    def __init__(self, kind: str, title: str):
        super().__init__(classes="tool")
        self.kind, self.title, self.state, self.output = kind or "tool", title, "run", ""
        self.frame = 0
        self.refresh_line()

    def refresh_line(self) -> None:
        mark = {"run": (SPINNER[self.frame % len(SPINNER)], "cyan"),
                "ok": ("✓", "green"), "fail": ("✗", "red")}[self.state]
        t = Text()
        t.append(f"  {mark[0]} ", style=mark[1])
        t.append(f"{KIND_ICON.get(self.kind, self.kind):<7}", style="bold " + mark[1])
        first = (self.title.strip().splitlines() or [""])[0]
        shown = first[:96] + ("…" if len(first) > 96 or "\n" in self.title.strip() else "")
        t.append(" " + shown, style="dim" if self.state != "fail" else "")
        if self.state == "fail" and self.output.strip():
            for line in self.output.strip().splitlines()[:6]:
                t.append("\n      " + line[:200], style="red")
        self.update(t)

    def finish(self, ok: bool, output: str) -> None:
        self.state, self.output = ("ok" if ok else "fail"), output or ""
        self.refresh_line()


class LessonsScreen(ModalScreen[list[str]]):
    """End-of-session review: tick what future sessions should be told."""

    BINDINGS = [Binding("escape", "skip", "Later"), Binding("ctrl+s", "save", "Save")]

    def __init__(self, cards: list[dict]):
        super().__init__()
        self.cards = [c for c in cards if c["accepted"] and c["status"] == "pending"]

    def compose(self) -> ComposeResult:
        with Vertical(id="lessons-box"):
            yield Static("[b]Learned from this session[/b]\n"
                         "[dim]Ticked entries are given to future sessions in this repository. "
                         "Nothing is used unless you accept it.[/dim]", id="lessons-title")
            yield SelectionList[str](*[
                (Text(("lesson  " if c["kind"] == "lesson" else "fact    ")
                      + ((c["subject"] + ": ") if c.get("subject") and c["kind"] == "fact" else "")
                      + c["text"]), c["entry_id"], True) for c in self.cards], id="lessons-list")
            yield Static("[dim]space[/dim] toggle   [dim]enter / ctrl+s[/dim] save   "
                         "[dim]esc[/dim] decide later", id="lessons-keys")

    def on_mount(self) -> None:
        self.query_one(SelectionList).focus()

    def on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.stop()
            self.action_save()

    def action_save(self) -> None:
        self.dismiss(list(self.query_one(SelectionList).selected))

    def action_skip(self) -> None:
        self.dismiss(None)


class ChatApp(App[dict]):
    CSS = """
    Screen { layout: vertical; background: $background; }
    #top { height: 1; padding: 0 1; background: $panel; color: $text-muted;
           text-wrap: nowrap; text-overflow: ellipsis; }
    #body { height: 1fr; }
    #log { width: 1fr; padding: 1 2 0 2; scrollbar-size-vertical: 1; }
    #side { width: 36; height: 100%; border-left: solid $panel; padding: 1 1 0 2; display: none; }
    #side.open { display: block; }
    .user { margin: 1 0 1 0; padding: 0 1; background: $boost; color: $text; }
    .assistant { margin: 1 0 0 0; padding: 0; background: transparent; }
    .assistant MarkdownFence { margin: 1 0; }
    .tool { margin: 0; }
    .note { margin: 1 0 0 0; color: $text-muted; }
    .perm { margin: 1 0 0 0; padding: 0 1; border-left: thick $warning; }
    .diff { margin: 1 0 0 0; }
    #slash { height: auto; max-height: 9; margin: 0 2; border: round $panel; display: none; }
    #slash.open { display: block; }
    #prompt { margin: 0 1; border: round $primary; }
    #prompt.busy { border: round $panel; }
    #status { height: 1; padding: 0 2; color: $text-muted;
              text-wrap: nowrap; text-overflow: ellipsis; }
    #lessons-box { width: 90%; max-width: 110; height: auto; max-height: 80%;
                   border: round $primary; background: $surface; padding: 1 2; }
    LessonsScreen { align: center middle; }
    #lessons-list { height: auto; max-height: 20; margin: 1 0; border: none; }
    """

    BINDINGS = [
        Binding("ctrl+c", "interrupt_or_quit", "Interrupt / quit", priority=True),
        Binding("ctrl+d", "finish", "Finish", priority=True),
        Binding("escape", "interrupt", "Interrupt"),
        Binding("shift+tab", "cycle_mode", "Mode", priority=True),
        Binding("ctrl+b", "toggle_side", "Panel", priority=True),
        Binding("ctrl+o", "toggle_verbose", "Tool output", priority=True),
    ]

    def __init__(self, afs, workspace, backend, *, mode: str = "ask", learning: bool = True,
                 verify_cmd: str | None = None, auto_accept: bool = False,
                 config: dict | None = None, router=None, resume: str | None = None,
                 sandbox_agent: bool = False, side: bool = True):
        super().__init__()
        self.afs, self.workspace, self.backend = afs, workspace, backend
        self.verify_cmd, self.auto_accept = verify_cmd, auto_accept
        self.config, self.router, self.sandbox_agent = config or {}, router, sandbox_agent
        self.session = Session(afs, workspace, backend, learning=learning,
                               permissions=Permissions(mode, ask=self._ask),
                               on_event=self._on_event, session_id=resume,
                               connectors=_connectors.active(workspace.root))
        self._side_open = side
        self._busy = False
        self._started = False
        self._assistant: Markdown | None = None
        self._assistant_text = ""
        self._dirty = False
        self._tools: dict[str, ToolLine] = {}
        self._perm: asyncio.Future | None = None
        self._perm_widget: Static | None = None
        self._perm_head = ""
        self._reviewer: str | None = None
        self._verbose = False
        self._last_ctrl_c = 0.0
        self._frame = 0
        self._turn_started = 0.0
        self._pending_cards: list[dict] = []
        self._finishing = False

    # ── layout ───────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        yield Static("", id="top")
        with Horizontal(id="body"):
            yield VerticalScroll(id="log")
            yield Static("", id="side", classes="open" if self._side_open else "")
        yield OptionList(id="slash")
        yield PromptInput(placeholder="Connecting to the agent…", id="prompt", disabled=True)
        yield Static("", id="status")

    def on_mount(self) -> None:
        self.title = "KAOS"
        self.query_one("#slash", OptionList).can_focus = False
        self.set_interval(0.08, self._tick)
        self._render_top()
        self._render_status()
        self.run_worker(self._start(), exclusive=True, group="session")

    async def _start(self) -> None:
        try:
            await self.session.start()
        except Exception as e:  # noqa: BLE001
            self._note(f"[red]Could not start the agent:[/red] {escape(str(e))}\n"
                       "[dim]Run `kaos up` to see which agents are ready. Press ctrl+c to quit.[/dim]")
            return
        self._started = True
        s = self.session
        banner = (f"[b]KAOS[/b] · {escape(s.backend.name)} · session {s.agent_id[-8:]}"
                  + ("  [dim](resumed)[/dim]" if s._resumed else ""))
        known = (len(s.applied_entries) or len(s.bank.lessons(s.scope))
                 + len(s.bank.entries(s.scope, layer="state", kind="fact"))) if s.learning else 0
        if known:
            banner += (f"\n[dim]{known} memory entries from earlier sessions are on hand; "
                       "the ones that fit your task go to the agent with it "
                       "(see the panel, ctrl+b).[/dim]")
        elif not s.learning:
            banner += "\n[dim]Learning is off: this session is journaled and nothing more.[/dim]"
        if s.learning and not s._resumed:
            try:
                from kaos.harness import autopilot
                ask = autopilot.verify_question(self.afs, s.scope, s.workspace.root,
                                                getattr(self, "config", None))
            except Exception:  # noqa: BLE001
                ask = None
            if ask is not None:
                banner += ("\n[yellow]KAOS cannot score its work here yet.[/yellow] [dim]Run the "
                           "tests once with /verify "
                           + escape(ask["suggested"] or "<your test command>")
                           + " and it will use that command from then on.[/dim]")
        banner += "\n[dim]Type a task. / for commands · shift+tab changes the permission mode.[/dim]"
        self._note(banner)
        for m in s.transcript[-6:] if s._resumed else []:
            if m["role"] == "user":
                self._mount(Static(Text("› " + m["text"]), classes="user"))
            else:
                self._mount(Markdown(m["text"], classes="assistant"))
        self._render_top()
        self._render_side()
        self._set_busy(False)

    # ── small render helpers ─────────────────────────────────────────

    def _q(self, selector: str, kind):
        """Look a widget up on the main screen (a modal may be on top) and
        return None while the app is starting up or shutting down."""
        try:
            base = self.screen_stack[0] if self.screen_stack else self.screen
            return base.query_one(selector, kind)
        except Exception:  # noqa: BLE001 — NoMatches / no screen during teardown
            return None

    @property
    def log_view(self) -> VerticalScroll | None:
        return self._q("#log", VerticalScroll)

    def _mount(self, widget) -> None:
        log = self.log_view
        if log is None:
            return
        log.mount(widget)
        log.scroll_end(animate=False)

    def _note(self, markup: str) -> None:
        self._mount(Static(markup, classes="note"))

    def _render_top(self) -> None:
        ws = self.workspace
        sb = ws.sandbox if ws.sandbox != "none" else "no sandbox"
        import os
        root = str(ws.root)
        home = os.path.expanduser("~")
        if root == home or root.startswith(home + os.sep):
            root = "~" + root[len(home):]
        if len(root) > 60:                    # keep the end: that is the project
            root = "…/" + "/".join(root.split(os.sep)[-3:])
        top = self._q("#top", Static)
        if top is not None:
            top.update(f"[b]KAOS[/b]  {escape(self.backend.name)}  ·  {escape(root)}  ·  {sb}")

    def _render_status(self) -> None:
        s = self.session
        mode = s.permissions.mode
        color = {"ask": "yellow", "auto": "green", "readonly": "cyan"}[mode]
        parts = [f"[{color}]● {mode}[/{color}] [dim]{MODE_HINT[mode]}[/dim]",
                 f"learning {'on' if s.learning else 'off'}"]
        usage = s._usage or {}
        if usage.get("used") and usage.get("size"):
            parts.append(f"context {usage['used'] * 100 // usage['size']}%")
        elif usage.get("total_tokens"):
            parts.append(f"{usage['total_tokens']:,} tokens")
        cost = (usage.get("cost") or {}).get("amount") if isinstance(usage.get("cost"), dict) else None
        if cost:
            parts.append(f"${cost:.2f}")
        if self._perm is not None:
            # a pending question outranks the spinner: the agent is waiting on you
            parts.insert(0, "[yellow]waiting for your answer[/yellow] [dim]y · a · n[/dim]")
        elif self._busy:
            secs = int(time.time() - self._turn_started)
            lead = (f"[cyan]{SPINNER[self._frame % len(SPINNER)]} working {secs}s[/cyan] "
                    "[dim]esc to interrupt[/dim]")
            parts.insert(0, lead)
        else:
            parts.append("[dim]/ commands · ctrl+b panel · ctrl+c twice to finish[/dim]")
        status = self._q("#status", Static)
        if status is not None:
            status.update("  ·  ".join(parts))

    def _render_side(self) -> None:
        s = self.session
        side = self._q("#side", Static)
        if not self._started or side is None:
            return
        out = [f"[b]Session[/b] [dim]{s.agent_id[-8:]}[/dim]",
               f"{s.turns} turns · {s.tool_calls} tools · {s.tool_errors} errors"]
        if s.outcome:
            out.append("outcome " + ("[green]pass[/green]" if s.outcome == "pass" else "[red]fail[/red]"))
        out.append("")
        shown = [s.bank.get(i) for i in s.applied_entries[:8]]
        title = "Memory applied"
        if s.learning and not s.applied_entries and getattr(s, "_memory_pending", False):
            # nothing is sent until the task is known; show what is on hand
            shown = (s.bank.lessons(s.scope)
                     + s.bank.entries(s.scope, layer="state", kind="fact"))[:8]
            title = "Memory on hand"
        out.append(f"[b]{title}[/b] [dim]({len(s.applied_entries) or len(shown)})[/dim]")
        if not s.learning:
            out.append("[dim]learning is off[/dim]")
        elif not shown:
            out.append("[dim]nothing yet — it fills in as you work[/dim]")
        for e in shown:
            if e:
                tag = "lesson" if e["kind"] == "lesson" else "state"
                out.append(f"[dim]{tag}[/dim] {escape(e['text'][:110])}")
        if s.skill_cards:
            out.append("")
            out.append(f"[b]Skills applied[/b] [dim]({len(s.skill_cards)})[/dim]")
            out += [f"[dim]{c['wins']}/{c['uses']}[/dim] {escape(c['name'][:40])}"
                    for c in s.skill_cards]
        try:
            changed = s.workspace.changed_files(s.start_snapshot) if s.start_snapshot else []
        except Exception:  # noqa: BLE001
            changed = []
        out.append("")
        out.append(f"[b]Changed[/b] [dim]({len(changed)})[/dim]")
        out += [escape(f) for f in changed[:12]] or ["[dim]no files changed[/dim]"]
        if len(changed) > 12:
            out.append(f"[dim]… {len(changed) - 12} more[/dim]")
        pending = s.bank.entries(s.scope, status="pending", limit=20)
        if pending:
            out.append("")
            out.append(f"[b]Waiting for review[/b] [dim]({len(pending)})[/dim]")
            out += [f"[yellow]{e['entry_id'][-6:]}[/yellow] {escape(e['text'][:90])}"
                    for e in pending[:5]]
            out.append("[dim]/accept all · /reject <id>[/dim]")
        side.update("\n".join(out))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        prompt = self._q("#prompt", PromptInput)
        if prompt is None:
            return
        prompt.disabled = busy or not self._started
        prompt.set_class(busy, "busy")
        prompt.placeholder = "Working… esc to interrupt" if busy else \
            "Ask for a change, or / for commands"
        if not busy and self._started and self._perm is None:
            prompt.focus()
        self._render_status()

    def _tick(self) -> None:
        self._frame += 1
        if self._dirty and self._assistant is not None and self._assistant.is_mounted:
            self._dirty = False
            self._assistant.update(self._assistant_text)
            if self.log_view is not None:
                self.log_view.scroll_end(animate=False)
        if self._busy:
            for t in self._tools.values():
                if t.state == "run":
                    t.frame = self._frame
                    t.refresh_line()
            if self._frame % 3 == 0:
                self._render_status()

    # ── session events ───────────────────────────────────────────────

    def _on_event(self, ev: Event) -> None:
        d = ev.data
        if ev.type == "text":
            if self._assistant is None:
                self._assistant_text = d["text"]
                self._assistant = Markdown(d["text"], classes="assistant")
                self._mount(self._assistant)
                return
            self._assistant_text += d["text"]
            self._dirty = True
        elif ev.type == "tool_call":
            self._close_assistant()
            tid = str(d.get("id"))
            title = str(d.get("title") or "")
            if tid in self._tools:
                if title and title not in ("Terminal",):
                    self._tools[tid].title = title
                    self._tools[tid].refresh_line()
                return
            line = ToolLine(str(d.get("kind") or "tool"), title)
            self._tools[tid] = line
            self._mount(line)
        elif ev.type == "tool_update":
            line = self._tools.get(str(d.get("id")))
            if line is not None:
                if d.get("title"):
                    line.title = str(d["title"])
                out = d.get("output") or ""
                line.finish(bool(d.get("ok")), out)
                if self._verbose and d.get("ok") and out.strip():
                    self._mount(Static(Text("      " + "\n      ".join(
                        out.strip().splitlines()[:12]), style="dim"), classes="tool"))
        elif ev.type == "plan":
            entries = d.get("entries") or []
            if entries:
                marks = {"completed": "[green]✓[/green]", "in_progress": "[cyan]›[/cyan]"}
                self._note("\n".join(
                    f"  {marks.get(e.get('status'), '[dim]○[/dim]')} {escape(str(e.get('content', '')))}"
                    for e in entries[:12]))
        elif ev.type == "usage":
            self._render_status()
        elif ev.type == "connectors":
            for line in _connectors.status_lines(d["connectors"]):
                self._note(f"[dim]{line}[/dim]")
        elif ev.type == "retry":
            self._note(f"[dim]{retry_note(d)}[/dim]")
        elif ev.type == "memory":
            pick = (f"{d['lessons']} of {d['total_lessons']} lessons chosen for this task"
                    if d.get("ranked") else f"{d['lessons']} lessons")
            self._note(f"[dim]memory: {pick}, {d['facts']} project facts "
                       "(see the panel, ctrl+b)[/dim]")
            self._render_side()
        elif ev.type == "skills":
            names = ", ".join(escape(c["name"]) for c in d.get("skills") or [])
            self._note(f"[dim]skills from the library shown to the agent: {names}[/dim]")
            self._render_side()
        elif ev.type == "error":
            self._note(f"[red]{escape(str(d.get('message')))}[/red]")

    def _close_assistant(self) -> None:
        if self._assistant is not None:
            md, text = self._assistant, self._assistant_text
            if self._dirty:
                # the widget may still be mounting; queue the final text on
                # its own message pump so it lands after the mount
                md.call_after_refresh(md.update, text)
            self._assistant = None
            self._dirty = False

    # ── permissions ──────────────────────────────────────────────────

    async def _ask(self, req: dict):
        self._close_assistant()
        self._perm = asyncio.get_running_loop().create_future()
        self._perm_head = (f"[yellow]Allow {escape(str(req['kind']))}?[/yellow]  "
                           f"{escape(str(req['title'])[:300])}")
        self._perm_widget = Static(
            self._perm_head + "\n[b]y[/b] yes   [b]a[/b] always for this kind   [b]n[/b] no",
            classes="perm")
        self._mount(self._perm_widget)
        self._render_status()
        self.screen.focus()
        try:
            return await self._perm
        finally:
            self._perm = None
            self._render_status()

    def on_key(self, event: events.Key) -> None:
        if self._perm is None or self._perm.done():
            return
        answer = {"y": True, "enter": True, "a": "always", "n": False, "escape": False}.get(event.key)
        if answer is None:
            return
        event.stop()
        label = {True: "[green]allowed[/green]", "always": "[green]always allowed[/green]",
                 False: "[red]denied[/red]"}[answer]
        if self._perm_widget is not None:
            self._perm_widget.update(f"{self._perm_head}  → {label}")
        self._perm.set_result(answer)

    # ── input ────────────────────────────────────────────────────────

    def on_input_changed(self, event: Input.Changed) -> None:
        menu = self.query_one("#slash", OptionList)
        v = event.value
        if v.startswith("/") and " " not in v:
            hits = [(c, h) for c, h in self._commands() if c.startswith(v)]
            menu.clear_options()
            for c, h in hits[:8]:
                menu.add_option(Option(f"[b]{c}[/b]  [dim]{escape(h)}[/dim]", id=c))
            menu.set_class(bool(hits), "open")
            if hits:
                menu.highlighted = 0
        else:
            menu.set_class(False, "open")

    def _commands(self) -> list[tuple[str, str]]:
        """Built-in commands plus the prompts this conversation's connectors offer."""
        status = self.session.connector_status if self.session else []
        return COMMANDS + [(p, f"prompt from the {c['name']} connector")
                           for c in status for p in c.get("prompts") or []]

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        prompt = self.query_one("#prompt", PromptInput)
        menu = self.query_one("#slash", OptionList)
        if text.startswith("/") and " " not in text and menu.has_class("open"):
            hits = [c for c, _ in self._commands() if c.startswith(text)]
            if hits and text not in hits and len(hits) >= 1:
                prompt.value = hits[0] + " "
                prompt.cursor_position = len(prompt.value)
                return
        prompt.value = ""
        menu.set_class(False, "open")
        if not text or self._busy or not self._started:
            return
        prompt.remember(text)
        status = self.session.connector_status if self.session else []
        if text.startswith("/") and not _connectors.is_prompt(text, status):
            await self._command(text)
        else:
            self._send(text)

    def _send(self, text: str) -> None:
        self._mount(Static(Text("› " + text), classes="user"))
        self._turn_started = time.time()
        self._set_busy(True)
        self.run_worker(self._turn(text), exclusive=True, group="turn")

    async def _turn(self, text: str) -> None:
        s = self.session
        try:
            if self._reviewer:
                from kaos.harness.consensus import ConsensusBuilder
                reviewer, self._reviewer = self._reviewer, None
                cb = ConsensusBuilder(self.afs, self.workspace, config=self.config,
                                      router=self.router, sandbox_agent=self.sandbox_agent)
                res = await cb.second_opinion(s, text, reviewer, verify_cmd=self.verify_cmd)
                self._close_assistant()
                issues = "".join(f"\n  - {escape(i)}" for i in res.review.get("issues", []))
                self._note(f"[b]Second opinion ({escape(reviewer)}):[/b] {escape(res.reason)}{issues}")
            else:
                result = await s.prompt(text)
                self._close_assistant()
                if result.stop_reason not in ("end_turn",):
                    self._note(f"[dim]stopped: {escape(result.stop_reason)}[/dim]")
                if result.changed_files:
                    files = ", ".join(result.changed_files[:6])
                    more = f" +{len(result.changed_files) - 6}" if len(result.changed_files) > 6 else ""
                    self._note(f"[dim]changed {escape(files)}{more} · {result.duration_ms / 1000:.0f}s"
                               " · /diff to review · /undo to revert[/dim]")
        except asyncio.CancelledError:
            self._close_assistant()
            self._note("[dim]interrupted[/dim]")
            raise
        except Exception as e:  # noqa: BLE001
            self._close_assistant()
            self._note(f"[red]{escape(type(e).__name__)}: {escape(str(e))}[/red]")
        finally:
            for t in self._tools.values():
                if t.state == "run":
                    t.finish(False, "interrupted")
            self._tools.clear()
            self._render_side()
            self._set_busy(False)

    # ── slash commands ───────────────────────────────────────────────

    async def _command(self, line: str) -> None:
        s = self.session
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        if cmd in ("/exit", "/quit"):
            await self.action_finish()
        elif cmd == "/help":
            rows = "\n".join(f"  [b]{c:<9}[/b] [dim]{escape(h)}[/dim]" for c, h in COMMANDS)
            self._note(rows + "\n\n  [dim]shift+tab mode · esc interrupt · ctrl+b panel · "
                       "ctrl+o tool output · ctrl+c twice to quit[/dim]")
        elif cmd == "/undo":
            self._note("[dim]rolled back the last turn[/dim]" if s.undo()
                       else "[dim]nothing to undo[/dim]")
            self._render_side()
        elif cmd == "/diff":
            diff = s.diff()
            self._mount(Static(Syntax(diff, "diff", theme="ansi_dark", word_wrap=True),
                               classes="diff") if diff.strip()
                        else Static("[dim]no changes in this session[/dim]", classes="note"))
        elif cmd == "/verify":
            command = arg or self.verify_cmd
            if not command:
                self._note("[dim]usage: /verify <test command>[/dim]")
                return
            self.verify_cmd = command
            self._turn_started = time.time()
            self._set_busy(True)
            self.run_worker(self._verify(command), exclusive=True, group="turn")
        elif cmd in ("/good", "/bad"):
            s.set_outcome("pass" if cmd == "/good" else "fail", "user")
            self._note(f"[dim]outcome recorded: {s.outcome}[/dim]")
            self._render_side()
        elif cmd == "/second":
            self._reviewer = arg or None
            self._note(f"[dim]the next prompt gets a second opinion from {escape(arg)}[/dim]"
                       if arg else "[dim]usage: /second <agent>[/dim]")
        elif cmd == "/race":
            agents, _, task = arg.partition(" ")
            names = [a for a in agents.split(",") if a]
            if len(names) < 2 or not task.strip():
                self._note("[dim]usage: /race claude,codex <task>   (repeat an agent to "
                           "sample it twice)[/dim]")
                return
            self._mount(Static(Text(f"› race {agents}: {task.strip()}"), classes="user"))
            self._turn_started = time.time()
            self._set_busy(True)
            self.run_worker(self._race(names, task.strip()), exclusive=True, group="turn")
        elif cmd == "/lessons":
            entries = s.bank.entries(s.scope, status=("active", "pending"))
            if not entries:
                self._note("[dim]nothing learned yet for this repository[/dim]")
            else:
                self._note("\n".join(
                    f"  [{'yellow' if e['status'] == 'pending' else 'green'}]{e['entry_id'][-6:]}"
                    f"[/] [dim]{e['layer']}[/dim] {escape(e['text'][:150])}"
                    + (f" [dim]used {e['uses']}× won {e['wins']}×[/dim]" if e["uses"] else "")
                    for e in entries[:30]))
        elif cmd == "/dream":
            from kaos.harness.plasticity import dream_proposals
            r = dream_proposals(self.afs, s.scope)
            lines = [f"  [yellow]{c['entry_id'][-6:]}[/yellow] [dim]proposed {c['kind']} "
                     f"({c['sessions']} sessions)[/dim] {escape(c['text'][:150])}"
                     for c in r["proposed"]]
            lines += [f"  [red]{c['entry_id'][-6:]}[/red] [dim]consider /reject:[/dim] "
                      f"{escape(c['text'][:90])} [dim]— {escape(c['reason'])}[/dim]"
                      for c in r["review"]]
            self._note("\n".join(lines) if lines else
                       "[dim]plasticity found nothing to propose or review[/dim]")
            self._render_side()
        elif cmd in ("/accept", "/reject"):
            self._decide(arg, "active" if cmd == "/accept" else "rejected")
        elif cmd == "/learn":
            if arg in ("on", "off"):
                s.learning = arg == "on"
            self._note(f"[dim]learning {'on' if s.learning else 'off'}[/dim]")
            self._render_status()
            self._render_side()
        elif cmd == "/mode":
            if arg in MODES:
                s.permissions.mode = arg
                self._render_status()
            else:
                self._note("[dim]usage: /mode ask|auto|readonly[/dim]")
        elif cmd == "/connectors":
            for line in _connectors.status_lines(s.connector_status) or [
                    "no connectors in this conversation — add one with `kaos connectors`"]:
                self._note(f"[dim]{escape(line)}[/dim]")
        elif cmd == "/side":
            self.action_toggle_side()
        elif cmd == "/clear" and self.log_view is not None:
            await self.log_view.remove_children()
        else:
            self._note(f"[dim]unknown command {escape(cmd)} — /help[/dim]")

    def _decide(self, arg: str, status: str) -> None:
        s = self.session
        pending = s.bank.entries(s.scope, status=("pending", "active"), limit=2000)
        if arg == "all":
            targets = [e for e in pending if e["status"] == "pending"]
        else:
            targets = [e for e in pending if arg and e["entry_id"].endswith(arg.upper())]
        if not targets:
            self._note("[dim]no matching entry — /lessons lists ids[/dim]")
            return
        for e in targets:
            s.bank.set_status(s.scope, e["entry_id"], status, s.agent_id)
        self._note(f"[dim]{len(targets)} entr{'y' if len(targets) == 1 else 'ies'} "
                   f"{'accepted' if status == 'active' else 'rejected'}[/dim]")
        self._render_side()

    async def _verify(self, command: str) -> None:
        try:
            ok = await asyncio.to_thread(self.session.verify, command)
            tail = "\n".join(self.session.last_verify_output.strip().splitlines()[-12:])
            self._note(f"[dim]$ {escape(command)}[/dim]\n{escape(tail)}\n"
                       + ("[green]PASS[/green]" if ok else "[red]FAIL[/red]"))
        finally:
            self._render_side()
            self._set_busy(False)

    async def _race(self, names: list[str], task: str) -> None:
        from kaos.harness.consensus import ConsensusBuilder
        lines: dict[str, Static] = {}

        def progress(label: str, ev: Event) -> None:
            if label not in lines:
                lines[label] = Static("", classes="tool")
                self._mount(lines[label])
            if ev.type == "tool_call" and not ev.data.get("retitle"):
                lines[label].update(Text.from_markup(
                    f"  [cyan]{SPINNER[self._frame % len(SPINNER)]}[/cyan] [b]{label}[/b] "
                    f"[dim]{escape(str(ev.data.get('title') or '')[:120])}[/dim]"))
            elif ev.type == "turn_end":
                lines[label].update(Text.from_markup(
                    f"  [green]✓[/green] [b]{label}[/b] [dim]finished · "
                    f"{len(ev.data.get('changed_files') or [])} files changed[/dim]"))
        try:
            cb = ConsensusBuilder(self.afs, self.workspace, config=self.config, router=self.router,
                                  sandbox_agent=self.sandbox_agent, on_event=progress)
            res = await cb.race(task, names, verify_cmd=self.verify_cmd)
            rows = []
            for c in sorted(res.candidates, key=lambda c: c.label):
                v = "—" if c.passed is None else ("[green]pass[/green]" if c.passed else "[red]fail[/red]")
                if c.error:
                    v = "[red]error[/red]"
                star = "[b]★[/b]" if res.winner is c else " "
                rows.append(f"  {star} {c.label}  {escape(c.agent):<10} {v}   "
                            f"[dim]{c.tool_calls} tools · {len(c.diff)} chars[/dim]")
            self._note("\n".join(rows) + f"\n  {escape(res.reason)}"
                       + ("\n  [green]Winner's change applied.[/green] [dim]/diff to review[/dim]"
                          if res.applied else ""))
            if not self.verify_cmd:
                self._note("[dim]No test command set: the blind judge decided alone. "
                           "Set one with /verify <cmd> for races decided by tests.[/dim]")
        except Exception as e:  # noqa: BLE001
            self._note(f"[red]{escape(type(e).__name__)}: {escape(str(e))}[/red]")
        finally:
            self._render_side()
            self._set_busy(False)

    # ── actions ──────────────────────────────────────────────────────

    def action_cycle_mode(self) -> None:
        p = self.session.permissions
        p.mode = MODES[(MODES.index(p.mode) + 1) % len(MODES)]
        self._render_status()

    def action_toggle_side(self) -> None:
        side = self._q("#side", Static)
        if side is not None:
            side.toggle_class("open")
            self._render_side()

    def action_toggle_verbose(self) -> None:
        self._verbose = not self._verbose
        self._note(f"[dim]tool output {'shown' if self._verbose else 'hidden'}[/dim]")

    async def action_interrupt(self) -> None:
        if self._busy:
            await self.session.cancel()
            self.workers.cancel_group(self, "turn")

    async def action_interrupt_or_quit(self) -> None:
        if self._busy:
            await self.action_interrupt()
            return
        now = time.time()
        if now - self._last_ctrl_c < 2 or not self._started:
            await self.action_finish()
        else:
            self._last_ctrl_c = now
            self._note("[dim]press ctrl+c again to finish the session[/dim]")

    async def action_finish(self) -> None:
        if self._finishing:
            return
        self._finishing = True
        self.run_worker(self._finish(), exclusive=True, group="session")

    async def _finish(self) -> None:
        s = self.session
        cards: list[dict] = []
        if self._started and s.learning and s.turns:
            from kaos.harness.autopilot import wrap_up
            self._turn_started = time.time()
            self._set_busy(True)
            self._note("[dim]reflecting on this session…[/dim]")
            try:
                cards = (await wrap_up(s, self.config,
                                       "auto" if self.auto_accept else "review"))["cards"]
            except Exception:  # noqa: BLE001
                cards = []
            self._set_busy(False)
            reviewable = [c for c in cards if c["accepted"] and c["status"] == "pending"]
            if reviewable:
                chosen = await self.push_screen_wait(LessonsScreen(cards))
                if chosen is not None:
                    for c in reviewable:
                        s.bank.set_status(s.scope, c["entry_id"],
                                          "active" if c["entry_id"] in chosen else "rejected",
                                          s.agent_id)
        loop: dict = {}
        try:
            await s.close()
            if self._started and s.learning:
                from kaos.harness.autopilot import cycle
                loop = cycle(self.afs, s.scope, "auto" if self.auto_accept else "review")
        except Exception:  # noqa: BLE001
            pass
        self.exit({"session_id": s.agent_id, "turns": s.turns, "outcome": s.outcome,
                   "proposals": len(cards),
                   "learned": len([c for c in cards if c["accepted"]
                                   and c["status"] == "active"]) + len(loop.get("learned", [])),
                   "retired": len(loop.get("retired", [])),
                   "accepted": len(s.bank.entries(s.scope, status="active", limit=5000))})
