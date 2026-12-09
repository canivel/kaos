"""Session engine — multi-turn coding sessions over any backend.

A Session is one conversation between a user and one agent in one Workspace.
It is backend-agnostic:

- ``ACPBackend``     drives a vendor agent (Claude Code, Codex, Gemini CLI, …)
                     over the Agent Client Protocol
- ``NativeBackend``  drives the KAOS loop through the model router with the
                     workspace coding tools

Whatever the backend, the Session does the same things around it:

- snapshots the workspace before every turn (undo, per-turn diff)
- journals every prompt, reply, tool call and permission decision
- persists the transcript so a session can be resumed after a crash
- injects what was learned before (memory bank) at the start, when learning is on
- records turns / tool calls / errors / outcome in ``harness_sessions``
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from kaos.harness.acp import ACPClient, ACPError, AgentSpec, content_text
from kaos.harness.bank import MemoryBank
from kaos.harness.workspace import Workspace

EventSink = Callable[["Event"], Any]
AskFn = Callable[[dict], Awaitable[bool]]

MUTATING_KINDS = {"edit", "delete", "move", "execute"}


@dataclass
class Event:
    """Something that happened in a turn, streamed to the UI as it happens."""
    type: str   # text | thought | tool_call | tool_update | permission | usage |
                # plan | turn_start | turn_end | info | error
    data: dict = field(default_factory=dict)


@dataclass
class TurnResult:
    text: str
    stop_reason: str
    snapshot: str | None = None        # workspace state before the turn
    changed_files: list[str] = field(default_factory=list)
    tool_calls: int = 0
    tool_errors: int = 0
    duration_ms: int = 0


class Permissions:
    """Decides tool permission requests.

    mode: ``ask`` (call ``ask`` for mutating actions), ``auto`` (allow
    everything), ``readonly`` (refuse anything that edits or executes).
    """

    def __init__(self, mode: str = "ask", ask: AskFn | None = None):
        if mode not in ("ask", "auto", "readonly"):
            raise ValueError(f"unknown permission mode: {mode}")
        self.mode = mode
        self.ask = ask
        self._always: set[str] = set()

    async def decide(self, title: str, kind: str, detail: Any = None) -> bool:
        mutating = kind in MUTATING_KINDS or kind not in (
            "read", "search", "think", "fetch")
        if self.mode == "auto" or not mutating:
            return True
        if self.mode == "readonly":
            return False
        if kind in self._always:
            return True
        if self.ask is None:
            return False
        answer = await self.ask({"title": title, "kind": kind, "detail": detail})
        if answer == "always":
            self._always.add(kind)
            return True
        return bool(answer)


# ── backends ────────────────────────────────────────────────────────


class Backend:
    name = "backend"

    async def start(self, session: "Session") -> None: ...
    async def prompt(self, text: str) -> str: ...
    async def cancel(self) -> None: ...
    async def close(self) -> None: ...

    def resume_token(self) -> str | None:
        return None


class ACPBackend(Backend):
    """A vendor agent over ACP."""

    def __init__(self, spec: AgentSpec, *, sandbox_agent: bool = False,
                 resume_session_id: str | None = None):
        self.spec = spec
        self.name = f"acp:{spec.name}"
        self.sandbox_agent = sandbox_agent
        self.client: ACPClient | None = None
        self.session_id: str | None = None
        self._resume = resume_session_id
        self._session: Session | None = None
        self._calls: dict[str, str] = {}      # ACP toolCallId -> kaos call_id
        self.resumed = False

    async def start(self, session: "Session") -> None:
        self._session = session
        self.client = ACPClient(
            self.spec, str(session.workspace.root), workspace=session.workspace,
            permission_handler=self._on_permission, sandbox_agent=self.sandbox_agent)
        await self.client.start()
        if self._resume and await self.client.load_session(self._resume):
            self.session_id, self.resumed = self._resume, True
        else:
            servers = []
            if session.connectors:
                from kaos.harness.connectors import to_acp
                servers = to_acp(session.connectors)
            self.session_id = await self.client.new_session(mcp_servers=servers)
            if servers:
                # The agent connects by itself; KAOS only knows what it handed over.
                session._connectors_ready([{"name": m["name"], "ok": None, "tools": [],
                                            "error": ""} for m in servers])

    def resume_token(self) -> str | None:
        return self.session_id

    async def _on_permission(self, params: dict) -> str | None:
        s = self._session
        tool = params.get("toolCall") or {}
        options = params.get("options") or []
        title = tool.get("title") or "tool call"
        kind = tool.get("kind") or "other"
        allowed = await s.permissions.decide(title, kind, tool.get("rawInput"))
        s._emit(Event("permission", {"title": title, "kind": kind, "allowed": allowed}))
        s._journal("permission", {"title": title[:500], "kind": kind, "allowed": allowed})
        want = ("allow_once", "allow_always") if allowed else ("reject_once", "reject_always")
        for w in want:
            for o in options:
                if o.get("kind") == w:
                    return o.get("optionId")
        return None

    def _on_update(self, u: dict) -> None:
        s = self._session
        kind = u.get("sessionUpdate")
        if kind == "agent_message_chunk":
            text = content_text(u.get("content"))
            if text:
                s._turn_text.append(text)
                s._emit(Event("text", {"text": text}))
        elif kind == "agent_thought_chunk":
            text = content_text(u.get("content"))
            if text:
                s._emit(Event("thought", {"text": text}))
        elif kind == "tool_call":
            tcid = u.get("toolCallId", "")
            title = u.get("title") or u.get("kind") or "tool"
            call_id = s._tool_started(u.get("kind") or "other", title, u.get("rawInput"))
            self._calls[tcid] = call_id
            s._emit(Event("tool_call", {"id": tcid, "title": title, "kind": u.get("kind"),
                                        "input": u.get("rawInput"),
                                        "locations": u.get("locations")}))
            if u.get("status") in ("completed", "failed"):
                self._finish(tcid, u)
        elif kind == "tool_call_update":
            tcid = u.get("toolCallId", "")
            if tcid not in self._calls and u.get("title"):
                self._calls[tcid] = s._tool_started(
                    u.get("kind") or "other", u["title"], u.get("rawInput"))
            elif u.get("title") and u.get("status") not in ("completed", "failed"):
                # adapters often send a placeholder first and the real title later
                s._emit(Event("tool_call", {"id": tcid, "title": u["title"],
                                            "kind": u.get("kind"), "retitle": True,
                                            "input": u.get("rawInput")}))
            if u.get("status") in ("completed", "failed"):
                self._finish(tcid, u)
        elif kind == "plan":
            s._emit(Event("plan", {"entries": u.get("entries") or []}))
        elif kind == "usage_update":
            s._usage = {"used": u.get("used"), "size": u.get("size"), "cost": u.get("cost")}
            s._emit(Event("usage", dict(s._usage)))

    def _finish(self, tcid: str, u: dict) -> None:
        s = self._session
        call_id = self._calls.pop(tcid, None)
        ok = u.get("status") == "completed"
        output = content_text(u.get("content")) or (
            json.dumps(u.get("rawOutput"))[:4000] if u.get("rawOutput") is not None else "")
        if call_id:
            s._tool_finished(call_id, ok, output)
        s._emit(Event("tool_update", {"id": tcid, "ok": ok, "output": output[:4000],
                                      "title": u.get("title")}))

    async def prompt(self, text: str) -> str:
        return await self.client.prompt(self.session_id, text, self._on_update)

    async def cancel(self) -> None:
        if self.client and self.session_id:
            await self.client.cancel(self.session_id)

    async def close(self) -> None:
        if self.client:
            await self.client.close()


NATIVE_SYSTEM_PROMPT = """\
You are a coding agent working in a real project directory: {root}

