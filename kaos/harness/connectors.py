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
- Signing in to a remote connector (OAuth) only happens when a person asks
  for it (``login``). A conversation never opens a browser; it uses the saved
  sign-in, refreshes it, or reports that sign-in is needed. Sign-ins are kept
  in ``KAOS_HOME/connector_auth`` (owner-only files) and are never handed to
  another agent: a vendor agent over ACP gets the URL and signs in itself.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, field
from pathlib import Path

from kaos.ccr.tools import ToolDefinition
from kaos.harness import hostos

USER_FILE = "connectors.json"
PROJECT_FILE = ".mcp.json"
AUTH_DIR = "connector_auth"
TOOL_PREFIX = "mcp__"
LOGIN_TIMEOUT = 300.0
MAX_LISTED = 200                      # resources / prompts listed per connector
CONNECT_TIMEOUT = 20.0
NETWORK_HINT = ("Check the MCP URL and your network. If the server is private, "
                "connect to its VPN and choose Test again.")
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
            "signed_in": signed_in(self),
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
    hostos.restrict_to_owner(tmp)     # may hold tokens a person typed in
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

# ── Sign-in for remote connectors (OAuth) ────────────────────────────

class NeedsLogin(ConnectorError):
    """The server wants a sign-in and nobody is here to do it."""


def _auth_path(name: str) -> Path:
    return _home() / AUTH_DIR / f"{name}.json"


class _TokenStore:
    """Where one connector's sign-in lives. Tied to the URL it was made for:
    if the connector later points somewhere else, the sign-in is not used."""

    def __init__(self, connector: Connector):
        self.path = _auth_path(connector.name)
        self.url = connector.url

    def read(self) -> dict:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) and data.get("url") == self.url else {}

    def write(self, data: dict) -> None:
        data["url"] = self.url
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # owner-only; on Windows the user profile's access list is the protection
        hostos.restrict_to_owner(self.path.parent, directory=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(data))
        os.replace(tmp, self.path)

    def expires_at(self) -> float | None:
        return self.read().get("expires_at")

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken
        d = self.read().get("tokens")
        return OAuthToken.model_validate(d) if d else None

    async def set_tokens(self, tokens) -> None:
        data = self.read()
        data["tokens"] = tokens.model_dump(mode="json")
        data["expires_at"] = (time.time() + tokens.expires_in) if tokens.expires_in else None
        self.write(data)

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull
        d = self.read().get("client")
        return OAuthClientInformationFull.model_validate(d) if d else None

    async def set_client_info(self, info) -> None:
        data = self.read()
        data["client"] = info.model_dump(mode="json")
        self.write(data)


def signed_in(c: Connector) -> bool:
    """Whether a saved sign-in exists for this connector as it is defined now."""
    if c.transport != "http":
        return False
    try:
        c = resolved(c)
    except ConnectorError:
        return False
    return bool(_TokenStore(c).read().get("tokens"))


def logout(c: Connector) -> bool:
    """Forget the saved sign-in. Returns whether there was one."""
    try:
        _auth_path(c.name).unlink()
        return True
    except OSError:
        return False


_DONE_PAGE = (b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
              b"Connection: close\r\n\r\n<!doctype html><title>KAOS</title>"
              b"<body style='font:16px system-ui;margin:4em auto;max-width:28em'>"
              b"<h2>Return to Kaos</h2><p>Check the connection result in Kaos. You can close this tab.</p>")


class _Callback:
    """A one-shot listener on this computer that receives the sign-in result."""

    def __init__(self):
        self.result: asyncio.Future = asyncio.get_running_loop().create_future()
        self.server = None
        self.port = 0

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def _handle(self, reader, writer) -> None:
        from urllib.parse import parse_qs, urlsplit
        try:
            line = (await asyncio.wait_for(reader.readline(), 5)).decode("latin-1")
            target = line.split(" ")[1] if line.count(" ") >= 2 else ""
            query = parse_qs(urlsplit(target).query)
            if urlsplit(target).path == "/callback" and not self.result.done():
                if "code" in query:
                    self.result.set_result((query["code"][0], (query.get("state") or [None])[0]))
                elif "error" in query:
                    self.result.set_exception(ConnectorError(
                        "sign-in was refused: " + (query.get("error_description")
                                                   or query["error"])[0]))
            writer.write(_DONE_PAGE)
            await writer.drain()
        except Exception:  # noqa: BLE001 — a stray request must not end the sign-in
            pass
        finally:
            writer.close()

    async def wait(self) -> tuple[str, str | None]:
        return await self.result

    async def close(self) -> None:
        if self.server is not None:
            self.server.close()


