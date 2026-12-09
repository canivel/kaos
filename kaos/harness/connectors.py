"""Connectors: MCP servers the agent may use, and who allowed them.

A connector is one MCP server: a local command (``stdio``) or a URL
(``http``). Two places define them:

- **yours** — ``KAOS_HOME/connectors.json``, managed by ``kaos connectors``
  and the app. Applies to every project.
- **the project's** — ``.mcp.json`` at the project root, the same file
  Claude clients read. A repository can ship one, so a project connector
  does nothing until a person approves that exact definition on this
  machine. If the definition changes, the approval no longer matches.

``ConnectorHub`` connects to the enabled ones and exposes their tools to the
KAOS agent as ``mcp__<connector>__<tool>``. Vendor agents over ACP are handed
the same list (``to_acp``) and connect by themselves.

Rules this module keeps:

- A connector that fails to start is reported and skipped. It never stops a
  conversation from starting.
- Secret values (``env``, ``headers``) can be written as ``${NAME}`` and are
  read from the environment when connecting. ``public()`` never returns a
  value, only the key names.
- Tool output from a connector is untrusted text, like any agent-authored text.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, field
from pathlib import Path

from kaos.ccr.tools import ToolDefinition

USER_FILE = "connectors.json"
PROJECT_FILE = ".mcp.json"
TOOL_PREFIX = "mcp__"
CONNECT_TIMEOUT = 20.0
CALL_TIMEOUT = 120
MAX_OUTPUT_CHARS = 20_000
MAX_DESCRIPTION_CHARS = 1_000
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")
_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class ConnectorError(ValueError):
    pass


@dataclass
class Connector:
    name: str
    transport: str = "stdio"                 # stdio | http
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    scope: str = "user"                      # user | project
    approved: bool = True                    # project connectors start False

    def validate(self) -> "Connector":
        if not _NAME.match(self.name or ""):
            raise ConnectorError(
                "a connector name is 1-40 letters, digits, '-' or '_', "
                "starting with a letter or digit")
        if self.transport not in ("stdio", "http"):
            raise ConnectorError("transport must be 'stdio' or 'http'")
        if self.transport == "stdio" and not self.command:
            raise ConnectorError("a stdio connector needs a command")
        if self.transport == "http" and not re.match(r"^https?://", self.url or ""):
            raise ConnectorError("an http connector needs an http(s) URL")
        return self

    @property
    def active(self) -> bool:
        return self.enabled and self.approved

    def definition(self) -> dict:
        """What actually runs. Approval of a project connector is tied to this."""
        if self.transport == "http":
            return {"type": "http", "url": self.url, "headers": dict(self.headers)}
        return {"command": self.command, "args": list(self.args), "env": dict(self.env)}

    def fingerprint(self) -> str:
        blob = json.dumps(self.definition(), sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()

    def public(self) -> dict:
        """Safe to show: secret values are replaced by their key names."""
        return {
            "name": self.name, "transport": self.transport, "scope": self.scope,
            "enabled": self.enabled, "approved": self.approved, "active": self.active,
            "command": self.command, "args": list(self.args), "url": self.url,
            "env": sorted(self.env), "headers": sorted(self.headers),
        }


def _home() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos")


def _user_path() -> Path:
    return _home() / USER_FILE


def _read_user() -> dict:
    try:
        data = json.loads(_user_path().read_text())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("connectors", {})
    data.setdefault("projects", {})
    return data


def _write_user(data: dict) -> None:
    path = _user_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    try:
        os.chmod(tmp, 0o600)          # may hold tokens a person typed in
    except OSError:
        pass
    os.replace(tmp, path)


def _from_definition(name: str, d: dict, **extra) -> Connector | None:
    """Read one entry in the ``mcpServers`` shape Claude clients use."""
    if not isinstance(d, dict):
        return None
    kind = str(d.get("type") or ("http" if d.get("url") else "stdio")).lower()
    try:
        if kind in ("http", "streamable-http", "streamable_http", "sse"):
            return Connector(name=name, transport="http", url=str(d.get("url", "")),
                             headers={str(k): str(v) for k, v in
                                      (d.get("headers") or {}).items()},
                             **extra).validate()
        return Connector(name=name, transport="stdio", command=str(d.get("command", "")),
                         args=[str(a) for a in (d.get("args") or [])],
                         env={str(k): str(v) for k, v in (d.get("env") or {}).items()},
                         **extra).validate()
    except ConnectorError:
        return None


def _project_key(root: str | Path) -> str:
    return str(Path(root).resolve())


def load(root: str | Path | None = None) -> list[Connector]:
    """Every connector known for this project: yours, then the project's.
    A project connector with the same name as one of yours is hidden."""
    data = _read_user()
    out: list[Connector] = []
    for name, d in sorted(data["connectors"].items()):
        c = _from_definition(name, d, enabled=bool(d.get("enabled", True)))
        if c is not None:
            out.append(c)
    if root is None:
        return out
    names = {c.name for c in out}
    try:
        project = json.loads((Path(root) / PROJECT_FILE).read_text())
        servers = project.get("mcpServers") or {}
    except (OSError, ValueError, AttributeError):
        servers = {}
    state = data["projects"].get(_project_key(root), {})
    for name, d in sorted(servers.items()) if isinstance(servers, dict) else []:
        if name in names:
            continue
        c = _from_definition(str(name), d, scope="project", approved=False)
        if c is None:
            continue
        seen = state.get(c.name, {})
        c.approved = seen.get("approved") == c.fingerprint()
        c.enabled = bool(seen.get("enabled", True))
        out.append(c)
    return out


def active(root: str | Path | None = None) -> list[Connector]:
    """The connectors a new conversation in this project should get."""
    return [c for c in load(root) if c.active]


def find(name: str, root: str | Path | None = None) -> Connector:
    for c in load(root):
        if c.name == name:
            return c
    raise ConnectorError(f"no connector named '{name}'")


def add(connector: Connector) -> Connector:
    """Add or replace one of your connectors."""
    connector.scope, connector.approved = "user", True
    connector.validate()
    data = _read_user()
    data["connectors"][connector.name] = {**connector.definition(),
                                          "enabled": connector.enabled}
    _write_user(data)
    return connector


def remove(name: str) -> None:
    data = _read_user()
    if name not in data["connectors"]:
        raise ConnectorError(
            f"'{name}' is not one of your connectors. A project connector is "
            f"defined in {PROJECT_FILE}; turn it off instead.")
    del data["connectors"][name]
    _write_user(data)


def set_enabled(name: str, enabled: bool, root: str | Path | None = None) -> Connector:
    c = find(name, root)
    data = _read_user()
    if c.scope == "user":
        data["connectors"][name]["enabled"] = bool(enabled)
    else:
        data["projects"].setdefault(_project_key(root), {}).setdefault(name, {})[
            "enabled"] = bool(enabled)
    _write_user(data)
    c.enabled = bool(enabled)
    return c


def approve(name: str, root: str | Path, approved: bool = True) -> Connector:
    """A person allows (or stops allowing) one project connector as it is
    defined right now. Only a person calls this, from the app or the CLI."""
    c = find(name, root)
    if c.scope != "project":
        raise ConnectorError(f"'{name}' is one of your own connectors; it needs no approval")
    data = _read_user()
    entry = data["projects"].setdefault(_project_key(root), {}).setdefault(name, {})
    entry["approved"] = c.fingerprint() if approved else ""
    _write_user(data)
    c.approved = approved
    return c


def _expand(value: str, missing: set[str]) -> str:
    def sub(m):
        got = os.environ.get(m.group(1))
        if got is None:
            missing.add(m.group(1))
            return ""
        return got
    return _VAR.sub(sub, value)


def resolved(c: Connector) -> Connector:
    """A copy with ``${NAME}`` filled in from the environment."""
    missing: set[str] = set()
    out = Connector(
        name=c.name, transport=c.transport, command=_expand(c.command, missing),
        args=[_expand(a, missing) for a in c.args],
        env={k: _expand(v, missing) for k, v in c.env.items()},
        url=_expand(c.url, missing),
        headers={k: _expand(v, missing) for k, v in c.headers.items()},
        enabled=c.enabled, scope=c.scope, approved=c.approved)
    if missing:
        raise ConnectorError(
            "environment variable(s) not set: " + ", ".join(sorted(missing)))
    return out


def to_acp(connectors: list[Connector]) -> list[dict]:
    """The ``mcpServers`` list an ACP agent is given in ``session/new``."""
    out = []
    for c in connectors:
        try:
            r = resolved(c)
        except ConnectorError:
            continue
        if r.transport == "http":
            out.append({"type": "http", "name": r.name, "url": r.url,
                        "headers": [{"name": k, "value": v} for k, v in r.headers.items()]})
        else:
            out.append({"name": r.name, "command": r.command, "args": r.args,
                        "env": [{"name": k, "value": v} for k, v in r.env.items()]})
    return out


def tool_name(connector: str, tool: str) -> str:
    return f"{TOOL_PREFIX}{connector}__{tool}"


def split_tool_name(name: str) -> tuple[str, str] | None:
    if not name.startswith(TOOL_PREFIX):
        return None
    connector, sep, tool = name[len(TOOL_PREFIX):].partition("__")
    return (connector, tool) if sep and tool else None


def _result_text(result) -> str:
    parts = []
    for item in getattr(result, "content", None) or []:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(str(text))
        else:
            parts.append(f"[{getattr(item, 'type', 'content')} omitted]")
    structured = getattr(result, "structuredContent", None)
    if not parts and structured is not None:
        parts.append(json.dumps(structured))
    text = "\n".join(parts) or "(no output)"
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + f"\n[... {len(text) - MAX_OUTPUT_CHARS} more characters cut]"
    if getattr(result, "isError", False):
        return "Error: " + text
    return text


class _Link:
    """One live connection, owned by a single task so the MCP client's
    task groups are entered and left where they were created."""

    def __init__(self, connector: Connector):
        self.connector = connector
        self.session = None
        self.tools: list = []
        self.error = ""
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None

    async def _run(self) -> None:
        try:
            from kaos._extras import require
            require("mcp", "mcp", "connectors")
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            c = resolved(self.connector)
            async with AsyncExitStack() as stack:
                if c.transport == "http":
                    from mcp.client.streamable_http import streamablehttp_client
                    streams = await stack.enter_async_context(
                        streamablehttp_client(c.url, headers=c.headers or None))
                else:
                    params = StdioServerParameters(
                        command=c.command, args=c.args,
                        env={**os.environ, **c.env} if c.env else None)
                    streams = await stack.enter_async_context(stdio_client(params))
                session = await stack.enter_async_context(
                    ClientSession(streams[0], streams[1]))
                await session.initialize()
                self.tools = list((await session.list_tools()).tools)
                self.session = session
                self._ready.set()
                await self._stop.wait()
        except asyncio.CancelledError:
            raise
        except BaseException as e:  # noqa: BLE001 — reported, never fatal
            inner = getattr(e, "exceptions", None)
            cause = inner[0] if inner else e
            self.error = f"{type(cause).__name__}: {cause}"[:300]
        finally:
            self.session = None
            self._ready.set()

    async def open(self, timeout: float) -> None:
        self._task = asyncio.create_task(self._run())
        try:
            await asyncio.wait_for(self._ready.wait(), timeout)
        except asyncio.TimeoutError:
            self.error = f"did not answer within {timeout:.0f}s"
            await self.close()

    async def close(self) -> None:
        self._stop.set()
        task, self._task = self._task, None
        if task is None:
            return
        try:
            await asyncio.wait_for(task, 5.0)
        except (asyncio.TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001
            task.cancel()


class ConnectorHub:
    """The connectors one conversation is using."""

    def __init__(self, connectors: list[Connector], *, timeout: float = CONNECT_TIMEOUT):
        self.connectors = [c for c in connectors if c.active]
        self.timeout = timeout
        self._links: dict[str, _Link] = {}

    async def connect(self) -> list[dict]:
        """Connect to every connector at once. Returns ``status()``."""
        links = [_Link(c) for c in self.connectors]
        await asyncio.gather(*(link.open(self.timeout) for link in links))
        self._links = {link.connector.name: link for link in links}
        return self.status()

    def status(self) -> list[dict]:
        return [{"name": name, "ok": link.session is not None,
                 "tools": [t.name for t in link.tools] if link.session else [],
                 "error": link.error}
                for name, link in self._links.items()]

    async def call(self, connector: str, tool: str, arguments: dict) -> str:
        link = self._links.get(connector)
        if link is None or link.session is None:
            return f"Error: connector '{connector}' is not connected."
        result = await link.session.call_tool(tool, arguments or {})
        return _result_text(result)

    def tools(self) -> list[ToolDefinition]:
        """Tool definitions for the KAOS agent, one per connector tool."""
        out = []
        for name, link in self._links.items():
            if link.session is None:
                continue
            for t in link.tools:
                async def handler(_c=name, _t=t.name, **kwargs):
                    return await self.call(_c, _t, kwargs)
                description = f"[connector: {name}] " + " ".join(
                    (t.description or t.name).split())[:MAX_DESCRIPTION_CHARS]
                out.append(ToolDefinition(
                    name=tool_name(name, t.name), description=description,
                    parameters=t.inputSchema or {"type": "object", "properties": {}},
                    handler=handler, is_async=True, timeout_seconds=CALL_TIMEOUT))
        return out

    async def close(self) -> None:
        links, self._links = list(self._links.values()), {}
        await asyncio.gather(*(link.close() for link in links), return_exceptions=True)


async def test(connector: Connector, *, timeout: float = CONNECT_TIMEOUT) -> dict:
    """Connect once, list the tools, disconnect."""
    if not connector.approved:
        raise ConnectorError(
            f"'{connector.name}' comes from the project's {PROJECT_FILE} and has "
            "not been approved on this machine. Approve it before testing it.")
    probe = Connector(**{**asdict(connector), "enabled": True, "approved": True})
    hub = ConnectorHub([probe], timeout=timeout)
    try:
        status = await hub.connect()
        info = status[0]
        link = hub._links[probe.name]
        info["tool_details"] = [
            {"name": t.name, "description": " ".join((t.description or "").split())[:200]}
            for t in link.tools] if info["ok"] else []
        return info
    finally:
        await hub.close()


def status_lines(status: list[dict]) -> list[str]:
    """What a client prints when a conversation's connectors are ready."""
    ok = [c for c in status if c.get("ok") is not False]
    lines = []
    if ok:
        lines.append("connectors: " + ", ".join(
            c["name"] + (f" ({len(c['tools'])} tools)" if c.get("ok") else "") for c in ok))
    lines += [f"connector {c['name']} did not connect: {c.get('error', '')}"
              for c in status if c.get("ok") is False]
    return lines
