"""First-run setup: what KAOS needs on this computer, and getting it.

``checks()`` looks; nothing is installed or changed. ``install(key)`` runs
one install command, and only ever after a person said yes to that exact
command (``kaos doctor fix`` asks, the app has a button per item). Commands that
would need an administrator password are shown for the person to run and are
never run from here.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

# What each program is for, in the words shown to the person.
ITEMS = [
    {"key": "git", "name": "Git", "program": "git", "required": True,
     "why": "keeps every change undoable and carries your team's shared memory"},
    {"key": "gh", "name": "GitHub CLI", "program": "gh", "required": False,
     "why": "pull requests and issues from a conversation (`/pr`, `/issue`)",
     "after": "then sign in once: gh auth login"},
    {"key": "claude", "name": "Claude Code", "program": "claude", "required": False,
     "model": True, "npm": "@anthropic-ai/claude-code",
     "why": "lets KAOS think with your Claude subscription",
     "after": "then run `claude` once and sign in", "url": "https://claude.com/claude-code"},
    {"key": "codex", "name": "Codex CLI", "program": "codex", "required": False,
     "model": True, "npm": "@openai/codex",
     "why": "lets KAOS think with your ChatGPT subscription",
     "after": "then run `codex` once and sign in", "url": "https://developers.openai.com/codex"},
    {"key": "gemini", "name": "Gemini CLI", "program": "gemini", "required": False,
     "model": True, "npm": "@google/gemini-cli",
     "why": "lets KAOS think with your Google account",
     "after": "then run `gemini` once and sign in",
     "url": "https://github.com/google-gemini/gemini-cli"},
    {"key": "bwrap", "name": "Bubblewrap", "program": "bwrap", "required": False,
     "only": "linux", "why": "the sandbox that keeps an agent's commands inside the project"},
]

_PACKAGES = {  # package names per manager
    "brew": {"git": "git", "gh": "gh"},
    "winget": {"git": "Git.Git", "gh": "GitHub.cli"},
    "apt-get": {"git": "git", "gh": "gh", "bwrap": "bubblewrap"},
    "dnf": {"git": "git", "gh": "gh", "bwrap": "bubblewrap"},
    "pacman": {"git": "git", "gh": "github-cli", "bwrap": "bubblewrap"},
}


def _platform() -> str:
    return "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux"


def install_command(item: dict, which=shutil.which) -> dict | None:
    """How to get one program here: ``{"argv", "text", "admin"}`` or None when
    this computer has no package manager KAOS knows. ``admin`` commands are
    for the person to run; KAOS does not."""
    key, plat = item["key"], _platform()
    if item.get("npm"):
        if which("npm"):
            argv = ["npm", "install", "-g", item["npm"]]
            return {"argv": argv, "text": " ".join(argv), "admin": False}
        return None
    if plat == "macos" and which("brew") and key in _PACKAGES["brew"]:
        argv = ["brew", "install", _PACKAGES["brew"][key]]
        return {"argv": argv, "text": " ".join(argv), "admin": False}
    if plat == "macos" and key == "git":
        return {"argv": ["xcode-select", "--install"], "text": "xcode-select --install",
                "admin": False}
    if plat == "windows" and which("winget") and key in _PACKAGES["winget"]:
        argv = ["winget", "install", "--id", _PACKAGES["winget"][key], "-e", "--source",
                "winget", "--accept-source-agreements", "--accept-package-agreements"]
        return {"argv": argv, "text": " ".join(argv[:6]), "admin": False}
    if plat == "linux":
        for mgr, flags in (("apt-get", ["install", "-y"]), ("dnf", ["install", "-y"]),
                           ("pacman", ["-S", "--noconfirm"])):
            if which(mgr) and key in _PACKAGES[mgr]:
                argv = ["sudo", mgr, *flags, _PACKAGES[mgr][key]]
                return {"argv": argv, "text": " ".join(argv), "admin": True}
    return None


def _version(program: str) -> str:
    try:
        r = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=10,
                           stdin=subprocess.DEVNULL)
        return (r.stdout or r.stderr).strip().splitlines()[0][:80] if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError, IndexError):
        return ""


def checks(which=shutil.which) -> list[dict]:
    """One row per program: found or not, and how to get it."""
    out = []
    plat = _platform()
    for item in ITEMS:
        if item.get("only") and item["only"] != plat:
            continue
        path = which(item["program"])
        row = {k: item.get(k) for k in ("key", "name", "why", "required", "after", "url")}
        row.update(found=bool(path), model=bool(item.get("model")),
                   version=_version(path) if path else "", install=None)
        if not path:
            row["install"] = install_command(item, which)
        out.append(row)
    return out


def summary(rows: list[dict]) -> dict:
    """``ready`` when Git is here and at least one way to think is: a signed-in
    CLI is checked later by ``kaos models``; here a CLI being installed counts."""
    missing_required = [r["name"] for r in rows if r["required"] and not r["found"]]
    has_model = any(r["found"] for r in rows if r["model"]) or bool(
        os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    return {"ready": not missing_required and has_model,
            "missing_required": missing_required, "has_model": has_model}


def install(key: str, which=shutil.which, timeout: int = 900) -> dict:
    """Run the install command for one program. Call only after the person
    agreed to it. Returns ``{"ok", "output", "text"}``."""
    item = next((i for i in ITEMS if i["key"] == key), None)
    cmd = install_command(item, which) if item else None
    if cmd is None:
        return {"ok": False, "text": "", "output": "There is no automatic install for this "
                                                   "here. " + ((item or {}).get("url") or "")}
    if cmd["admin"]:
        return {"ok": False, "text": cmd["text"],
                "output": f"This one needs your administrator password, so run it yourself "
                          f"in a terminal: {cmd['text']}"}
    try:
        r = subprocess.run(cmd["argv"], capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "text": cmd["text"], "output": f"{type(e).__name__}: {e}"}
    out = ((r.stdout or "") + (r.stderr or "")).strip()[-2000:]
    return {"ok": r.returncode == 0 and (bool(which(item["program"])) or key == "git"),
            "text": cmd["text"], "output": out}


# ── the `kaos` command on PATH, for a packaged app ──────────────────

def packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def cli_binary() -> Path | None:
    """The command-line program inside a packaged app."""
    if not packaged():
        return None
    here = Path(sys.executable).resolve().parent
    for name in ("kaos", "kaos.exe"):
        if (here / name).is_file():
            return here / name
    return Path(sys.executable).resolve()


def link_cli() -> dict:
    """Make ``kaos`` work in a terminal for a packaged macOS or Linux app, by a
    link in ``~/.local/bin`` (no administrator password). Windows' installer
    does this itself."""
    target = cli_binary()
    if target is None or os.name == "nt":
        return {"ok": False, "detail": "nothing to do here"}
    bindir = Path.home() / ".local" / "bin"
    link = bindir / "kaos"
    try:
        bindir.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or link.exists():
            if link.resolve() == target:
                return {"ok": True, "detail": f"{link} already points at this app",
                        "on_path": _on_path(bindir)}
            if not link.is_symlink():
                return {"ok": False, "detail": f"{link} is another program; left alone"}
            link.unlink()
        link.symlink_to(target)
    except OSError as e:
        return {"ok": False, "detail": f"could not create {link}: {e}"}
    return {"ok": True, "detail": f"{link} → {target}", "on_path": _on_path(bindir)}


def _on_path(d: Path) -> bool:
    return str(d) in os.environ.get("PATH", "").split(os.pathsep)


def fix_gui_path() -> None:
    """An app started from the Finder or a desktop launcher gets a bare PATH,
    without Homebrew, npm or the person's own tools, so `git`, `claude` and
    `codex` would look missing. Add what a terminal would have."""
    if os.name == "nt":
        return
    extra: list[str] = []
    shell = os.environ.get("SHELL") or "/bin/zsh"
    try:
        r = subprocess.run([shell, "-ilc", 'printf "\\n__KAOS__%s" "$PATH"'],
                           capture_output=True, text=True, timeout=8,
                           stdin=subprocess.DEVNULL)
        if "__KAOS__" in r.stdout:
            extra += r.stdout.rsplit("__KAOS__", 1)[1].strip().split(os.pathsep)
    except (OSError, subprocess.SubprocessError):
        pass
    home = Path.home()
    extra += ["/opt/homebrew/bin", "/usr/local/bin", str(home / ".local/bin"),
              str(home / ".npm-global/bin"), str(home / ".bun/bin"),
              str(home / ".cargo/bin"), str(home / ".claude/local")]
    have = os.environ.get("PATH", "").split(os.pathsep)
    for p in extra:
        if p and p not in have and os.path.isdir(p):
            have.append(p)
    os.environ["PATH"] = os.pathsep.join(have)