def _oauth(c: Connector, *, callback: _Callback | None = None, open_url=None):
    """The httpx auth for one remote connector. Without ``callback`` it can
    use and refresh a saved sign-in but never start a new one."""
    import logging

    from mcp.client.auth import OAuthClientProvider
    from mcp.shared.auth import OAuthClientMetadata
    # The SDK logs a traceback for every refused or missing sign-in; the
    # reason is reported through the connector's status instead.
    logging.getLogger("mcp.client.auth").setLevel(logging.CRITICAL)
    store = _TokenStore(c)

    class Provider(OAuthClientProvider):
        async def _initialize(self) -> None:
            await super()._initialize()
            # The SDK forgets when a saved token expires; tell it, so it
            # refreshes instead of sending a dead token.
            self.context.token_expiry_time = store.expires_at()

    async def redirect(url: str) -> None:
        if callback is None:
            raise NeedsLogin("sign-in needed")
        from urllib.parse import urlsplit
        target = urlsplit(url)
        if not target.hostname or target.username is not None or not (
            target.scheme == "https" or
            (target.scheme == "http" and target.hostname in ("127.0.0.1", "::1", "localhost"))
        ):
            raise ConnectorError("The server supplied an unsafe sign-in address.")
        if open_url is not None:
            open_url(url)

    async def wait_for_code():
        if callback is None:
            raise NeedsLogin("sign-in needed")
        return await callback.wait()

    port = callback.port if callback else 1
    return Provider(
        server_url=c.url,
        client_metadata=OAuthClientMetadata(
            client_name="KAOS", redirect_uris=[f"http://127.0.0.1:{port}/callback"],
            grant_types=["authorization_code", "refresh_token"], response_types=["code"],
            token_endpoint_auth_method="none"),
        storage=store, redirect_handler=redirect, callback_handler=wait_for_code,
        timeout=LOGIN_TIMEOUT)


async def login(connector: Connector, *, open_url=None,
                timeout: float = LOGIN_TIMEOUT) -> dict:
    """A person signs in to a remote connector in their browser. ``open_url``
    is called with the page to open (default: the system browser). Returns
    the same thing as ``test``."""
    if connector.transport != "http":
        raise ConnectorError(f"'{connector.name}' runs on this computer; only a "
                             "remote connector (a URL) has a sign-in")
    if not connector.approved:
        raise ConnectorError(f"approve '{connector.name}' before signing in to it")
    if open_url is None:
        import webbrowser
        open_url = webbrowser.open
    target = resolved(connector)
    _TokenStore(target).write({})   # a new sign-in registers again: the return address changes
    callback = _Callback()
    await callback.start()
    try:
        return await test(connector, timeout=timeout,
                          _auth=_oauth(target, callback=callback,
                                       open_url=open_url))
    finally:
        await callback.close()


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


_PROMPT_CMD = re.compile(r"^/([A-Za-z0-9][A-Za-z0-9_-]{0,39}):([^\s]+)(?:\s+(.*))?$", re.S)
_KV = re.compile(r"(\w+)=(\"[^\"]*\"|\S+)")


def prompt_command(connector: str, prompt: str) -> str:
    return f"/{connector}:{prompt}"


def parse_prompt_command(text: str) -> tuple[str, str, str] | None:
    m = _PROMPT_CMD.match((text or "").strip())
    return (m.group(1), m.group(2), (m.group(3) or "").strip()) if m else None


def prompt_arguments(rest: str, arguments: list[dict]) -> dict:
    """``key=value`` pairs, or the whole text as the first argument."""
    names = [a["name"] for a in arguments]
    pairs = {k: v.strip('"') for k, v in _KV.findall(rest) if k in names}
    if pairs:
        return pairs
    return {names[0]: rest} if rest and names else {}


