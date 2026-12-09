"""Codex CLI and Gemini CLI as plain models.

Like ``ClaudeCodeProvider``: the vendor's own program runs as a subprocess and
keeps its own login, the conversation is serialized into one prompt, and tool
calls come back as ``<tool_call>`` text that the caller executes. KAOS never
reads a credential.

A CLI used as a model must not act by itself, or its actions would skip the
caller's permissions, journal and sandbox:

- Codex has no switch that removes its shell tool, so it runs in its
  ``read-only`` sandbox, in an empty directory, without the user's MCP
  servers, rules, apps, browser or computer-use features. It cannot change
  anything; it could still *read* a file by itself.
- Gemini runs in ``plan`` (read-only) approval mode in an empty directory.

No SDK is used and no HTTP call is made here — only the user's CLI.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile

from kaos.harness import hostos

from kaos.router.providers import LLMProvider, LLMResponse, parse_tool_response, \
    serialize_conversation

_RULE = ("\n\nYou are being used as a model only. Do NOT use any tool of your own (no shell, "
         "no file reads, no web). Reply with text, and request actions only with the "
         "<tool_call> format described above.\n")


class _CLIModel(LLMProvider):
    binary = ""

    def __init__(self, model_id: str = "", timeout: float = 900.0, **_ignored):
        self.model_id = "" if model_id in ("", "default") else model_id
        self.timeout = timeout
        self.exe = shutil.which(self.binary) or self.binary

    def _command(self, model: str, workdir: str, out_file: str) -> list[str]:
        raise NotImplementedError

    def _result(self, stdout: str, out_file: str) -> str:
        return stdout

    async def close(self) -> None:
        return None

    async def chat(self, model: str, messages: list[dict], temperature: float = 0.1,
                   max_tokens: int = 4096, tools: list[dict] | None = None,
                   tool_choice: str | None = None) -> LLMResponse:
        prompt = serialize_conversation(messages, tools) + _RULE
        wanted = "" if model in ("", "default") else model
        with tempfile.TemporaryDirectory(prefix="kaos-model-") as workdir:
            out_file = os.path.join(workdir, ".last-message")
            proc = await asyncio.create_subprocess_exec(
                *hostos.resolve_argv(self._command(wanted or self.model_id, workdir, out_file)),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, cwd=workdir, **hostos.spawn_kwargs())
            try:
                out, err = await asyncio.wait_for(
                    proc.communicate(prompt.encode("utf-8")), self.timeout)
            except asyncio.TimeoutError:
                _kill(proc)
                raise TimeoutError(f"{self.binary} wall timeout after {self.timeout}s") from None
            except asyncio.CancelledError:
                _kill(proc)
                raise
            text = self._result(out.decode("utf-8", "replace"), out_file).strip()
            if proc.returncode != 0 and not text:
                tail = err.decode("utf-8", "replace").strip()[-600:]
                raise RuntimeError(f"{self.binary} exited {proc.returncode}: {tail}")
            if not text:
                raise RuntimeError(f"{self.binary} returned an empty reply")
        return parse_tool_response(text)


def _kill(proc) -> None:
    # the whole tree: on Windows the CLI is a .cmd shim with node under it
    if not hostos.signal_tree(proc.pid, force=True):
        try:
            proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            pass


class CodexCLIProvider(_CLIModel):
    """``codex exec`` with the user's Codex login."""
    binary = "codex"

    def _command(self, model: str, workdir: str, out_file: str) -> list[str]:
        cmd = [self.exe, "exec", "--sandbox", "read-only", "--skip-git-repo-check",
               "--ephemeral", "--ignore-rules", "--color", "never", "-C", workdir,
               "-c", "mcp_servers={}", "--disable", "apps", "--disable", "browser_use",
               "--disable", "computer_use", "--disable", "hooks",
               "--output-last-message", out_file]
        if model:
            cmd += ["--model", model]
        return cmd + ["-"]

    def _result(self, stdout: str, out_file: str) -> str:
        try:
            with open(out_file, encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""


class GeminiCLIProvider(_CLIModel):
    """``gemini -p`` with the user's Gemini login."""
    binary = "gemini"

    def _command(self, model: str, workdir: str, out_file: str) -> list[str]:
        cmd = [self.exe, "--approval-mode", "plan", "--skip-trust", "--output-format", "text"]
        if model and model != "auto":
            cmd += ["--model", model]
        return cmd + ["--prompt", "Reply as the assistant to the conversation given on stdin."]
