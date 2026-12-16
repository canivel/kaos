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
from kaos.harness import commands as _commands  # noqa: E402
from kaos.harness import connectors as _connectors  # noqa: E402
from kaos.harness import hooks as _hooks  # noqa: E402

SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
MODES = ["ask", "auto", "readonly", "plan"]
MODE_HINT = {"ask": "asks before edits and commands", "auto": "allows everything",
             "readonly": "refuses edits and commands",
             "plan": "looks and proposes; /go to build"}
MODE_COLOR = {"ask": "yellow", "auto": "green", "readonly": "cyan", "plan": "magenta"}

# what only this client does; everything else is kaos.harness.commands
LOCAL_COMMANDS: list[tuple[str, str]] = [
    ("/side", "show or hide the session panel (ctrl+b)"),
    ("/clear", "clear the screen (the conversation and its journal are kept)"),
]
STYLE = {"dim": "[dim]{}[/dim]", "ok": "[green]{}[/green]", "warn": "[yellow]{}[/yellow]",
         "error": "[red]{}[/red]", "title": "[b]{}[/b]", "": "{}"}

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
        # a list to pick from is open and nothing is typed: the keys drive it
        handle = getattr(self.app, "_choice_key", None)
        if handle is not None and not self.value and handle(event.key):
            event.stop()
            event.prevent_default()
            return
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
                 sandbox_agent: bool = False, side: bool = True,
                 budget: dict | None = None):
        super().__init__()
        self.afs, self.workspace, self.backend = afs, workspace, backend
        self.auto_accept = auto_accept
        self.config, self.router, self.sandbox_agent = config or {}, router, sandbox_agent
        self.session = Session(afs, workspace, backend, learning=learning,
                               permissions=Permissions(mode, ask=self._ask),
                               on_event=self._on_event, session_id=resume,
                               connectors=_connectors.active(workspace.root),
                               hooks=_hooks.load(self.config), remote=True,
                               budget=budget, config=self.config)
        if hasattr(backend, "plan"):
            backend.plan = mode == "plan"
        self.cmds = _commands.Commands(
            self.session, afs, self.config, self._say, router=router,
            sandbox_agent=sandbox_agent, verify_cmd=verify_cmd,
            hooks={"exit": lambda: self.call_later(self.action_finish),
                   "choice": self._on_choice,
                   "mode_changed": lambda m: self._render_status(),
                   "changed": self._refresh_panels, "model_changed": self._render_status,
                   "renamed": lambda n: self._render_top()})
        self._queue: list[str] = []          # typed while the agent was working
        self._continued: list[str] = []      # lines of a prompt ending in a backslash
        self._files: list[str] | None = None
        self._model = ""
        self._side_open = side
        self._busy = False
        self._choice: dict | None = None      # a list a command offered (see _on_choice)
        self._started = False
        self._assistant: Markdown | None = None
        self._assistant_text = ""
        self._dirty = False
        self._tools: dict[str, ToolLine] = {}
        self._perm: asyncio.Future | None = None
        self._perm_widget: Static | None = None
        self._perm_head = ""
        self._verbose = False
        self._last_ctrl_c = 0.0
        self._frame = 0
        self._turn_started = 0.0
        self._pending_cards: list[dict] = []
        self._finishing = False
        self._closing_session: asyncio.Task | None = None

    # /verify and /second live in the shared commands; these keep one copy
    @property
    def verify_cmd(self) -> str | None:
        return self.cmds.verify_cmd

    @verify_cmd.setter
    def verify_cmd(self, value: str | None) -> None:
        self.cmds.verify_cmd = value

    @property
    def _reviewer(self) -> str | None:
        return self.cmds.reviewer

    @_reviewer.setter
    def _reviewer(self, value: str | None) -> None:
        self.cmds.reviewer = value

    def _say(self, text: str, style: str = "") -> None:
        """How a shared command shows a line here."""
        self._close_assistant()
        if style == "diff":
            self._mount(Static(Syntax(text, "diff", theme="ansi_dark", word_wrap=True),
                               classes="diff"))
        else:
            self._note(STYLE.get(style, "{}").format(escape(text)))

    def _refresh_panels(self) -> None:
        self._render_status()
        self._render_side()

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
                settled = autopilot.settle_verify(self.afs, s.scope, s.workspace.root,
                                                  getattr(self, "config", None))
            except Exception:  # noqa: BLE001
                settled = None
            if settled is not None:
                banner += f"\n[dim]{escape(autopilot.verify_note(settled))}[/dim]"
        banner += ("\n[dim]Type a task. / for commands · @ to attach a file · shift+tab changes "
                   "the permission mode.[/dim]")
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

    # ── a list to pick from ──────────────────────────────────────────

    def _on_choice(self, d: dict) -> None:
        """A command offers a list (/model, /mode, /share…): up and down move,
        space marks several where allowed, enter chooses, a number works too."""
        self._end_choice()
        self._close_assistant()
        self._choice = {"d": d, "idx": 0, "picked": [], "widget": Static("", classes="note")}
        self._mount(self._choice["widget"])
        self._paint_choice()

    def _paint_choice(self, live: bool = True) -> None:
        c = self._choice
        if c is None:
            return
        d = c["d"]
        lines = [f"[b]{escape(d['title'])}[/b]"] if d.get("title") else []
        for i, o in enumerate(d["options"]):
            at = c["picked"].index(i) + 1 if i in c["picked"] else 0
            mark = (f"[{at}] " if at else "[ ] ") if d.get("multi") else ""
            row = f"{i + 1:>2}  {escape(mark)}{escape(o['label'])}"
            lines.append(f"[b green]› {row}[/b green]" if live and i == c["idx"]
                         else f"  {row}" if live else f"[dim]  {row}[/dim]")
        if live:
            lines.append(f"[dim]{escape(d.get('hint') or '')}  ↑ ↓ move · "
                         + ("space marks · " if d.get("multi") else "")
                         + "enter chooses · or type the number[/dim]")
        c["widget"].update("\n".join(lines))

    def _end_choice(self) -> None:
        if getattr(self, "_choice", None) is not None:
            self._paint_choice(live=False)
        self._choice = None

    def _choice_key(self, key: str) -> bool:
        c = getattr(self, "_choice", None)
        if c is None:
            return False
        n = len(c["d"]["options"])
        if key == "down":
            c["idx"] = (c["idx"] + 1) % n
        elif key == "up":
            c["idx"] = (c["idx"] - 1) % n
        elif key == "space" and c["d"].get("multi"):
            i = c["idx"]
            c["picked"].remove(i) if i in c["picked"] else c["picked"].append(i)
        elif key == "escape":
            self._end_choice()
            return True
        else:
            return False
        self._paint_choice()
        return True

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
            from kaos.buildinfo import stamp
            top.update(f"[b]KAOS[/b] [dim]{escape(stamp())}[/dim]  "
                       f"{escape(self.backend.name)}  ·  {escape(root)}  ·  {sb}")

    def _render_status(self) -> None:
        s = self.session
        mode = s.permissions.mode
        color = MODE_COLOR.get(mode, "yellow")
        parts = [f"[{color}]● {mode}[/{color}] [dim]{MODE_HINT.get(mode, '')}[/dim]",
                 f"learning {'on' if s.learning else 'off'}"]
        usage = s._usage or {}
        totals = _commands.usage_line(s)
        if totals:
            parts.append(escape(totals))
        if usage.get("used") and usage.get("size"):
            parts.append(f"context {usage['used'] * 100 // usage['size']}%")
        elif usage.get("total_tokens") and not totals:
            parts.append(f"{usage['total_tokens']:,} tokens")
        cost = (usage.get("cost") or {}).get("amount") if isinstance(usage.get("cost"), dict) else None
        if cost:
            parts.append(f"${cost:.2f}")
        if self._queue:
            parts.append(f"[cyan]{len(self._queue)} queued[/cyan]")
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
        prompt.disabled = not self._started       # stays open: typing while busy queues
        prompt.set_class(busy, "busy")
        prompt.placeholder = "Working… type to queue your next message · esc to interrupt" \
            if busy else "Ask for a change · / for commands · @ to attach a file"
        if self._started and self._perm is None:
            prompt.focus()
        self._render_status()
        if not busy and self._queue and self._started and not self._finishing:
            self.call_later(self._dispatch, self._queue.pop(0))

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
        elif ev.type == "text_discard":
            # the model that wrote this failed part-way; another answers
            if self._assistant is not None:
                self._assistant_text = ""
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
        elif ev.type == "model":
            if self._model and d.get("name") != self._model:
                from kaos.harness.models import label
                self._note(f"[dim]now answering: {escape(label(str(d.get('name'))))}[/dim]")
            self._model = str(d.get("name") or "")
            self._render_status()
        elif ev.type == "compact":
            self._note(f"[dim]older turns summarised to free room "
                       f"(about {d.get('before', 0):,} → {d.get('after', 0):,} tokens)[/dim]")
        elif ev.type == "attached":
            self._note("[dim]attached " + escape(", ".join(d.get("files") or [])) + "[/dim]")
        elif ev.type == "lsp":
            self._note(f"[dim]diagnostics: {escape(str(d.get('server') or ''))}[/dim]")
        elif ev.type == "hook":
            self._note(f"[dim]hook: {escape(str(d.get('text'))[:600])}[/dim]")
        elif ev.type == "subagent":
            self._note(f"[dim]  ↳ {escape(str(d.get('task')))} · "
                       f"{escape(str(d.get('title'))[:110])}[/dim]")
        elif ev.type == "todo":
            marks = {"done": "[green]✓[/green]", "in_progress": "[cyan]›[/cyan]"}
            self._note("\n".join(
                f"  {marks.get(i.get('status'), '[dim]○[/dim]')} {escape(str(i.get('text', '')))}"
                for i in (d.get("items") or [])[:14]))
        elif ev.type == "connectors":
            for line in _connectors.status_lines(d["connectors"]):
                self._note(f"[dim]{line}[/dim]")
        elif ev.type == "retry":
            self._note(f"[dim]{retry_note(d)}[/dim]")
        elif ev.type == "budget":
            from rich.markup import escape as _esc
            self._note(f"[yellow]budget[/yellow] {_esc(str(d.get('text') or ''))}")
        elif ev.type == "info_note":
            self._note(f"[dim]{escape(str(d.get('text') or ''))}[/dim]")
        elif ev.type == "team":
            from rich.markup import escape as _esc
            self._note(f"[cyan]team[/cyan] [dim]{_esc(str(d.get('text') or ''))}[/dim]")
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
        remember = str(req.get("remember") or "")
        always = (f"always allow [b]{escape(remember.partition(':')[2] or remember)}[/b] "
                  "in this project") if remember else "always for this kind"
        if req.get("preview"):
            self._mount(Static(Syntax(str(req["preview"]), "diff", theme="ansi_dark",
                                      word_wrap=True), classes="diff"))
        self._perm_widget = Static(
            self._perm_head + f"\n[b]y[/b] yes   [b]a[/b] {always}   [b]n[/b] no",
            classes="perm")
        self._mount(self._perm_widget)
        self._render_status()
        self.set_focus(None)        # y / a / n go to the question, not the prompt
        try:
            return await self._perm
        finally:
            self._perm = None
            self._render_status()
            prompt = self._q("#prompt", PromptInput)
            if prompt is not None and self._started:
                prompt.focus()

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

    def _project_files(self) -> list[str]:
        """Files of the project for @ completion (listed once)."""
        if self._files is None:
            import subprocess
            try:
                out = subprocess.run(
                    ["git", "-C", str(self.workspace.root), "ls-files", "--cached",
                     "--others", "--exclude-standard"],
                    capture_output=True, text=True, timeout=5).stdout.splitlines()
            except Exception:  # noqa: BLE001
                out = []
            if not out:
                root = self.workspace.root
                out = [p.relative_to(root).as_posix() for p in list(root.glob("*"))
                       + list(root.glob("*/*")) if p.is_file()]
            self._files = sorted(out)[:20000]
        return self._files

    def on_input_changed(self, event: Input.Changed) -> None:
        menu = self.query_one("#slash", OptionList)
        v = event.value
        last = v.rsplit(" ", 1)[-1]
        if v.startswith("/") and " " not in v:
            hits = [(c, h) for c, h in self._commands() if c.startswith(v)]
            menu.clear_options()
            for c, h in hits[:8]:
                menu.add_option(Option(f"[b]{c}[/b]  [dim]{escape(h)}[/dim]", id=c))
            menu.set_class(bool(hits), "open")
            if hits:
                menu.highlighted = 0
        elif last.startswith("@") and len(last) > 1:
            needle = last[1:].lower()
            files = self._project_files()
            hits = [f for f in files if f.lower().startswith(needle)] \
                + [f for f in files if needle in f.lower() and not f.lower().startswith(needle)]
            menu.clear_options()
            for f in hits[:8]:
                menu.add_option(Option(f"[b]@{escape(f)}[/b]", id="@" + f))
            menu.set_class(bool(hits), "open")
            if hits:
                menu.highlighted = 0
        else:
            menu.set_class(False, "open")

    def _commands(self) -> list[tuple[str, str]]:
        """Shared commands, this client's own, and the prompts connectors offer."""
        status = self.session.connector_status if self.session else []
        return _commands.menu(self.cmds.native) + LOCAL_COMMANDS + [
            (p, f"prompt from the {c['name']} connector")
            for c in status for p in c.get("prompts") or []]

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        prompt = self.query_one("#prompt", PromptInput)
        menu = self.query_one("#slash", OptionList)
        choice = getattr(self, "_choice", None)
        if choice is not None:
            if not text:                         # enter on the list: what is marked, else the row
                text = " ".join(str(i + 1) for i in (choice["picked"] or [choice["idx"]]))
            self._end_choice()
        if menu.has_class("open") and text:
            last = text.rsplit(" ", 1)[-1]
            if text.startswith("/") and " " not in text:
                hits = [c for c, _ in self._commands() if c.startswith(text)]
                if hits and text not in hits:
                    prompt.value = hits[0] + " "
                    prompt.cursor_position = len(prompt.value)
                    return
            elif last.startswith("@") and menu.highlighted is not None \
                    and menu.option_count and last[1:] not in self._project_files():
                pick = str(menu.get_option_at_index(menu.highlighted).id or "")
                if pick.startswith("@"):
                    prompt.value = event.value[:len(event.value) - len(last)] + pick + " "
                    prompt.cursor_position = len(prompt.value)
                    menu.set_class(False, "open")
                    return
        prompt.value = ""
        menu.set_class(False, "open")
        if not self._started:
            return
        if text.endswith("\\"):                 # a trailing backslash continues the prompt
            self._continued.append(text[:-1].rstrip())
            prompt.placeholder = f"… line {len(self._continued) + 1} (enter without \\ to send)"
            return
        if self._continued:
            text = "\n".join(self._continued + [text]).strip()
            self._continued = []
        if not text:
            return
        prompt.remember(text)
        text = self.cmds.answer(text) or text      # a number answering a list
        if self._busy and text.startswith("/") and self.cmds.runs_now(text):
            # a quick command never stops or waits for the agent
            self._mount(Static(Text("› " + text), classes="user"))
            await self.cmds.run(text)
            self._refresh_panels()
            return
        if self._busy:
            self._queue.append(text)
            self._note(f"[dim]queued: {escape(text[:120])}[/dim]")
            self._render_status()
            return
        await self._dispatch(text)

    async def _dispatch(self, text: str) -> None:
        status = self.session.connector_status if self.session else []
        text = self.cmds.answer(text) or text      # "3" after a /model list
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
                await self.cmds._turn(text)
                self._close_assistant()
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
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        if cmd == "/help":
            for style, text in _commands.help_text(self.cmds.native):
                self._say(text, style)
            for name, text in LOCAL_COMMANDS:
                self._say(f"  {name:<34} {text}", "")
            self._note("  [dim]shift+tab mode · esc interrupt · ctrl+b panel · ctrl+o tool "
                       "output · end a line with \\ to keep typing · ctrl+c twice to quit[/dim]")
        elif cmd == "/side":
            self.action_toggle_side()
        elif cmd == "/clear" and self.log_view is not None:
            await self.log_view.remove_children()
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
        elif _commands.find(cmd) is None:
            self._note(f"[dim]unknown command {escape(cmd)} — /help lists them[/dim]")
        elif self.cmds.is_long(line):
            # it runs agent turns: treat it as one, so stop and the stream work
            self._mount(Static(Text("› " + line), classes="user"))
            self._turn_started = time.time()
            self._set_busy(True)
            self.run_worker(self._long_command(line), exclusive=True, group="turn")
        else:
            await self.cmds.run(line)
            self._refresh_panels()

    async def _long_command(self, line: str) -> None:
        try:
            await self.cmds.run(line)
            self._close_assistant()
        except asyncio.CancelledError:
            self._close_assistant()
            self._note("[dim]interrupted[/dim]")
            raise
        finally:
            for t in self._tools.values():
                if t.state == "run":
                    t.finish(False, "interrupted")
            self._tools.clear()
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
        self.cmds._set_mode(MODES[(MODES.index(p.mode) + 1) % len(MODES)])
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

    async def _close_session(self) -> None:
        # A worker doing a normal finish can be cancelled during app teardown.
        # Keep its cleanup alive so unmount can await the same close operation.
        if self._closing_session is None:
            self._closing_session = asyncio.create_task(self.session.close())
        await asyncio.shield(self._closing_session)

    async def on_unmount(self) -> None:
        # Textual can shut down without the user choosing Finish. Release the
        # backend and its pipes without opening a lesson dialog during exit.
        await self._close_session()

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
            await self._close_session()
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
