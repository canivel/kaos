"""Workspace — a real working directory an agent can edit and run code in.

The pre-harness loop was split-brained: files lived in the SQLite VFS while
``shell_exec`` ran on the host, so an agent could not run what it wrote. A
Workspace fixes that by making one real directory the single source of truth:

- **Containment.** Every path a tool touches is resolved against the root and
  refused if it escapes it.
- **Sandboxed shell.** Commands run with writes confined to the workspace (and
  temp dirs) via ``sandbox-exec`` on macOS or ``bwrap`` on Linux. When neither
  is usable the sandbox mode degrades to ``none`` and says so — it never
  claims a sandbox it does not have (``strict=True`` refuses to run instead).
  Windows has neither, so there it is always ``none``; what differs on Windows
  (the shell, ending a process tree) lives in ``kaos.harness.hostos``.
  Inside the sandbox the repository's ``.git/hooks`` and ``.git/config`` stay
  read-only (they would run code later, outside it) and credentials
  (``~/.ssh``, ``~/.aws``, ``~/.gnupg``, ``~/.config/gh``, ``~/.netrc``, saved
  connector sign-ins) cannot be read. Background commands get the same rules
  and are stopped by ``Workspace.close()``.
- **Journal mirror.** File writes are mirrored into the agent's KAOS VFS and
  every command lands in the event journal, so the SQLite file stays the
  audit trail.
- **Snapshots / undo.** A shadow git repository (outside the workspace, never
  touching the project's own ``.git``) records the tree before each turn, so
  any turn can be diffed or rolled back.
- **Worktrees.** ``Workspace.worktree`` gives a candidate its own isolated
  checkout — the unit of isolation for the consensus builder.
"""

from __future__ import annotations

import codecs
import hashlib
import os
import platform
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import weakref
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from kaos.harness import hostos

if TYPE_CHECKING:
    from kaos.core import Kaos

MAX_MIRROR_BYTES = 1_000_000
MAX_OUTPUT_CHARS = 30_000
MAX_BACKGROUND = 8                 # background commands running at once
MAX_BACKGROUND_OUTPUT = 200_000    # unread characters kept per background command

_commit_turn = ContextVar("kaos_commit_turn", default=False)


@contextmanager
def commit_environment(enabled):
    """Scope defaults to this turn and its worker threads, never the host process."""
    token = _commit_turn.set(enabled)
    try:
        yield
    finally:
        _commit_turn.reset(token)


def _command_env(env):
    defaults = {"PYTHONDONTWRITEBYTECODE": "1"} if _commit_turn.get() else {}
    return {**os.environ, **defaults, **(env or {})}


_SNAPSHOT_ENV = {
    "GIT_AUTHOR_NAME": "kaos",
    "GIT_AUTHOR_EMAIL": "kaos@localhost",
    "GIT_COMMITTER_NAME": "kaos",
    "GIT_COMMITTER_EMAIL": "kaos@localhost",
}


# A snapshot uses several git commands against one shared index. Different
# Desk threads can reach this from executor threads for the same project.
_SNAPSHOT_LOCKS = tuple(threading.RLock() for _ in range(64))


class WorkspaceError(Exception):
    """A workspace operation was refused or failed."""


@dataclass
class CommandResult:
    returncode: int
    output: str
    timed_out: bool = False
    sandbox: str = "none"
    interrupted: bool = False

    def render(self) -> str:
        out = self.output
        if len(out) > MAX_OUTPUT_CHARS:
            half = MAX_OUTPUT_CHARS // 2
            out = (out[:half] + f"\n… [{len(out) - MAX_OUTPUT_CHARS} chars elided] …\n"
                   + out[-half:])
        if self.interrupted:
            pass                            # the output already ends with [interrupted]
        elif self.timed_out:
            out += "\n[command timed out]"
        elif self.returncode != 0:
            out += f"\n[exit code {self.returncode}]"
        return out or "[no output]"


def scope_key(root: str | os.PathLike) -> str:
    """What lessons and memory are kept under for this folder: its project's
    scope when the folder belongs to a project (``kaos.harness.projects``),
    else the repository's top folder, else the folder itself."""
    p = Path(root).resolve()
    try:
        from kaos.harness import projects
        project = projects.find(p)
        if project is not None:
            return str(project["scope"])
    except Exception:  # noqa: BLE001 — an unreadable list never breaks a workspace
        pass
    try:
        top = subprocess.run(
            ["git", "-C", str(p), "rev-parse", "--path-format=absolute",
             "--git-common-dir"],
            capture_output=True, text=True, timeout=10,
        )
        if top.returncode == 0 and top.stdout.strip():
            common = Path(top.stdout.strip())
            # the common dir is <repo>/.git for both the main checkout and
            # every worktree, so all worktrees share one scope
            return str(common.parent if common.name == ".git" else common)
    except (OSError, subprocess.SubprocessError):
        pass
    return str(p)


