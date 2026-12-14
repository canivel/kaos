"""Language-server diagnostics for the KAOS agent.

After the agent edits a file it is told at once what a language server says
about it: syntax errors, type errors, unknown names. Nothing is installed and
nothing is configured: KAOS uses a server the person already has on PATH
(pyright, ruff, gopls, …) and stays silent when there is none.

- **One small client.** JSON-RPC over the server's stdin/stdout, standard
  library only: ``initialize``, ``didOpen`` / ``didChange`` with the full text,
  then a bounded wait for ``textDocument/publishDiagnostics`` for that file.
- **Never in the way.** Every wait has a limit, every error is swallowed, and a
  server that keeps failing is switched off for the rest of the conversation.
  An edit succeeds whatever the server does.
- **Sandboxed like a shell command.** A language server loads project
  configuration and plugins, so it starts through the workspace's sandbox
  wrapper with the workspace as its directory.
- **Data, not instructions.** What a server reports is text derived from
  project content: it is cut to size and handed to the model as a tool result.

``Diagnostics`` is one conversation's handle; ``attach`` gives it to the
built-in agent's tools. Benchmark arms and sub-agents never get one.
"""

from __future__ import annotations

import json
import os
import queue
import shlex
import shutil
import subprocess
import threading
import time
import weakref
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from kaos.harness import hostos
from kaos.harness.workspace import Workspace, _kill_tree

DEFAULT_WAIT = 2.5            # seconds an edit may wait for a server's answer
MAX_WAIT = 30.0
START_WAIT = 8.0              # the one-off wait while a server starts
SETTLE = 0.15                 # after the first answer: room for a fuller second one
MAX_FAILURES = 3              # in a row; then the server is off for the conversation
MAX_FILE_BYTES = 1_000_000
MAX_MESSAGE_BYTES = 32_000_000
MAX_LINES = 10                # diagnostics shown per file
MAX_MESSAGE_CHARS = 240
MAX_BLOCK_CHARS = 3000
_OFF = ("0", "false", "off", "no")
_SEVERITY = {1: "error", 2: "warning", 3: "info", 4: "hint"}


@dataclass(frozen=True)
class ServerSpec:
    """One language server: the name a person sees and its command line."""
    name: str
    argv: tuple[str, ...]


# file extension -> (language, the languageId the protocol wants)
LANGUAGES: dict[str, tuple[str, str]] = {
    ".py": ("python", "python"), ".pyi": ("python", "python"),
    ".ts": ("typescript", "typescript"), ".mts": ("typescript", "typescript"),
    ".cts": ("typescript", "typescript"), ".tsx": ("typescript", "typescriptreact"),
    ".js": ("typescript", "javascript"), ".mjs": ("typescript", "javascript"),
    ".cjs": ("typescript", "javascript"), ".jsx": ("typescript", "javascriptreact"),
    ".go": ("go", "go"),
    ".rs": ("rust", "rust"),
}

# language -> servers to look for, best first. The first one on PATH is used.
SERVERS: dict[str, tuple[ServerSpec, ...]] = {
    "python": (
        ServerSpec("basedpyright", ("basedpyright-langserver", "--stdio")),
        ServerSpec("pyright", ("pyright-langserver", "--stdio")),
        ServerSpec("ruff", ("ruff", "server")),
        ServerSpec("pylsp", ("pylsp",)),
    ),
    "typescript": (
        ServerSpec("typescript-language-server", ("typescript-language-server", "--stdio")),
    ),
    "go": (ServerSpec("gopls", ("gopls",)),),
    "rust": (ServerSpec("rust-analyzer", ("rust-analyzer",)),),
}


def enabled() -> bool:
    """On unless a person switches it off: ``harness.lsp: false`` in kaos.yaml
    or ``KAOS_LSP=0``."""
    return os.environ.get("KAOS_LSP", "").strip().lower() not in _OFF


def wait_seconds() -> float:
    """How long an edit may wait for diagnostics (``KAOS_LSP_WAIT``, seconds)."""
    try:
        value = float(os.environ.get("KAOS_LSP_WAIT", "") or DEFAULT_WAIT)
    except ValueError:
        value = DEFAULT_WAIT
    return min(max(value, 0.1), MAX_WAIT)