You have tools to read, search, edit and write files and to run shell commands
in that directory (sandbox: {sandbox}). Work in small verified steps:
1. Look before you change: read the relevant files and search the codebase.
2. Make the smallest change that solves the task. Prefer edit_file over rewriting.
3. Run the code or tests to check your work before you say it is done.
4. Finish with a short, factual summary of what you changed and what you verified.
{memory}"""


class NativeBackend(Backend):
    """The KAOS loop: model router + workspace coding tools."""

    def __init__(self, router, *, model: str | None = None, max_iterations: int = 60,
                 tools=None, system_prompt: str | None = None):
        self.router = router
        self._tools_override = tools          # e.g. tools that act inside a container
        self._system_prompt = system_prompt
        self.name = f"native:{model}" if model else "native"
        self.model = model
        self.max_iterations = max_iterations
        self._session: Session | None = None
        self.conversation: list[dict] = []
        self._cancelled = False

    async def start(self, session: "Session") -> None:
        from kaos.harness.tools import build_registry
        self._session = session
        self.tools = self._tools_override or build_registry(session.afs, session.workspace)
        self._hub = None
        if session.connectors:
            from kaos.harness.connectors import ConnectorHub
            self._hub = ConnectorHub(session.connectors)
            status = await self._hub.connect()
            for td in self._hub.tools():
                self.tools.register(td)
            session._connectors_ready(status)
        # Show the person when the router is waiting out a limit or an outage.
        if hasattr(self.router, "on_retry"):
            self.router.on_retry = lambda d: session._emit(Event("retry", dict(d)))
        saved = session.afs.get_state_or(session.agent_id, "native_conversation")
        if saved:
            self.conversation = saved
        else:
            memory = ("\n" + session.preface) if session.preface else ""
            content = (self._system_prompt + memory) if self._system_prompt else \
                NATIVE_SYSTEM_PROMPT.format(root=session.workspace.root,
                                            sandbox=session.workspace.sandbox, memory=memory)
            self.conversation = [{"role": "system", "content": content}]
            session.preface = ""      # already in the system prompt

    async def cancel(self) -> None:
        self._cancelled = True

    async def close(self) -> None:
        hub, self._hub = getattr(self, "_hub", None), None
        if hub is not None:
            await hub.close()

    async def prompt(self, text: str) -> str:
        s = self._session
        self._cancelled = False
        hub = getattr(self, "_hub", None)
        if hub is not None and text.lstrip().startswith("/"):
            # "/connector:prompt ..." is a ready-made prompt a connector offers.
            try:
                expanded = await hub.expand(text)
            except Exception as e:  # noqa: BLE001 — say why, do not send it to the model
                note = f"Could not run {text.split()[0]}: {e}"
                s._turn_text.append(note)
                s._emit(Event("text", {"text": note}))
                return "end_turn"
            if expanded:
                text = expanded
        self.conversation.append({"role": "user", "content": text})
        config = {"force_model": self.model} if self.model else {}
        for _ in range(self.max_iterations):
            if self._cancelled:
                return "cancelled"
            response = await self.router.route(
                agent_id=s.agent_id, messages=self.conversation,
                tools=self.tools.list_tools(), config=config)
            if response.usage:
                s._usage = dict(response.usage)
                s._emit(Event("usage", dict(response.usage)))
            msg: dict = {"role": "assistant", "content": response.content or ""}
            if response.content:
                s._turn_text.append(response.content)
                s._emit(Event("text", {"text": response.content}))
            if response.tool_calls:
                msg["tool_calls"] = [{
                    "id": tc.id, "type": "function",
                    "function": {"name": tc.name, "arguments": json.dumps(tc.input)},
                } for tc in response.tool_calls]
            self.conversation.append(msg)
            if not response.tool_calls:
                self._persist()
                return response.stop_reason or "end_turn"
            for tc in response.tool_calls:
                kind = {"read_file": "read", "glob": "search", "grep": "search",
                        "write_file": "edit", "edit_file": "edit",
                        "bash": "execute"}.get(tc.name, "other")
                if tc.name.startswith("mcp__"):
                    # One "always allow" covers one connector, not all of them.
                    kind = "connector:" + tc.name[5:].partition("__")[0]
                title = f"{tc.name} {json.dumps(tc.input)[:160]}"
                s._emit(Event("tool_call", {"id": tc.id, "title": title, "kind": kind,
                                            "input": tc.input}))
                call_id = s._tool_started(kind, title, tc.input)
                allowed = await s.permissions.decide(title, kind, tc.input)
                if not allowed:
                    s._emit(Event("permission", {"title": title, "kind": kind,
                                                 "allowed": False}))
                    result, ok = "Error: the user denied permission for this action.", False
                else:
                    try:
                        tool = self.tools.get(tc.name)
                        if tool is not None and tool.is_async:
                            raw = await asyncio.wait_for(
                                tool.handler(**dict(tc.input)), tool.timeout_seconds)
                        else:
                            raw = await asyncio.to_thread(
                                self._run_tool, s.agent_id, tc.name, dict(tc.input))
                        result, ok = (raw if isinstance(raw, str) else json.dumps(raw)), True
                    except Exception as e:  # noqa: BLE001 — fed back to the model
                        result, ok = f"Error: {type(e).__name__}: {e}", False
                s._tool_finished(call_id, ok, result)
                s._emit(Event("tool_update", {"id": tc.id, "ok": ok,
                                              "output": result[:4000]}))
                self.conversation.append({"role": "tool", "content": result,
                                          "tool_call_id": tc.id})
            self._compact()
            self._persist()
        return "max_turn_requests"

    def _run_tool(self, agent_id: str, name: str, args: dict):
        tool = self.tools.get(name)
        if tool is None:
            raise ValueError(f"unknown tool: {name}")
        return tool.handler(**args)

    def _compact(self, max_chars: int = 240_000, keep_recent: int = 12) -> None:
        """Bound the context without throwing tool evidence away: old tool
        outputs are clipped to their head and tail rather than replaced by a
        stub, so the model still sees what a command printed."""
        total = sum(len(str(m.get("content") or "")) for m in self.conversation)
        if total <= max_chars:
            return
        for m in self.conversation[1:-keep_recent]:
            c = m.get("content")
            if m.get("role") == "tool" and isinstance(c, str) and len(c) > 1200:
                m["content"] = c[:600] + f"\n… [{len(c) - 1000} chars clipped] …\n" + c[-400:]

    def _persist(self) -> None:
        s = self._session
        s.afs.set_state(s.agent_id, "native_conversation", self.conversation)


# ── the session ─────────────────────────────────────────────────────


class Session:
    def __init__(
        self,
        afs,
        workspace: Workspace,
        backend: Backend,
        *,
        name: str | None = None,
        permissions: Permissions | None = None,
        on_event: EventSink | None = None,
        learning: bool = True,
        session_id: str | None = None,
        metadata: dict | None = None,
        skills: bool = True,
        connectors: list | None = None,
    ):
        # MCP servers this conversation may use (kaos.harness.connectors).
        # None means none: callers that want them pass connectors.active(root).
        self.connectors = list(connectors or [])
        self.connector_status: list[dict] = []
        self.afs = afs
        self.workspace = workspace
        self.backend = backend
        self.name = name or f"session-{backend.name}"
        self.permissions = permissions or Permissions("ask")
        self.on_event = on_event
        self.learning = learning
        self.agent_id: str | None = session_id
        self.metadata = metadata or {}
        self.bank = MemoryBank(afs._get_conn)
        self.scope = workspace.scope
        self.preface = ""
        self.applied_entries: list[str] = []
        self._memory_pending = False
        # plasticity bridge: library skills shown with the first prompt
        self.skills = skills
        self.applied_skills: list[int] = []
        self.skill_cards: list[dict] = []
        self._skills_checked = False
        self.transcript: list[dict] = []
        self.turn_snapshots: list[str] = []
        self.start_snapshot: str | None = None
        self.turns = self.tool_calls = self.tool_errors = 0
        self.outcome: str | None = None
        self._turn_text: list[str] = []
        self._turn_tools = self._turn_errors = 0
        self._muted = False
        self.last_verify_output = ""
        self._usage: dict = {}
        self._started = time.time()
        self._resumed = session_id is not None
        self._closed = False

    # ── plumbing used by backends ────────────────────────────────────

    def _emit(self, event: Event) -> None:
        if self.on_event is None or self._muted:
            return
        try:
            self.on_event(event)
        except Exception:  # noqa: BLE001 — a UI bug must not kill the turn
            pass

    def _journal(self, event_type: str, payload: dict) -> int | None:
        try:
            eid = self.afs.events.log(self.agent_id, event_type, payload)
            self.afs.conn.commit()
            return eid
        except Exception:  # noqa: BLE001
            return None

    def _tool_started(self, kind: str, title: str, raw_input: Any) -> str:
        self.tool_calls += 1
        self._turn_tools += 1
        try:
            payload = raw_input if isinstance(raw_input, dict) else {"input": raw_input}
            call_id = self.afs.log_tool_call(
                self.agent_id, kind, {"title": title[:500], **_clip(payload)})
            self.afs.start_tool_call(call_id)
            return call_id
        except Exception:  # noqa: BLE001
            return ""

    def _tool_finished(self, call_id: str, ok: bool, output: str) -> None:
        if not ok:
            self.tool_errors += 1
            self._turn_errors += 1
        if not call_id:
            return
        try:
            self.afs.complete_tool_call(
                call_id, {"result": output[:8000]} if ok else {"error": output[:8000]},
                status="success" if ok else "error",
                error_message=None if ok else output[:500])
        except Exception:  # noqa: BLE001
            pass

    # ── lifecycle ────────────────────────────────────────────────────

    async def start(self) -> "Session":
        if self.agent_id is None:
            self.agent_id = self.afs.spawn(self.name, config={
                "harness": True, "backend": self.backend.name,
                "cwd": str(self.workspace.root), "scope": self.scope,
                **self.metadata})
        else:
            self.transcript = self.afs.get_state_or(self.agent_id, "transcript", [])
            self.turn_snapshots = self.afs.get_state_or(self.agent_id, "turn_snapshots", [])
        self.afs.set_status(self.agent_id, "running")
        self.workspace.bind(self.afs, self.agent_id)
        self.start_snapshot = self.afs.get_state_or(self.agent_id, "start_snapshot") \
            or self.workspace.snapshot(f"session-start {self.agent_id}")
        self.afs.set_state(self.agent_id, "start_snapshot", self.start_snapshot)

        if self.learning and not self._resumed:
            from kaos.harness.learning import build_preface
            if self.skills:
                # memory is chosen for the task, so it waits for the first prompt
                from kaos.harness.plasticity import sync_lessons
                sync_lessons(self.afs.conn, self.scope)
                self._memory_pending = True
            else:
                self.preface, self.applied_entries = build_preface(self.bank, self.scope)

        await self.backend.start(self)
        if self.backend.resume_token():
            self.afs.set_state(self.agent_id, "backend_session", self.backend.resume_token())
        if self._resumed and not getattr(self.backend, "resumed", False) \
                and not isinstance(self.backend, NativeBackend) and self.transcript:
            # the agent could not reload its own session — hand it the gist
            self.preface = _transcript_digest(self.transcript)

        self.afs.conn.execute(
            "INSERT INTO harness_sessions (session_id, scope, backend, learning, "
            "applied_entries, metadata) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(session_id) DO UPDATE SET ended_at = NULL",
            (self.agent_id, self.scope, self.backend.name, 1 if self.learning else 0,
             json.dumps(self.applied_entries), json.dumps(self.metadata)))
        self.afs.conn.commit()
        self._emit(Event("info", {
            "session_id": self.agent_id, "backend": self.backend.name,
            "sandbox": self.workspace.sandbox, "learning": self.learning,
            "applied_entries": len(self.applied_entries), "resumed": self._resumed}))
        return self

    async def prompt(self, text: str, *, internal: bool = False) -> TurnResult:
        """Run one user turn. ``internal`` turns (reflection, review) are
        journaled but not counted as user turns."""
        if self.agent_id is None:
            raise RuntimeError("session not started")
        t0 = time.time()
        self._turn_text, self._turn_tools, self._turn_errors = [], 0, 0
        snapshot = self.workspace.snapshot(f"turn {self.turns + 1}")
        sent = text
        if self._memory_pending and not internal:
            self._attach_memory(text)
        if self.learning and self.skills and not internal and not self._skills_checked \
                and not self._resumed:
            self._attach_skills(text)
        if self.preface:
            sent = f"{self.preface}\n\n{text}"
            self.preface = ""
        self._journal("user_prompt", {"text": text[:8000], "internal": internal})
        self._emit(Event("turn_start", {"turn": self.turns + 1}))
        self._muted = internal          # internal turns are not shown to the user
        try:
            stop = await self.backend.prompt(sent)
        except (ACPError, Exception) as e:  # noqa: BLE001
            self._muted = False
            self._journal("error", {"error": f"{type(e).__name__}: {e}"[:2000]})
            self._emit(Event("error", {"message": f"{type(e).__name__}: {e}"}))
            raise
        self._muted = False
        reply = "".join(self._turn_text).strip()
        self._journal("assistant_message", {"text": reply[:8000], "stop_reason": stop,
                                            "internal": internal})
        try:
            changed = self.workspace.changed_files(snapshot)
        except Exception:  # noqa: BLE001
            changed = []
        result = TurnResult(reply, stop, snapshot, changed, self._turn_tools,
                            self._turn_errors, int((time.time() - t0) * 1000))
        if not internal:
            self.turns += 1
            self.turn_snapshots.append(snapshot)
            self.transcript.append({"role": "user", "text": text})
            self.transcript.append({"role": "assistant", "text": reply,
                                    "changed_files": changed})
            self.afs.set_state(self.agent_id, "transcript", self.transcript)
            self.afs.set_state(self.agent_id, "turn_snapshots", self.turn_snapshots)
        self._sync_row()
        self.afs.heartbeat(self.agent_id)
        self._emit(Event("turn_end", {"stop_reason": stop, "changed_files": changed,
                                      "tool_calls": result.tool_calls,
                                      "duration_ms": result.duration_ms}))
        return result

    async def cancel(self) -> None:
        await self.backend.cancel()

    def _attach_memory(self, task: str) -> None:
        """Hand the first prompt the lessons and facts that fit it."""
        self._memory_pending = False
        try:
            from kaos.harness.learning import build_preface, select_memory
            chosen = select_memory(self.bank, self.scope, task)
            block, ids = build_preface(self.bank, self.scope, task, select=True)
        except Exception:  # noqa: BLE001 — memory is an extra, never a blocker
            return
        if not block:
            return
        self.applied_entries = ids
        self.preface = f"{block}\n\n{self.preface}" if self.preface else block
        self.afs.conn.execute(
            "UPDATE harness_sessions SET applied_entries = ? WHERE session_id = ?",
            (json.dumps(ids), self.agent_id))
        self.afs.conn.commit()
        summary = {"lessons": len(chosen["lessons"]), "total_lessons": chosen["total_lessons"],
                   "facts": len(chosen["state"]), "total_facts": chosen["total_facts"],
                   "related": len(chosen["related"]), "ranked": chosen["ranked"],
                   "chars": len(block)}
        self._journal("memory_applied", {**summary, "entries": ids})
        self._emit(Event("memory", {**summary, "applied_entries": len(ids)}))

    def _attach_skills(self, task: str) -> None:
        """Add matching library skills to the first prompt (plasticity bridge)."""
        self._skills_checked = True
        try:
            from kaos.harness.plasticity import find_skills, render_skills
            cards = find_skills(self.afs.conn, task, scope=self.scope)
        except Exception:  # noqa: BLE001 — skills are an extra, never a blocker
            return
        if not cards:
            return
        self.skill_cards = cards
        self.applied_skills = [c["skill_id"] for c in cards]
        self.metadata["applied_skills"] = self.applied_skills
        block = render_skills(cards)
        self.preface = f"{self.preface}\n\n{block}" if self.preface else block
        self._journal("skills_applied", {
            "skills": [{"skill_id": c["skill_id"], "name": c["name"]} for c in cards]})
        self._emit(Event("skills", {"skills": cards}))

    # ── workspace helpers ────────────────────────────────────────────

    def undo(self) -> bool:
        """Roll the workspace back to before the last turn."""
        if not self.turn_snapshots:
            return False
        snap = self.turn_snapshots.pop()
        self.workspace.restore(snap)
        self.afs.set_state(self.agent_id, "turn_snapshots", self.turn_snapshots)
        self._journal("undo", {"snapshot": snap})
        return True

    def diff(self, stat: bool = False) -> str:
        return self.workspace.diff(self.start_snapshot, stat=stat) \
            if self.start_snapshot else ""

    def verify(self, command: str, timeout: int = 900) -> bool:
        """Run a verification command (tests); its exit code sets the outcome."""
        result = self.workspace.run(command, timeout=timeout, pipefail=True)
        passed = result.returncode == 0
        self._journal("verify", {"command": command[:500], "passed": passed,
                                 "returncode": result.returncode,
                                 "tail": result.output[-1500:]})
        self.set_outcome("pass" if passed else "fail", "verify")
        self.last_verify_output = result.output
        return passed

    def set_outcome(self, outcome: str, source: str = "user") -> None:
        if outcome not in ("pass", "fail"):
            raise ValueError("outcome must be 'pass' or 'fail'")
        self.outcome = outcome
        self.afs.conn.execute(
            "UPDATE harness_sessions SET outcome = ?, outcome_source = ? "
            "WHERE session_id = ?", (outcome, source, self.agent_id))
        self.afs.conn.commit()

    def _sync_row(self) -> None:
        self.afs.conn.execute(
            "UPDATE harness_sessions SET turns = ?, tool_calls = ?, tool_errors = ?, "
            "duration_ms = ?, metadata = ? WHERE session_id = ?",
            (self.turns, self.tool_calls, self.tool_errors,
             int((time.time() - self._started) * 1000),
             json.dumps({**self.metadata, "usage": self._usage}), self.agent_id))
        self.afs.conn.commit()

    def _connectors_ready(self, status: list[dict]) -> None:
        self.connector_status = status
        self._journal("connectors", {"connectors": status})
        self._emit(Event("connectors", {"connectors": status}))

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self.backend.close()
        finally:
            if self.agent_id:
                self._sync_row()
                self.afs.conn.execute(
                    "UPDATE harness_sessions SET ended_at = "
                    "strftime('%Y-%m-%dT%H:%M:%f','now') WHERE session_id = ?",
                    (self.agent_id,))
                self.afs.conn.commit()
                if self.learning and self.applied_entries and self.outcome:
                    self.bank.record_use(self.applied_entries, self.outcome == "pass")
                if self.learning and self.skills and self.outcome:
                    try:
                        from kaos.harness.plasticity import record_session_outcome
                        record_session_outcome(self)
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    if self.outcome == "fail":
                        self.afs.fail(self.agent_id, error="verification failed")
                    else:
                        self.afs.complete(self.agent_id)
                except Exception:  # noqa: BLE001
                    pass

    async def __aenter__(self) -> "Session":
        return await self.start()

    async def __aexit__(self, *exc) -> None:
        await self.close()


def _clip(d: dict, limit: int = 4000) -> dict:
    out = {}
    for k, v in d.items():
        s = v if isinstance(v, str) else json.dumps(v, default=str)
        out[k] = s[:limit] if isinstance(v, str) else (v if len(s) <= limit else s[:limit])
    return out


def _transcript_digest(transcript: list[dict], max_chars: int = 6000) -> str:
    lines = ["<previous_conversation>",
             "This session is being resumed. Earlier turns, most recent last:"]
    for m in transcript[-12:]:
        lines.append(f"[{m['role']}] {m['text'][:800]}")
    lines.append("</previous_conversation>")
    return "\n".join(lines)[:max_chars]


def make_backend(agent: str, *, config: dict | None = None, router=None,
                 sandbox_agent: bool = False,
                 resume_session_id: str | None = None) -> Backend:
    """Backend for an agent name: an ACP agent, or ``native[:model]``."""
    from kaos.harness.acp import load_agents
    if agent == "native" or agent.startswith("native:"):
        if router is None:
            raise ValueError("the native backend needs a model router (kaos.yaml)")
        return NativeBackend(router, model=agent.split(":", 1)[1] if ":" in agent else None)
    agents = load_agents(config)
    if agent not in agents:
        raise ValueError(f"unknown agent '{agent}'. Known: {', '.join(sorted(agents))}, native")
    return ACPBackend(agents[agent], sandbox_agent=sandbox_agent,
                      resume_session_id=resume_session_id)