def _kaos_home() -> Path:
    home = Path(os.environ.get("KAOS_HOME", Path.home() / ".kaos"))
    home.mkdir(parents=True, exist_ok=True)
    return home


_SANDBOX_PROBE: dict[str, bool] = {}


def detect_sandbox() -> str:
    """Which sandbox mechanism actually works here: 'seatbelt', 'bwrap', 'none'."""
    system = platform.system()
    if system == "Darwin" and shutil.which("sandbox-exec"):
        if "seatbelt" not in _SANDBOX_PROBE:
            try:
                r = subprocess.run(
                    ["sandbox-exec", "-p", "(version 1)(allow default)", "/usr/bin/true"],
                    capture_output=True, timeout=10,
                )
                _SANDBOX_PROBE["seatbelt"] = r.returncode == 0
            except (OSError, subprocess.SubprocessError):
                _SANDBOX_PROBE["seatbelt"] = False
        if _SANDBOX_PROBE["seatbelt"]:
            return "seatbelt"
    if system == "Linux" and shutil.which("bwrap"):
        if "bwrap" not in _SANDBOX_PROBE:
            try:
                r = subprocess.run(
                    ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "true"],
                    capture_output=True, timeout=10,
                )
                _SANDBOX_PROBE["bwrap"] = r.returncode == 0
            except (OSError, subprocess.SubprocessError):
                _SANDBOX_PROBE["bwrap"] = False
        if _SANDBOX_PROBE["bwrap"]:
            return "bwrap"
    return "none"


def _real(paths) -> list[str]:
    seen, out = set(), []
    for p in paths:
        for cand in (os.path.abspath(str(p)), os.path.realpath(str(p))):
            if cand not in seen:
                seen.add(cand)
                out.append(cand)
    return out


def secret_paths() -> list[str]:
    """Credentials a sandboxed command may not read: SSH, AWS and GnuPG keys,
    the GitHub CLI's token, ``.netrc`` and saved connector sign-ins."""
    home = Path.home()
    paths = [home / ".ssh", home / ".aws", home / ".gnupg", home / ".config" / "gh",
             home / ".netrc", home / ".kaos" / "connector_auth"]
    if os.environ.get("KAOS_HOME"):
        paths.append(Path(os.environ["KAOS_HOME"]) / "connector_auth")
    return _real(paths)


def git_guard_paths(writable: list[str]) -> list[str]:
    """Inside the writable paths, what stays read-only: a repository's hooks
    and its config. Both run code or redirect git *later*, outside the
    sandbox, when the person next uses the repository. Ordinary git work
    (add, commit, branch, stash) writes neither."""
    out: list[str] = []
    for p in writable:
        base = Path(p)
        git_dirs = [base / ".git"]
        if base.name == ".git" or ((base / "HEAD").is_file() and (base / "objects").is_dir()):
            git_dirs.append(base)          # the path is itself a git directory
        for g in git_dirs:
            out += [str(g / "hooks"), str(g / "config"), str(g / "config.worktree")]
    return _real(out)


def _seatbelt_profile(writable: list[str], network: bool) -> str:
    def q(p: str) -> str:
        return p.replace("\\", "\\\\").replace('"', '\\"')

    rules = ["(version 1)", "(allow default)", "(deny file-write*)"]
    subpaths = " ".join(f'(subpath "{q(p)}")' for p in writable)
    rules.append(
        f"(allow file-write* {subpaths} "
        '(literal "/dev/null") (literal "/dev/zero") (literal "/dev/random") '
        '(literal "/dev/urandom") (literal "/dev/tty") (subpath "/dev/fd") '
        '(regex #"^/dev/ttys[0-9]+$") (literal "/dev/ptmx"))'
    )
    # later rules win: these hold even inside a writable path
    guard = " ".join(f'(subpath "{q(p)}")' for p in git_guard_paths(writable))
    if guard:
        rules.append(f"(deny file-write* {guard})")
    secrets = " ".join(f'(subpath "{q(p)}")' for p in secret_paths())
    if secrets:
        rules.append(f"(deny file-read* file-write* {secrets})")
    if not network:
        rules.append("(deny network*)")
    return "\n".join(rules)


def _bwrap_args(writable: list[str], network: bool) -> list[str]:
    args = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for p in writable:
        if os.path.exists(p):
            args += ["--bind", p, p]
    # later mounts win: these hold even inside a writable path
    for p in git_guard_paths(writable):
        if os.path.exists(p):
            args += ["--ro-bind", p, p]
    for p in secret_paths():
        if os.path.isdir(p):
            args += ["--tmpfs", p]                    # an empty directory in its place
        elif os.path.exists(p):
            args += ["--ro-bind", "/dev/null", p]     # an empty file in its place
    if not network:
        args.append("--unshare-net")
    return args