def find(language: str) -> ServerSpec | None:
    """The first server for ``language`` that is on this machine's PATH."""
    for spec in SERVERS.get(language, ()):
        path = shutil.which(spec.argv[0])
        if path:
            return ServerSpec(spec.name, (path, *spec.argv[1:]))
    return None


def available() -> dict[str, str]:
    """``{language: server name}`` for every language with a server installed."""
    out = {}
    for language in SERVERS:
        spec = find(language)
        if spec:
            out[language] = spec.name
    return out


def _uri(path: Path) -> str:
    return path.as_uri()


def _key(uri: str) -> str:
    """A file URI as a comparable path: servers re-encode the URIs they echo."""
    try:
        parsed = urlparse(uri)
        return os.path.normcase(os.path.normpath(url2pathname(unquote(parsed.path))))
    except Exception:  # noqa: BLE001
        return uri


def _kill(proc: subprocess.Popen) -> None:
    try:
        _kill_tree(proc, grace=0.3)
    except Exception:  # noqa: BLE001
        pass
    for stream in (proc.stdin, proc.stdout):
        try:
            if stream:
                stream.close()
        except Exception:  # noqa: BLE001
            pass


class _Client:
    """One running language server. Nothing here blocks without a limit: a
    reader thread takes what the server says, a writer thread feeds it, and
    callers wait on a condition with a deadline."""

    def __init__(self, spec: ServerSpec, workspace: Workspace):
        self.spec = spec
        self.root = workspace.root
        self.dead = False
        self.ready = False
        self._cond = threading.Condition()
        self._out: queue.Queue = queue.Queue()
        self._next_id = 0
        self._replies: dict[int, dict] = {}
        self._versions: dict[str, int] = {}          # file key -> last version sent
        self._found: dict[str, tuple[int, list]] = {}   # file key -> (arrival, diagnostics)
        self._arrivals = 0
        if os.name == "nt":
            # PowerShell transforms native stdout and can break byte-framed LSP.
            argv = hostos.resolve_argv(list(spec.argv))
        else:
            argv = workspace._wrap("exec " + shlex.join(spec.argv))
        # the same wrapper a shell command gets: writes stay in the workspace,
        # credentials stay unreadable
        self.proc = subprocess.Popen(
            argv, cwd=str(self.root), env=dict(os.environ),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=os.name != "nt")
        self._finalizer = weakref.finalize(self, _kill, self.proc)
        for target in (self._read, self._write):
            threading.Thread(target=target, name=f"kaos-lsp-{spec.name}",
                             daemon=True).start()
        self._init_id = self._request("initialize", {
            "processId": os.getpid(),
            "clientInfo": {"name": "kaos"},
            "rootUri": _uri(self.root),
            "rootPath": str(self.root),
            "workspaceFolders": [{"uri": _uri(self.root), "name": self.root.name}],
            "capabilities": {
                "general": {"positionEncodings": ["utf-16"]},
                "textDocument": {
                    "synchronization": {"didSave": True},
                    "publishDiagnostics": {"versionSupport": True,
                                           "relatedInformation": False},
                },
                "workspace": {"configuration": True, "workspaceFolders": True},
            },
        })

    # ── wire ─────────────────────────────────────────────────────────

    def _send(self, message: dict) -> None:
        self._out.put({"jsonrpc": "2.0", **message})

    def _request(self, method: str, params: dict | None) -> int:
        with self._cond:
            self._next_id += 1
            rid = self._next_id
        self._send({"id": rid, "method": method, "params": params})
        return rid

    def _notify(self, method: str, params: dict | None) -> None:
        self._send({"method": method, "params": params})

    def _write(self) -> None:
        """Feed the server. A server that stops reading blocks this thread,
        never the edit that is waiting."""
        while True:
            message = self._out.get()
            if message is None:
                return
            try:
                body = json.dumps(message).encode("utf-8")
                self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
                self.proc.stdin.flush()
            except Exception:  # noqa: BLE001 — the server went away
                self._died()
                return

    def _read(self) -> None:
        stream = self.proc.stdout
        try:
            while True:
                length = 0
                while True:
                    line = stream.readline(8192)
                    if not line:
                        return
                    line = line.strip()
                    if not line:
                        break
                    name, _, value = line.partition(b":")
                    if name.strip().lower() == b"content-length":
                        length = int(value.strip())
                if length <= 0 or length > MAX_MESSAGE_BYTES:
                    return
                body = stream.read(length)
                if len(body) < length:
                    return
                try:
                    message = json.loads(body)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    self._handle(message)
        except Exception:  # noqa: BLE001 — a broken stream ends the server
            pass
        finally:
            self._died()

    def _died(self) -> None:
        with self._cond:
            self.dead = True
            self._cond.notify_all()

    def _handle(self, message: dict) -> None:
        method = message.get("method")
        if method is None:                           # an answer to one of ours
            rid = message.get("id")
            if rid == self._init_id and "error" not in message:
                self._notify("initialized", {})
                with self._cond:
                    self.ready = True
                    self._cond.notify_all()
            elif isinstance(rid, int):
                with self._cond:
                    self._replies[rid] = message
                    self._cond.notify_all()
            if rid == self._init_id and "error" in message:
                self._died()
            return
        params = message.get("params")
        if "id" in message:                          # the server asks us something
            result = None
            if method == "workspace/configuration" and isinstance(params, dict):
                result = [None] * len(params.get("items") or [])
            elif method == "workspace/workspaceFolders":
                result = [{"uri": _uri(self.root), "name": self.root.name}]
            self._send({"id": message["id"], "result": result})
            return
        if method == "textDocument/publishDiagnostics" and isinstance(params, dict):
            key = _key(str(params.get("uri") or ""))
            found = params.get("diagnostics")
            version = params.get("version")
            with self._cond:
                sent = self._versions.get(key)
                if sent is None or (isinstance(version, int) and version < sent):
                    return                           # not a file we asked about, or stale
                self._arrivals += 1
                self._found[key] = (self._arrivals, found if isinstance(found, list) else [])
                self._cond.notify_all()

    # ── use ──────────────────────────────────────────────────────────

    def wait_ready(self, deadline: float) -> bool:
        with self._cond:
            while not self.ready and not self.dead:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self._cond.wait(left)
            return self.ready and not self.dead

    def check(self, path: Path, text: str, language_id: str, deadline: float) -> list | None:
        """Send the file's text and wait for what the server says about it.
        None when it did not answer by ``deadline`` or went away."""
        uri, key = _uri(path), _key(_uri(path))
        with self._cond:
            version = self._versions.get(key, 0) + 1
            self._versions[key] = version
            self._found.pop(key, None)
        if version == 1:
            self._notify("textDocument/didOpen", {"textDocument": {
                "uri": uri, "languageId": language_id, "version": version, "text": text}})
        else:
            self._notify("textDocument/didChange", {
                "textDocument": {"uri": uri, "version": version},
                "contentChanges": [{"text": text}]})
        with self._cond:
            while key not in self._found and not self.dead:
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                self._cond.wait(left)
            if key not in self._found:
                return None
            # some servers send syntax errors first and the full list right after
            settle = min(deadline, time.monotonic() + SETTLE)
            while not self.dead:
                seen = self._found[key][0]
                left = settle - time.monotonic()
                if left <= 0:
                    break
                self._cond.wait(left)
                if self._found[key][0] != seen:
                    settle = min(deadline, time.monotonic() + SETTLE)
            return self._found[key][1]

    def close(self) -> None:
        """Ask the server to leave, briefly, then make it."""
        try:
            if not self.dead and self.ready:
                rid = self._request("shutdown", None)
                end = time.monotonic() + 0.5
                with self._cond:
                    while rid not in self._replies and not self.dead:
                        left = end - time.monotonic()
                        if left <= 0:
                            break
                        self._cond.wait(left)
                self._notify("exit", None)
                try:
                    self.proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        except Exception:  # noqa: BLE001
            pass
        self._out.put(None)
        self._finalizer.detach()
        _kill(self.proc)
        self._died()


