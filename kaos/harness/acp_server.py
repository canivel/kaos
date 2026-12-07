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
import sys
from typing import Any

from kaos.harness.acp import PROTOCOL_VERSION, _version
from kaos.harness.session import Event, Permissions, Session

_KIND_OK = {"read", "edit", "delete", "move", "search", "execute", "think", "fetch", "other"}


class ACPServer:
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
        return on_event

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
                    "agentCapabilities": {"loadSession": False,
                                          "promptCapabilities": {"image": False,
                                                                 "audio": False,
                                                                 "embeddedContext": True}},
                    "agentInfo": {"name": "kaos", "title": "KAOS", "version": _version()},
                    "authMethods": []}
        if method == "session/new":
            from kaos.harness.workspace import Workspace
            session = Session(self.afs, Workspace(params.get("cwd") or "."),
                              self.make_backend(), learning=self.learning,
                              permissions=Permissions("ask"))
            await session.start()
            sid = session.agent_id
            session.on_event = self._forward(sid)
            session.permissions = Permissions("ask", ask=self._asker(sid))
            self.sessions[sid] = session
            return {"sessionId": sid}
        if method == "session/prompt":
            sid = params["sessionId"]
            session = self.sessions.get(sid)
            if session is None:
                raise KeyError(f"unknown session {sid}")
            text = "\n".join(_block_text(b) for b in params.get("prompt") or []).strip()
            task = asyncio.current_task()
            self._prompts[sid] = task
            try:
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
        if self.reader is None:
            loop = asyncio.get_running_loop()
            self.reader = asyncio.StreamReader(limit=32 * 1024 * 1024)
            await loop.connect_read_pipe(
                lambda: asyncio.StreamReaderProtocol(self.reader), sys.stdin)
        try:
            while True:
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