def is_prompt(text: str, status: list[dict]) -> bool:
    """Whether ``text`` is one of the ``/connector:prompt`` commands in ``status``."""
    parsed = parse_prompt_command(text)
    if parsed is None:
        return False
    command = prompt_command(parsed[0], parsed[1])
    return any(command in (c.get("prompts") or []) for c in status)


def _contents_text(contents) -> str:
    parts = []
    for item in contents or []:
        text = getattr(item, "text", None)
        parts.append(str(text) if text is not None else
                     f"[{getattr(item, 'mimeType', None) or 'binary'} content omitted]")
    text = "\n".join(parts) or "(empty)"
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + f"\n[... {len(text) - MAX_OUTPUT_CHARS} more characters cut]"
    return text


def _explain(error: BaseException) -> tuple[str, bool]:
    """A short reason a connector did not connect, and whether it wants a sign-in."""
    inner = getattr(error, "exceptions", None)
    while inner:
        error = inner[0]
        inner = getattr(error, "exceptions", None)
    text = f"{type(error).__name__}: {error}"
    status = getattr(getattr(error, "response", None), "status_code", None)
    if isinstance(error, NeedsLogin) or status == 401 or "401" in text:
        return "needs sign-in", True
    if isinstance(error, ConnectorError):
        return str(error), False
    if isinstance(error, FileNotFoundError):
        return f"command not found: {getattr(error, 'filename', '') or error}", False
    if status == 403:
        return "the server refused access (403): check the token or sign in again", False
    if type(error).__name__ in ("ConnectError", "ConnectTimeout"):
        return "could not reach the server", False
    return text[:300], False