def _signal_tree(proc: subprocess.Popen, sig: int) -> None:
    """Signal a process started with ``hostos.spawn_kwargs()`` and everything
    in its group. Only while the leader is not reaped yet: until then its pid
    (the group id) cannot have been given to an unrelated process. On Windows
    the tree is ended with taskkill whatever the signal."""
    if proc.returncode is not None:
        return
    force = sig == getattr(signal, "SIGKILL", 9)
    if not hostos.signal_tree(proc.pid, force=force) and hostos.is_windows():
        try:
            proc.kill()                        # taskkill failed: at least the leader
        except (ProcessLookupError, PermissionError, OSError):
            pass


def _kill_tree(proc: subprocess.Popen, grace: float = 2.0, reap: bool = True) -> None:
    """Ask the whole tree to stop, then make it. With ``reap=False`` the
    caller's own ``communicate``/``wait`` collects the process (another thread
    is already waiting on it)."""
    _signal_tree(proc, signal.SIGTERM)
    if not reap:
        # the waiting thread reaps; make sure it has something to reap
        timer = threading.Timer(grace, _signal_tree, (proc, getattr(signal, "SIGKILL", 9)))
        timer.daemon = True
        timer.start()
        return
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and not _exited(proc):
        time.sleep(0.05)
    _signal_tree(proc, getattr(signal, "SIGKILL", signal.SIGTERM))   # stragglers too
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _exited(proc: subprocess.Popen) -> bool:
    """Has the process ended? Asked without reaping it where the system
    allows, so its group can still be signalled safely afterwards."""
    if proc.returncode is not None:
        return True
    if hasattr(os, "waitid"):
        try:
            return os.waitid(os.P_PID, proc.pid,
                             os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
        except (ChildProcessError, OSError):
            pass
    return proc.poll() is not None


def _drain(proc: subprocess.Popen) -> str:
    """What a killed foreground command printed before it died."""
    try:
        out, _ = proc.communicate(timeout=5)
        return out or ""
    except subprocess.TimeoutExpired as e:      # something escaped the group and holds the pipe
        raw = e.stdout or ""
        if proc.stdout:
            proc.stdout.close()
        return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw


class _Background:
    """One background command: its process and a bounded buffer of what it
    printed since the last read."""

    def __init__(self, bid: str, command: str, proc: subprocess.Popen):
        self.id, self.command, self.proc = bid, command, proc
        self._buf = ""
        self._dropped = 0
        self._lock = threading.Lock()
        self.reader = threading.Thread(target=self._pump, name=f"kaos-{bid}", daemon=True)
        self.reader.start()

    def _pump(self) -> None:
        decode = codecs.getincrementaldecoder("utf-8")("replace")
        fd = self.proc.stdout.fileno()
        while True:
            try:
                chunk = os.read(fd, 8192)
            except (OSError, ValueError):
                break
            if not chunk:
                break
            text = decode.decode(chunk)
            with self._lock:
                self._buf += text
                over = len(self._buf) - MAX_BACKGROUND_OUTPUT
                if over > 0:                    # keep the newest output
                    self._buf = self._buf[over:]
                    self._dropped += over

    def read(self) -> tuple[str, int]:
        with self._lock:
            out, dropped = self._buf, self._dropped
            self._buf, self._dropped = "", 0
        return out, dropped

    def running(self) -> bool:
        return not _exited(self.proc)

    def returncode(self) -> int | None:
        if not _exited(self.proc):
            return None
        if self.proc.returncode is None and hasattr(os, "waitid"):
            try:
                info = os.waitid(os.P_PID, self.proc.pid,
                                 os.WEXITED | os.WNOHANG | os.WNOWAIT)
                if info is not None:
                    return info.si_status if info.si_code == os.CLD_EXITED \
                        else -info.si_status
            except (ChildProcessError, OSError):
                pass
        return self.proc.poll()

    def stop(self) -> None:
        _kill_tree(self.proc)
        self.reader.join(timeout=2)
        try:
            if self.proc.stdout:
                self.proc.stdout.close()
        except OSError:
            pass


def _stop_all(background: dict) -> None:
    for b in list(background.values()):
        try:
            b.stop()
        except Exception:  # noqa: BLE001 — stop the others regardless
            pass
    background.clear()


class Workspace:
    """A contained, journaled, snapshot-able working directory."""

    def __init__(
        self,
        root: str | os.PathLike,
        afs: "Kaos | None" = None,
        agent_id: str | None = None,
        *,
        sandbox: str = "auto",      # auto | seatbelt | bwrap | none
        strict: bool = False,       # True: refuse to run unsandboxed
        network: bool = True,
        extra_writable: list[str] | None = None,
    ):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise WorkspaceError(f"workspace root is not a directory: {self.root}")
        self.afs = afs
        self.agent_id = agent_id
        self.network = network
        self.strict = strict
        self.sandbox = detect_sandbox() if sandbox == "auto" else sandbox
        # Only disposable regression copies get a Windows AppContainer.
        # Live workspace commands must continue to report their actual isolation.
        self.check_sandbox = ("appcontainer" if sandbox == "auto" and hostos.is_windows()
                              else self.sandbox)
        if strict and self.sandbox == "none":
            raise WorkspaceError(
                "strict sandboxing requested but no sandbox mechanism is "
                "available on this machine (need sandbox-exec or bwrap"
                + ("; Windows has neither)" if hostos.is_windows() else ")")
            )
        self._extra_writable = [str(Path(p).resolve()) for p in (extra_writable or [])]
        self.scope = scope_key(self.root)
        # run() works in a worker thread while interrupt()/close() are called
        # from the event loop: everything below is guarded by this lock
        self._lock = threading.RLock()
        self._foreground: dict[subprocess.Popen, bool] = {}    # proc -> interrupted
        self._background: dict[str, _Background] = {}
        self._bg_seq = 0
        self._closed = False
        self._finalizer = None

    # ── binding ──────────────────────────────────────────────────────

    def bind(self, afs: "Kaos", agent_id: str) -> "Workspace":
        self.afs, self.agent_id = afs, agent_id
        return self

    def _journal(self, event_type: str, payload: dict) -> None:
        if self.afs is None or self.agent_id is None:
            return
        try:
            self.afs.events.log(self.agent_id, event_type, payload)
            self.afs.conn.commit()
        except Exception:  # noqa: BLE001 — the journal must never break a tool
            pass

    # ── paths ────────────────────────────────────────────────────────

    def resolve(self, path: str | os.PathLike) -> Path:
        """Resolve ``path`` inside the workspace or raise WorkspaceError."""
        p = Path(path)
        if not p.is_absolute():
            p = self.root / p
        p = Path(os.path.normpath(str(p)))
        real = p.resolve() if p.exists() else p.parent.resolve() / p.name
        if real != self.root and self.root not in real.parents:
            raise WorkspaceError(f"path escapes the workspace: {path}")
        if hostos.is_windows() and any(
                hostos.odd_windows_name(part) for part in real.relative_to(self.root).parts):
            # `config::$DATA`, `config.` and `config ` all open `config` there:
            # a name like that would walk past every check made on names
            raise WorkspaceError(
                f"{path}: a name with ':' or a trailing dot or space is not used here")
        return real

    def rel(self, path: str | os.PathLike) -> str:
        """The path inside the workspace, with forward slashes on every system
        (the form git and the journal use)."""
        return self.resolve(path).relative_to(self.root).as_posix()

    # ── files ────────────────────────────────────────────────────────

    def read_text(self, path: str) -> str:
        p = self.resolve(path)
        if not p.is_file():
            raise WorkspaceError(f"no such file: {path}")
        return p.read_text(encoding="utf-8", errors="replace")

    def write_text(self, path: str, content: str, *, create: bool = False) -> int:
        p = self.resolve(path)
        # the same two places a sandboxed command may not write: they run code
        # or redirect git later, when the person (or git_push) uses the repository
        for g in git_guard_paths([str(self.root)]):
            if hostos.same_or_inside(p, g):
                raise WorkspaceError(
                    f"{path} is git's own hooks or config. An agent does not change "
                    "those; ask the person to.")
        p.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8")
        if create:
            if (self.root / path) != p:
                raise WorkspaceError("Cannot create a file through a symlink")
            with p.open("xb") as file:
                file.write(data)
        else:
            p.write_bytes(data)
        self._mirror(p, data)
        return len(data)

    def _mirror(self, p: Path, data: bytes) -> None:
        """Mirror a written file into the agent's VFS (audit + checkpoints)."""
        if self.afs is None or self.agent_id is None:
            return
        rel = "/" + p.relative_to(self.root).as_posix()
        try:
            if len(data) <= MAX_MIRROR_BYTES:
                self.afs.write(self.agent_id, rel, data)
            else:
                self._journal("file_write", {"path": rel, "size": len(data),
                                             "mirrored": False})
        except Exception:  # noqa: BLE001
            pass

    # ── shell ────────────────────────────────────────────────────────

    def _writable_paths(self) -> list[str]:
        paths = [str(self.root), tempfile.gettempdir(), "/tmp", "/private/tmp",
                 "/private/var/folders", "/var/folders"]
        # a git worktree keeps its index/refs in the main repo's .git — allow
        # that so `git add/commit` works inside the sandbox
        try:
            r = subprocess.run(
                ["git", "-C", str(self.root), "rev-parse", "--path-format=absolute",
                 "--git-common-dir"], capture_output=True, text=True, timeout=10)
            if r.returncode == 0 and r.stdout.strip():
                paths.append(r.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
        for cache in (".cache", ".npm", ".cargo", ".local/share/uv", "Library/Caches"):
            paths.append(str(Path.home() / cache))
        paths.extend(self._extra_writable)
        seen, out = set(), []
        for p in paths:
            rp = os.path.realpath(p)
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
        return out

    def _wrap(self, command: str, pipefail: bool = False, *,
              writable: list[str] | None = None) -> list[str]:
        # non-login shell: the command sees exactly the environment KAOS was
        # started in (an activated venv stays activated). bash here, PowerShell
        # (or Git Bash, when the person chose it) on Windows.
        shell = hostos.shell_argv(command, pipefail)
        if self.sandbox == "seatbelt":
            return ["sandbox-exec", "-p",
                    _seatbelt_profile(writable or self._writable_paths(), self.network), *shell]
        if self.sandbox == "bwrap":
            writable = writable or self._writable_paths()
            # a mount can only protect what exists, so make sure the hooks
            # directory does (git creates it empty on init anyway)
            for p in git_guard_paths(writable):
                if p.endswith(os.sep + "hooks") and os.path.isdir(os.path.dirname(p)):
                    try:
                        os.makedirs(p, exist_ok=True)
                    except OSError:
                        pass
            return [*_bwrap_args(writable, self.network), "--chdir", str(self.root), *shell]
        return shell

    def run(self, command: str, timeout: int = 120, cwd: str | None = None,
            env: dict | None = None, pipefail: bool = False) -> CommandResult:
        """Run a shell command in the workspace, sandboxed when possible.

        ``pipefail`` makes a pipeline fail when any stage fails — used for
        verification, where ``pytest | tail`` must not report tail's exit 0."""
        workdir = self.resolve(cwd) if cwd else self.root
        return self._execute(self._wrap(command, pipefail), command, timeout, workdir,
                             _command_env(env), self.sandbox)

    def run_argv(self, argv: list[str], timeout: int = 120) -> CommandResult:
        """Run one program with these arguments under the same rules as
        ``run`` (sandboxed when there is a sandbox, journaled). For KAOS's own
        fixed commands, where quoting for the shell would be the only reason
        to build a line: PowerShell and bash quote differently, so where the
        shell is PowerShell the program is started without one."""
        argv = [str(a) for a in argv]
        if hostos.is_powershell():
            try:
                real = hostos.resolve_argv(argv)
            except hostos.UnsafeBatchArgument as e:
                return CommandResult(126, f"{e}\n", False, self.sandbox, False)
            return self._execute(real, shlex.join(argv), timeout, self.root,
                                 dict(os.environ), self.sandbox)
        return self.run(shlex.join(argv), timeout=timeout)

    def run_direct(self, argv: list[str], timeout: int = 300) -> CommandResult:
        """Run one program with these exact arguments: no shell, no sandbox.

        Only for the fixed git and GitHub calls in ``kaos.harness.remote``,
        which need the person's own sign-in and are approved by the person
        first. Never pass it text an agent wrote as a command line."""
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1",
               "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1", "GIT_PAGER": "cat",
               "GH_PAGER": "cat", "PAGER": "cat"}
        try:
            real = hostos.resolve_argv(argv)      # gh/git by full path on Windows
        except hostos.UnsafeBatchArgument as e:
            return CommandResult(126, f"{e}\n", False, "none", False)
        return self._execute(real, shlex.join(str(a) for a in argv),
                             timeout, self.root, env, "none")

    def _execute(self, argv: list[str], command: str, timeout: int, workdir: Path,
                 full_env: dict, sandbox: str) -> CommandResult:
        timed_out = interrupted = False
        # its own process group, so a timeout or interrupt() stops the whole
        # tree (a test runner's children, a server it started), not just the shell.
        # It also has no terminal, so nothing can stop to ask for a password.
        try:
            proc = subprocess.Popen(
                argv, cwd=str(workdir), env=full_env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                **hostos.spawn_kwargs(),
            )
        except FileNotFoundError:
            return CommandResult(127, f"{argv[0]}: not installed on this machine\n",
                                 False, sandbox, False)
        with self._lock:
            self._foreground[proc] = False
        try:
            try:
                out, _ = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_tree(proc)
                out = _drain(proc)
            rc = proc.returncode
        finally:
            with self._lock:
                interrupted = self._foreground.pop(proc, False)
        out = out or ""
        if interrupted:
            timed_out, rc = False, 130
            out += ("" if not out or out.endswith("\n") else "\n") + "[interrupted]\n"
        elif timed_out:
            rc = 124
        result = CommandResult(rc, out, timed_out, sandbox, interrupted)
        self._journal("command", {
            "command": command[:2000], "returncode": rc, "timed_out": timed_out,
            "interrupted": interrupted, "sandbox": sandbox, "output_chars": len(out),
        })
        return result

    def interrupt(self) -> int:
        """Stop the foreground command(s) running in ``run`` right now, with
        everything they started. The interrupted ``run`` returns exit code
        130 and the output so far followed by ``[interrupted]``. Safe to call
        from another thread, and when nothing is running. Background commands
        are not touched (``close`` stops those). Returns how many were stopped."""
        with self._lock:
            procs = list(self._foreground)
            for p in procs:
                self._foreground[p] = True
        for p in procs:
            _kill_tree(p, reap=False)      # run()'s own thread collects it
        return len(procs)

    # ── background commands ──────────────────────────────────────────

    def start_background(self, command: str, cwd: str | None = None,
                         env: dict | None = None) -> str:
        """Start a long-running command (a dev server, a watcher) under the
        same sandbox as ``run`` and return its id at once. Read it with
        ``background_output`` and end it with ``stop_background``; ``close``
        ends all of them."""
        workdir = self.resolve(cwd) if cwd else self.root
        with self._lock:
            if self._closed:
                raise WorkspaceError("this workspace is closed; no new background commands")
            running = [b for b in self._background.values() if b.running()]
            if len(running) >= MAX_BACKGROUND:
                raise WorkspaceError(
                    f"{MAX_BACKGROUND} background commands are already running "
                    f"({', '.join(b.id for b in running)}). Stop one with bash_stop first.")
            # make room: forget finished commands, oldest first
            for old in [b for b in self._background.values() if not b.running()]:
                if len(self._background) < MAX_BACKGROUND:
                    break
                old.stop()
                del self._background[old.id]
            self._bg_seq += 1
            bid = f"bg{self._bg_seq}"
            proc = subprocess.Popen(
                self._wrap(command), cwd=str(workdir), env=_command_env(env),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, **hostos.spawn_kwargs(),
            )
            self._background[bid] = _Background(bid, command, proc)
            if self._finalizer is None:
                # last resort when nobody calls close(): at garbage collection or exit
                self._finalizer = weakref.finalize(self, _stop_all, self._background)
        self._journal("command", {"command": command[:2000], "background": bid,
                                  "sandbox": self.sandbox})
        return bid

    def _bg(self, bid: str) -> "_Background":
        with self._lock:
            b = self._background.get(str(bid).strip())
            known = ", ".join(self._background) or "none"
        if b is None:
            raise WorkspaceError(f"no background command with id '{bid}'. Known ids: {known}.")
        return b

    def background_output(self, bid: str) -> dict:
        """Output since the last read, and whether the command still runs:
        ``{"id", "command", "running", "returncode", "output", "dropped"}``.
        ``dropped`` counts characters lost because nobody read in time."""
        b = self._bg(bid)
        if not b.running():
            b.reader.join(timeout=1)       # let the last lines arrive
        output, dropped = b.read()
        return {"id": b.id, "command": b.command, "running": b.running(),
                "returncode": b.returncode(), "output": output, "dropped": dropped}

    def stop_background(self, bid: str) -> dict:
        """Stop one background command and everything it started. Returns the
        same shape as ``background_output`` with the last of its output."""
        b = self._bg(bid)
        was_running = b.running()
        b.stop()
        output, dropped = b.read()
        with self._lock:
            self._background.pop(b.id, None)
        self._journal("command_stopped", {"background": b.id, "was_running": was_running})
        return {"id": b.id, "command": b.command, "running": False,
                "returncode": b.returncode(), "output": output, "dropped": dropped,
                "was_running": was_running}

    def background(self) -> list[dict]:
        """The background commands this workspace holds (for a UI)."""
        with self._lock:
            items = list(self._background.values())
        return [{"id": b.id, "command": b.command, "running": b.running(),
                 "returncode": b.returncode()} for b in items]

    def close(self) -> None:
        """Stop every background command. Idempotent, safe to call when there
        are none and from any thread. The workspace's files and snapshots stay
        usable; only new background commands are refused afterwards."""
        with self._lock:
            self._closed = True
            items = list(self._background.values())
            self._background.clear()
        _stop_all({b.id: b for b in items})

    def __enter__(self) -> "Workspace":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ── snapshots (shadow git) ───────────────────────────────────────

    @property
    def _shadow_dir(self) -> Path:
        digest = hashlib.sha256(str(self.root).encode()).hexdigest()[:16]
        return _kaos_home() / "snapshots" / f"{digest}.git"

    def _shadow(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        env = {**os.environ, **_SNAPSHOT_ENV,
               "GIT_DIR": str(self._shadow_dir), "GIT_WORK_TREE": str(self.root)}
        env.pop("GIT_INDEX_FILE", None)
        # Git patches contain both protocol newlines and file bytes. Text
        # mode would normalize the file content before another worker applies it.
        patch = "--binary" in args
        r = subprocess.run(["git", *args], cwd=str(self.root), env=env,
                           capture_output=True, text=not patch, timeout=120)
        if patch:
            r.stdout = r.stdout.decode("utf-8")
            r.stderr = r.stderr.decode("utf-8", errors="replace")
        if check and r.returncode != 0:
            raise WorkspaceError(f"snapshot git {' '.join(args)} failed: {r.stderr.strip()}")
        return r

    _EXCLUDES = (".git\n.kaos/\n*.db\n*.db-wal\n*.db-shm\n__pycache__/\n*.pyc\n"
                 "node_modules/\n.venv/\n.pytest_cache/\n.ruff_cache/\n.mypy_cache/\n")

    def _ensure_shadow(self) -> str | None:
        fresh = not (self._shadow_dir / "HEAD").exists()
        if fresh:
            self._shadow_dir.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", "--bare", "-q", str(self._shadow_dir)],
                           check=True, capture_output=True, timeout=60)
        # never descend into the project's own .git; skip caches and deps
        info = self._shadow_dir / "info"
        info.mkdir(exist_ok=True)
        exclude = info / "exclude"
        rules = self._EXCLUDES
        nested = None
        # A custom KAOS_HOME can sit inside the checkout. Staging the object
        # store itself makes each successive snapshot grow exponentially.
        store = self._shadow_dir.parent.resolve()
        if store.is_relative_to(self.root):
            rel = store.relative_to(self.root).as_posix()
            if rel == "." or "\n" in rel or "\r" in rel:
                raise WorkspaceError("Choose a snapshot directory outside this workspace")
            literal = "".join(("\\" + c) if c in "\\*?[]" else c for c in rel)
            rules += f"/{literal}/\n"
            nested = f":(top,literal){rel}"
            if not fresh and (not exclude.exists() or exclude.read_text() != rules):
                # Upgrade old indexes without removing files from disk.
                self._shadow("rm", "-rf", "--cached", "--ignore-unmatch", "--", nested)
        if fresh or not exclude.exists() or exclude.read_text() != rules:
            exclude.write_text(rules)
        if fresh:
            self._shadow("config", "core.autocrlf", "false")
        return nested

    def snapshot(self, label: str = "") -> str:
        """Record the current tree. Returns a snapshot id (a commit sha)."""
        with _SNAPSHOT_LOCKS[hash(self._shadow_dir) % len(_SNAPSHOT_LOCKS)]:
            return self._snapshot_locked(label)

    def _snapshot_locked(self, label):
        self._ensure_shadow()
        self._shadow("add", "-A", ".")
        tree = self._shadow("write-tree").stdout.strip()
        parent = self._shadow("rev-parse", "-q", "--verify", "HEAD", check=False)
        args = ["commit-tree", tree, "-m", label or "snapshot"]
        if parent.returncode == 0 and parent.stdout.strip():
            args += ["-p", parent.stdout.strip()]
        sha = self._shadow(*args).stdout.strip()
        self._shadow("update-ref", "HEAD", sha)
        self._journal("snapshot", {"snapshot": sha, "label": label})
        return sha

    def diff(self, since: str, until: str | None = None, stat: bool = False,
             binary: bool = False) -> str:
        """Unified diff from snapshot ``since`` to ``until`` (default: the
        working tree as it is now)."""
        self._ensure_shadow()
        if until is None:
            until = self.snapshot("diff-probe")
        args = ["diff", "--no-color"]
        if stat:
            args.append("--stat")
        if binary:
            args.append("--binary")
        return self._shadow(*args, since, until).stdout

    def changed_files(self, since: str) -> list[str]:
        self._ensure_shadow()
        until = self.snapshot("diff-probe")
        out = self._shadow("diff", "--name-only", "-z", since, until).stdout
        return [path for path in out.split("\0") if path]

    def restore(self, snapshot: str) -> None:
        """Roll the working tree back to a snapshot (tracked + untracked,
        ignored files are left alone)."""
        nested = self._ensure_shadow()
        if nested and self._shadow("ls-tree", snapshot, "--", nested).stdout:
            raise WorkspaceError("Cannot restore a snapshot containing its own storage")
        self.snapshot("pre-restore")           # the undo is itself undoable
        self._shadow("read-tree", "--reset", "-u", snapshot)
        self._shadow("clean", "-fdq")
        self._shadow("update-ref", "HEAD", snapshot)
        self._journal("snapshot_restore", {"snapshot": snapshot})

    def has_snapshot(self, snapshot: str | None) -> bool:
        """True when ``snapshot`` is a snapshot this workspace still holds."""
        if not snapshot or not (self._shadow_dir / "HEAD").exists():
            return False
        return self._shadow("cat-file", "-e", f"{snapshot}^{{commit}}",
                            check=False).returncode == 0

    def _checkout_snapshot(self, snapshot: str, dest: Path,
                           paths: list[str] | None = None) -> None:
        """Write a snapshot's files (all, or just ``paths``) into ``dest``
        through a throwaway index, so the shadow repository's own index and
        HEAD are not touched."""
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, **_SNAPSHOT_ENV, "GIT_DIR": str(self._shadow_dir),
                   "GIT_WORK_TREE": str(dest), "GIT_INDEX_FILE": os.path.join(tmp, "index")}
            for args in (["read-tree", snapshot],
                         ["checkout-index", "-f", *(["--", *paths] if paths else ["-a"])]):
                r = subprocess.run(["git", *args], cwd=str(dest), env=env,
                                   capture_output=True, text=True, timeout=120)
                if r.returncode != 0:
                    raise WorkspaceError(
                        f"snapshot git {args[0]} failed: {r.stderr.strip()}")

    def restore_paths(self, snapshot: str, paths: list[str]) -> list[str]:
        """Put only ``paths`` back to how they were in ``snapshot`` (a file
        the snapshot does not have is removed). Everything else in the tree is
        left exactly as it is. Returns the paths that were put back."""
        self._ensure_shadow()
        rels = sorted({self.rel(p) for p in paths})
        if not rels:
            return []
        self.snapshot("pre-restore")           # the undo is itself undoable
        known = set(self._shadow("ls-tree", "-r", "--name-only", "-z", snapshot,
                                 "--", *rels).stdout.split("\0"))
        keep = [r for r in rels if r in known]
        if keep:
            self._checkout_snapshot(snapshot, self.root, keep)
        for r in rels:
            if r not in known:
                (self.root / r).unlink(missing_ok=True)
        self._journal("snapshot_restore", {"snapshot": snapshot, "paths": rels})
        return rels

    def apply_patch(self, patch: str) -> None:
        """Apply a unified diff produced by ``diff`` to this workspace."""
        if not patch.strip():
            return
        # Text stdin inserts CRs on Windows, including on Git's final
        # no-newline marker. Send the original UTF-8 patch bytes unchanged.
        data = patch.encode("utf-8")
        # Diffs are relative to this workspace. If Git discovers an enclosing
        # repository it can silently skip *every* file outside the nested prefix.
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(self.root.parent))
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            env.pop(key, None)
        r = subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", "-"],
                           cwd=str(self.root), env=env, input=data, capture_output=True, timeout=120)
        if r.returncode != 0:
            detail = r.stderr.decode("utf-8", errors="replace").strip()
            raise WorkspaceError(f"patch did not apply: {detail}")
        self._journal("patch_applied", {"bytes": len(data)})

    # ── worktrees ────────────────────────────────────────────────────

    def is_git_repo(self) -> bool:
        r = subprocess.run(["git", "-C", str(self.root), "rev-parse", "--is-inside-work-tree"],
                           capture_output=True, text=True, timeout=10)
        return r.returncode == 0 and r.stdout.strip() == "true"

    def worktree(self, name: str, snapshot: str | None = None) -> "Workspace":
        """Create an isolated copy of this workspace for one candidate.

        In a git repo this is a detached ``git worktree`` seeded with the
        *current* working-tree state (including uncommitted changes). Outside
        git it is a plain directory copy.

        With ``snapshot`` the copy holds the files exactly as that snapshot
        recorded them instead — the state *before* a turn, for a replay that
        must not start from a tree that already contains the answer.
        """
        if snapshot is not None and not self.has_snapshot(snapshot):
            raise WorkspaceError(f"no such snapshot in this workspace: {snapshot}")
        base = _kaos_home() / "worktrees" / hashlib.sha256(
            str(self.root).encode()).hexdigest()[:16]
        base.mkdir(parents=True, exist_ok=True)
        dest = base / name
        if dest.exists():
            self.remove_worktree(dest)
        if self.is_git_repo():
            r = subprocess.run(
                ["git", "-C", str(self.root), "worktree", "add", "--detach", "-q", str(dest)],
                capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                raise WorkspaceError(f"git worktree add failed: {r.stderr.strip()}")
        if snapshot is not None:
            dest.mkdir(parents=True, exist_ok=True)
            for child in dest.iterdir():       # keep only the checkout's .git link
                if child.name == ".git":
                    continue
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            self._checkout_snapshot(snapshot, dest)
        elif self.is_git_repo():
            # carry over uncommitted work so every candidate starts from what
            # the user actually has on disk
            diff = subprocess.run(["git", "-C", str(self.root), "diff", "HEAD", "--binary"],
                                  capture_output=True, text=True, timeout=120).stdout
            if diff.strip():
                subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], cwd=str(dest),
                               input=diff, text=True, capture_output=True, timeout=120)
            untracked = subprocess.run(
                ["git", "-C", str(self.root), "ls-files", "--others", "--exclude-standard"],
                capture_output=True, text=True, timeout=60).stdout.splitlines()
            for relp in untracked:
                src, dst = self.root / relp, dest / relp
                if src.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
        else:
            shutil.copytree(self.root, dest, symlinks=True,
                            ignore=shutil.ignore_patterns(".kaos", "*.db", "*.db-wal",
                                                          "*.db-shm", "node_modules",
                                                          ".venv", "__pycache__"))
        copy = Workspace(dest, self.afs, None, sandbox=self.sandbox,
                         network=self.network, extra_writable=self._extra_writable)
        copy.scope = self.scope         # a copy of a project is that project
        return copy

    def remove_worktree(self, dest: "Path | Workspace | None" = None) -> None:
        target = dest.root if isinstance(dest, Workspace) else Path(dest or self.root)
        r = subprocess.run(["git", "-C", str(target), "rev-parse", "--path-format=absolute",
                            "--git-common-dir"], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            main = Path(r.stdout.strip()).parent
            subprocess.run(["git", "-C", str(main), "worktree", "remove", "--force", str(target)],
                           capture_output=True, timeout=60)
        shutil.rmtree(target, ignore_errors=True)
