"""KAOS Desk — the desktop app's backend.

One local process owns the conversations: each is an ordinary harness
``Session`` whose events are buffered and streamed to the page. The page is
shown in a native window (``kaos app``; WKWebView on macOS, WebView2 on
Windows) or, without the ``[desktop]`` extra, in a browser tab.

Learning needs no button here. After a conversation has been idle for a
while, when it is finished, and when the app closes, the autopilot wraps the
session up, runs the keep-or-revert cycle, and — within the daily budget —
measures one lesson in the background. The page only shows what happened.

Security: the server binds to loopback and every ``/api/desk`` call must
carry the per-launch token that is embedded in the page. Requests whose Host
is not loopback are refused (DNS rebinding). Agent text reaches the page as
JSON and is rendered with ``textContent`` only.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.routing import Route

from kaos import buildinfo
from kaos.ui import conversation
from kaos.harness import autopilot, connector_catalog, connectors
from kaos.harness.bank import MemoryBank
from kaos.harness import hooks as _hooks
from kaos.harness.session import Event, Permissions, Session, make_backend
from kaos.harness.workspace import Workspace, scope_key

STATIC = Path(__file__).parent / "static"
IDLE_WRAP_SECONDS = 180
_LOOPBACK = ("127.0.0.1", "localhost", "[::1]", "::1", "testserver")
_CLIP = 6000

AGENT_BLURB = {
    "claude": ("Claude Code", "Anthropic's Claude Code, using the login you already have."),
    "codex": ("Codex", "OpenAI's Codex CLI, using the login you already have."),
    "gemini": ("Gemini CLI", "Google's Gemini CLI, using the login you already have."),
    "opencode": ("opencode", "The open source opencode agent."),
    "openhands": ("OpenHands", "The OpenHands CLI agent."),
    "copilot": ("GitHub Copilot", "GitHub Copilot CLI."),
    "native": ("Kaos agent", "The built-in agent uses Kaos tools, sandbox and permissions."),
}


def _home() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos")


def _clip(v: Any) -> Any:
    if isinstance(v, str):
        return v if len(v) <= _CLIP else v[:_CLIP] + "\n…"
    if isinstance(v, dict):
        return {k: _clip(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clip(x) for x in v[:200]]
    return v


def _usage_line(session: Session) -> str:
    try:
        from kaos.harness.commands import usage_line
        return usage_line(session)
    except Exception:  # noqa: BLE001
        return ""


def _budget_info(session: Session) -> dict | None:
    """What this conversation and the agents it started used, and its ceilings."""
    try:
        return session.ledger.status() if session.ledger is not None else None
    except Exception:  # noqa: BLE001
        return None


def _context(session: Session) -> float | None:
    """How full the model's context is, 0..1, when it is known."""
    used = getattr(session.backend, "context_used", None)
    try:
        if used is not None and getattr(session.backend, "conversation", None):
            return used()["share"]
        u = session._usage
        if u.get("used") and u.get("size"):
            return round(int(u["used"]) / int(u["size"]), 3)
    except Exception:  # noqa: BLE001
        pass
    return None


class Conversation:
    def __init__(self, desk: "Desk", session: Session, agent: str, cwd: str):
        self.desk, self.session, self.agent, self.cwd = desk, session, agent, cwd
        self.events: list[dict] = []
        self.changed = asyncio.Event()
        self.busy = False
        self.queue: list[str] = []            # sent while the agent was working
        self.stopped = False                  # the person pressed stop during this turn
        self.finishing = False
        self.task: asyncio.Task | None = None
        self.asks: dict[str, asyncio.Future] = {}
        self.phone_requests = {}
        self.closed = False
        self.last_active = time.time()
        self.title = ""
        self.cmds = None                      # kaos.harness.commands.Commands, set on open

    # the test command lives in the shared commands, so /verify and the
    # Tests button agree
    @property
    def verify_cmd(self) -> str | None:
        return self.cmds.verify_cmd if self.cmds is not None else self._verify_cmd

    @verify_cmd.setter
    def verify_cmd(self, value: str | None) -> None:
        self._verify_cmd = value
        if self.cmds is not None:
            self.cmds.verify_cmd = value

    _verify_cmd: str | None = None

    @property
    def id(self) -> str:
        return self.session.agent_id

    def emit(self, type_: str, data: dict | None = None) -> None:
        payload = _clip(data or {})
        if type_ in ("user", "text", "history") and data and "text" in data:
            payload["text"] = data["text"]  # copying and editing require the complete message
        self.events.append({"seq": len(self.events), "type": type_, "at": time.time(),
                            "data": payload})
        self.changed.set()

    def on_event(self, ev: Event) -> None:
        data = dict(ev.data)
        if ev.type == "turn_end":
            data["file_count"] = len(data.get("changed_files", ()))
        if ev.type == "retry":
            from kaos.router.resilience import retry_note
            data["note"] = retry_note(data)
        elif ev.type == "model":
            try:
                from kaos.harness.models import label
                data["label"] = label(str(data.get("name") or ""))
            except Exception:  # noqa: BLE001
                data["label"] = str(data.get("name") or "")
        self.emit(ev.type, data)

    async def ask(self, req: dict) -> bool | str:
        rid = secrets.token_hex(6)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self.asks[rid] = fut
        from kaos.ui.remote_chat import permission_card
        self.phone_requests[rid] = permission_card(rid, req)
        self.emit("ask", {"id": rid, "title": str(req.get("title") or ""),
                          "kind": str(req.get("kind") or "other"),
                          "remember": str(req.get("remember") or ""),
                          "preview": str(req.get("preview") or "")[:6000]})
        try:
            return await fut
        finally:
            decision = "cancelled" if fut.cancelled() or not fut.done() else (
                "always" if fut.result() == "always" else "allow" if fut.result() else "deny"
            )
            self.phone_requests.pop(rid, None)
            self.asks.pop(rid, None)
            self.emit("ask_done", {"id": rid, "decision": decision})

    def info(self) -> dict:
        s = self.session
        return {"id": self.id, "title": self.title, "cwd": self.cwd, "agent": self.agent,
                "pending_permissions": sum(not f.done() for f in self.asks.values()),
                "busy": self.busy, "closed": self.closed, "live": not self.closed,
                "turns": s.turns, "tool_calls": s.tool_calls, "tool_errors": s.tool_errors,
                "outcome": s.outcome, "mode": s.permissions.mode, "sandbox": s.workspace.sandbox,
                "learning": s.learning, "verify": self.verify_cmd, "usage": s._usage,
                "applied": len(s.applied_entries), "skills": s.skill_cards,
                "usage_total": dict(s.usage_total), "usage_line": _usage_line(s),
                "todo": list(s.todo), "goal": self.cmds.goal if self.cmds else None,
                "context": _context(s), "budget": _budget_info(s)}