class _Link:
    """One live connection, owned by a single task so the MCP client's
    task groups are entered and left where they were created."""

    def __init__(self, connector: Connector, auth=None):
        self.connector = connector
        self.auth = auth
        self.session = None
        self.tools: list = []
        self.prompts: list = []
        self.has_resources = False
        self.error = ""
        self.needs_login = False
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
                    auth = self.auth
                    if auth is None and signed_in(c):
                        auth = _oauth(c)
                    streams = await stack.enter_async_context(
                        streamablehttp_client(c.url, headers=c.headers or None, auth=auth))
                else:
                    params = StdioServerParameters(
                        command=c.command, args=c.args,
                        env={**os.environ, **c.env} if c.env else None)
                    streams = await stack.enter_async_context(stdio_client(params))
                session = await stack.enter_async_context(
                    ClientSession(streams[0], streams[1]))
                init = await session.initialize()
                caps = getattr(init, "capabilities", None)
                self.tools = list((await session.list_tools()).tools) \
                    if caps is None or getattr(caps, "tools", None) is not None else []
                if getattr(caps, "resources", None) is not None:
                    # Most servers announce resources and have none: only offer
                    # the reading tools when there is something to read.
                    try:
                        self.has_resources = bool(
                            (await session.list_resources()).resources
                            or (await session.list_resource_templates()).resourceTemplates)
                    except Exception:  # noqa: BLE001 — resources are optional
                        self.has_resources = False
                if getattr(caps, "prompts", None) is not None:
                    try:
                        self.prompts = list((await session.list_prompts()).prompts)[:MAX_LISTED]
                    except Exception:  # noqa: BLE001 — prompts are optional
                        self.prompts = []
                self.session = session
                self._ready.set()
                await self._stop.wait()
        except asyncio.CancelledError:
            raise
        except BaseException as e:  # noqa: BLE001 — reported, never fatal
            self.error, self.needs_login = _explain(e)
        finally:
            self.session = None
            self._ready.set()

    async def open(self, timeout: float) -> None:
        self._task = asyncio.create_task(self._run())
        try:
            await asyncio.wait_for(self._ready.wait(), timeout)
        except asyncio.TimeoutError:
            self.error = f"did not answer within {timeout:.0f}s"
            self._task.cancel()
            await self.close()
        except asyncio.CancelledError:
            self._task.cancel()
            await self.close()
            raise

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

    def __init__(self, connectors: list[Connector], *, timeout: float = CONNECT_TIMEOUT,
                 _auth=None):
        self.connectors = [c for c in connectors if c.active]
        self.timeout = timeout
        self._auth = _auth
        self._links: dict[str, _Link] = {}

    async def connect(self, on_ready=None) -> list[dict]:
        """Connect to every connector at once. Returns ``status()``.
        ``on_ready()`` is called each time one of them is in (or has failed),
        so a quick connector is usable while a slow one is still starting."""
        links = [_Link(c, self._auth) for c in self.connectors]

        async def one(link: _Link) -> None:
            await link.open(self.timeout)
            self._links[link.connector.name] = link
            if on_ready is not None:
                on_ready()
        await asyncio.gather(*(one(link) for link in links))
        self._links = {link.connector.name: link for link in links}     # in the person's order
        return self.status()

    def status(self) -> list[dict]:
        return [{"name": name, "ok": link.session is not None,
                 "tools": [t.name for t in link.tools] if link.session else [],
                 "prompts": [prompt_command(name, p.name) for p in link.prompts]
                 if link.session else [],
                 "resources": bool(link.session and link.has_resources),
                 "error": link.error, "needs_login": link.needs_login}
                for name, link in self._links.items()]

    async def call(self, connector: str, tool: str, arguments: dict) -> str:
        link = self._links.get(connector)
        if link is None or link.session is None:
            return f"Error: connector '{connector}' is not connected."
        result = await link.session.call_tool(tool, arguments or {})
        return _result_text(result)

    def _live(self, connector: str):
        link = self._links.get(connector)
        return link.session if link is not None else None

    async def list_resources(self, connector: str) -> str:
        session = self._live(connector)
        if session is None:
            return f"Error: connector '{connector}' is not connected."
        lines = []
        for r in list((await session.list_resources()).resources)[:MAX_LISTED]:
            note = " ".join(str(getattr(r, "description", "") or "").split())[:160]
            lines.append(f"{r.uri}  {r.name}" + (f" — {note}" if note else ""))
        try:
            for t in list((await session.list_resource_templates()).resourceTemplates)[:MAX_LISTED]:
                lines.append(f"{t.uriTemplate}  {t.name} (template: fill in the braces)")
        except Exception:  # noqa: BLE001 — templates are optional
            pass
        return "\n".join(lines) or "(this connector lists no resources)"

    async def read_resource(self, connector: str, uri: str) -> str:
        session = self._live(connector)
        if session is None:
            return f"Error: connector '{connector}' is not connected."
        from pydantic import AnyUrl
        return _contents_text((await session.read_resource(AnyUrl(uri))).contents)

    def prompts(self) -> list[dict]:
        """Ready-made prompts the connectors offer, as ``/connector:name`` commands."""
        out = []
        for name, link in self._links.items():
            if link.session is None:
                continue
            for p in link.prompts:
                out.append({
                    "command": prompt_command(name, p.name), "connector": name,
                    "name": p.name,
                    "description": " ".join((p.description or "").split())[:200],
                    "arguments": [{"name": a.name, "required": bool(a.required)}
                                  for a in (p.arguments or [])]})
        return out

    async def get_prompt(self, connector: str, name: str, arguments: dict) -> str:
        session = self._live(connector)
        if session is None:
            raise ConnectorError(f"connector '{connector}' is not connected")
        result = await session.get_prompt(name, {k: str(v) for k, v in arguments.items()})
        parts = []
        for m in result.messages:
            text = getattr(m.content, "text", None)
            if text is None and getattr(m.content, "resource", None) is not None:
                text = getattr(m.content.resource, "text", None)
            if text:
                parts.append(str(text))
        text = "\n\n".join(parts)
        if not text:
            raise ConnectorError(f"prompt '{name}' returned no text")
        return text[:MAX_OUTPUT_CHARS]

    async def expand(self, text: str) -> str | None:
        """If ``text`` is a connector prompt command (``/connector:name ...``),
        return what the connector says to send instead. Otherwise ``None``."""
        parsed = parse_prompt_command(text)
        if parsed is None:
            return None
        connector, name, rest = parsed
        known = next((p for p in self.prompts()
                      if p["connector"] == connector and p["name"] == name), None)
        if known is None:
            return None
        return await self.get_prompt(connector, name,
                                     prompt_arguments(rest, known["arguments"]))

    def tools(self) -> list[ToolDefinition]:
        """Tool definitions for the KAOS agent, one per connector tool, plus
        two for reading a connector's resources when it has any."""
        out = []
        for name, link in self._links.items():
            if link.session is None:
                continue
            taken = {t.name for t in link.tools}
            if link.has_resources and not taken & {"list_resources", "read_resource"}:
                async def lister(_c=name, **_):
                    return await self.list_resources(_c)

                async def reader(_c=name, uri: str = "", **_):
                    return await self.read_resource(_c, uri)
                out.append(ToolDefinition(
                    name=tool_name(name, "list_resources"),
                    description=f"[connector: {name}] List the documents and data "
                                "this connector can show you, with their URIs.",
                    parameters={"type": "object", "properties": {}},
                    handler=lister, is_async=True, timeout_seconds=CALL_TIMEOUT))
                out.append(ToolDefinition(
                    name=tool_name(name, "read_resource"),
                    description=f"[connector: {name}] Read one resource by its URI "
                                "(from list_resources).",
                    parameters={"type": "object", "properties": {
                        "uri": {"type": "string"}}, "required": ["uri"]},
                    handler=reader, is_async=True, timeout_seconds=CALL_TIMEOUT))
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


