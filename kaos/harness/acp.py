"""Agent Client Protocol (ACP) client — bring your own agent.

ACP is JSON-RPC 2.0 over an agent subprocess's stdio (newline-delimited). KAOS
is the *client*: it spawns the vendor's own agent (Claude Code, Codex, Gemini
CLI, opencode, OpenHands, …), which authenticates with whatever login the user
already did in that vendor's CLI. KAOS never reads, stores or brokers a
subscription credential.

What KAOS adds around the agent:
- every message, tool call and permission decision goes into the event journal
- file reads/writes the agent delegates to the client go through the Workspace
- the whole agent process can be wrapped in the workspace sandbox

Protocol reference: https://agentclientprotocol.com
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from kaos.harness import hostos

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = 1
STREAM_LIMIT = 32 * 1024 * 1024

# Claude's rejection of an extended-context ("[1m]") model selection (#77)
_MODEL_REJECTED = re.compile(r"issue with the selected model \((claude-[a-zA-Z0-9_.-]+)\[1m\]\)")
# session/update kinds that carry no tool, file or content activity
_PASSIVE_UPDATES = {"available_commands_update", "current_mode_update",
                    "config_option_update", "session_info_update", "usage_update"}


@dataclass
class AgentSpec:
    """How to launch an ACP agent."""
    name: str
    command: list[str]
    env: dict[str, str] = field(default_factory=dict)
    # directories the agent itself must be able to write when sandboxed
    state_dirs: list[str] = field(default_factory=list)
    description: str = ""

    def available(self) -> bool:
        return hostos.which(self.command[0]) is not None


def _home(*parts: str) -> str:
    return os.path.join(os.path.expanduser("~"), *parts)


# Launch commands for well-known agents. Overridable from kaos.yaml:
#   harness:
#     agents:
#       myagent: {command: ["my-agent", "acp"], state_dirs: ["~/.myagent"]}
KNOWN_AGENTS: dict[str, AgentSpec] = {
    "claude": AgentSpec(
        "claude", ["npx", "-y", "@agentclientprotocol/claude-agent-acp"],
        state_dirs=[_home(".claude"), _home(".claude.json"), _home(".npm"),
                    _home("Library", "Application Support", "Claude")],
        description="Claude Code via the Claude Agent SDK ACP adapter"),
    "codex": AgentSpec(
        "codex", ["npx", "-y", "@agentclientprotocol/codex-acp"],
        state_dirs=[_home(".codex"), _home(".npm")],
        description="OpenAI Codex CLI via the codex-acp adapter"),
    "gemini": AgentSpec(
        "gemini", ["gemini", "--acp"],
        state_dirs=[_home(".gemini")],
        description="Gemini CLI (native ACP)"),
    "opencode": AgentSpec(
        "opencode", ["opencode", "acp"],
        state_dirs=[_home(".local", "share", "opencode"), _home(".config", "opencode")],
        description="opencode (native ACP)"),
    "openhands": AgentSpec(
        "openhands", ["openhands", "acp"],
        state_dirs=[_home(".openhands")],
        description="OpenHands (native ACP)"),
    "copilot": AgentSpec(
        "copilot", ["copilot", "--acp"],
        state_dirs=[_home(".copilot")],
        description="GitHub Copilot CLI (ACP preview)"),
}

# which vendor CLI must be installed/logged-in for an adapter to work
_REQUIRES = {"claude": "claude", "codex": "codex"}


def load_agents(config: dict | None = None) -> dict[str, AgentSpec]:
    """KNOWN_AGENTS plus any ``harness.agents`` entries from kaos.yaml."""
    agents = dict(KNOWN_AGENTS)
    for name, raw in ((config or {}).get("harness", {}) or {}).get("agents", {}).items():
        if not isinstance(raw, dict) or not raw.get("command"):
            continue
        agents[name] = AgentSpec(
            name, list(raw["command"]), dict(raw.get("env") or {}),
            [os.path.expanduser(p) for p in raw.get("state_dirs") or []],
            raw.get("description", "custom agent"))
    return agents


def detect_agents(config: dict | None = None) -> list[dict]:
    """What is installed on this machine (used by ``kaos up``)."""
    out = []
    for name, spec in load_agents(config).items():
        launcher_ok = spec.available()
        needs = _REQUIRES.get(name)
        vendor_ok = hostos.which(needs) is not None if needs else launcher_ok
        out.append({
            "name": name, "command": " ".join(spec.command),
            "available": bool(launcher_ok and vendor_ok),
            "missing": None if (launcher_ok and vendor_ok)
            else (needs if (needs and not vendor_ok) else spec.command[0]),
            "description": spec.description,
        })
    return out


class ACPError(Exception):
    def __init__(self, message: str, code: int | None = None, data: Any = None):
        super().__init__(message)
        self.code, self.data = code, data


UpdateHandler = Callable[[dict], Awaitable[None] | None]
PermissionHandler = Callable[[dict], Awaitable[str | None]]


class ACPClient:
    """One connection to one ACP agent process."""

    def __init__(
        self,
        spec: AgentSpec,
        cwd: str,
        *,
        workspace=None,                       # kaos.harness.workspace.Workspace
        permission_handler: PermissionHandler | None = None,
        sandbox_agent: bool = False,
        startup_timeout: float = 120.0,
    ):
        self.spec = spec
        self.cwd = cwd
        self.workspace = workspace
        self.permission_handler = permission_handler
        self.sandbox_agent = sandbox_agent
        self.startup_timeout = startup_timeout
        self.proc: asyncio.subprocess.Process | None = None
        self.agent_capabilities: dict = {}
        self.agent_info: dict = {}
        self.auth_methods: list = []
        self._next_id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._update_handlers: dict[str, UpdateHandler] = {}
        self._reader_task: asyncio.Task | None = None
        self._stderr_task: asyncio.Task | None = None
        self._stderr_tail: list[str] = []
        self._write_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()
        self._config_options: dict[str, list] = {}   # per session
        self._activity: set[str] = set()
        self._prompting: set[str] = set()

    # ── lifecycle ────────────────────────────────────────────────────

    def _argv(self) -> list[str]:
        argv = list(self.spec.command)
        if not (self.sandbox_agent and self.workspace is not None
                and self.workspace.sandbox == "seatbelt"):
            return argv
        from kaos.harness.workspace import _seatbelt_profile
        writable = self.workspace._writable_paths() + [
            os.path.realpath(p) for p in self.spec.state_dirs]
        return ["sandbox-exec", "-p",
                _seatbelt_profile(writable, self.workspace.network), *argv]

    async def start(self) -> dict:
        env = {**os.environ, **self.spec.env}
        try:
            # the launch command is the person's own (or a known agent's), so a
            # .cmd launcher such as npx is started as it is written
            self.proc = await asyncio.create_subprocess_exec(
                *hostos.resolve_argv(self._argv(), strict=False), cwd=self.cwd, env=env,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, limit=STREAM_LIMIT,
                **hostos.spawn_kwargs(),
            )
        except FileNotFoundError as e:
            raise ACPError(
                f"cannot launch agent '{self.spec.name}': {self.spec.command[0]} "
                "is not installed or not on PATH") from e
        self._reader_task = asyncio.create_task(self._read_loop())
        self._stderr_task = asyncio.create_task(self._drain_stderr())
        try:
            result = await asyncio.wait_for(self.request("initialize", {
                "protocolVersion": PROTOCOL_VERSION,
                "clientCapabilities": {
                    "fs": {"readTextFile": self.workspace is not None,
                           "writeTextFile": self.workspace is not None},
                    "terminal": False,
                },
                "clientInfo": {"name": "kaos", "title": "KAOS", "version": _version()},
            }), timeout=self.startup_timeout)
        except asyncio.TimeoutError as e:
            await self.close()
            raise ACPError(f"agent '{self.spec.name}' did not answer initialize "
                           f"within {self.startup_timeout:.0f}s") from e
        self.agent_capabilities = result.get("agentCapabilities") or {}
        self.agent_info = result.get("agentInfo") or {}
        self.auth_methods = result.get("authMethods") or []
        return result

    async def close(self) -> None:
        proc = self.proc
        if proc is not None and proc.returncode is None:
            try:
                if proc.stdin:
                    proc.stdin.close()
                await asyncio.wait_for(proc.wait(), timeout=2)
            except (asyncio.TimeoutError, ProcessLookupError, OSError):
                pass
        if proc is not None:
            # launchers (npx) leave grandchildren holding the pipes; the agent
            # runs in its own process group so the whole tree goes at once.
            # On Windows a tree can only be found through a leader that is
            # still alive, so nothing is sent once it has been collected.
            if not hostos.is_windows() or proc.returncode is None:
                hostos.signal_tree(proc.pid)
            try:
                await asyncio.wait_for(proc.wait(), timeout=2)
            except (asyncio.TimeoutError, ProcessLookupError, OSError):
                hostos.signal_tree(proc.pid, force=True)
        for t in (self._reader_task, self._stderr_task, *self._tasks):
            if t and not t.done():
                t.cancel()
        self._fail_pending(ACPError("agent connection closed"))

    # ── JSON-RPC plumbing ────────────────────────────────────────────

    async def _send(self, msg: dict) -> None:
        if self.proc is None or self.proc.stdin is None or self.proc.returncode is not None:
            raise ACPError(self._dead_message())
        data = (json.dumps(msg, separators=(",", ":")) + "\n").encode()
        async with self._write_lock:
            self.proc.stdin.write(data)
            await self.proc.stdin.drain()

    async def request(self, method: str, params: dict | None = None) -> Any:
        self._next_id += 1
        rid = self._next_id
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        await self._send({"jsonrpc": "2.0", "id": rid, "method": method,
                          "params": params or {}})
        return await fut

    async def notify(self, method: str, params: dict | None = None) -> None:
        await self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def _dead_message(self) -> str:
        tail = " | ".join(self._stderr_tail[-5:])
        rc = self.proc.returncode if self.proc else None
        return (f"agent '{self.spec.name}' is not running"
                + (f" (exit {rc})" if rc is not None else "")
                + (f": {tail}" if tail else ""))

    def _fail_pending(self, exc: Exception) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(exc)
        self._pending.clear()

    async def _drain_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        while True:
            line = await self.proc.stderr.readline()
            if not line:
                return
            text = line.decode("utf-8", "replace").rstrip()
            if text:
                self._stderr_tail.append(text[:500])
                del self._stderr_tail[:-50]

    async def _read_loop(self) -> None:
        assert self.proc and self.proc.stdout
        try:
            while True:
                line = await self.proc.stdout.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    logger.debug("acp: non-JSON line from agent: %r", line[:200])
                    continue
                if not isinstance(msg, dict):
                    continue
                if "method" in msg:
                    # synchronously, so a later error reply cannot overtake it
                    self._note_activity(msg["method"], msg.get("params"))
                    task = asyncio.create_task(self._handle_incoming(msg))
                    self._tasks.add(task)
                    task.add_done_callback(self._tasks.discard)
                elif "id" in msg:
                    fut = self._pending.pop(msg["id"], None)
                    if fut is None or fut.done():
                        continue
                    if "error" in msg and msg["error"] is not None:
                        err = msg["error"]
                        fut.set_exception(ACPError(
                            err.get("message", "agent error"), err.get("code"),
                            err.get("data")))
                    else:
                        fut.set_result(msg.get("result") or {})
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            logger.debug("acp read loop ended: %s", e)
        finally:
            await asyncio.sleep(0.05)   # let stderr drain for a useful message
            self._fail_pending(ACPError(self._dead_message()))

    async def _handle_incoming(self, msg: dict) -> None:
        method, params, rid = msg["method"], msg.get("params") or {}, msg.get("id")
        try:
            result = await self._dispatch(method, params, recorded=True)
            if rid is not None:
                await self._send({"jsonrpc": "2.0", "id": rid, "result": result})
        except ACPError as e:
            if rid is not None:
                await self._send({"jsonrpc": "2.0", "id": rid, "error": {
                    "code": e.code or -32603, "message": str(e)}})
        except Exception as e:  # noqa: BLE001
            logger.debug("acp handler %s failed: %s", method, e)
            if rid is not None:
                try:
                    await self._send({"jsonrpc": "2.0", "id": rid, "error": {
                        "code": -32603, "message": f"{type(e).__name__}: {e}"}})
                except ACPError:
                    pass

    def _retain_config(self, session_id: Any, source: Any) -> None:
        options = source.get("configOptions") if isinstance(source, dict) else None
        if isinstance(session_id, str) and isinstance(options, list):
            self._config_options[session_id] = options

    def _note_activity(self, method: Any, params: Any) -> None:
        """Record that the agent did something a replayed prompt could repeat."""
        params = params if isinstance(params, dict) else {}
        sid = params.get("sessionId")
        sid = sid if isinstance(sid, str) else None
        if method == "session/update":
            update = params.get("update")
            update = update if isinstance(update, dict) else {}
            if str(update.get("sessionUpdate")) in _PASSIVE_UPDATES:
                self._retain_config(sid, update)
                return
        if sid is None:
            self._activity.update(self._prompting)
        elif sid in self._prompting:
            self._activity.add(sid)

    def model_choices(self, session_id: str) -> tuple[str, str, list[str]]:
        """Return the ACP option id, selection and offered values for this session."""
        for opt in self._config_options.get(session_id, []):
            if (not isinstance(opt, dict) or opt.get("category") != "model"
                    or not isinstance(opt.get("id"), str)
                    or not isinstance(opt.get("options"), list)):
                continue
            values = []
            for choice in opt["options"]:
                if not isinstance(choice, dict):
                    continue
                group = choice.get("options")
                for item in group if isinstance(group, list) else [choice]:
                    if isinstance(item, dict) and isinstance(item.get("value"), str):
                        values.append(item["value"])
            return opt["id"], opt.get("currentValue"), values
        return "", "", []

    async def select_model(self, session_id: str, value: str) -> None:
        key, _, choices = self.model_choices(session_id)
        if not key or value not in choices:
            raise ACPError("Choose a model listed by /model for this session.")
        result = await self.request("session/set_config_option", {
            "sessionId": session_id, "configId": key, "value": value})
        self._retain_config(session_id, result)
        if "configOptions" not in result:
            for opt in self._config_options[session_id]:
                if isinstance(opt, dict) and opt.get("id") == key:
                    opt["currentValue"] = value

    async def _dispatch(self, method: str, params: dict, *, recorded=False) -> Any:
        if not recorded:
            self._note_activity(method, params)
        if method == "session/update":
            handler = self._update_handlers.get(params.get("sessionId", ""))
            if handler:
                res = handler(params.get("update") or {})
                if asyncio.iscoroutine(res):
                    await res
            return None
        if method == "session/request_permission":
            option_id = None
            if self.permission_handler:
                option_id = await self.permission_handler(params)
            if option_id is None:
                return {"outcome": {"outcome": "cancelled"}}
            return {"outcome": {"outcome": "selected", "optionId": option_id}}
        if method == "fs/read_text_file":
            if self.workspace is None:
                raise ACPError("fs not supported", -32601)
            text = self.workspace.read_text(params["path"])
            line, limit = params.get("line"), params.get("limit")
            if line or limit:
                lines = text.splitlines(keepends=True)
                start = max(0, (line or 1) - 1)
                text = "".join(lines[start:start + limit] if limit else lines[start:])
            return {"content": text}
        if method == "fs/write_text_file":
            if self.workspace is None:
                raise ACPError("fs not supported", -32601)
            self.workspace.write_text(params["path"], params.get("content", ""))
            return None
        raise ACPError(f"method not found: {method}", -32601)

    # ── sessions ─────────────────────────────────────────────────────

    async def authenticate_if_needed(self, exc: ACPError) -> bool:
        """Some agents require an explicit ``authenticate`` using a method that
        needs no interaction (cached login). Returns True if it succeeded."""
        for m in self.auth_methods:
            mid = m.get("id") if isinstance(m, dict) else None
            if not mid:
                continue
            try:
                await self.request("authenticate", {"methodId": mid})
                return True
            except ACPError:
                continue
        return False

    async def new_session(self, cwd: str | None = None,
                          mcp_servers: list | None = None) -> str:
        params = {"cwd": cwd or self.cwd, "mcpServers": mcp_servers or []}
        try:
            result = await self.request("session/new", params)
        except ACPError as e:
            if e.code == -32000 and await self.authenticate_if_needed(e):
                result = await self.request("session/new", params)
            else:
                raise
        self._retain_config(result["sessionId"], result)
        return result["sessionId"]

    async def load_session(self, session_id: str, cwd: str | None = None,
                           on_update: UpdateHandler | None = None) -> bool:
        if not self.agent_capabilities.get("loadSession"):
            return False
        if on_update:
            self._update_handlers[session_id] = on_update
        try:
            result = await self.request("session/load", {
                "sessionId": session_id, "cwd": cwd or self.cwd, "mcpServers": []})
            self._retain_config(session_id, result)
            return True
        except ACPError:
            return False
        finally:
            self._update_handlers.pop(session_id, None)

    async def prompt(self, session_id: str, text: str,
                     on_update: UpdateHandler | None = None, *, images=()) -> str:
        """Send one user turn. Returns the stop reason
        (end_turn | max_tokens | max_turn_requests | refusal | cancelled)."""
        if on_update:
            self._update_handlers[session_id] = on_update
        try:
            params = {"sessionId": session_id,
                      "prompt": [{"type": "text", "text": text}, *images]}
            self._prompting.add(session_id)
            try:
                result = await self.request("session/prompt", params)
            except ACPError as e:
                match = _MODEL_REJECTED.search(str(e))
                if self.spec.name != "claude" or not match:
                    raise
                base = match.group(1)
                _, selected, choices = self.model_choices(session_id)
                hint = ("Use /model to list available models and /model ID to select one."
                        if choices else "Choose an available model in Claude Code and start a new chat.")
                # Some Claude adapters display the base ID even when the SDK
                # sends the extended context suffix to the provider.
                if (session_id in self._activity or base not in choices
                        or selected not in (base, base + "[1m]")):
                    raise ACPError(f"{e} {hint}", e.code, e.data) from e
                try:
                    await self.select_model(session_id, base)
                    if session_id in self._activity or self.model_choices(session_id)[1] != base:
                        raise ACPError("Unable to safely retry this turn.")
                    result = await self.request("session/prompt", params)
                except ACPError as again:
                    raise ACPError(f"{again} {hint}", again.code, again.data) from again
            # updates are dispatched as tasks; let any stragglers land
            for _ in range(3):
                await asyncio.sleep(0)
            pending = [t for t in self._tasks if not t.done()]
            if pending:
                await asyncio.wait(pending, timeout=2)
            return result.get("stopReason", "end_turn")
        finally:
            self._update_handlers.pop(session_id, None)
            self._prompting.discard(session_id)
            self._activity.discard(session_id)

    async def cancel(self, session_id: str) -> None:
        if session_id in self._prompting:
            self._activity.add(session_id)
        try:
            await self.notify("session/cancel", {"sessionId": session_id})
        except ACPError:
            pass


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("kaos-harness")
    except Exception:  # noqa: BLE001
        return "0"


def content_text(content: Any) -> str:
    """Flatten an ACP content block (or list of tool-call content) to text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(content_text(c) for c in content)
    if isinstance(content, dict):
        t = content.get("type")
        if t == "text":
            return content.get("text", "")
        if t == "content":
            return content_text(content.get("content"))
        if t == "diff":
            return f"[diff {content.get('path', '')}]"
        if t == "resource":
            return content_text((content.get("resource") or {}).get("text"))
        if t == "terminal":
            return "[terminal]"
    return ""
