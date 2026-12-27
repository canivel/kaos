"""Start the installed provider's own sign-in flow with a fixed argument list."""

import asyncio
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

LOGINS = {
    "claude": ("auth", "login"),
    "codex": ("login",),
    "gemini": (),
    "gh": ("auth", "login", "--web", "--hostname", "github.com"),
}


def interactive(program, args):
    # Providers that require a TTY handle their own menus and device codes.
    argv = [program, *args]
    if sys.platform == "darwin":
        script = 'on run argv\ntell application "Terminal"\nactivate\ndo script (item 1 of argv)\nend tell\nend run'
        return ["/usr/bin/osascript", "-e", script, "cd ~ && " + shlex.join(argv)], {}
    if os.name == "nt":
        return argv, {"creationflags": subprocess.CREATE_NEW_CONSOLE}
    for name in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
        terminal = shutil.which(name)
        if terminal:
            return [terminal, "--" if name == "gnome-terminal" else "-e", *argv], {}
    raise ValueError("This provider needs an interactive sign-in window.")


async def login(provider):
    if not isinstance(provider, str) or provider not in LOGINS:
        raise ValueError("Choose a supported provider.")
    program = shutil.which(provider)
    if not program or not Path(program).is_absolute():
        return {"install": True}
    args = LOGINS[provider]
    if provider in ("gemini", "gh"):
        argv, extra = interactive(program, args)
        proc = await asyncio.create_subprocess_exec(*argv, cwd=Path.home(), **extra)
        try:
            await asyncio.wait_for(proc.wait(), 1)
        except TimeoutError:
            return {"interactive": True}
        if proc.returncode:
            raise ValueError("Could not open the provider window. Check system permissions.")
        return {"interactive": True}
    # No provider credentials, codes or browser URLs go through the page.
    proc = await asyncio.create_subprocess_exec(
        program,
        *args,
        cwd=Path.home(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if await asyncio.wait_for(proc.wait(), 240):
            raise ValueError("Sign-in did not finish. Check your browser and try again.")
        return {"completed": True}
    except TimeoutError as exc:
        raise ValueError("Sign-in expired. Try again.") from exc
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
