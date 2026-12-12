"""What differs between Windows and everything else, in one place.

The harness was written on macOS and Linux. Every choice that depends on the
operating system goes through a small function here, so each can be tested on
any machine by replacing ``is_windows`` and ``shutil.which`` and looking at the
exact argument list, creation flags and kill command it gives back.

On Windows:

- **Shell.** Commands run through PowerShell: ``pwsh`` when it is installed,
  else ``powershell.exe``. Git Bash is used instead when the person asks for it
  (``harness.shell: bash`` in kaos.yaml, or ``KAOS_SHELL=bash``) and it is
  found. WSL's ``bash.exe`` in System32 is never taken for Git Bash.
- **Process trees.** A command starts in its own process group with no console
  window; the tree is ended with ``taskkill /T /F /PID``. There is no polite
  stop first: a console program without a shared console cannot be sent one.
- **Sandbox.** There is none. ``detect_sandbox`` says ``none`` and everything
  that needs a real sandbox (background credit) stays off.
- **Owner-only files.** ``chmod`` means nothing there. The protection is the
  access list of the user profile that holds ``KAOS_HOME``; ``restrict_to_owner``
  does nothing and says so by returning False.
- **Programs.** ``claude``, ``codex``, ``gemini``, ``npx`` are ``.cmd`` shims,
  which only start when named in full, so ``resolve_argv`` looks the program up
  first. A ``.cmd`` file is run by ``cmd.exe``: an argument that ``cmd.exe``
  would read as syntax is refused rather than passed to it.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess

CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008

SHELL_ENV = "KAOS_SHELL"                  # the person's choice: "bash" or "powershell"

# what cmd.exe reads as syntax inside an argument, quoted or not
_BATCH_UNSAFE = re.compile(r'["%!^&|<>\r\n]')

# Put in front of every PowerShell command: UTF-8 output, and no progress
# records (Windows PowerShell writes them to a redirected stderr as XML).
_PS_PRELUDE = ("$ProgressPreference='SilentlyContinue'; "
               "try { [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false) } "
               "catch {}")
# `-Command` reports only 0 or 1 by itself; these hand back the real exit code.
_PS_EXIT = "if (-not $?) { if ($LASTEXITCODE) { exit $LASTEXITCODE }; exit 1 }"
# for verification: a failing program earlier in a pipeline fails the line
_PS_EXIT_STRICT = _PS_EXIT + "; if ($LASTEXITCODE) { exit $LASTEXITCODE }"


class UnsafeBatchArgument(OSError):
    """An argument that ``cmd.exe`` would read as syntax was about to be given
    to a ``.cmd``/``.bat`` program."""


def is_windows() -> bool:
    return os.name == "nt"


# ── programs ─────────────────────────────────────────────────────────

def which(program: str) -> str | None:
    """Full path of a program on PATH. On Windows this finds the ``.cmd`` and
    ``.exe`` forms (PATHEXT)."""
    return shutil.which(program)


def resolve_argv(argv: list[str], *, strict: bool = True) -> list[str]:
    """The argument list to hand to the system. Unchanged except on Windows,
    where the program is replaced by its full path (a ``.cmd`` shim does not
    start by its bare name without a shell, and KAOS does not use one).

    With ``strict``, arguments for a ``.cmd``/``.bat`` program may not contain
    anything ``cmd.exe`` treats as syntax: raises ``UnsafeBatchArgument``.
    Pass ``strict=False`` only for a command line a person configured."""
    argv = [str(a) for a in argv]
    if not argv or not is_windows():
        return argv
    found = which(argv[0])
    if found:
        argv = [found, *argv[1:]]
    if strict and argv[0].lower().endswith((".cmd", ".bat")):
        for a in argv[1:]:
            if _BATCH_UNSAFE.search(a):
                raise UnsafeBatchArgument(
                    f"{os.path.basename(argv[0])} is a batch file and this argument "
                    f"would be read by cmd.exe as syntax: {a[:80]!r}")
    return argv


# ── the shell ────────────────────────────────────────────────────────

def shell_preference() -> str:
    """What the person asked for: 'bash', 'powershell' or '' (no preference)."""
    return (os.environ.get(SHELL_ENV) or "").strip().lower()


def configure(config: dict | None) -> None:
    """Take ``harness.shell`` from kaos.yaml. An environment variable the
    person already set wins."""
    value = ((config or {}).get("harness") or {}).get("shell")
    if isinstance(value, str) and value.strip():
        os.environ.setdefault(SHELL_ENV, value.strip().lower())


def _is_wsl_launcher(path: str) -> bool:
    p = path.replace("/", "\\").lower()
    return "\\windows\\system32\\" in p or "\\windowsapps\\" in p


def find_git_bash() -> str | None:
    """Git for Windows' bash.exe, or None. Never WSL's launcher."""
    candidates: list[str] = []
    git = which("git")
    if git:
        # ...\Git\cmd\git.exe  or  ...\Git\bin\git.exe  ->  ...\Git\bin\bash.exe
        base = os.path.dirname(os.path.dirname(git))
        candidates.append(os.path.join(base, "bin", "bash.exe"))
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
        root = os.environ.get(var)
        if root:
            sub = ("Programs", "Git") if var == "LocalAppData" else ("Git",)
            candidates.append(os.path.join(root, *sub, "bin", "bash.exe"))
    for c in candidates:
        if os.path.isfile(c):
            return c
    on_path = which("bash")
    if on_path and not _is_wsl_launcher(on_path):
        return on_path
    return None


def shell() -> tuple[str, str]:
    """``(kind, program)`` for the shell commands run through.

    kind is ``bash`` or ``sh`` (POSIX rules apply), or ``pwsh`` /
    ``powershell`` (PowerShell rules apply)."""
    if not is_windows():
        if os.path.exists("/bin/bash"):
            return "bash", "/bin/bash"
        return "sh", "/bin/sh"
    if shell_preference() in ("bash", "git-bash", "gitbash"):
        bash = find_git_bash()
        if bash:
            return "bash", bash
    pwsh = which("pwsh")
    if pwsh:
        return "pwsh", pwsh
    return "powershell", which("powershell") or "powershell.exe"


def is_powershell() -> bool:
    return shell()[0] in ("pwsh", "powershell")


def shell_argv(command: str, pipefail: bool = False) -> list[str]:
    """The argument list that runs ``command`` as a shell line.

    A non-login, non-interactive shell with no profile: the command sees
    exactly the environment KAOS was started in."""
    kind, program = shell()
    if kind == "bash":
        return [program, "-c", ("set -o pipefail; " if pipefail else "") + command]
    if kind == "sh":
        return [program, "-c", command]
    script = "\n".join([_PS_PRELUDE, command, _PS_EXIT_STRICT if pipefail else _PS_EXIT])
    return [program, "-NoProfile", "-NonInteractive", "-Command", script]


def shell_description() -> str:
    """One sentence for the model about the shell it has. Empty where the
    shell is the bash (or sh) it expects anyway."""
    if not is_windows():
        return ""
    kind, _ = shell()
    if kind == "bash":
        return ("This is Windows; the shell is Git Bash (bash syntax, Unix-style "
                "paths such as /c/Users/me).")
    name = "PowerShell 7 (pwsh)" if kind == "pwsh" else "Windows PowerShell 5.1 (powershell.exe)"
    return (f"This is Windows; the shell is {name}, not bash. Write PowerShell: "
            "Get-ChildItem, Get-Content, Select-String, $env:NAME, `;` between "
            "commands" + ("" if kind == "pwsh" else " (`&&` does not exist here)") + ".")


# ── processes ────────────────────────────────────────────────────────

def spawn_kwargs(*, detached: bool = False) -> dict:
    """Keyword arguments for ``subprocess.Popen`` / ``asyncio.create_subprocess_exec``
    that give the child its own process group and no terminal.

    ``detached`` is for a child that must outlive this program."""
    if not is_windows():
        return {"start_new_session": True}
    if detached:
        return {"creationflags": DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP}
    return {"creationflags": CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW}


def kill_tree_argv(pid: int) -> list[str]:
    """The Windows command that ends a process and everything it started."""
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or ""
    exe = os.path.join(root, "System32", "taskkill.exe") if root else ""
    return [exe if exe and os.path.isfile(exe) else "taskkill", "/T", "/F", "/PID", str(int(pid))]


def signal_tree(pid: int, *, force: bool = False) -> bool:
    """Stop a process started with ``spawn_kwargs()`` and everything in its
    tree. ``force`` is SIGKILL instead of SIGTERM; on Windows both end the tree
    at once. Returns False when it could not be done (the caller may fall back
    to killing the one process). Never raises."""
    try:
        if not is_windows():
            sig = getattr(signal, "SIGKILL", signal.SIGTERM) if force else signal.SIGTERM
            os.killpg(pid, sig)
            return True
        r = subprocess.run(kill_tree_argv(pid), capture_output=True, timeout=15,
                           stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        return r.returncode == 0
    except (ProcessLookupError, PermissionError, OSError, subprocess.SubprocessError,
            ValueError):
        return False


# ── files ────────────────────────────────────────────────────────────

def restrict_to_owner(path: str | os.PathLike, *, directory: bool = False) -> bool:
    """Make a file (0600) or directory (0700) readable by its owner only.

    Returns True when that was done. On Windows nothing is changed and the
    answer is False: the file is as private as the user profile it lives in.
    Never raises."""
    if is_windows():
        return False
    try:
        os.chmod(path, 0o700 if directory else 0o600)
        return True
    except OSError:
        return False


def same_or_inside(path: str | os.PathLike, parent: str | os.PathLike) -> bool:
    """Is ``path`` the directory ``parent`` or something in it? Compared the
    way the system compares names (case does not matter on Windows)."""
    a, b = os.path.normcase(str(path)), os.path.normcase(str(parent))
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def odd_windows_name(part: str) -> bool:
    """A file name Windows quietly reads as another one: ``config::$DATA`` and
    ``config.`` and ``config `` all open ``config``. A guard that compares
    names must refuse these."""
    return ":" in part or (part not in (".", "..") and part != part.rstrip(". "))


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        if os.name == "nt":
            # On Windows signal 0 is CTRL_C_EVENT, not a liveness check.
            import _winapi
            # SYNCHRONIZE grants wait access only.
            handle = _winapi.OpenProcess(0x00100000, False, int(pid))
            try:
                return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
            finally:
                _winapi.CloseHandle(handle)
        os.kill(int(pid), 0)
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False
    return True