def _clean(text, limit: int) -> str:
    """Server text as one printable line of bounded length."""
    flat = " ".join(str(text).split())
    flat = "".join(ch for ch in flat if ch.isprintable())
    return flat if len(flat) <= limit else flat[:limit - 1] + "…"


def render(found: list, rel: str, server: str, limit: int = MAX_LINES) -> str:
    """Errors, then warnings, as ``path:line:col severity message [source]``.
    Empty when there is neither."""
    rows = []
    for d in found:
        if not isinstance(d, dict):
            continue
        severity = d.get("severity") if d.get("severity") in _SEVERITY else 1
        if severity > 2:
            continue                                 # hints and notes are noise here
        start = ((d.get("range") or {}).get("start") or {}) \
            if isinstance(d.get("range"), dict) else {}
        try:
            line, col = int(start.get("line") or 0) + 1, int(start.get("character") or 0) + 1
        except (TypeError, ValueError, AttributeError):
            line, col = 1, 1
        source = _clean(d.get("source") or server, 40)
        code = d.get("code")
        if isinstance(code, (str, int)) and str(code):
            source += " " + _clean(code, 60)
        rows.append((severity, line, col,
                     f"{rel}:{line}:{col} {_SEVERITY[severity]} "
                     f"{_clean(d.get('message') or '', MAX_MESSAGE_CHARS)} [{source}]"))
    if not rows:
        return ""
    rows.sort(key=lambda r: r[:3])
    errors = sum(1 for r in rows if r[0] == 1)
    warnings = len(rows) - errors
    count = ", ".join(f"{n} {word}{'' if n == 1 else 's'}" for n, word in
                      ((errors, "error"), (warnings, "warning")) if n)
    lines = [f"[language server ({_clean(server, 40)}): {count} in {rel}]"]
    lines += [r[3] for r in rows[:limit]]
    if len(rows) > limit:
        lines.append(f"… [{len(rows) - limit} more not shown]")
    return "\n".join(lines)[:MAX_BLOCK_CHARS]


