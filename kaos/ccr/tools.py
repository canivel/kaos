"""Tool registry, permissions, and tool execution for agents.

``fs_*`` and ``state_*`` tools only touch the agent's own virtual filesystem.
``shell_exec`` runs a real command on this machine: inside the OS sandbox from
``kaos.harness.workspace`` (writes confined to the working directory and temp
dirs) when one is available, and as a plain shell — said so in the tool's own
description — when it is not.

Permission model learned from Claude Code internals (via claw-code analysis):
- Three modes: Allow, Deny, Prompt
- Per-tool overrides via ToolPermissionPolicy
- Denied tools get error results injected back into conversation so the LLM adapts
- Prefix-based deny lists for blocking tool families (e.g. deny all "mcp_" tools)
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Awaitable, TYPE_CHECKING

if TYPE_CHECKING:
    from kaos.core import Kaos


class PermissionMode(Enum):
    """Tool permission modes."""
    ALLOW = "allow"
    DENY = "deny"


@dataclass
class ToolPermissionPolicy:
    """Permission policy for tool execution.

    Supports per-tool overrides and prefix-based deny lists.
    When a tool is denied, an error result is injected into the conversation
    so the LLM knows the tool was blocked and can adapt its approach.
    """
    default_mode: PermissionMode = PermissionMode.ALLOW
    tool_modes: dict[str, PermissionMode] = field(default_factory=dict)
    deny_prefixes: list[str] = field(default_factory=list)

    def authorize(self, tool_name: str) -> tuple[bool, str]:
        """Check if a tool is allowed.

        Returns (is_allowed, denial_reason).
        """
        lowered = tool_name.lower()

        # Check prefix deny list
        for prefix in self.deny_prefixes:
            if lowered.startswith(prefix.lower()):
                return False, f"Tool '{tool_name}' blocked by deny prefix '{prefix}'"

        # Check per-tool override
        if tool_name in self.tool_modes:
            mode = self.tool_modes[tool_name]
            if mode == PermissionMode.DENY:
                return False, f"Tool '{tool_name}' denied by permission policy"
            return True, ""

        # Fall back to default
        if self.default_mode == PermissionMode.DENY:
            return False, f"Tool '{tool_name}' denied by default policy"
        return True, ""

    def deny_tool(self, name: str) -> ToolPermissionPolicy:
        """Deny a specific tool. Returns self for chaining."""
        self.tool_modes[name] = PermissionMode.DENY
        return self

    def allow_tool(self, name: str) -> ToolPermissionPolicy:
        """Allow a specific tool. Returns self for chaining."""
        self.tool_modes[name] = PermissionMode.ALLOW
        return self


@dataclass
class ToolDefinition:
    """Definition of a tool available to agents."""

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any] | Callable[..., Awaitable[Any]]
    is_async: bool = False
    timeout_seconds: int = 60


class ToolRegistry:
    """Registry of tools available to agents, with permissions and timeouts."""

    def __init__(self, afs: Kaos, permission_policy: ToolPermissionPolicy | None = None,
                 shell_sandbox: str | None = None, shell_cwd: str | None = None):
        """``shell_sandbox``: ``auto`` (default; sandbox when the machine has
        one), ``none`` (plain shell), or ``strict`` (refuse to run a command
        without a sandbox). Defaults to ``$KAOS_SHELL_SANDBOX`` or ``auto``.
        ``shell_cwd``: where ``shell_exec`` runs (default: the current dir)."""
        self.afs = afs
        self._tools: dict[str, ToolDefinition] = {}
        self.permission_policy = permission_policy or ToolPermissionPolicy()
        self._shell_cwd = shell_cwd
        self._shell_mode = (shell_sandbox
                            or os.environ.get("KAOS_SHELL_SANDBOX") or "auto").lower()
        self.shell_sandbox = self._detect_shell_sandbox()
        self._register_builtins()

    def _detect_shell_sandbox(self) -> str:
        """The sandbox ``shell_exec`` will really use: seatbelt, bwrap or none."""
        if self._shell_mode in ("none", "off", "0", "false"):
            return "none"
        try:
            from kaos.harness.workspace import detect_sandbox
            return detect_sandbox()
        except Exception:  # noqa: BLE001 — no harness, no sandbox
            return "none"

    def register(self, tool: ToolDefinition) -> None:
        """Register a tool."""
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition | None:
        """Get a tool definition by name."""
        return self._tools.get(name)

    def list_tools(self) -> list[dict]:
        """List all registered tools as OpenAI-compatible tool definitions."""
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    def list_tool_metadata(self) -> list[dict]:
        """List tool names and descriptions."""
        return [
            {"name": t.name, "description": t.description}
            for t in self._tools.values()
        ]

    async def execute(
        self, agent_id: str, tool_name: str, arguments: dict[str, Any]
    ) -> Any:
        """Execute a tool with a permission check and a timeout.

        Sync handlers run in a worker thread, so a slow tool (a shell command,
        a big file) never freezes the event loop that the other agents of a
        parallel run are waiting on."""
        # Permission check — denied tools raise PermissionError
        # The caller (runner.py) catches this and injects an error result
        # so the LLM knows the tool was blocked and can adapt
        allowed, reason = self.permission_policy.authorize(tool_name)
        if not allowed:
            raise PermissionError(reason)

        tool = self._tools.get(tool_name)
        if not tool:
            raise ValueError(f"Unknown tool: {tool_name}")

        # Inject agent_id for filesystem tools
        if tool_name.startswith("fs_") or tool_name.startswith("state_"):
            arguments["agent_id"] = agent_id

        try:
            if tool.is_async:
                result = await asyncio.wait_for(
                    tool.handler(**arguments),
                    timeout=tool.timeout_seconds,
                )
            elif self.afs.db_path == ":memory:":
                # an in-memory database exists only on the connection of the
                # thread that opened it — stay on that thread
                result = tool.handler(**arguments)
            else:
                result = await asyncio.wait_for(
                    asyncio.to_thread(tool.handler, **arguments),
                    timeout=tool.timeout_seconds,
                )
            return result
        except asyncio.TimeoutError:
            raise TimeoutError(
                f"Tool {tool_name} timed out after {tool.timeout_seconds}s"
            )

    def _register_builtins(self) -> None:
        """Register built-in filesystem and state tools."""
        self.register(ToolDefinition(
            name="fs_read",
            description="Read a file from the agent's virtual filesystem",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to read"},
                },
                "required": ["path"],
            },
            handler=self._fs_read,
        ))

        self.register(ToolDefinition(
            name="fs_write",
            description="Write content to a file in the agent's virtual filesystem",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to write"},
                    "content": {"type": "string", "description": "Content to write"},
                },
                "required": ["path", "content"],
            },
            handler=self._fs_write,
        ))

        self.register(ToolDefinition(
            name="fs_ls",
            description="List files and directories at a path",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path", "default": "/"},
                },
            },
            handler=self._fs_ls,
        ))

        self.register(ToolDefinition(
            name="fs_delete",
            description="Delete a file from the agent's virtual filesystem",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to delete"},
                },
                "required": ["path"],
            },
            handler=self._fs_delete,
        ))

        self.register(ToolDefinition(
            name="fs_mkdir",
            description="Create a directory in the agent's virtual filesystem",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path to create"},
                },
                "required": ["path"],
            },
            handler=self._fs_mkdir,
        ))

        self.register(ToolDefinition(
            name="state_get",
            description="Get a state value by key",
            parameters={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "State key"},
                },
                "required": ["key"],
            },
            handler=self._state_get,
        ))

        self.register(ToolDefinition(
            name="state_set",
            description="Set a state value",
            parameters={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "State key"},
                    "value": {"description": "Value to store (any JSON-serializable type)"},
                },
                "required": ["key", "value"],
            },
            handler=self._state_set,
        ))

        self.register(ToolDefinition(
            name="shell_exec",
            description=self._shell_description(),
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to execute"},
                    "timeout": {"type": "integer", "description": "Timeout in seconds", "default": 30},
                },
                "required": ["command"],
            },
            handler=self._shell_exec,
            timeout_seconds=120,
        ))

    # ── Built-in tool handlers ───────────────────────────────────────

    def _fs_read(self, agent_id: str, path: str) -> str:
        content = self.afs.read(agent_id, path)
        return content.decode("utf-8", errors="replace")

    def _fs_write(self, agent_id: str, path: str, content: str) -> str:
        self.afs.write(agent_id, path, content.encode("utf-8"))
        return f"Written {len(content)} bytes to {path}"

    def _fs_ls(self, agent_id: str, path: str = "/") -> str:
        entries = self.afs.ls(agent_id, path)
        return json.dumps(entries, indent=2)

    def _fs_delete(self, agent_id: str, path: str) -> str:
        self.afs.delete(agent_id, path)
        return f"Deleted {path}"

    def _fs_mkdir(self, agent_id: str, path: str) -> str:
        self.afs.mkdir(agent_id, path)
        return f"Created directory {path}"

    def _state_get(self, agent_id: str, key: str) -> str:
        value = self.afs.get_state_or(agent_id, key)
        return json.dumps(value)

    def _state_set(self, agent_id: str, key: str, value: Any) -> str:
        self.afs.set_state(agent_id, key, value)
        return f"State '{key}' updated"

    def _shell_description(self) -> str:
        if self.shell_sandbox != "none":
            return (
                "Execute a shell command on the host machine, in an OS sandbox "
                f"({self.shell_sandbox}): it can read the machine's files and use "
                "the network, but can only write inside the working directory "
                "and temp dirs. It does not see the agent's virtual filesystem "
                "(fs_* tools)."
            )
        if self._shell_mode == "strict":
            return (
                "Execute a shell command. UNAVAILABLE here: strict sandboxing "
                "was requested and this machine has no sandbox (needs "
                "sandbox-exec on macOS or bwrap on Linux)."
            )
        return (
            "Execute a shell command on the host machine. NOT sandboxed: it runs "
            "with the full permissions of the user who started KAOS. It does not "
            "see the agent's virtual filesystem (fs_* tools)."
        )

    def _shell_exec(self, command: str, timeout: int = 30, **kwargs) -> str:
        """Run a shell command with a timeout and capped output — sandboxed
        when the machine has a sandbox (see ``shell_sandbox``)."""
        timeout = max(1, min(int(timeout or 30), 110))  # under the tool's own 120s
        if self.shell_sandbox != "none":
            from kaos.harness.workspace import Workspace
            ws = Workspace(self._shell_cwd or os.getcwd(), sandbox=self.shell_sandbox)
            res = ws.run(command, timeout=timeout)
            if res.timed_out:
                return (res.output + f"\nCommand timed out after {timeout}s")[:10000]
            output = res.output
            if res.returncode != 0:
                output += f"\nExit code: {res.returncode}"
            return output[:10000]
        if self._shell_mode == "strict":
            raise PermissionError(
                "shell_exec is disabled: strict sandboxing was requested and "
                "this machine has no sandbox (sandbox-exec or bwrap)")
        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=self._shell_cwd,
            )
            output = result.stdout
            if result.stderr:
                output += f"\nSTDERR:\n{result.stderr}"
            if result.returncode != 0:
                output += f"\nExit code: {result.returncode}"
            return output[:10000]  # Cap output size
        except subprocess.TimeoutExpired:
            return f"Command timed out after {timeout}s"
