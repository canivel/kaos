"""Your own commands, run at fixed points of a conversation.

A hook is a shell command a *person* configured, in ``KAOS_HOME/hooks.json``
or under ``harness.hooks`` in kaos.yaml:

    {"pre_tool":  [{"match": "bash", "command": "./scripts/guard.sh"}],
     "post_tool": [{"match": "edit_file|write_file", "command": "ruff check --quiet ."}],
     "turn_end":  [{"command": "afplay /System/Library/Sounds/Glass.aiff"}]}

- ``pre_tool`` runs before a tool of the KAOS agent. Exit code 2 blocks the
  call, and what the command printed is given to the agent as the reason.
- ``post_tool`` runs after a tool. What it prints is added to the tool's
  result, so the agent sees a linter's complaint right after its edit.
- ``turn_end`` runs when a turn finishes. What it prints is shown to you.

Each command gets one JSON object on stdin (``event``, ``tool``, ``input``,
``cwd``, and for post_tool ``ok`` and ``output``) and runs in the project
folder with a time limit. Hooks are the person's commands: they are read only
from the two places above, never from a project's files and never from
anything an agent wrote, and a conversation gets them only when its caller
passes them (benchmark arms, background runs and consensus workers do not).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

EVENTS = ("pre_tool", "post_tool", "turn_end")
TIMEOUT = 30
MAX_OUTPUT = 4000


@dataclass
class Hook:
    command: str
    match: str = ""
    timeout: int = TIMEOUT

    def applies(self, tool: str) -> bool:
        if not self.match:
            return True
        try:
            return re.fullmatch(self.match, tool) is not None
        except re.error:
            return self.match == tool


@dataclass
class Hooks:
    by_event: dict[str, list[Hook]] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return any(self.by_event.values())

    def listing(self) -> list[dict]:
        return [{"event": ev, "match": h.match, "command": h.command}
                for ev in EVENTS for h in self.by_event.get(ev, [])]

    def _run(self, hook: Hook, payload: dict, cwd: str) -> tuple[int, str]:
        try:
            r = subprocess.run(hook.command, shell=True, cwd=cwd, input=json.dumps(payload),
                               capture_output=True, text=True, timeout=hook.timeout,
                               env={**os.environ, "KAOS_HOOK_EVENT": payload["event"]})
            return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()[:MAX_OUTPUT]
        except subprocess.TimeoutExpired:
            return 1, f"hook timed out after {hook.timeout}s: {hook.command[:80]}"
        except OSError as e:
            return 1, f"hook could not run: {e}"

    def pre_tool(self, tool: str, args: dict, cwd: str) -> tuple[bool, str]:
        """``(allowed, reason)``. Only exit code 2 blocks; a hook that fails
        any other way is reported and the call goes on."""
        for hook in self.by_event.get("pre_tool", []):
            if hook.applies(tool):
                code, out = self._run(hook, {"event": "pre_tool", "tool": tool, "input": args,
                                             "cwd": cwd}, cwd)
                if code == 2:
                    return False, out or f"blocked by your hook: {hook.command[:80]}"
        return True, ""

    def post_tool(self, tool: str, args: dict, ok: bool, output: str, cwd: str) -> str:
        notes = []
        for hook in self.by_event.get("post_tool", []):
            if hook.applies(tool):
                _, out = self._run(hook, {"event": "post_tool", "tool": tool, "input": args,
                                          "ok": ok, "output": output[:MAX_OUTPUT], "cwd": cwd},
                                   cwd)
                if out:
                    notes.append(out)
        return "\n".join(notes)

    def turn_end(self, info: dict, cwd: str) -> list[str]:
        out = []
        for hook in self.by_event.get("turn_end", []):
            _, text = self._run(hook, {"event": "turn_end", "cwd": cwd, **info}, cwd)
            if text:
                out.append(text)
        return out


def _parse(raw) -> dict[str, list[Hook]]:
    out: dict[str, list[Hook]] = {}
    if not isinstance(raw, dict):
        return out
    for event in EVENTS:
        for item in raw.get(event) or []:
            if isinstance(item, str):
                item = {"command": item}
            if isinstance(item, dict) and str(item.get("command") or "").strip():
                try:
                    limit = max(1, min(int(item.get("timeout") or TIMEOUT), 600))
                except (TypeError, ValueError):
                    limit = TIMEOUT
                out.setdefault(event, []).append(Hook(
                    str(item["command"]), str(item.get("match") or ""), limit))
    return out


def path() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos") / "hooks.json"


def load(config: dict | None = None) -> Hooks:
    """The person's hooks: ``KAOS_HOME/hooks.json`` first, then kaos.yaml."""
    merged: dict[str, list[Hook]] = {}
    try:
        file_hooks = _parse(json.loads(path().read_text()))
    except (OSError, ValueError):
        file_hooks = {}
    for source in (file_hooks, _parse(((config or {}).get("harness") or {}).get("hooks"))):
        for event, hooks in source.items():
            merged.setdefault(event, []).extend(hooks)
    return Hooks(merged)
