"""A one-use handoff between two native Desk processes. Never replay a prompt."""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import subprocess
import sys

from kaos import _updates as boot

_MARKER = "KAOS_DESK_RESUME"
_MAX = 512 * 1024


def view(data):
    if not isinstance(data, dict):
        raise ValueError("Can't restore this view.")
    result = {}
    for key in ("conversation", "build", "cwd", "first", "input", "tab"):
        value = data.get(key, "")
        if not isinstance(value, str) or "\0" in value:
            raise ValueError("Can't restore this view.")
        if key in ("conversation", "build") and value and not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
            raise ValueError("Invalid history identifier.")
        result[key] = value
    if result["tab"] not in ("", "changes", "agents", "learning", "connectors", "team"):
        result["tab"] = ""
    result["panel"] = data.get("panel") is True
    distance = data.get("scroll")
    result["scroll"] = distance if type(distance) is int and 0 <= distance <= 10**8 else 0
    if len(json.dumps(result, ensure_ascii=False).encode()) > _MAX:
        raise ValueError("Save your long draft before updating.")
    return result


def receive():
    token = os.environ.pop(_MARKER, "")
    if not boot.RUNTIME or not re.fullmatch("[0-9a-f]{48}", token):
        return None
    path = boot.directory() / ("resume-" + token)
    try:
        with path.open("rb") as f:
            return view(json.loads(f.read(_MAX + 1)))
    except (ValueError, OSError):
        return None
    finally:
        path.unlink(missing_ok=True)


def launch(token, db, config):
    # This must be a fresh PyInstaller process, including for one-file builds.
    # No executable, flags or URL come from the webview.
    args = [sys.executable, "app", "--db", db]
    if config and config.get("_path"):
        args.extend(["--config-file", config["_path"]])
    subprocess.Popen(args, env={**os.environ, _MARKER: token, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                     close_fds=True)


def available(desk):
    return bool(boot.RUNTIME and getattr(sys, "_kaos_desk_launch", False)
                and desk.window is not None and not desk.stopping)


def idle(desk):
    if not available(desk) or desk.updates.restart:
        raise ValueError("Restart is available in the native desktop window.")
    if any(c.busy or c.finishing or c.asks or c.queue or (c.task and not c.task.done())
           for c in desk.conversations.values() if not c.closed):
        raise ValueError("Finish the active conversation or permission request before restarting.")
    if desk.plan_request or desk.preview.starting or desk.preview.rid:
        raise ValueError("Finish planning or stop the running preview before restarting.")
    if getattr(desk, "project_work", None) and desk.project_work.jobs:
        raise ValueError("Wait for the running project requests or stop them before restarting.")
    desk.factory._idle()
    if desk.review.host is not None:
        raise ValueError("Close the active review connection before restarting.")
    if desk.connecting or any(not t.done() for t in desk._background):
        raise ValueError("Wait for the current operation to finish, then restart.")


async def prepare(desk, data):
    idle(desk)
    state = desk.updates.state
    number = state.get("latest")
    if (state["phase"] != "ready" or not number or data.get("version") != number
            or boot.version(number) <= boot.version(state["current"])):
        raise ValueError("Check for updates again before restarting.")
    payload = json.dumps(view(data.get("view")), ensure_ascii=False).encode()
    verified = await asyncio.to_thread(boot.installed, "pending")
    idle(desk)
    if verified != number or state["phase"] != "ready" or state["latest"] != number:
        raise ValueError("The signed update changed. Check for updates again.")
    token = secrets.token_hex(24)
    boot.atomic(boot.directory() / ("resume-" + token), payload)
    desk.updates.restart = token


async def close(desk):
    # Called after the response has been sent, outside the native UI thread.
    try:
        await asyncio.to_thread(desk.window.destroy)
    except Exception:
        token, desk.updates.restart = desk.updates.restart, None
        (boot.directory() / ("resume-" + token)).unlink(missing_ok=True)
