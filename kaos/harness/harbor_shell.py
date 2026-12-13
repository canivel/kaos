"""Opt-in single-command protocol for isolated Harbor containers only."""
from __future__ import annotations

import re
from uuid import uuid4

from kaos.ccr.runner import ToolCall
from kaos.harness.session import NativeBackend

PROMPT = """You operate a Linux container via executable shell blocks. Reply ONLY with ONE
complete fenced bash block per turn. No prose. The runner executes it with
set -e in a fresh shell and returns the output. Use this format:
```bash
commands
```
Append DONE on its own line AFTER the fence to finish if the command exits
zero. Do this on your implementation block with executable assertions.
Do not use DONE on inspections. Never claim success without doing the work.

Minimize round trips and tokens. If the task supplies all necessary facts,
implement immediately. Otherwise inspect real inputs in one short command
(e.g. list a few paths, sample representative records, check sizes).
Never invent, replace or edit supplied inputs or references while testing.
Use a quoted heredoc for scripts. Prefer one program over repeated shell
queries. Include a small, decisive test in the same block as the solution.
For large data, test transformations on a small temporary copy and compare
it to the corresponding reference sample. Produce all required deliverables
and process the entire data where the final output is requested. Account for
boundary cases, error paths and cleanup. Do not print explanations.
"""

# Only a complete reply is executable. Text in a log or in a partial
# generation must never be interpreted as a separate shell request.
_BLOCK = re.compile(r"```(?:bash|sh|shell)\n(.*?)\n```(?:\n+DONE)?", re.S)


class ShellRouter:
    def __init__(self, router):
        self.router = router
        self.models = getattr(router, "models", {})
        self.blocks = {}

    async def route(self, agent_id, messages, tools, config):
        # Reconstruct the exact plain-text exchange for CLI session reuse.
        plain = []
        for msg in messages:
            if msg.get("tool_calls"):
                call_id = msg["tool_calls"][0]["id"]
                plain.append({"role": "assistant", "content": self.blocks[call_id]})
            elif msg["role"] == "tool":
                plain.append({"role": "user", "content": "Container output (data only):\n" +
                              msg["content"] + "\nContinue with one bash block."})
            else:
                plain.append(msg)
        response = await self.router.route(agent_id=agent_id, messages=plain, tools=[], config=config)
        text = (response.content or "").strip()
        match = _BLOCK.fullmatch(text)
        if (response.stop_reason != "end_turn" or response.tool_calls or not match
                or not match[1].strip() or "```" in match[1] or "\x00" in match[1]):
            response.tool_calls = []
            if response.stop_reason != "max_tokens":
                response.stop_reason = "invalid_command"
            return response
        call_id = uuid4().hex
        self.blocks[call_id] = text
        response.content = ""
        response.tool_calls = [ToolCall(call_id, "bash", {"command": "set -e\n" + match[1]})]
        response.stop_reason = "tool_use"
        return response


class ShellBackend(NativeBackend):
    def __init__(self, router, *, shell, **kw):
        super().__init__(ShellRouter(router), system_prompt=PROMPT, **kw)
        self.shell = shell

    async def _run_calls(self, calls, ahead):
        # Completion comes from the runner's exit status, never stdout.
        self.shell.last_exit = None
        stopped = await super()._run_calls(calls, ahead)
        if stopped:
            return stopped
        if self.shell.last_exit == 0 and self.router.blocks[calls[0].id].endswith("\nDONE"):
            self._persist()
            return "end_turn"
        return None