class Desk:
    """State for one running app."""

    def __init__(self, afs, config: dict | None = None, *, token: str | None = None):
        from kaos.ui.updates import Updates
        self.updates = Updates(self)
        self.afs = afs
        self.config = config or {}
        from kaos.harness.factory import Factory
        from kaos.harness.factory_preview import Preview
        self.preview = Preview(self.config)
        self.factory = Factory(afs, lambda model: self._backend("native:" + model), self.config)
        from kaos.ui.project_work import Coordinator
        self.project_work = Coordinator(self)
        from kaos.ui.releases import Releases
        self.releases = Releases(self)
        self.token = token or secrets.token_urlsafe(24)
        self.conversations: dict[str, Conversation] = {}
        self.plan_request: tuple[str, asyncio.Task] | None = None
        self.connecting: dict[str, asyncio.Task] = {}
        self.authorizations: dict[str, str] = {}
        self.window = None                    # set by the native launcher
        self._background: set[asyncio.Task] = set()
        self._janitor: asyncio.Task | None = None
        self.backend_factory = None           # tests substitute a scripted agent
        from kaos.harness.companion import Review
        self.review = Review(self.factory, lambda: (self.token, id(self.afs), id(self.factory)))
        from kaos.ui.remote_chat import RemoteChat
        self.phone = RemoteChat(self)
        from kaos.ui.workspace import Workspace
        self.workspace = Workspace()
        self.stopping = False                 # set when the app is quitting

    # ── preferences ──────────────────────────────────────────────────

    @property
    def prefs_path(self) -> Path:
        return _home() / "desk.json"

    def prefs(self) -> dict:
        base = {"auto_update": True, "simple": False, "onboarded": False, "agent": None, "second_agent": None, "consensus": False,
                "model": None, "budget": "",
                "learning": autopilot.settings(self.config)["mode"], "mode": "ask",
                "folders": []}
        try:
            base.update(json.loads(self.prefs_path.read_text()))
        except (OSError, json.JSONDecodeError):
            pass
        try:
            from kaos.harness.models import ALIASES
            if not self.config.get("models"):
                base["model"] = ALIASES.get(base["model"], base["model"])
        except Exception:  # noqa: BLE001
            pass
        return base

    def save_prefs(self, changes: dict) -> dict:
        p = self.prefs()
        for k in ("onboarded", "consensus", "simple", "auto_update"):
            if k in changes:
                p[k] = bool(changes[k])
        for k in ("agent", "second_agent", "model"):
            if k in changes:
                p[k] = str(changes[k]) if changes[k] else None
        if changes.get("learning") in autopilot.MODES:
            p["learning"] = changes["learning"]
        if changes.get("mode") in ("ask", "auto", "readonly", "plan"):
            p["mode"] = changes["mode"]
        if "budget" in changes:
            # the ceiling for each new conversation, as the person typed it
            from kaos.harness import budget as _budget
            typed = str(changes["budget"] or "").strip()
            p["budget"] = typed if typed and _budget.parse(typed) else ""
        self.prefs_path.parent.mkdir(parents=True, exist_ok=True)
        self.prefs_path.write_text(json.dumps(p, indent=2))
        return p

    def _remember_folder(self, cwd: str) -> None:
        p = self.prefs()
        p["folders"] = ([cwd] + [f for f in p["folders"] if f != cwd])[:8]
        self.prefs_path.parent.mkdir(parents=True, exist_ok=True)
        self.prefs_path.write_text(json.dumps(p, indent=2))

    # ── agents ───────────────────────────────────────────────────────

    def agents(self) -> list[dict]:
        from kaos.harness.acp import detect_agents
        out = []
        models = self.models()
        label, blurb = AGENT_BLURB["native"]
        if models:
            first = next((m for m in models if m["name"] == (self.model_order()[0] or [""])[0]),
                         models[0])
            blurb += f" Thinks with {first['label']} through {first['source']}."
        order, chosen = self.model_order()
        if len(order) > 1:
            blurb += " If that one hits its limit, it carries on with the next in your order."
        out.append({"name": "native", "label": label, "description": blurb,
                    "available": bool(models), "recommended": True, "models": models,
                    "order": order, "order_chosen": chosen,
                    "order_editable": not self.config.get("models"),
                    "custom": self._custom_families(), "signed_out": self._signed_out(),
                    "missing": None if models else
                    "Claude Code, Codex or Gemini signed in, an ANTHROPIC_API_KEY, "
                    "or models in kaos.yaml"})
        for a in detect_agents(self.config):
            label, blurb = AGENT_BLURB.get(a["name"], (a["name"], a["description"]))
            out.append({"name": a["name"], "label": label, "description": blurb,
                        "available": a["available"], "missing": a["missing"]})
        return out

    def model_order(self) -> tuple[list[str], bool]:
        """The models the Kaos agent uses, in order, and whether a person chose them."""
        try:
            from kaos.harness import models as m
            return m.order(self.config), bool(m.saved_order())
        except Exception:  # noqa: BLE001
            return [], False

    def set_model_order(self, names: list) -> list[str]:
        from kaos.harness import models as m
        if self.config.get("models"):
            raise ValueError("kaos.yaml lists the models here; set router.order in it")
        saved = m.set_order([str(n) for n in names if n])
        self.save_prefs({"model": None})        # the order decides from now on
        return saved

    def _custom_families(self) -> list[dict]:
        try:
            from kaos.harness.models import custom_families
            return custom_families(self.config)
        except Exception:  # noqa: BLE001
            return []

    def _signed_out(self) -> list[dict]:
        try:
            from kaos.harness.models import missing_families
            return [] if self.config.get("models") else missing_families()
        except Exception:  # noqa: BLE001
            return []

    def models(self) -> list[dict]:
        try:
            from kaos.harness.models import describe
            return describe(self.config)
        except Exception:  # noqa: BLE001 — e.g. the [router] extra is missing
            return []

    def _backend(self, agent: str, resume_token: str | None = None):
        if self.backend_factory is not None:
            return self.backend_factory(agent)
        router = None
        if agent.startswith("native"):
            from kaos.cli.harness import get_router
            router = get_router(self.config, agent)
        return make_backend(agent, config=self.config, router=router,
                            resume_session_id=resume_token)

    # ── conversations ────────────────────────────────────────────────

    async def open(self, cwd: str, agent: str | None = None, resume: str | None = None,
                   *, fork=None, phone_mode=None) -> Conversation:
        prefs = self.prefs()
        resume_token = None
        if resume:
            row = self.afs.conn.execute(
                "SELECT backend FROM harness_sessions WHERE session_id = ?", (resume,)).fetchone()
            if row is None:
                raise ValueError("no such conversation")
            agent = agent or (row[0].split(":", 1)[1] if row[0].startswith("acp:") else row[0])
            cwd = cwd or self.afs.status(resume)["config"].get("cwd") or ""
            resume_token = self.afs.get_state_or(resume, "backend_session")
        agent = agent or prefs["agent"]
        if not agent:
            raise ValueError("choose an agent first")
        if agent == "native" and prefs.get("model"):
            from kaos.harness.models import model_config
            known = any(m["name"] == prefs["model"] for m in self.models())
            if known or (not self.config.get("models") and model_config(prefs["model"])):
                agent = f"native:{prefs['model']}"
        root = Path(cwd).expanduser()
        if not cwd or not root.is_dir():
            raise ValueError(f"folder not found: {cwd}")
        ws = Workspace(str(root))
        from kaos.harness import budget as _budget
        try:
            ceilings = _budget.from_config(self.config, prefs.get("budget") or None)
            # the setting is the default for new conversations; a resumed one
            # keeps what the person last set for it
            ceilings["explicit"] = False
        except _budget.BudgetError:
            ceilings = {"conversation": None, "day": None, "explicit": False}
        session = Session(self.afs, ws, self._backend(agent, resume_token),
                          learning=prefs["learning"] != "off", session_id=resume,
                          connectors=connectors.active(ws.root),
                          hooks=_hooks.load(self.config), remote=True, budget=ceilings, desktop_chat=True,
                          config=self.config)
        session.check_mode = prefs["learning"]
        conv = Conversation(self, session, agent, str(ws.root))
        session.on_event = conv.on_event
        mode = phone_mode or prefs["mode"]
        if fork:
            source = fork["mode"]
            if source in ("readonly", "plan"):
                mode = source
            elif mode == "auto":
                mode = "ask"
        session.permissions = Permissions(mode, ask=conv.ask)
        if hasattr(session.backend, "plan"):
            session.backend.plan = mode == "plan"
        await session.start()
        from kaos.harness.commands import Commands
        async def confirm_swarm(names, workers):
            mode = session.permissions.mode
            if mode != "ask":
                return mode == "auto"
            return await conv.ask({
                "kind": "parallel run",
                "title": f"Allow up to {workers} workers to edit and run commands automatically?",
                "preview": ", ".join(names) + "\nWorkers use separate project copies. Kaos applies "
                           "their changes here and can run tests and repair failures automatically.",
            }) is True

        conv.cmds = Commands(
            session, self.afs, self.config,
            lambda text, style="": conv.emit("note", {"text": text, "style": style}),
            router=getattr(session.backend, "router", None),
            hooks={"desktop_ui": True, "agent_event": conv.on_event, "worker_backend": self._backend,
                   "confirm_swarm": confirm_swarm, "exit": lambda: self._later(self.finish(conv)),
                   # a list to pick from: the page draws it (arrows, enter, a click)
                   "choice": lambda d: conv.emit("choice", d),
                   "new": lambda: conv.emit("note", {
                       "text": "Use “New conversation” in the sidebar to start a fresh one."})})
        conv.verify_cmd = autopilot.known_verify(self.afs, session.scope, self.config)
        if session.learning and not resume:
            # decided without asking, once per project (autopilot.settle_verify)
            settled = autopilot.settle_verify(self.afs, session.scope, ws.root, self.config)
            if settled is not None:
                conv.verify_cmd = settled["command"] or conv.verify_cmd
                conv.emit("note", {"text": autopilot.verify_note(settled), "style": "dim"})
        if fork:
            self.afs.set_state(conv.id, "desk_fork", fork)
        conv.fork = fork or self.afs.get_state_or(conv.id, "desk_fork", {})
        if conv.fork:
            for row in conv.fork["messages"]:
                conv.emit("history", row)
            count = conv.fork["omitted"]
            conv.emit("note", {"text": "Fork · same project files" +
                       (f" · {count} earlier messages omitted" if count else "")})
        if session.transcript:
            conv.title = session.transcript[0].get("text", "")[:80]
            for m in session.transcript:
                conv.emit("history", conversation.message(m))
        # a new conversation in the same project ends the idle ones there, so
        # their outcome and lessons are settled without anyone pressing "end"
        for other in list(self.conversations.values()):
            if not other.closed and not other.busy and other.id != conv.id \
                    and other.session.scope == session.scope and not fork and not phone_mode:
                t = asyncio.create_task(self.finish(other))
                self._background.add(t)
                t.add_done_callback(self._background.discard)
        self.conversations[conv.id] = conv
        self._remember_folder(conv.cwd)
        self._ensure_janitor()
        return conv

    def _later(self, coro) -> None:
        t = asyncio.create_task(coro)
        self._background.add(t)
        t.add_done_callback(self._background.discard)

    def commands(self, native: bool = True) -> list[dict]:
        """The slash commands, for the composer's menu."""
        from kaos.harness.commands import COMMANDS
        return [{"name": "/" + c.name, "usage": c.usage, "help": c.help, "group": c.group}
                for c in COMMANDS if native or not c.native]

    def prompt(self, conv: Conversation, text: str, *, context=None, phone=False) -> None:
        if conv.closed:
            raise ValueError("this conversation is finished")
        from kaos.harness import commands as _commands
        if context is not None:
            if conv.busy:
                raise ValueError("Wait for the current reply before sending attachments.")
            if self.prefs()["consensus"] or (conv.cmds and conv.cmds.reviewer):
                raise ValueError("Turn off second opinion before sending an attachment or fork.")
            if context.images:
                from kaos.harness.session import ACPBackend
                backend = conv.session.backend
                if isinstance(backend, ACPBackend) and not (
                    backend.client.agent_capabilities.get("promptCapabilities") or {}
                ).get("image"):
                    raise ValueError("This agent does not accept images. Choose a vision model.")
        elif phone:
            if text.lstrip().startswith("/") or conv.busy:
                raise ValueError("Send a plain message when the agent is idle.")
        elif conv.cmds is not None:
            text = conv.cmds.answer(text) or text
        is_command = text.startswith("/") and conv.cmds is not None \
            and _commands.parse(text)[0] is not None \
            and not connectors.is_prompt(text, conv.session.connector_status)
        if conv.busy:
            # Sending something never stops the agent. A command that only
            # looks or changes a setting runs beside the turn; anything else
            # waits for the turn to end.
            if is_command and conv.cmds.runs_now(text):
                conv.emit("user", {"text": text})
                asyncio.create_task(self._beside(conv, text))
            else:
                conv.queue.append(text)
                conv.emit("queued", {"text": text, "count": len(conv.queue)})
            return
        conv.busy = True
        conv.last_active = time.time()
        if not conv.title and (not is_command or text.startswith("/swarm ")):
            prompt = text.split(" ", 3)[-1] if is_command else text
            conv.title = prompt.strip().splitlines()[0][:80] if prompt.strip() else "Parallel run"
        conv.emit("user", {"text": text, **({"files": context.names} if context and context.names else {})})
        conv.task = asyncio.create_task(
            self._command(conv, text) if is_command else self._turn(conv, text, context=context))

    async def _beside(self, conv: Conversation, line: str) -> None:
        """A quick command while the agent works: the turn is not touched."""
        try:
            await conv.cmds.run(line)
        except Exception as e:  # noqa: BLE001
            conv.emit("error", {"message": f"{type(e).__name__}: {e}"})

    def _next(self, conv: Conversation) -> None:
        """The turn ended: send what was waiting, oldest first. A person's
        stop also drops what was waiting, so nothing starts behind their back."""
        stopped, conv.stopped = conv.stopped, False
        if stopped and conv.queue:
            conv.emit("note", {"text": f"stopped; {len(conv.queue)} waiting "
                                       f"message{'s' if len(conv.queue) != 1 else ''} dropped"})
            conv.queue.clear()
        if conv.queue and not conv.closed and not conv.busy and not conv.finishing \
                and not self.stopping:
            text = conv.queue.pop(0)
            try:
                self.prompt(conv, text)
            except ValueError:
                pass

    async def _command(self, conv: Conversation, line: str) -> None:
        """A slash command typed in the composer (kaos.harness.commands)."""
        try:
            await conv.cmds.run(line)
        except asyncio.CancelledError:
            conv.emit("note", {"text": "stopped"})
        except Exception as e:  # noqa: BLE001
            conv.emit("error", {"message": f"{type(e).__name__}: {e}"})
        finally:
            conv.busy = False
            conv.last_active = time.time()
            conv.emit("idle", {"info": conv.info()})
            self._next(conv)

    async def _turn(self, conv: Conversation, text: str, *, context=None) -> None:
        prefs = self.prefs()
        s = conv.session
        start = len(conv.events)
        try:
            reviewer = prefs["second_agent"] if prefs["consensus"] else None
            if context is not None:
                await s.prompt(text, context=context)
            elif conv.cmds is not None and conv.cmds.reviewer:       # /second, for one prompt
                await conv.cmds._turn(text)
            elif reviewer and reviewer != conv.agent:
                from kaos.harness.consensus import ConsensusBuilder
                from kaos.cli.harness import get_router
                cb = ConsensusBuilder(self.afs, s.workspace, config=self.config,
                                      router=get_router(self.config),
                                      backend_factory=self.backend_factory)
                from kaos.harness import budget as _budget
                with _budget.within(s.ledger):        # the reviewer draws from this budget
                    res = await cb.second_opinion(s, text, reviewer,
                                                  verify_cmd=conv.verify_cmd)
                conv.emit("consensus", {"reviewer": reviewer, "reason": res.reason,
                                        "issues": list((res.review or {}).get("issues") or []),
                                        "verdict": (res.review or {}).get("verdict")})
            else:
                await s.prompt(text)
        except asyncio.CancelledError:
            conv.emit("note", {"text": "stopped"})
        except Exception as e:  # noqa: BLE001
            # Session.prompt emits before raising. Errors outside it still need a row.
            data = {"message": f"{type(e).__name__}: {e}"}
            shown = _clip(data)
            if not any(event["type"] == "error" and event["data"] == shown
                       for event in conv.events[start:]):
                conv.emit("error", data)
        finally:
            conv.busy = False
            conv.last_active = time.time()
            conv.emit("idle", {"info": conv.info()})
            self._next(conv)

    async def verify(self, conv: Conversation, command: str | None) -> dict:
        cmd = (command or conv.verify_cmd or "").strip()
        if not cmd:
            raise ValueError("no test command known for this folder yet")
        if conv.busy:
            raise ValueError("the agent is still working")
        conv.busy = True
        try:
            conv.verify_cmd = cmd
            if command:                  # a person typed it: that settles the project's command
                autopilot.set_project_verify(conv.session.scope, cmd)
                conv.emit("verify_set", {"command": cmd})
            passed = await asyncio.to_thread(conv.session.verify, cmd)
            out = {"command": cmd, "passed": passed,
                   "output": conv.session.last_verify_output[-4000:]}
            conv.emit("verify", out)
            return out
        finally:
            conv.busy = False
            conv.last_active = time.time()
            conv.emit("idle", {"info": conv.info()})

    def scoring(self, conv: Conversation, command: str | None, decline: bool) -> dict:
        """A person answers the one-time question: score this project's work
        with this command, or do not score it."""
        if not decline and not (command or "").strip():
            raise ValueError("type the test command, or choose not to score this project")
        chosen = autopilot.set_project_verify(conv.session.scope, None if decline else command,
                                              declined=decline)
        conv.verify_cmd = chosen["command"]
        conv.emit("verify_set", chosen)
        return chosen

    # ── learning, by itself ──────────────────────────────────────────

    async def learn(self, conv: Conversation) -> dict:
        """One automatic pass for a conversation: score, reflect, keep or revert."""
        s = conv.session
        mode = self.prefs()["learning"]
        if mode == "off" or not s.learning or not s.turns or conv.busy \
                or getattr(s, "_wrapped_at", None) == s.turns:
            return {}
        conv.busy = True
        conv.emit("learning_start", {})
        try:
            await asyncio.to_thread(autopilot.auto_verify, s, self.config)
            wrapped = await autopilot.wrap_up(s, self.config, mode)
            loop = autopilot.cycle(self.afs, s.scope, mode)
            out = {"mode": mode, "outcome": s.outcome,
                   "cards": [c for c in wrapped["cards"] if c["accepted"]],
                   "learned": loop["learned"], "retired": loop["retired"]}
            conv.emit("learning", out)
            return out
        except Exception as e:  # noqa: BLE001
            conv.emit("learning", {"mode": mode, "cards": [], "learned": [], "retired": [],
                                   "error": f"{type(e).__name__}: {e}"})
            return {}
        finally:
            conv.busy = False
            conv.emit("idle", {"info": conv.info()})

    async def finish(self, conv: Conversation) -> None:
        if conv.closed:
            return
        conv.queue.clear()               # nothing new starts once it is finishing
        conv.finishing = True
        # a question still open is answered "no" first: otherwise the agent
        # waits on it for ever and the conversation can never be wrapped up
        for fut in list(conv.asks.values()):
            if not fut.done():
                fut.set_result(False)
        if conv.task and not conv.task.done():
            await conv.session.cancel()
            try:
                await asyncio.wait_for(conv.task, 10)
            except Exception:  # noqa: BLE001
                conv.task.cancel()
        await self.learn(conv)
        self.afs.set_state(conv.id, "desk_mode", conv.session.permissions.mode)
        conv.closed = True
        for fut in list(conv.asks.values()):
            if not fut.done():
                fut.set_result(False)
        try:
            await conv.session.close()
        except Exception:  # noqa: BLE001
            pass
        mode = self.prefs()["learning"]
        if conv.session.learning and mode != "off":
            try:
                autopilot.cycle(self.afs, conv.session.scope, mode)   # the outcome is in now
            except Exception:  # noqa: BLE001
                pass
        conv.emit("closed", {"info": conv.info()})
        if mode == "auto" and self.backend_factory is None:
            t = asyncio.create_task(self._measure(conv))
            self._background.add(t)
            t.add_done_callback(self._background.discard)

    async def _measure(self, conv: Conversation) -> None:
        with autopilot.RepoLock(conv.session.scope) as held:
            if not held:
                return
            try:
                await autopilot.credit_job(self.afs, conv.session.workspace, conv.agent,
                                           self.config)
            except Exception:  # noqa: BLE001
                pass

    def _ensure_janitor(self) -> None:
        if self._janitor is None or self._janitor.done():
            self._janitor = asyncio.create_task(self._idle_loop())

    async def _idle_loop(self) -> None:
        while any(not c.closed for c in self.conversations.values()):
            await asyncio.sleep(15)
            now = time.time()
            for conv in list(self.conversations.values()):
                if not conv.closed and not conv.busy and conv.session.turns \
                        and now - conv.last_active > IDLE_WRAP_SECONDS:
                    await self.learn(conv)

    async def shutdown(self) -> None:
        self.stopping = True
        await self.project_work.shutdown()
        await self.preview.close()
        await self.workspace.close()
        await self.phone.close()
        await self.review.close()
        if self.plan_request:
            self.plan_request[1].cancel()
        for task in list(self.connecting.values()):
            task.cancel()
        current = self.factory.current
        if current and self.factory.task and not self.factory.task.done():
            if current["state"] in ("preparing", "building", "verifying"):
                await self.factory.stop(current["id"], closing=True)
            await self.factory.wait(current["id"])
        if self._janitor:
            self._janitor.cancel()
        for conv in list(self.conversations.values()):
            try:
                await self.finish(conv)
            except Exception:  # noqa: BLE001
                pass
        for t in list(self._background):
            t.cancel()

    # ── readers ──────────────────────────────────────────────────────

    def recent(self, limit: int = 40) -> list[dict]:
        rows = self.afs.conn.execute(
            "SELECT h.session_id, h.scope, h.backend, h.started_at, h.turns, h.outcome, "
            "h.metadata, a.config FROM harness_sessions h JOIN agents a "
            "ON a.agent_id = h.session_id WHERE h.turns > 0 "
            "ORDER BY h.started_at DESC LIMIT ?", (limit * 3,)).fetchall()
        out = []
        try:
            from kaos.harness import budget as _budget
            used = _budget.usage_by_agent(self.afs)
        except Exception:  # noqa: BLE001 — the list still shows without it
            used = {}
        # First-turn requests can predate the first persisted turn.
        for conv in self.conversations.values():
            pending = sum(not f.done() for f in conv.asks.values())
            if pending and not conv.closed:
                out.append(dict(id=conv.id, title=conv.title or "New conversation", cwd=conv.cwd,
                                agent=conv.agent, turns=conv.session.turns, outcome=None, live=True,
                                busy=True, pending_permissions=pending, usage=used.get(conv.id)))
        waiting = {r["id"] for r in out}
        for r in rows:
            if r[0] in waiting or len(out) >= limit:
                continue
            try:
                meta, cfg = json.loads(r[6] or "{}"), json.loads(r[7] or "{}")
            except json.JSONDecodeError:
                meta, cfg = {}, {}
            if meta.get("role") or meta.get("credit_for") or meta.get("consensus_run") \
                    or meta.get("bench"):
                continue
            live = self.conversations.get(r[0])
            title = live.title if live else ""
            if not title:
                tr = self.afs.get_state_or(r[0], "transcript", [])
                title = (tr[0].get("text", "") if tr else "")[:80]
            out.append({"id": r[0], "title": title or "(no prompt)", "cwd": cfg.get("cwd", ""),
                        "agent": r[2].split(":", 1)[-1], "started_at": r[3], "turns": r[4],
                        "outcome": r[5], "live": bool(live and not live.closed),
                        "busy": bool(live and live.busy), "usage": used.get(r[0])})
            if len(out) >= limit:
                break
        return out

    def learning(self, cwd: str) -> dict:
        from kaos.harness import checks, patterns
        from kaos.harness.learning import improvement_curve
        scope = scope_key(cwd)
        bank = MemoryBank(self.afs._get_conn)
        curve = improvement_curve(self.afs, scope)
        return {"scope": scope, "mode": self.prefs()["learning"],
                "feed": autopilot.activity(self.afs, scope),
                "lessons": bank.lessons(scope),
                "facts": bank.entries(scope, layer="state", kind="fact"),
                "procedures": _procedures(self.afs, scope),
                "patterns": patterns.history(self.afs.conn, scope),
                "checks": checks.timeline(self.afs, scope, cwd),
                "pending": [e for e in bank.entries(scope, status="pending")
                            if e["kind"] != "check"],
                "summary": curve["summary"],
                "sessions": [{"outcome": s["outcome"], "applied": s["applied"],
                              "rate": s["rolling_pass_rate"]} for s in curve["sessions"][-40:]],
                "verify": autopilot.known_verify(self.afs, scope, self.config),
                "budget": autopilot.load_budget(self.config),
                "evidence": autopilot.budget_evidence(self.afs)}