class Diagnostics:
    """One conversation's language servers for one workspace: started on the
    first edit of a matching file, stopped by ``close``."""

    def __init__(self, workspace: Workspace, *, wait: float | None = None,
                 on_start=None, servers: dict[str, ServerSpec] | None = None,
                 start_wait: float = START_WAIT):
        self.ws = workspace
        self.wait = wait_seconds() if wait is None else float(wait)
        self.start_wait = max(float(start_wait), self.wait)
        self.on_start = on_start                   # called once per server, with its spec
        self._servers = servers                    # tests name their own
        self._specs: dict[str, ServerSpec | None] = {}
        self._clients: dict[str, _Client] = {}
        self._retiring: list[threading.Thread] = []
        self._failures: dict[str, int] = {}
        self._off: dict[str, str] = {}             # language -> why it was switched off
        self._announced: set[str] = set()
        self._last: dict[str, tuple[str, list]] = {}   # file -> (text, diagnostics)
        self._lock = threading.Lock()
        self._closed = False

    def _spec(self, language: str) -> ServerSpec | None:
        if language not in self._specs:
            self._specs[language] = (self._servers or {}).get(language) \
                if self._servers is not None else find(language)
        return self._specs[language]

    def _fail(self, language: str, why: str) -> str:
        n = self._failures[language] = self._failures.get(language, 0) + 1
        client = self._clients.get(language)
        if n >= MAX_FAILURES:
            self._off[language] = why
        if client is not None and (client.dead or n >= MAX_FAILURES):
            self._clients.pop(language, None)
            # A failed server may ignore shutdown. Release the edit immediately
            # and join the cleanup before closing its workspace.
            worker = threading.Thread(target=client.close, name="kaos-lsp-stop", daemon=True)
            try:
                worker.start()
            except RuntimeError:
                client.close()
            else:
                self._retiring = [t for t in self._retiring if t.is_alive()] + [worker]
        return why

    def check(self, path: str) -> tuple[list | None, str, str]:
        """``(diagnostics, server name, why not)`` for one file. ``diagnostics``
        is None when there is nothing to say: no server for this kind of file,
        or the server did not answer in time. Never raises."""
        try:
            with self._lock:
                return self._check(path)
        except Exception as e:  # noqa: BLE001 — diagnostics never break a tool
            return None, "", f"the language server could not be used ({type(e).__name__})"

    def _check(self, path: str) -> tuple[list | None, str, str]:
        if self._closed:
            return None, "", "this conversation has ended"
        target = self.ws.resolve(path)
        entry = LANGUAGES.get(target.suffix.lower())
        if entry is None:
            return None, "", f"no language server is known for {target.suffix or 'this'} files"
        language, language_id = entry
        spec = self._spec(language)
        if spec is None:
            return None, "", f"no {language} language server is installed on this machine"
        if language in self._off:
            return None, spec.name, (f"{spec.name} was switched off for this conversation: "
                                     f"{self._off[language]}")
        if not target.is_file() or target.stat().st_size > MAX_FILE_BYTES:
            return None, spec.name, "the file is missing or too large to check"
        text = target.read_text(encoding="utf-8", errors="replace")

        client = self._clients.get(language)
        if client is not None and client.dead:
            self._fail(language, "it stopped unexpectedly")
            client = None
            if language in self._off:
                return None, spec.name, f"{spec.name} stopped unexpectedly"
        if client is None:
            try:
                client = self._clients[language] = _Client(spec, self.ws)
            except Exception as e:  # noqa: BLE001 — not startable here
                return None, spec.name, self._fail(
                    language, f"it could not be started ({type(e).__name__})")
        started = time.monotonic()
        if not client.wait_ready(started + (self.wait if client.ready else self.start_wait)):
            return None, spec.name, self._fail(
                language, "it stopped while starting" if client.dead
                else "it did not start in time")
        if language not in self._announced:
            self._announced.add(language)
            if self.on_start is not None:
                try:
                    self.on_start(spec)
                except Exception:  # noqa: BLE001
                    pass
        key = str(target)
        found = client.check(target, text, language_id, time.monotonic() + self.wait)
        if found is None:
            last = self._last.get(key)
            if not client.dead and last is not None and last[0] == text:
                return last[1], spec.name, ""       # nothing changed, so nothing new was said
            return None, spec.name, self._fail(
                language, "it stopped unexpectedly" if client.dead
                else "it did not answer in time")
        self._failures[language] = 0
        self._last[key] = (text, found)
        if len(self._last) > 200:
            self._last.pop(next(iter(self._last)))
        return found, spec.name, ""

    def after_edit(self, path: str) -> str:
        """The block to add to an edit's result: empty when the file is clean,
        when no server covers it, or when the server had nothing in time."""
        found, server, _ = self.check(path)
        if not found:
            return ""
        try:
            return render(found, self.ws.rel(path), server)
        except Exception:  # noqa: BLE001
            return ""

    def report(self, path: str) -> str:
        """What the ``diagnostics`` tool answers: always says something."""
        found, server, why = self.check(path)
        try:
            rel = self.ws.rel(path)
        except Exception:  # noqa: BLE001
            rel = str(path)
        if found is None:
            return f"[no diagnostics for {rel}: {why}]"
        return render(found, rel, server) or f"[no problems found in {rel} ({server})]"

    def close(self) -> None:
        with self._lock:
            self._closed = True
            clients, self._clients = list(self._clients.values()), {}
            retiring, self._retiring = self._retiring, []
        for worker in retiring:
            worker.join()
        for client in clients:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass


def attach(registry, workspace: Workspace, *, on_start=None) -> Diagnostics | None:
    """Give a conversation's tool registry diagnostics: edits report what the
    language server found and a ``diagnostics`` tool is added. Returns None,
    changing nothing, when it is switched off or no server is installed."""
    tools = getattr(registry, "workspace_tools", None)
    if tools is None or not enabled() or not available():
        return None
    from kaos.harness.tools import diagnostics_tool
    tools.lsp = Diagnostics(workspace, on_start=on_start)
    registry.register(diagnostics_tool(tools))
    return tools.lsp
