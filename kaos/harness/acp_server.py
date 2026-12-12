"""KAOS as an ACP *agent* — so editors (Zed, JetBrains, Neovim, VS Code…)
can connect to KAOS and get its journal, memory and learning around whatever
agent KAOS is configured to drive.

    kaos acp -a claude          # editor ⇄ KAOS ⇄ Claude Code

The editor speaks ACP to KAOS over stdio; KAOS runs an ordinary harness
Session (ACP or native backend) and forwards its events back as
``session/update`` notifications. Permission prompts are relayed to the
editor. stdout carries only protocol messages; logs go to stderr.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from kaos.harness.acp import PROTOCOL_VERSION, _version
from kaos.harness.session import Event, Permissions, Session

_KIND_OK = {"read", "edit", "delete", "move", "search", "execute", "think", "fetch", "other"}
_MODES = [
    {"id": "ask", "name": "Ask", "description": "Asks before changes and commands"},
    {"id": "auto", "name": "Auto", "description": "Acts without asking"},
    {"id": "readonly", "name": "Read only", "description": "Can look, not change"},
    {"id": "plan", "name": "Plan", "description": "Looks and proposes a plan; /go builds it"},
]


def _note(ev: Event) -> str:
    """A one-line note for an event the editor has no view for."""
    d = ev.data
    if ev.type == "retry":
        from kaos.router.resilience import retry_note
        return retry_note(d)
    if ev.type == "team":
        return "team: " + str(d.get("text") or "")
    if ev.type == "lsp":
        return "diagnostics: " + str(d.get("server") or "")
    if ev.type == "budget":
        return "budget: " + str(d.get("text") or "")
    if ev.type == "compact":
        return "older turns summarised to free room"
    if ev.type == "attached":
        return "attached " + ", ".join(d.get("files") or [])
    return ""


class ACPServer:
    def _budget(self) -> dict | None:
        """The person's ceilings from kaos.yaml (kaos.harness.budget)."""
        from kaos.harness import budget
        try:
            return budget.from_config(self.config)
        except budget.BudgetError:
            return None

    def __init__(self, afs, make_backend, *, learning: bool = True, auto_accept: bool = False,
                 reader: asyncio.StreamReader | None = None, writer=None,
                 config: dict | None = None):
        self.afs = afs
        self.make_backend = make_backend      # () -> Backend
        self.learning = learning
        self.auto_accept = auto_accept
        self.config = config
        self.reader = reader
        self.writer = writer or sys.stdout
        self.sessions: dict[str, Session] = {}
        self._pending: dict[str, asyncio.Future] = {}
        self._next = 0
        self._tasks: set[asyncio.Task] = set()
        self._prompts: dict[str, asyncio.Task] = {}
        self._commands: dict[str, Any] = {}   # session id -> kaos.harness.commands.Commands

    # ── wire ─────────────────────────────────────────────────────────

    def _send(self, msg: dict) -> None:
        self.writer.write(json.dumps(msg, separators=(",", ":")) + "\n")
        self.writer.flush()

    def _notify(self, sid: str, update: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": "session/update",
                    "params": {"sessionId": sid, "update": update}})

    async def _request(self, method: str, params: dict) -> Any:
        self._next += 1
        rid = f"k{self._next}"
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        return await fut

    # ── session events → ACP updates ─────────────────────────────────

    def _forward(self, sid: str):
        def on_event(ev: Event) -> None:
            d = ev.data
            if ev.type == "text":
                self._notify(sid, {"sessionUpdate": "agent_message_chunk",
                                   "content": {"type": "text", "text": d["text"]}})
            elif ev.type == "text_discard":
                # the protocol cannot take a chunk back: say that it is void
                self._notify(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                    "type": "text",
                    "text": "\n\n_(the reply above was cut off; it starts again)_\n\n"}})
            elif ev.type == "thought":
                self._notify(sid, {"sessionUpdate": "agent_thought_chunk",
                                   "content": {"type": "text", "text": d["text"]}})
            elif ev.type == "tool_call":
                kind = d.get("kind") if d.get("kind") in _KIND_OK else "other"
                upd = {"toolCallId": str(d.get("id")), "title": str(d.get("title") or "tool"),
                       "kind": kind}
                if d.get("retitle"):
                    self._notify(sid, {"sessionUpdate": "tool_call_update", **upd})
                else:
                    self._notify(sid, {"sessionUpdate": "tool_call", "status": "pending",
                                       "rawInput": d.get("input"), **upd})
            elif ev.type == "tool_update":
                self._notify(sid, {
                    "sessionUpdate": "tool_call_update", "toolCallId": str(d.get("id")),
                    "status": "completed" if d.get("ok") else "failed",
                    "content": [{"type": "content", "content": {
                        "type": "text", "text": (d.get("output") or "")[:4000]}}]})
            elif ev.type == "plan":
                self._notify(sid, {"sessionUpdate": "plan", "entries": d.get("entries") or []})
            elif ev.type == "todo":
                # the KAOS agent's task list is the editor's plan view
                self._notify(sid, {"sessionUpdate": "plan", "entries": [
                    {"content": str(i.get("text") or ""), "priority": "medium",
                     "status": {"done": "completed"}.get(i.get("status"),
                                                         i.get("status") or "pending")}
                    for i in d.get("items") or []]})
            elif ev.type in ("retry", "compact", "model", "attached", "team", "lsp", "budget"):
                note = _note(ev)
                if note:
                    self._notify(sid, {"sessionUpdate": "agent_thought_chunk",
                                       "content": {"type": "text", "text": note + "\n"}})
        return on_event

    def _open(self, session: Session) -> dict:
        """Register a started session: its stream, permissions, slash commands
        and modes, as the editor will see them."""
        from kaos.harness.commands import COMMANDS, Commands
        sid = session.agent_id
        session.on_event = self._forward(sid)
        session.permissions = Permissions("ask", ask=self._asker(sid))
        self.sessions[sid] = session

        def say(text: str, style: str = "") -> None:
            block = f"```diff\n{text}\n```" if style == "diff" else text
            self._notify(sid, {"sessionUpdate": "agent_message_chunk",
                               "content": {"type": "text", "text": block + "\n"}})
        cmds = Commands(session, self.afs, self.config or {}, say,
                        router=getattr(session.backend, "router", None),
                        hooks={"mode_changed": lambda m: self._notify(sid, {
                            "sessionUpdate": "current_mode_update", "currentModeId": m})})
        self._commands[sid] = cmds
        self._notify(sid, {"sessionUpdate": "available_commands_update", "availableCommands": [
            {"name": c.name, "description": c.help,
             **({"input": {"hint": c.usage}} if c.usage else {})}
            for c in COMMANDS if c.name not in ("exit", "new", "resume")
            and (cmds.native or not c.native)]})
        return {"sessionId": sid, "modes": {"currentModeId": session.permissions.mode,
                                            "availableModes": _MODES}}

    def _asker(self, sid: str):
        async def ask(req: dict):
            res = await self._request("session/request_permission", {
                "sessionId": sid,
                "toolCall": {"toolCallId": f"perm-{self._next}", "title": req["title"],
                             "kind": req["kind"] if req["kind"] in _KIND_OK else "other"},
                "options": [
                    {"optionId": "allow", "name": "Allow", "kind": "allow_once"},
                    {"optionId": "always", "name": "Always allow this kind",
                     "kind": "allow_always"},
                    {"optionId": "reject", "name": "Reject", "kind": "reject_once"}]})
            outcome = (res or {}).get("outcome") or {}
            if outcome.get("outcome") != "selected":
                return False
            return {"allow": True, "always": "always"}.get(outcome.get("optionId"), False)
        return ask

    # ── methods ──────────────────────────────────────────────────────

    async def _handle(self, method: str, params: dict) -> Any:
        if method == "initialize":
            return {"protocolVersion": PROTOCOL_VERSION,
                    "agentCapabilities": {"loadSession": True,
                                          "promptCapabilities": {"image": False,
                                                                 "audio": False,
                                                                 "embeddedContext": True}},
                    "agentInfo": {"name": "kaos", "title": "KAOS", "version": _version()},
                    "authMethods": []}
        if method == "session/new":
            from kaos.harness.workspace import Workspace
            session = Session(self.afs, Workspace(params.get("cwd") or "."),
                              self.make_backend(), learning=self.learning,
                              permissions=Permissions("ask"), remote=True,
                              budget=self._budget())
            await session.start()
            return self._open(session)
        if method == "session/load":
            # an editor reopening a conversation KAOS has on record
            from kaos.harness.session import resolve_session
            from kaos.harness.workspace import Workspace
            sid = resolve_session(self.afs, str(params.get("sessionId") or ""))
            if sid is None:
                raise KeyError(f"unknown session {params.get('sessionId')}")
            cwd = params.get("cwd") or self.afs.status(sid)["config"].get("cwd") or "."
            session = Session(self.afs, Workspace(cwd), self.make_backend(),
                              learning=self.learning, permissions=Permissions("ask"),
                              session_id=sid, remote=True, budget=self._budget())
            await session.start()
            opened = self._open(session)
            for m in session.transcript:
                self._notify(sid, {
                    "sessionUpdate": "user_message_chunk" if m.get("role") == "user"
                    else "agent_message_chunk",
                    "content": {"type": "text", "text": str(m.get("text") or "")}})
            return {"modes": opened["modes"]}
        if method == "session/set_mode":
            cmds = self._commands.get(params.get("sessionId", ""))
            mode = str(params.get("modeId") or "")
            if cmds is None or mode not in [m["id"] for m in _MODES]:
                raise KeyError(f"unknown session or mode: {mode}")
            cmds._set_mode(mode)
            return {}
        if method == "session/prompt":
            sid = params["sessionId"]
            session = self.sessions.get(sid)
            if session is None:
                raise KeyError(f"unknown session {sid}")
            text = "\n".join(_block_text(b) for b in params.get("prompt") or []).strip()
            task = asyncio.current_task()
            self._prompts[sid] = task
            try:
                cmds = self._commands.get(sid)
                if cmds is not None:
                    text = cmds.answer(text) or text
                if text.startswith("/") and cmds is not None:
                    from kaos.harness import commands as _c
                    from kaos.harness import connectors as _k
                    if _c.parse(text)[0] is not None \
                            and not _k.is_prompt(text, session.connector_status):
                        await cmds.run(text)          # a KAOS slash command
                        return {"stopReason": "end_turn"}
                if cmds is not None and cmds.reviewer:
                    await cmds._turn(text)            # /second, for one prompt
                    return {"stopReason": "end_turn"}
                result = await session.prompt(text)
                return {"stopReason": result.stop_reason
                        if result.stop_reason in ("end_turn", "max_tokens", "max_turn_requests",
                                                  "refusal", "cancelled") else "end_turn"}
            except asyncio.CancelledError:
                return {"stopReason": "cancelled"}
            finally:
                self._prompts.pop(sid, None)
        if method == "session/cancel":
            session = self.sessions.get(params.get("sessionId", ""))
            if session is not None:
                await session.cancel()
            return None
        raise LookupError(f"method not found: {method}")

    async def _dispatch(self, msg: dict) -> None:
        rid, method = msg.get("id"), msg["method"]
        try:
            result = await self._handle(method, msg.get("params") or {})
            if rid is not None:
                self._send({"jsonrpc": "2.0", "id": rid, "result": result})
        except LookupError as e:
            if rid is not None:
                self._send({"jsonrpc": "2.0", "id": rid,
                            "error": {"code": -32601, "message": str(e)}})
        except Exception as e:  # noqa: BLE001
            if rid is not None:
                self._send({"jsonrpc": "2.0", "id": rid, "error": {
                    "code": -32603, "message": f"{type(e).__name__}: {e}"}})

    async def serve(self) -> None:
        import faulthandler; faulthandler.dump_traceback_later(14,repeat=True)
        # Windows stdio pipes do not support asyncio overlapped reads.
        if self.reader is None and sys.platform != "win32":
            loop = asyncio.get_running_loop()
            self.reader = asyncio.StreamReader(limit=32 * 1024 * 1024)
            await loop.connect_read_pipe(
                lambda: asyncio.StreamReaderProtocol(self.reader), sys.stdin)
        pipe = None
        if self.reader is None:
            # Git for Windows can wait on a pipe that another thread is
            # reading. Keep the ACP channel private to this server. Children
            # without an explicit stdin get EOF, never editor traffic.
            fd = sys.stdin.fileno()
            pipe = os.fdopen(os.dup(fd), "rb")
            with open(os.devnull, "rb") as empty:
                os.dup2(empty.fileno(), fd)
        try:
            while True:
                if pipe is not None:
                    limit = 32 * 1024 * 1024
                    line = await asyncio.to_thread(pipe.readline, limit + 1)
                    if len(line) > limit:
                        raise ValueError("ACP message too long")
                else:
                    line = await self.reader.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "method" in msg:
                    t = asyncio.create_task(self._dispatch(msg))
                    self._tasks.add(t)
                    t.add_done_callback(self._tasks.discard)
                elif "id" in msg:
                    fut = self._pending.pop(msg["id"], None)
                    if fut and not fut.done():
                        fut.set_result(msg.get("result"))
        finally:
            if pipe is not None:
                os.dup2(pipe.fileno(), fd)
                pipe.close()
            await self.shutdown()

    async def shutdown(self) -> None:
        from kaos.harness import autopilot
        mode = "auto" if self.auto_accept else "review"
        for t in list(self._tasks):
            t.cancel()
        for session in list(self.sessions.values()):
            try:
                session.on_event = None
                session.permissions = Permissions("readonly")
                await autopilot.wrap_up(session, self.config, mode)
            except Exception:  # noqa: BLE001
                pass
            try:
                await session.close()
                if session.learning:
                    autopilot.cycle(self.afs, session.scope, mode)
            except Exception:  # noqa: BLE001
                pass
        self.sessions.clear()


def _block_text(block: Any) -> str:
    if not isinstance(block, dict):
        return ""
    if block.get("type") == "text":
        return block.get("text", "")
    if block.get("type") == "resource":
        res = block.get("resource") or {}
        return f"<file uri={res.get('uri', '')!r}>\n{res.get('text', '')}\n</file>"
    if block.get("type") == "resource_link":
        return f"[{block.get('name', 'file')}]({block.get('uri', '')})"
    return ""