def _procedures(afs, scope: str) -> list[dict]:
    from kaos.harness.plasticity import procedures
    return procedures(afs.conn, scope)


# ── HTTP ────────────────────────────────────────────────────────────


def _desk(request: Request) -> Desk:
    return request.app.state.desk


def _guard(request: Request) -> JSONResponse | None:
    host = (request.headers.get("host") or "").rsplit(":", 1)[0]
    if host not in _LOOPBACK:
        return JSONResponse({"error": "loopback only"}, status_code=403)
    token = request.headers.get("x-kaos-token") or request.query_params.get("t") or ""
    if not secrets.compare_digest(token, _desk(request).token):
        return JSONResponse({"error": "bad token"}, status_code=403)
    if request.method == "POST" and _desk(request).updates.restart:
        return JSONResponse({"error": "Kaos is restarting."}, status_code=409)
    return None


def _fail(e: Exception, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": str(e) or type(e).__name__}, status_code=status)


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _conv(request: Request) -> Conversation:
    conv = _desk(request).conversations.get(request.path_params["id"])
    if conv is None:
        raise KeyError("conversation is not open")
    return conv


async def page(request: Request) -> HTMLResponse:
    host = (request.headers.get("host") or "").rsplit(":", 1)[0]
    if host not in _LOOPBACK:
        return HTMLResponse("loopback only", status_code=403)
    html = (STATIC / "desk.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("__KAOS_TOKEN__", _desk(request).token),
                        headers={"Cache-Control": "no-store"})


async def api_updates(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    updates = _desk(request).updates
    if request.method == "POST":
        data = await _body(request)
        action = data.get("action")
        if action == "confirm":
            from kaos import _updates
            _updates.confirm()
            resume, updates.resume = updates.resume, None
            return JSONResponse({**updates.status(), "resume": resume}, headers={"Cache-Control":"no-store"})
        elif action == "restart":
            from starlette.background import BackgroundTask
            from kaos.ui import restart
            try:
                await restart.prepare(updates.desk, data)
            except (OSError, ValueError) as e:
                return _fail(e, 409)
            return JSONResponse({"restarting": True}, background=BackgroundTask(restart.close, updates.desk))
        elif action in ("check", "install"):
            updates.start(action)
        else:
            return _fail(ValueError("Unknown update action."))
    return JSONResponse(updates.status())


async def api_voice_model(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    from kaos.ui import speech
    if (await _body(request)).get("download") is not True:
        return _fail(ValueError("Confirm model download."))
    try:
        await asyncio.to_thread(speech.install_model)
        return JSONResponse({"offline_voice": bool(speech.engine())})
    except ValueError as exc:
        return _fail(exc)


async def api_dictate(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    from kaos.ui import speech
    if request.headers.get("content-type") != "application/octet-stream":
        return JSONResponse({"error": "Expected PCM audio."}, status_code=415)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > speech.MAX_BYTES:
            return JSONResponse({"error": "Record up to one minute."}, status_code=413)
        data.extend(chunk)
    try:
        return JSONResponse({"text": await asyncio.to_thread(speech.transcribe, bytes(data))})
    except ValueError as exc:
        return _fail(exc)


async def api_state(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    d = _desk(request)
    from kaos.harness.workspace import detect_sandbox
    from kaos.ui import speech
    return JSONResponse({
        "offline_voice": bool(speech.engine()), "voice_setup": speech.can_install(),
        "agents": d.agents(), "prefs": d.prefs(), "recent": d.recent(),
        "home": str(Path.home()), "platform": sys.platform, "sandbox": detect_sandbox(),
        "native_window": d.window is not None, "db": d.afs.db_path,
        "build": {**buildinfo.info(), "stamp": buildinfo.stamp()},
        "credit_per_day": autopilot.settings(d.config)["credit_per_day"],
        "budget": autopilot.load_budget(d.config)})


async def api_budget(request: Request) -> JSONResponse:
    """A person sets how deeply KAOS learns, switches suggestions on or off,
    or answers KAOS's pending suggestion."""
    if (bad := _guard(request)):
        return bad
    d, body = _desk(request), await _body(request)
    try:
        if body.get("decision") in ("approve", "decline"):
            autopilot.decide_proposal(body["decision"] == "approve")
        if body.get("depth") is not None or "tuning" in body:
            autopilot.set_budget(body.get("depth"),
                                 tuning=body.get("tuning") if "tuning" in body else None)
    except (TypeError, ValueError) as e:
        return _fail(e)
    return JSONResponse(autopilot.load_budget(d.config))


async def api_prefs(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    try:
        body = await _body(request)
        if "auto_update" in body:
            _desk(request).updates.configure(body.pop("auto_update"))
        return JSONResponse(_desk(request).save_prefs(body))
    except ValueError as e:               # a budget KAOS could not read
        return _fail(e)


async def api_models(request: Request) -> JSONResponse:
    """The order of models the Kaos agent uses. A person sets it."""
    if (bad := _guard(request)):
        return bad
    d = _desk(request)
    if request.method == "POST":
        try:
            d.set_model_order((await _body(request)).get("order") or [])
        except (TypeError, ValueError) as e:
            return _fail(e)
    order, chosen = d.model_order()
    return JSONResponse({"order": order, "chosen": chosen, "models": d.models()})


async def api_commands(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    return JSONResponse({"commands": _desk(request).commands()})


async def api_pick_folder(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    d = _desk(request)
    if d.window is None:
        return JSONResponse({"error": "no native window"}, status_code=501)
    import webview
    kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) \
        or getattr(webview, "FOLDER_DIALOG", 20)
    picked = await asyncio.to_thread(d.window.create_file_dialog, kind)
    return JSONResponse({"path": picked[0] if picked else None})


def _project_paths(cwd: str, q: str, limit: int = 40) -> list[dict]:
    """Files and folders of a project that match ``q``, for the composer's +
    menu: tracked and untracked-but-not-ignored files, and the folders they
    are in. Names only; nothing is read."""
    import subprocess
    root = Path(cwd).expanduser()
    if not cwd or not root.is_dir():
        raise ValueError("folder not found")
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
            capture_output=True, text=True, timeout=8, stdin=subprocess.DEVNULL)
        files = out.stdout.splitlines() if out.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        files = []
    if not files:                         # not a git repository: two levels, no hidden files
        files = sorted(p.relative_to(root).as_posix()
                       for pat in ("*", "*/*") for p in root.glob(pat)
                       if p.is_file() and not any(s.startswith(".") for s in p.parts[len(root.parts):]))
    files = files[:20000]
    folders = sorted({str(Path(f).parent.as_posix()) + "/" for f in files
                      if "/" in f}, key=lambda d: (d.count("/"), d))
    needle = q.strip().lower()

    def rank(path: str) -> tuple:
        name = path.rstrip("/").rsplit("/", 1)[-1].lower()
        return (0 if name.startswith(needle) else 1 if needle in name else 2, len(path), path)
    hits = [p for p in files + folders if needle in p.lower()] if needle else \
        folders[:12] + [f for f in files if "/" not in f]
    if needle:
        hits.sort(key=rank)
    return [{"path": p, "folder": p.endswith("/")} for p in hits[:limit]]


async def api_files(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    try:
        rows = await asyncio.to_thread(_project_paths, str(request.query_params.get("cwd") or ""),
                                       str(request.query_params.get("q") or ""))
        return JSONResponse({"paths": rows})
    except Exception as e:  # noqa: BLE001
        return _fail(e)


async def api_open(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    d, body = _desk(request), await _body(request)
    try:
        text = str(body.get("text") or "")
        context = conversation.context(body, text)
        cwd, agent, fork = str(body.get("cwd") or ""), body.get("agent"), None
        if "fork" in body:
            if body.get("resume"):
                raise ValueError("Start a separate conversation for a fork.")
            cwd, agent, fork = conversation.branch(d, body["fork"])
            context.history = fork["messages"]
        if context and d.prefs()["consensus"]:
            raise ValueError("Turn off second opinion before sending an attachment or fork.")
        conv = await d.open(cwd, agent, body.get("resume"), fork=fork)
        if text:
            try:
                d.prompt(conv, text, context=context)
            except ValueError:
                if not body.get("resume"):
                    await d.finish(conv)
                raise
        return JSONResponse(conv.info())
    except Exception as e:  # noqa: BLE001
        return _fail(e)


async def api_conversation(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    d, cid = _desk(request), request.path_params["id"]
    conv = d.conversations.get(cid)
    if conv is not None:
        return JSONResponse({"info": conv.info(), "events": conv.events})
    row = d.afs.conn.execute(
        "SELECT backend, turns, outcome FROM harness_sessions WHERE session_id = ?",
        (cid,)).fetchone()
    if row is None:
        return _fail(KeyError("no such conversation"), 404)
    transcript = d.afs.get_state_or(cid, "transcript", [])
    cwd = (d.afs.status(cid).get("config") or {}).get("cwd", "")
    fork = d.afs.get_state_or(cid, "desk_fork", {})
    events = conversation.history(fork.get("messages", []) + transcript)
    if fork:
        events.insert(len(fork["messages"]), {"type": "note", "at": 0, "seq": -1,
                      "data": {"text": "Fork · same project files"}})
    return JSONResponse({"info": {
        "id": cid, "title": (transcript[0].get("text", "") if transcript else "")[:80],
        "cwd": cwd, "agent": row[0].split(":", 1)[-1], "busy": False, "closed": True,
        "live": False, "turns": row[1], "outcome": row[2], "skills": [], "applied": 0,
        "mode": "ask"}, "events": events})


async def api_stream(request: Request):
    if (bad := _guard(request)):
        return bad
    try:
        conv = _conv(request)
    except KeyError as e:
        return _fail(e, 404)
    try:
        since = int(request.query_params.get("since", "0"))
    except ValueError:
        since = 0

    async def gen():
        pos = since
        while True:
            while pos < len(conv.events):
                yield f"data: {json.dumps(conv.events[pos], default=str)}\n\n".encode()
                pos += 1
            # the app is quitting: end the stream, or the server waits on this
            # connection forever and never reaches its own shutdown
            if conv.closed or conv.desk.stopping:
                return
            conv.changed.clear()
            idle = 0.0
            while not conv.changed.is_set() and not conv.desk.stopping and idle < 20:
                try:
                    await asyncio.wait_for(conv.changed.wait(), 0.5)
                except asyncio.TimeoutError:
                    idle += 0.5
            if idle >= 20:
                yield b": keep-alive\n\n"
            if await request.is_disconnected():
                return
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def api_phone(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    try:
        result = await _desk(request).phone.command(await _body(request))
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
    except (ValueError, RuntimeError, OSError) as exc:
        return _fail(exc)


async def api_action(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    d, body, action = _desk(request), await _body(request), request.path_params["action"]
    try:
        conv = _conv(request)
        if action == "prompt":
            text = str(body.get("text") or "").strip()
            if not text:
                raise ValueError("empty message")
            d.prompt(conv, text, context=conversation.context(body, text))
        elif action == "permission":
            fut = conv.asks.get(str(body.get("id")))
            if not fut or fut.done():
                return _fail(ValueError("This request is no longer waiting."), 409)
            decision = body.get("decision")
            if decision not in ("allow", "always", "deny"):
                raise ValueError("Choose whether to allow or deny this request.")
            fut.set_result({"allow": True, "always": "always", "deny": False}[decision])
        elif action == "cancel":
            conv.stopped = True
            await conv.session.cancel()
            if conv.task is not None and not conv.task.done():
                conv.task.cancel()            # also ends a /swarm or /goal in progress
        elif action == "mode":
            if body.get("mode") not in ("ask", "auto", "readonly", "plan"):
                raise ValueError("mode must be ask, auto, readonly or plan")
            if conv.cmds is not None:
                conv.cmds._set_mode(body["mode"])
            else:
                conv.session.permissions.mode = body["mode"]
        elif action == "undo":
            if conv.busy:
                raise ValueError("the agent is still working")
            conv.emit("note", {"text": "last turn undone" if conv.session.undo()
                               else "nothing to undo"})
        elif action == "checks":
            from kaos.harness.checks import flag_reviews, scan, session_paths
            s = conv.session
            if conv.busy or not s.learning or s.check_mode == "off":
                raise ValueError("Finish the turn and enable learning first.")
            changed = session_paths(s)
            from kaos.harness.regression import replay
            report = scan(s, changed)
            await replay(s, changed or ["."], report)
            flag_reviews(s, report, recheck=True)
            conv.emit("project_check", report)
            return JSONResponse(report)
        elif action == "verify":
            return JSONResponse(await d.verify(conv, body.get("command")))
        elif action == "scoring":
            d.scoring(conv, body.get("command"), bool(body.get("decline")))
        elif action == "finish":
            await d.finish(conv)
        else:
            return _fail(LookupError("unknown action"), 404)
        return JSONResponse(conv.info())
    except KeyError as e:
        return _fail(e, 404)
    except Exception as e:  # noqa: BLE001
        return _fail(e)


async def api_diff(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    try:
        conv = _conv(request)
    except KeyError:
        return JSONResponse({"files": [], "diff": ""})
    s = conv.session
    try:
        files = s.workspace.changed_files(s.start_snapshot) if s.start_snapshot else []
        diff = s.diff()
    except Exception:  # noqa: BLE001
        files, diff = [], ""
    return JSONResponse({"files": files, "diff": diff[:400_000]})


async def api_learning(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    cwd = request.query_params.get("cwd") or ""
    if not cwd or not Path(cwd).is_dir():
        return _fail(ValueError("folder not found"))
    return JSONResponse(_desk(request).learning(cwd), )


def _connector_list(cwd: str | None) -> dict:
    root = cwd if cwd and Path(cwd).is_dir() else None
    mine = connectors.load(root)
    have = {c.name for c in mine}
    return {"connectors": [c.public() for c in mine],
            "project_file": connectors.PROJECT_FILE,
            "catalog": [{**e, "added": e["id"] in have} for e in connector_catalog.listing()],
            "importable": [{"app": f["app"], **f["connector"].public()}
                           for f in connector_catalog.importable()
                           if f["connector"].name not in have]}


async def _connect_interactive(desk: Desk, c: connectors.Connector, *, login=False) -> dict:
    """Only a user action can launch a browser. A chat still uses the short timeout."""
    import webbrowser

    def authorize(url):
        desk.authorizations[c.name] = url
        # A failed OS handoff leaves the link available in this desktop session.
        async def launch():
            try:
                await asyncio.to_thread(webbrowser.open, url)
            except Exception:  # noqa: BLE001
                pass
        task = asyncio.create_task(launch())
        desk._background.add(task)
        task.add_done_callback(desk._background.discard)

    async def connect():
        if c.transport == "stdio" and not login:
            # Local launchers may download a package and handle their own login.
            return await connectors.test(c, timeout=connectors.LOGIN_TIMEOUT)
        if not login and (c.headers or connectors.signed_in(c)):
            return await connectors.test(c)

        # An unreachable private endpoint should fail promptly. Give the user
        # the longer deadline only once the server has requested authorization.
        try:
            async with asyncio.timeout(connectors.CONNECT_TIMEOUT) as deadline:
                def handoff(url):
                    deadline.reschedule(None)
                    authorize(url)

                info = await connectors.login(c, open_url=handoff)
                if c.name in desk.authorizations and info.get("error", "").startswith("did not answer"):
                    info.update(error="Sign-in timed out.", hint="Choose Sign in to try again.")
                return info
        except TimeoutError:
            return dict(name=c.name, ok=False, tools=[], error="The MCP server did not respond.",
                        hint=connectors.NETWORK_HINT)

    if c.name in desk.connecting:
        raise connectors.ConnectorError("This connector is already starting.")
    task = desk.connecting[c.name] = asyncio.create_task(connect())
    try:
        return await task
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            raise
        return dict(name=c.name, ok=False, tools=[], error="Connection cancelled.")
    finally:
        desk.connecting.pop(c.name, None)
        desk.authorizations.pop(c.name, None)


async def api_connectors(request: Request) -> JSONResponse:
    """List connectors, or change one. Every change here is a person's click."""
    if (bad := _guard(request)):
        return bad
    if request.method == "GET":
        return JSONResponse(_connector_list(request.query_params.get("cwd")))
    body = await _body(request)
    op, name, cwd = body.get("op"), str(body.get("name") or ""), body.get("cwd") or None
    root = cwd if cwd and Path(cwd).is_dir() else None
    out: dict = {}
    desk = _desk(request)
    if op == "authorization":
        return JSONResponse({"url": desk.authorizations.get(name)}, headers={"Cache-Control": "no-store"})
    if op == "cancel":
        task = desk.connecting.get(name)
        if task:
            task.cancel()
        return JSONResponse({"cancelled": bool(task)})
    if name in desk.connecting:
        return _fail(ValueError("Cancel the current connection attempt first."))
    try:
        if op == "add":
            pairs = lambda v: {str(k): str(x) for k, x in (v or {}).items()}  # noqa: E731
            c = connectors.add(connectors.Connector(
                name=name, transport=str(body.get("transport") or "stdio"),
                command=str(body.get("command") or ""),
                args=[str(a) for a in (body.get("args") or [])],
                env=pairs(body.get("env")), url=str(body.get("url") or ""),
                headers=pairs(body.get("headers"))))
            if body.get("check"):                # say at once whether it works
                out["test"] = await _connect_interactive(desk, c)
        elif op == "add_catalog":
            c = connectors.add(connector_catalog.build(
                str(body.get("id") or ""), body.get("values") or {}))
            if body.get("check"):
                out["test"] = await _connect_interactive(desk, c)
        elif op == "import":
            wanted = set(body.get("names") or [])
            have = {c.name for c in connectors.load(None)}
            out["imported"] = []
            for f in connector_catalog.importable():
                c = f["connector"]
                if c.name in wanted and c.name not in have:
                    connectors.add(c)
                    out["imported"].append(c.name)
        elif op == "remove":
            c = connectors.find(name)
            connectors.remove(name)
            connectors.logout(c)
        elif op in ("enable", "disable"):
            connectors.set_enabled(name, op == "enable", root)
        elif op in ("approve", "revoke"):
            if root is None:
                raise connectors.ConnectorError("open the project folder first")
            connectors.approve(name, root, op == "approve")
        elif op == "test":
            out["test"] = await _connect_interactive(desk, connectors.find(name, root))
        elif op == "login":
            # Opens the person's browser on this computer and waits for them.
            out["test"] = await _connect_interactive(desk, connectors.find(name, root), login=True)
        elif op == "logout":
            connectors.logout(connectors.find(name, root))
        else:
            raise connectors.ConnectorError(f"unknown operation: {op}")
    except Exception as e:  # noqa: BLE001 — shown to the person
        return _fail(e if isinstance(e, ValueError) else ValueError(f"{type(e).__name__}: {e}"))
    return JSONResponse({**_connector_list(cwd), **out})


async def api_entry(request: Request) -> JSONResponse:
    """A person overrides the loop: put a retired lesson back, or remove one."""
    if (bad := _guard(request)):
        return bad
    d, body = _desk(request), await _body(request)
    status = body.get("status")
    if status not in ("active", "rejected"):
        return _fail(ValueError("status must be active or rejected"))
    bank = MemoryBank(d.afs._get_conn)
    entry = bank.get(str(body.get("entry_id")))
    if entry is None:
        return _fail(KeyError("no such entry"), 404)
    res = bank.set_status(entry["scope"], entry["entry_id"], status)
    if not res.accepted:
        return _fail(ValueError(res.reason or "refused"))
    from kaos.harness.plasticity import sync_lessons
    sync_lessons(d.afs.conn, entry["scope"])
    return JSONResponse({"entry_id": entry["entry_id"], "status": status})


# ── the team ────────────────────────────────────────────────────────

def _team_root(cwd: str) -> Path:
    """The repository's top folder: the team folder lives there."""
    import subprocess
    start = Path(cwd).expanduser().resolve()
    try:
        top = subprocess.run(["git", "-C", str(start), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        top = ""
    return Path(top) if top else start


def _team_view(db_path: str, cwd: str, check_mode: str = "auto") -> dict:
    """Everything the Team panel shows. Runs in a worker thread with its own
    database handle: it waits on git and, when there is a remote, the network."""
    from kaos import Kaos
    from kaos.harness import inflight, projects, shared, teamspace
    from kaos.harness.workspace import scope_key
    code = Path(cwd).expanduser().resolve()         # the folder the person works in
    root = shared.home(code)                        # where its project's team memory is
    team = shared.load(root)
    project = projects.find(code)
    tie = (project or {}).get("team") or {}
    teams = []
    for sp in teamspace.spaces():
        if tie.get("team_id") == sp["team_id"]:
            teamspace.pull(sp)
        teams.append({"team_id": sp["team_id"], "name": sp["name"], "url": sp["url"],
                      "members": teamspace.members(sp),
                      "projects": [p["name"] for p in teamspace.team_projects(sp)],
                      "join": f"kaos team join {sp['url']}",
                      "linked": tie.get("team_id") == sp["team_id"]})
    out: dict = {"root": str(root), "team": team, "learning": check_mode, "summary": None, "entries": [],
                 "project": {"name": project["name"], "folders": project["folders"]}
                 if project else {"name": code.name, "folders": [str(code)]},
                 "teams": teams, "in_space": shared.in_space(root),
                 "gh": teamspace.github_login(), "owners": teamspace.owners(),
                 "not_shared": {"count": 0, "entries": []}, "disagreements": [],
                 "in_flight": [], "claims_on": inflight.claims_on(team),
                 "dir": shared.TEAM_DIR}
    if team is None:
        return out
    try:
        inflight.fetch(code)
    except Exception:  # noqa: BLE001 — offline is not an error here
        pass
    afs = Kaos(db_path)
    try:
        bank, scope = MemoryBank(afs._get_conn), scope_key(code)
        review = shared.team_review(root)
        shared.sync(bank, scope, root, check_mode=check_mode, review=review)
        from kaos.harness import checks
        statuses = {checks.canonical(rule): row["status"] for rule, row in
                    checks.entries(bank, scope, ("active", "pending", "rejected"))}
        project_folder = shared._check_folder(root, scope)

        def pick(e):
            item = {k: e.get(k) for k in (
                "entry_id", "author", "kind", "subject", "needs_verification")}
            item["text"] = shared.display_text(e)
            if e["kind"] == "check":
                rule = checks.decode(e["text"])
                item["scope"] = checks.describe(rule, {**e, "status": ""})["scope"]
                item["removal_pending"] = e.get("removal_pending", False)
                item["status"] = "not imported"
                if e.get("reviewed") and e["folder"] == project_folder:
                    item["status"] = statuses.get(checks.canonical(rule), "not imported")
                else:
                    local = bank.get(e["entry_id"])
                    if local and local["scope"] == scope and local["text"] == e["text"]:
                        item["status"] = local["status"]
            return item

        live = sorted(shared.current(root, review=review), key=lambda e: e["op_id"], reverse=True)
        summary = shared.summary(root, entries=live)
        mine = shared.shareable(bank, scope, root)
        fresh = shared.uncommitted(root)

        def talk(sid: str | None) -> str:
            """The conversation an entry came from, in the person's own words."""
            if not sid:
                return ""
            try:
                first = (afs.get_state_or(sid, "transcript", []) or [{}])[0].get("text", "")
            except Exception:  # noqa: BLE001
                first = ""
            return " ".join(str(first).split())[:70]
        out.update(
            summary={**summary, "line": inflight.counts(summary)},
            review_incomplete=review.incomplete,
            entries=[{**pick(e), "uncommitted": e["entry_id"] in fresh} for e in live[:200]],
            not_shared={"count": len(mine),
                        "entries": [{"entry_id": e["entry_id"], "text": shared.display_text(e)[:200],
                                     "kind": e["kind"],
                                     "conversation": talk(e["source_session"])}
                                    for e in reversed(mine[-60:])]},
            disagreements=[[pick(e) for e in g] for g in shared.disagreements(root)],
            doubtful=[{**pick(e), "uses": e["uses"], "wins": e["wins"],
                       "members": e["members"]} for e in shared.doubtful(root)],
            organisation={"url": team.get("organisation"),
                          "entries": len(shared.live(shared.org_ops(team)))})
        who = shared.me(code)
        try:
            branch = inflight._git(code, "symbolic-ref", "--short", "-q", "HEAD")[1]
            out["in_flight"] = [{**it, "ago": inflight.ago(it["updated"]),
                                 "files": it["files"][:30], "file_count": len(it["files"])}
                                for it in inflight.in_flight(code, branch, who["id"])[:30]]
        except Exception:  # noqa: BLE001
            out["in_flight"] = []
    finally:
        afs.close()
    return out


def _team_change(db_path: str, action: str, body: dict) -> dict:
    from kaos import Kaos
    from kaos.harness import projects, shared, teamspace
    from kaos.harness.workspace import scope_key
    cwd = str(body.get("cwd") or "")
    try:
        if action == "create":
            sp = teamspace.create(str(body.get("name") or ""), str(body.get("url") or "") or None,
                                  str(body.get("owner") or "") or None)
            return {"team_id": sp["team_id"], "name": sp["name"]}
        if action == "join":
            sp = teamspace.join(str(body.get("url") or "").strip())
            return {"team_id": sp["team_id"], "name": sp["name"]}
        if action in ("invite", "remove", "leave", "link"):
            sp = teamspace.space(str(body.get("team_id") or ""))
            if sp is None:
                raise shared.TeamError("You are not on that team on this computer.")
            if action == "invite":
                return teamspace.invite(sp, str(body.get("user") or ""))
            if action == "remove":
                return teamspace.remove(sp, str(body.get("user") or ""))
            if action == "leave":
                teamspace.leave(sp)
                return {"left": sp["name"]}
            project, _ = projects.ensure(Path(cwd).expanduser().resolve())
            return {**teamspace.link(sp, project), "team": sp["name"], "project": project["name"]}
        if action == "unlink":
            project = projects.find(Path(cwd).expanduser().resolve())
            if project is not None:
                teamspace.unlink(project)
            return {"unlinked": True}
    except teamspace.SpaceError as e:
        raise shared.TeamError(str(e)) from e
    if action == "init":
        team = shared.init(_team_root(cwd), str(body.get("name") or "").strip() or None)
        return {"team": team, "dir": shared.TEAM_DIR}
    code = Path(cwd).expanduser().resolve()
    root = shared.home(code)
    afs = Kaos(db_path)
    try:
        bank, scope = MemoryBank(afs._get_conn), scope_key(code)
        if action == "share":
            ids = body.get("ids")
            res = shared.share(bank, scope, root,
                               [str(i) for i in ids] if isinstance(ids, list) and ids else None)
            return {"shared": len(res["shared"]), "paths": res["paths"],
                    "refused": [{"text": e["text"][:200], "why": why}
                                for e, why in res["refused"]]}
        if action == "take_back":
            res = shared.take_back(root, str(body.get("entry_id") or ""))
            return {"took_back": res["entry"]["entry_id"]}
        res = shared.forget(bank, scope, root, str(body.get("entry_id") or ""),
                            str(body.get("reason") or ""))
        return {"forgot": res["entry"]["entry_id"], "path": res["path"],
                "still_shared": res["still_shared"], "review_incomplete": res["review_incomplete"]}
    finally:
        afs.close()


async def api_team(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    cwd = request.query_params.get("cwd") or ""
    if not cwd or not Path(cwd).expanduser().is_dir():
        return _fail(ValueError("folder not found"))
    try:
        return JSONResponse(await asyncio.to_thread(
            _team_view, _desk(request).afs.db_path, cwd, _desk(request).prefs()["learning"]))
    except Exception as e:  # noqa: BLE001
        return _fail(e)


async def api_team_action(request: Request) -> JSONResponse:
    """Start a team, share, forget, or switch claims. Each is a person's click."""
    if (bad := _guard(request)):
        return bad
    from kaos.harness import inflight, shared
    action, body = request.path_params["action"], await _body(request)
    if action == "claims":
        inflight.set_claims(bool(body.get("on")))
        return JSONResponse({"claims_on": bool(body.get("on"))})
    if action not in ("init", "share", "forget", "take_back", "create", "join", "link",
                      "unlink", "invite", "remove", "leave"):
        return _fail(KeyError("unknown team action"), 404)
    cwd = str(body.get("cwd") or "")
    if action not in ("create", "join", "invite", "remove", "leave") \
            and (not cwd or not Path(cwd).expanduser().is_dir()):
        return _fail(ValueError("folder not found"))
    try:
        return JSONResponse(await asyncio.to_thread(
            _team_change, _desk(request).afs.db_path, action, body))
    except shared.TeamError as e:
        return _fail(e, 400)
    except Exception as e:  # noqa: BLE001
        return _fail(e, 500)


async def api_setup(request: Request) -> JSONResponse:
    """What this computer has and lacks (GET), or install one item after the
    person pressed its button (POST {"key": ...}). Only fixed commands from
    kaos.setup_check run; nothing here takes a command from the page."""
    if (bad := _guard(request)):
        return bad
    from kaos import setup_check as sc
    if request.method == "POST":
        body = await _body(request)
        if "signin" in body:
            from kaos.ui.provider_setup import login
            try:
                if body.get("approved") is not True:
                    raise ValueError("Confirm the provider sign-in first.")
                return JSONResponse(await login(body["signin"]))
            except (OSError,ValueError) as exc:
                return _fail(exc)
        if body.get("link_cli"):
            return JSONResponse(await asyncio.to_thread(sc.link_cli))
        result = await asyncio.to_thread(sc.install, str(body.get("key") or ""))
        rows = await asyncio.to_thread(sc.checks)
        return JSONResponse({"result": result, "checks": rows, **sc.summary(rows)})
    rows = await asyncio.to_thread(sc.checks)
    return JSONResponse({"checks": rows, **sc.summary(rows), "packaged": sc.packaged()})


async def api_factory(request: Request) -> JSONResponse:
    if (bad := _guard(request)):
        return bad
    d = _desk(request)
    f = d.factory
    data = await _body(request)
    action = data.get("action")
    prefs = d.prefs()
    mode = prefs["learning"]
    rid = data.get("id")
    cwd = data.get("cwd")
    try:
        from kaos.harness import factory_environment, factory_review
        if action in ("get", "stop", "worker_control", "pause", "apply"):
            f = d.project_work.runner(rid)
        if action == "release_hint":
            from kaos.harness.intake import repository
            import subprocess
            try:
                repo = await asyncio.to_thread(repository, cwd)
            except (ValueError, OSError, subprocess.TimeoutExpired):
                repo = ""
            return JSONResponse({"repo":repo})
        if action in ("release_status","release_check","release_start","release_recover","release_scan","release_setup"):
            return JSONResponse(await asyncio.to_thread(d.releases.command,cwd,data))
        if action == "project_send":
            return JSONResponse(d.project_work.send(cwd, data))
        if action == "project_cancel":
            await d.project_work.cancel(cwd, rid)
            return JSONResponse({"ok": True})
        if action == "project_messages":
            return JSONResponse(d.project_work.page(cwd, data.get("before")))
        if action == "business_profile":
            return JSONResponse(factory_review.profile(d.afs, cwd))
        if action == "business_save":
            if d.stopping or prefs["mode"] not in ("auto", "ask"):
                raise ValueError("Enable project edits before changing review settings.")
            return JSONResponse(factory_review.save(d.afs, cwd, data))
        if action == "preview_plan":
            plan=await asyncio.to_thread(factory_environment.plan, cwd, data.get("goal",""), data.get("target","auto"))
            from kaos.harness import verification_plan
            checks_plan=verification_plan.suggestion(d.afs,Path(cwd),d.config) if cwd and Path(cwd).is_dir() else {}
            checks_list=[checks_plan.get(k) for k in ("verify","acceptance") if checks_plan.get(k)]
            if not checks_list:
                if checks_plan.get("reason")=="Project verification is disabled":
                    checks_list=["Project tests disabled. Select a test in Advanced."]
                elif any(factory_environment.runner_available(tool) for tool in ("python3","python","node")):
                    checks_list=["Generate a smoke test in the temporary project"]
                else:
                    checks_list=["Install Python or Node, or set an available test command in Advanced."]
            policy = factory_review.profile(d.afs, cwd) if cwd and Path(cwd).is_dir() else factory_review.DEFAULT
            return JSONResponse(dict(plan,checks=checks_list,review_revision=policy["revision"],automatic=policy["automatic"]))
        if action in ("preview_status", "preview_start", "preview_stop", "preview_capture"):
            if not isinstance(rid,str) or not rid:
                raise ValueError("Choose a build to preview.")
            if action == "preview_status":
                return JSONResponse(d.preview.status(rid))
            if data.get("approved") is not True:
                raise ValueError("Approve the preview first.")
            if action == "preview_stop":
                await d.preview.close(rid)
                return JSONResponse({"url": None})
            if prefs["mode"] not in ("auto", "ask"):
                raise ValueError("Preview requires permission to run this project.")
            if action == "preview_capture":
                return JSONResponse(await d.preview.capture(rid))
            return JSONResponse(await d.preview.launch(f.get(rid),data.get("runtime"),data.get("inputs")))
        if action == "pin_module":
            from kaos.harness import factory_modules
            return JSONResponse(factory_modules.pin(d.afs,cwd,rid,data.get("digest"),approved=data.get("approved")))
        if action in ("patterns", "pattern", "save_pattern", "delete_pattern"):
            from kaos.harness import factory_patterns as patterns
            if action == "patterns":
                result = patterns.discover(d.afs, data.get("goal", ""), cwd, data.get("tasks"))
            elif action == "pattern":
                result = patterns.preview(d.afs, rid, data.get("goal"))
            elif action == "delete_pattern":
                result = patterns.delete(d.afs, rid, approved=data.get("approved"))
            else:
                result = patterns.save(d.afs, data.get("name"), data.get("assignments"),
                    data.get("terms", []), approved=data.get("approved"), replace=rid)
            return JSONResponse(result)
        if action == "workflow" or (isinstance(action, str) and action.startswith("demand_")):
            from kaos.harness.workflows import handle
            return JSONResponse(await handle(f, data))
        if action in ("plan_status", "cancel_plan"):
            if not rid or not d.plan_request or rid != d.plan_request[0]:
                return JSONResponse({"phase": "idle"})
            if action == "cancel_plan":
                d.plan_request[1].cancel()
                return JSONResponse({"phase": "stopping"})
            return JSONResponse(f.plan_progress)
        from kaos.harness.factory_queue import Queue
        if action == "preflight":
            from kaos.harness.factory import preflight
            return JSONResponse(await asyncio.to_thread(preflight, cwd, data.get("assignments"), data.get("goal", "")))
        if action == "false_alarm":
            from kaos.harness.checks import false_alarm
            if data.get("approved") is not True:
                raise ValueError("Confirm the false alarm first.")
            return JSONResponse(false_alarm(d.afs,scope_key(cwd),data["entry"],data["event"]))
        if action in ("stations", "station", "station_options", "station_enable", "station_disable",
                      "station_register", "station_forget", "delivery_open", "delivery_end", "review_join", "review_end"):
            from kaos.ui.workspace import handle
            return JSONResponse(await handle(d,data,prefs["mode"]))
        if action == "project_overview":
            from kaos.harness.factory_insights import overview
            if not isinstance(cwd, str) or not cwd.strip():
                raise ValueError("Choose a project folder first.")
            folder = str(Path(cwd).resolve())
            resolved_scope = scope_key(folder)
            info = overview(f, resolved_scope, folder)
            if Path(folder).is_dir():
                info["policy"] = factory_review.profile(d.afs, folder)
                info["conversation"] = d.project_work.page(folder, resolved_scope=resolved_scope)
            return JSONResponse(info)
        if action == "insights":
            from kaos.harness.factory_insights import summary
            return JSONResponse(summary(d.afs, scope_key(cwd)))
        if action == "team_status":
            from kaos.harness.runner_report import report
            from kaos.harness.message_report import report as channels
            return JSONResponse({"team":await asyncio.to_thread(report,cwd),
                                 "messaging":await asyncio.to_thread(channels,cwd)})
        if action == "queue":
            return JSONResponse({"jobs":Queue(f).list()})
        if action == "schedule_change":
            if data.get("approved") is not True:
                raise ValueError("Review the schedule change first.")
            return JSONResponse(Queue(f).change(rid, data.get("change")))
        if action == "history":
            result = {"runs": f.history()}
            if cwd:
                result["project_activity"] = d.project_work.has_messages(cwd)
            return JSONResponse(result)
        if action == "inspect":
            return JSONResponse(await asyncio.to_thread(f.inspect, cwd, mode))
        if action == "revise_checks":
            from kaos.harness.verification_plan import revise
            info = await asyncio.to_thread(f.inspect, cwd, mode)
            return JSONResponse(revise(info["proposal"], data.get("message"),
                                       bool(info["verify"]) and mode != "off"))
        if action == "get":
            result = f.get(rid)
            pipeline = getattr(d.project_work, "rehearsal", None)
            if pipeline and (status := await asyncio.to_thread(pipeline.status, rid)):
                result = dict(result, git_rehearsal=status)
            return JSONResponse(result)
        if action == "stop":
            await f.stop(rid)
            return JSONResponse(f.get(rid))
        if d.stopping:
            raise ValueError("Kaos is closing.")
        if action == "remote_review":
            result = await d.review.command(rid, data)
            if data.get("change", "status") == "status":
                result["browser_available"] = bool(
                    os.getenv("KAOS_REVIEW_RELAY") and os.getenv("KAOS_REMOTE_ISSUER")
                )
            return JSONResponse(result)
        if action == "worker_control":
            return JSONResponse(f.intervene(rid,data["number"],data["change"],data["token"]))
        if action == "pause":
            return JSONResponse(f.pause(rid))
        from kaos.harness import browser, checks, intake
        if action == "issues":
            return JSONResponse({"items":await asyncio.to_thread(intake.issues,cwd,data.get("linear"))})
        if action in ("start", "schedule", "apply","recheck","resume","draft","install_browser","scenario","examples","capture_examples","reuse","stage","delivery_change"):

            if prefs["mode"] not in ("auto", "ask") or data.get("approved") is not True:
                raise ValueError("Allow changes and approve this action first.")
        if action in ("delivery", "stage", "delivery_change"):
            from kaos.harness.rollout import Delivery
            delivery = Delivery(f)
            if action == "stage":
                return JSONResponse(await asyncio.to_thread(delivery.stage,rid))
            info = delivery.inspect(rid)
            info["serving"] = bool(d.workspace.url("delivery"))
            if action == "delivery_change":
                if not info["id"] or info["id"] != data.get("bundle"):
                    raise ValueError("Review the staged files for this build first.")
                info["target"] = delivery.change(info["target"]["scope"],data.get("revision"),
                    data.get("change"),info["id"],data.get("percent",0))
            return JSONResponse(info)
        if action == "draft":
            return JSONResponse({"url":await asyncio.to_thread(intake.draft,f,rid)})
        if action == "install_browser":
            return JSONResponse(await asyncio.to_thread(browser.install))
        if action == "capture_examples":
            return JSONResponse(await f.capture_examples(cwd, data.get("inputs"), approved=data.get("approved"),
                                                         strengthen=data.get("strengthen") is True))
        if action == "examples":
            from kaos.harness import acceptance_examples
            return JSONResponse(acceptance_examples.status(d.afs, scope_key(cwd), rid, data["status"]))
        if action == "scenario":
            return JSONResponse(browser.status(d.afs,scope_key(cwd),rid,data["status"]))
        if action == "reuse":
            return JSONResponse(checks.reuse(f.bank,scope_key(data["source"]),scope_key(cwd),data["entry"]))
        if action == "apply":
            result = await f.apply(rid, mode, accept_disputes=data.get("accept_disputes") is True)
            d.project_work.notify(rid)
            return JSONResponse(result)
        models = {m["name"] for m in d.models()}
        if action == "recheck":
            replacement = f.recheck(rid,mode,prefs["budget"], revised_examples=data.get("revised_examples"))
            d.project_work.reconnect(rid, replacement)
            return JSONResponse(replacement)
        if action == "resume":
            if any(w["model"] not in models or (w["fallback"] and w["fallback"] not in models)
                   for w in f.get(rid)["workers"]):
                raise ValueError("Reconnect the approved models before resuming.")
            return JSONResponse(f.resume(rid,mode,prefs["budget"]))
        if action == "simple" or (action == "plan" and data.get("model") in models):
            if d.plan_request:
                raise ValueError("A planner is already running.")
            if action == "simple":
                from kaos.harness import factory_simple
                if prefs["mode"] not in ("auto", "ask") or data.get("approved") is not True:
                    raise ValueError("Allow changes and approve this build first.")
                model = prefs.get("model")
                if model not in models:
                    model = next((m for m in d.model_order()[0] if m in models), None)
                if not model:
                    model = next((m["name"] for m in d.models()), None)
                review = factory_review.desktop(d, cwd, data)
                task = asyncio.create_task(factory_simple.start(
                    f, cwd, data.get("goal"), model, mode, prefs["budget"], approved=True,
                    **({"_review": review} if review else {}),
                    **({"retry_acceptance": True} if data.get("retry_acceptance") is True else {}),
                    **({"general": True} if data.get("general") is True else {}),
                    **({"preview_required":True} if data.get("autoPreview") is True else {})))
            else:
                delivery = await asyncio.to_thread(factory_environment.plan,cwd,data.get("goal"),data.get("target","auto"))
                if d.plan_request:
                    raise ValueError("A planner is already running.")
                task = asyncio.create_task(f.plan(
                    cwd, data.get("goal"), data["model"], mode, prefs["budget"], delivery,
                    **({"review_examples": True} if data.get("review_examples") is True else {}),
                    **({"acceptance": data["acceptance"]} if data.get("acceptance") else {})))
            d.plan_request = (str(rid or ""), task)
            try:
                return JSONResponse(await task)
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
                return JSONResponse({"cancelled": True})
            finally:
                d.plan_request = None
        if action in ("start", "schedule"):
            assignments = data.get("assignments")
            if not isinstance(assignments, list) or not all(
                    isinstance(a, dict) and a.get("model") in models
                    and (not a.get("fallback") or a["fallback"] in models) for a in assignments):
                raise ValueError("Choose an available Kaos model for each assignment.")
            from kaos.harness.factory import current_assignments
            current_assignments(assignments)
            if action == "schedule":
                return JSONResponse(Queue(f).add(data,mode,prefs["budget"],owner="desktop",
                    delay=data["delay"], interval=data["interval"],count=data["count"]))
            delivery=await asyncio.to_thread(factory_environment.plan,cwd,data.get("goal"),data.get("target","auto"))
            if data.get("autoPreview") is True and not delivery["ready"]:
                raise ValueError("Check the preview requirements or turn off the automatic preview.")
            review = factory_review.desktop(d, cwd, data)
            run = f.start(cwd, data.get("goal"), assignments, data.get("verify"), mode, prefs["budget"],
                          **({"_review": review} if review else {}),
                          acceptance=data.get("acceptance", ""),scenario=data.get("scenario"),issue=data.get("issue"),_delivery=delivery,
                          retry_acceptance=data.get("retry_acceptance") is True, full_turns=data.get("full_turns") is True)
            return JSONResponse(run)
        raise ValueError("Choose an available Kaos model and a valid factory action.")
    except Exception as exc:
        return _fail(exc)


def routes() -> list[Route]:
    return [
        Route("/desk", page),
        Route("/api/desk/setup", api_setup, methods=["GET", "POST"]),
        Route("/api/desk/state", api_state),
        Route("/api/desk/phone", api_phone, methods=["POST"]),
        Route("/api/desk/factory", api_factory, methods=["POST"]),
        Route("/api/desk/updates", api_updates, methods=["GET", "POST"]),
        Route("/api/desk/voice-model", api_voice_model, methods=["POST"]),
        Route("/api/desk/dictate", api_dictate, methods=["POST"]),
        Route("/api/desk/prefs", api_prefs, methods=["POST"]),
        Route("/api/desk/budget", api_budget, methods=["POST"]),
        Route("/api/desk/models", api_models, methods=["GET", "POST"]),
        Route("/api/desk/commands", api_commands),
        Route("/api/desk/pick-folder", api_pick_folder, methods=["POST"]),
        Route("/api/desk/files", api_files),
        Route("/api/desk/learning", api_learning),
        Route("/api/desk/connectors", api_connectors, methods=["GET", "POST"]),
        Route("/api/desk/learning/entry", api_entry, methods=["POST"]),
        Route("/api/desk/team", api_team),
        Route("/api/desk/team/{action}", api_team_action, methods=["POST"]),
        Route("/api/desk/conversations", api_open, methods=["POST"]),
        Route("/api/desk/conversations/{id}", api_conversation),
        Route("/api/desk/conversations/{id}/stream", api_stream),
        Route("/api/desk/conversations/{id}/diff", api_diff),
        Route("/api/desk/conversations/{id}/{action}", api_action, methods=["POST"]),
    ]


def create_app(desk: Desk):
    """A Starlette app serving only the desk (no permissive CORS)."""
    from contextlib import asynccontextmanager

    from starlette.applications import Starlette
    from starlette.responses import RedirectResponse
    from starlette.staticfiles import StaticFiles

    @asynccontextmanager
    async def lifespan(app):
        from kaos.harness.factory_queue import schedule
        await desk.phone.restore()
        recovery = asyncio.create_task(asyncio.to_thread(desk.releases.recover))
        scheduler = asyncio.create_task(schedule(desk))
        timer = asyncio.create_task(desk.updates.schedule())
        try:
            yield
        finally:
            await desk.updates.close(timer)
            await desk.shutdown()
            scheduler.cancel()
            await asyncio.gather(scheduler, recovery, return_exceptions=True)

    async def root(request: Request):
        return RedirectResponse("/desk")

    from kaos.ui.rsi import routes as rsi_routes
    app = Starlette(routes=[Route("/", root), *routes(), *rsi_routes], lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(STATIC)))
    app.state.desk = desk
    return app