async def test(connector: Connector, *, timeout: float = CONNECT_TIMEOUT,
               _auth=None) -> dict:
    """Connect once, list the tools, disconnect."""
    if not connector.approved:
        raise ConnectorError(
            f"'{connector.name}' comes from the project's {PROJECT_FILE} and has "
            "not been approved on this machine. Approve it before testing it.")
    probe = Connector(**{**asdict(connector), "enabled": True, "approved": True})
    hub = ConnectorHub([probe], timeout=timeout, _auth=_auth)
    try:
        status = await hub.connect()
        info = status[0]
        link = hub._links[probe.name]
        info["tool_details"] = [
            {"name": t.name, "description": " ".join((t.description or "").split())[:200]}
            for t in link.tools] if info["ok"] else []
        info["prompt_details"] = hub.prompts()
        if not info["ok"] and probe.transport == "http" and info["error"].startswith(
                ("did not answer", "could not reach", "ReadTimeout:", "WriteTimeout:")):
            info["hint"] = NETWORK_HINT
        else:
            info["hint"] = hint(info)
        return info
    finally:
        await hub.close()


def hint(info: dict) -> str:
    """What a person can do about a connector that did not connect."""
    name, error = info.get("name", ""), info.get("error", "")
    if info.get("ok") is not False:
        return ""
    if info.get("needs_login"):
        return (f"Sign in with: kaos connectors login {name}  (or the Sign in "
                "button in the app). If the service uses a token instead, add it "
                "as a header.")
    if error.startswith("command not found"):
        program = error.rpartition(": ")[2]
        need = {"npx": "Node.js (https://nodejs.org)", "node": "Node.js (https://nodejs.org)",
                "uvx": "uv (https://docs.astral.sh/uv)", "uv": "uv (https://docs.astral.sh/uv)",
                "docker": "Docker"}.get(program)
        return f"Install {need} and try again." if need else \
            f"'{program}' is not installed or not on your PATH."
    if error.startswith("environment variable"):
        return "Set it in the shell you start KAOS from, or add the connector again with the value."
    if error.startswith("did not answer"):
        return ("The first start can be slow while the connector downloads. "
                "Test it again; if it keeps failing, run its command yourself to see the error.")
    return ""


def status_lines(status: list[dict]) -> list[str]:
    """What a client prints when a conversation's connectors are ready."""
    ok = [c for c in status if c.get("ok") is not False]
    lines = []
    if ok:
        lines.append("connectors: " + ", ".join(
            c["name"] + (f" ({len(c['tools'])} tools)" if c.get("ok") else "") for c in ok))
    commands = [p for c in ok for p in c.get("prompts") or []]
    if commands:
        lines.append("connector prompts: " + "  ".join(commands[:12]))
    for c in status:
        if c.get("ok") is False:
            tip = hint(c)
            lines.append(f"connector {c['name']} did not connect: {c.get('error', '')}"
                         + (f". {tip}" if tip else ""))
    return lines
