"""Provider-agnostic LLM clients.

Supports three provider types — all using raw httpx (no SDK dependencies):
  - openai:    OpenAI API, Azure OpenAI, or any OpenAI-compatible endpoint
  - anthropic: Anthropic Claude API (/v1/messages format)
  - local:     vLLM, ollama, llama.cpp, or any local /v1/chat/completions server

API keys are read from environment variables — never stored in config files.

Usage in kaos.yaml:
    models:
      claude-sonnet:
        provider: anthropic
        api_key_env: ANTHROPIC_API_KEY
        model_id: claude-sonnet-4-20250514
        max_context: 200000
        use_for: [complex, critical]

      gpt-4o:
        provider: openai
        api_key_env: OPENAI_API_KEY
        model_id: gpt-4o
        max_context: 128000
        use_for: [moderate]

      local-qwen:
        provider: local
        endpoint: http://localhost:8000/v1
        max_context: 32768
        use_for: [trivial]
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from kaos._extras import require

httpx = require("httpx", "router", "Model providers")

logger = logging.getLogger(__name__)


# ── Response types (shared across providers) ─────────────────────

@dataclass
class LLMMessage:
    role: str
    content: str | None = None
    tool_calls: list[dict] | None = None

@dataclass
class LLMChoice:
    message: LLMMessage
    finish_reason: str | None = None

@dataclass
class LLMUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float | None = None     # what the provider itself reported, if it did
    # What else the provider said about the call, for the record only: how the
    # input divides (fresh, written to cache, read from cache), which model
    # served it, how long it took. Nothing is decided on it.
    detail: dict | None = None

@dataclass
class LLMResponse:
    choices: list[LLMChoice]
    usage: LLMUsage | None = None


class ProposerStalled(Exception):
    """A subprocess-based provider (e.g. Claude Code CLI) produced no new
    output for ``idle_timeout`` seconds. The call is RECOVERABLE — the
    meta-harness should mark the iteration ``incomplete`` and continue
    to the next iteration rather than abort the search.

    Distinct from ``TimeoutError`` (wall-clock exceeded — hard failure)
    and ``RuntimeError`` (process exited non-zero — hard failure).
    """


# ── Abstract provider ────────────────────────────────────────────

class LLMProvider(ABC):
    """Base class for LLM providers."""

    @abstractmethod
    async def chat(
        self,
        model: str,
        messages: list[dict],
        temperature: float = 0.1,
        max_tokens: int = 4096,
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
    ) -> LLMResponse:
        """Send a chat completion request.

        A provider that can stream also takes ``on_delta``: a callable given
        each piece of reply text as it is generated (display only; the
        returned response is still the whole reply), and ``None`` when what
        it was given so far must be thrown away. The router passes it only
        to a ``chat`` that names the parameter."""

    @abstractmethod
    async def close(self) -> None:
        """Close the HTTP client."""


# ── OpenAI-compatible provider ───────────────────────────────────

class OpenAIProvider(LLMProvider):
    """OpenAI API, Azure OpenAI, or any OpenAI-compatible endpoint.

    Raw httpx — no openai SDK.
    """

    def __init__(self, base_url: str = "https://api.openai.com/v1", api_key: str = "", timeout: float = 120.0,
                 repetition_penalty: float | None = None):
        self.repetition_penalty = repetition_penalty
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            headers = {}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            self._client = httpx.AsyncClient(timeout=self.timeout, headers=headers)
        return self._client

    async def chat(self, model, messages, temperature=0.1, max_tokens=4096, tools=None,
                   tool_choice=None, on_delta=None) -> LLMResponse:
        client = await self._get_client()
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if self.repetition_penalty is not None:
            payload["repetition_penalty"] = self.repetition_penalty
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice or "auto"

        from kaos.router.vllm_client import post_chat
        return self._parse(await post_chat(
            client, f"{self.base_url}/chat/completions", payload, on_delta))

    @staticmethod
    def _parse(data: dict) -> LLMResponse:
        choices = []
        for c in data.get("choices", []):
            msg = c.get("message", {})
            tool_calls = None
            if msg.get("tool_calls"):
                tool_calls = [
                    {
                        "id": tc.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": tc.get("function", {}).get("name", ""),
                            "arguments": tc.get("function", {}).get("arguments", "{}"),
                        },
                    }
                    for tc in msg["tool_calls"]
                ]
            choices.append(LLMChoice(
                message=LLMMessage(
                    role=msg.get("role", "assistant"),
                    content=msg.get("content"),
                    tool_calls=tool_calls,
                ),
                finish_reason=c.get("finish_reason"),
            ))

        usage = None
        if data.get("usage"):
            u = data["usage"]
            usage = LLMUsage(
                input_tokens=u.get("prompt_tokens", 0),
                output_tokens=u.get("completion_tokens", 0),
                total_tokens=u.get("total_tokens", 0),
            )
        return LLMResponse(choices=choices, usage=usage)

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()


# ── Anthropic provider ───────────────────────────────────────────

class AnthropicProvider(LLMProvider):
    """Anthropic Claude API (/v1/messages format).

    Raw httpx — no anthropic SDK.
    """

    def __init__(self, api_key: str = "", timeout: float = 120.0):
        self.api_key = api_key
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
            )
        return self._client

    async def chat(self, model, messages, temperature=0.1, max_tokens=4096, tools=None,
                   tool_choice=None, on_delta=None) -> LLMResponse:
        client = await self._get_client()

        # Convert OpenAI-format messages to Anthropic format
        system_prompt = ""
        anthropic_messages = []
        for msg in messages:
            if msg.get("role") == "system":
                system_prompt += msg.get("content", "") + "\n"
            elif msg.get("role") == "tool":
                # Anthropic uses tool_result content blocks
                anthropic_messages.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": msg.get("tool_call_id", ""),
                        "content": msg.get("content", ""),
                    }],
                })
            elif msg.get("role") == "assistant" and msg.get("tool_calls"):
                # Convert tool calls to Anthropic content blocks
                content = []
                if msg.get("content"):
                    content.append({"type": "text", "text": msg["content"]})
                for tc in msg["tool_calls"]:
                    fn = tc.get("function", {})
                    try:
                        input_data = json.loads(fn.get("arguments", "{}"))
                    except json.JSONDecodeError:
                        input_data = {}
                    content.append({
                        "type": "tool_use",
                        "id": tc.get("id", ""),
                        "name": fn.get("name", ""),
                        "input": input_data,
                    })
                anthropic_messages.append({"role": "assistant", "content": content})
            else:
                from kaos.harness.attachments import split_images
                plain, images = split_images([msg])
                content = plain[0].get("content", "")
                anthropic_messages.append({
                    "role": msg.get("role", "user"),
                    "content": [{"type": "text", "text": content}, *images] if images else content,
                })

        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": anthropic_messages,
        }
        if system_prompt.strip():
            payload["system"] = system_prompt.strip()
        if temperature != 0.1:
            payload["temperature"] = temperature
        if tools:
            # Convert OpenAI tool format to Anthropic
            payload["tools"] = [
                {
                    "name": t["function"]["name"],
                    "description": t["function"].get("description", ""),
                    "input_schema": t["function"].get("parameters", {}),
                }
                for t in tools
            ]

        if on_delta is not None:
            return self._parse(await self._stream(client, payload, on_delta))
        response = await client.post(self.URL, json=payload)
        response.raise_for_status()
        return self._parse(response.json())

    URL = "https://api.anthropic.com/v1/messages"

    async def _stream(self, client, payload: dict, on_delta) -> dict:
        """The same call with ``stream: true``: text is handed to ``on_delta``
        as it arrives and the events are put back together into the body a
        plain call returns."""
        blocks: dict[int, dict] = {}
        partial: dict[int, list[str]] = {}
        data: dict[str, Any] = {"content": [], "usage": {}}
        async with client.stream("POST", self.URL, json={**payload, "stream": True}) as response:
            if response.status_code >= 400:
                await response.aread()      # so the error carries the server's reason
                response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                try:
                    ev = json.loads(line[5:])
                except ValueError:
                    continue
                kind = ev.get("type") if isinstance(ev, dict) else None
                if kind == "message_start":
                    data["usage"].update((ev.get("message") or {}).get("usage") or {})
                elif kind == "content_block_start":
                    blocks[ev.get("index", 0)] = dict(ev.get("content_block") or {})
                elif kind == "content_block_delta":
                    idx, delta = ev.get("index", 0), ev.get("delta") or {}
                    block = blocks.setdefault(idx, {"type": "text", "text": ""})
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        block["text"] = (block.get("text") or "") + delta["text"]
                        on_delta(delta["text"])
                    elif delta.get("type") == "input_json_delta":
                        partial.setdefault(idx, []).append(delta.get("partial_json") or "")
                elif kind == "message_delta":
                    if (ev.get("delta") or {}).get("stop_reason"):
                        data["stop_reason"] = ev["delta"]["stop_reason"]
                    data["usage"].update({k: v for k, v in (ev.get("usage") or {}).items()
                                          if v is not None})
                elif kind == "error":
                    err = ev.get("error") or {}
                    raise RuntimeError(f"anthropic stream error: {err.get('type', '')}: "
                                       f"{err.get('message', '')}")
        for idx in sorted(blocks):
            block = blocks[idx]
            if block.get("type") == "tool_use":
                try:
                    block["input"] = json.loads("".join(partial.get(idx, [])) or "{}")
                except ValueError:
                    block["input"] = {}
            data["content"].append(block)
        return data

    @staticmethod
    def _parse(data: dict) -> LLMResponse:
        content_text = ""
        tool_calls = []

        for block in data.get("content", []):
            if block.get("type") == "text":
                content_text += block.get("text", "")
            elif block.get("type") == "tool_use":
                tool_calls.append({
                    "id": block.get("id", ""),
                    "type": "function",
                    "function": {
                        "name": block.get("name", ""),
                        "arguments": json.dumps(block.get("input", {})),
                    },
                })

        finish_reason = data.get("stop_reason", "end_turn")
        if finish_reason == "tool_use":
            finish_reason = "tool_calls"

        choices = [LLMChoice(
            message=LLMMessage(
                role="assistant",
                content=content_text or None,
                tool_calls=tool_calls or None,
            ),
            finish_reason=finish_reason,
        )]

        usage = None
        if data.get("usage"):
            u = data["usage"]
            inp = u.get("input_tokens", 0)
            out = u.get("output_tokens", 0)
            usage = LLMUsage(input_tokens=inp, output_tokens=out, total_tokens=inp + out)

        return LLMResponse(choices=choices, usage=usage)

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()


# ── Local provider (vLLM, ollama, llama.cpp) ─────────────────────

class LocalProvider(OpenAIProvider):
    """Local vLLM/ollama/llama.cpp — same as OpenAI format, no API key."""

    def __init__(self, endpoint: str = "http://localhost:8000/v1", timeout: float = 120.0):
        super().__init__(base_url=endpoint, api_key="", timeout=timeout)


# ── Claude Code subprocess provider ──────────────────────────────

class PartialTextField:
    """Reads one top-level string field out of a JSON object that arrives in
    pieces, and returns the decoded characters as they become available.

    The schema-checked reply is ``{"text": ..., "tool_calls": [...]}`` and it
    is generated left to right, so the person can read ``text`` while the
    rest is still being written. Only that field's value is ever returned:
    keys, other values and anything nested (the tool calls) are skipped,
    wherever the field sits in the object. Display only; the whole reply is
    still parsed from the finished JSON.
    """

    _ESC = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n",
            "r": "\r", "t": "\t"}

    def __init__(self, field: str = "text"):
        self.field = field
        self.depth = 0
        self.in_str = False
        self.esc = False
        self.hex: str | None = None         # digits of a \uXXXX in progress
        self.high = ""                      # a high surrogate waiting for its pair
        self.is_key = False                 # the string being read is a key at depth 1
        self.capture = False                # ... or the value of our field
        self.key: list[str] = []
        self.last_key = ""
        self.want_key = False               # at depth 1, the next string is a key
        self.want_value = False             # at depth 1, just after a colon

    def feed(self, chunk: str) -> str:
        out: list[str] = []
        for ch in chunk:
            if self.in_str:
                self._in_string(ch, out)
            elif ch == '"':
                self.in_str = True
                self.is_key = self.depth == 1 and self.want_key
                self.capture = (self.depth == 1 and self.want_value
                                and self.last_key == self.field)
                self.key = []
                self.want_value = False
            elif ch in "{[":
                self.depth += 1
                self.want_key = self.depth == 1 and ch == "{"
                self.want_value = False
            elif ch in "}]":
                self.depth -= 1
            elif self.depth == 1:
                if ch == ":":
                    self.want_value = True
                elif ch == ",":
                    self.want_key, self.want_value = True, False
        return "".join(out)

    def _in_string(self, ch: str, out: list[str]) -> None:
        if self.hex is not None:
            self.hex += ch
            if len(self.hex) == 4:
                try:
                    self._char(chr(int(self.hex, 16)), out)
                except ValueError:
                    self._char("\ufffd", out)
                self.hex = None
        elif self.esc:
            self.esc = False
            if ch == "u":
                self.hex = ""
            else:
                self._char(self._ESC.get(ch, ch), out)
        elif ch == "\\":
            self.esc = True
        elif ch == '"':
            self._char("", out)             # a lone high surrogate is dropped here
            self.in_str = False
            if self.is_key:
                self.last_key, self.want_key = "".join(self.key), False
            self.is_key = self.capture = False
        else:
            self._char(ch, out)

    def _char(self, ch: str, out: list[str]) -> None:
        if self.high:
            high, self.high = self.high, ""
            if ch and 0xDC00 <= ord(ch) <= 0xDFFF:
                ch = chr(0x10000 + ((ord(high) - 0xD800) << 10) + (ord(ch) - 0xDC00))
            else:
                ch = "\ufffd" + ch
        elif ch and 0xD800 <= ord(ch) <= 0xDBFF:
            self.high = ch
            return
        elif ch and 0xDC00 <= ord(ch) <= 0xDFFF:
            ch = "\ufffd"
        if not ch:
            return
        if self.capture:
            out.append(ch)
        elif self.is_key:
            self.key.append(ch)


class CLIStreamText:
    """Turns the claude CLI's ``stream-json`` output, fed as raw bytes while
    the process runs, into ``on_delta(text)`` calls.

    With a schema-checked reply the text is the ``text`` field of the
    ``StructuredOutput`` call's partial JSON; anything else the model writes
    (its thinking, a stray sentence outside the call, the tool calls) is not
    shown. If the model starts the call again, ``on_delta(None)`` says the
    text so far is void. Without a schema the reply's text blocks are passed
    on as they are.
    """

    def __init__(self, on_delta, structured: bool):
        self.on_delta = on_delta
        self.structured = structured
        self._buf = b""
        self._field: PartialTextField | None = None
        self._index = None
        self.sent = False

    def feed(self, chunk: bytes) -> None:
        self._buf += chunk
        *lines, self._buf = self._buf.split(b"\n")
        for raw in lines:
            raw = raw.strip()
            if b"stream_event" not in raw:
                continue
            try:
                ev = json.loads(raw.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            if isinstance(ev, dict) and ev.get("type") == "stream_event" \
                    and not ev.get("parent_tool_use_id") and isinstance(ev.get("event"), dict):
                self._event(ev["event"])

    def reset(self) -> None:
        """The call is being run again: drop what was shown."""
        self._buf, self._field, self._index = b"", None, None
        if self.sent:
            self.sent = False
            self.on_delta(None)

    def _emit(self, text: str) -> None:
        if text:
            self.sent = True
            self.on_delta(text)

    def _event(self, ev: dict) -> None:
        kind, index = ev.get("type"), ev.get("index")
        if kind == "content_block_start":
            block = ev.get("content_block") or {}
            if self.structured and block.get("type") == "tool_use" \
                    and block.get("name") == "StructuredOutput":
                if self.sent:               # a second attempt at the reply
                    self.sent = False
                    self.on_delta(None)
                self._field, self._index = PartialTextField("text"), index
            elif not self.structured and block.get("type") == "text":
                self._index = index
                self._emit(str(block.get("text") or ""))
        elif kind == "content_block_delta" and index == self._index:
            delta = ev.get("delta") or {}
            if self._field is not None and delta.get("type") == "input_json_delta":
                self._emit(self._field.feed(str(delta.get("partial_json") or "")))
            elif not self.structured and delta.get("type") == "text_delta":
                self._emit(str(delta.get("text") or ""))
        elif kind == "content_block_stop" and index == self._index:
            self._field, self._index = None, None


TOOL_CALL_RE = re.compile(
    r'<tool_call\s+id="([^"]+)"\s+name="([^"]+)">\s*(.*?)\s*</tool_call>',
    re.DOTALL,
)


def parse_tool_response(output: str) -> LLMResponse:
    """Parse model text emitted under the KAOS ``<tool_call>`` protocol into
    an LLMResponse with OpenAI-style tool_calls. Shared by the claude_code
    and agent_sdk providers."""
    tool_calls: list[dict] = []
    text_segments: list[str] = []
    last_end = 0

    for m in TOOL_CALL_RE.finditer(output):
        pre = output[last_end : m.start()].strip()
        if pre:
            text_segments.append(pre)
        tc_id, tc_name, tc_args_raw = m.group(1), m.group(2), m.group(3).strip()
        try:
            args_str = json.dumps(json.loads(tc_args_raw))
        except json.JSONDecodeError:
            args_str = json.dumps({"raw": tc_args_raw})
        tool_calls.append({
            "id": tc_id,
            "type": "function",
            "function": {"name": tc_name, "arguments": args_str},
        })
        last_end = m.end()

    tail = output[last_end:].strip()
    if tail:
        text_segments.append(tail)

    final_text = "\n".join(text_segments) or None
    stop_reason = "tool_calls" if tool_calls else "end_turn"

    return LLMResponse(
        choices=[LLMChoice(
            message=LLMMessage(
                role="assistant",
                content=final_text,
                tool_calls=tool_calls or None,
            ),
            finish_reason=stop_reason,
        )],
    )


class ClaudeCodeProvider(LLMProvider):
    """Uses the Claude Code CLI subprocess (claude --print).

    No API key needed — uses Claude Code subscription auth automatically.
    Serializes the full conversation history into each call.

    Usage in kaos.yaml:
        models:
          claude-sonnet:
            provider: claude_code
            model_id: claude-sonnet-4-6   # optional, uses CC default if omitted
            max_context: 200000
            use_for: [trivial, moderate, complex, critical, code_completion, code_generation, planning]
    """

    _TOOL_CALL_RE = TOOL_CALL_RE

    # Fallback paths to try when 'claude' is not in PATH
    _FALLBACK_PATHS = [
        os.environ.get("CLAUDE_EXECUTABLE", ""),
        os.path.expanduser("~/.nvm/versions/node/v23.6.1/bin/claude"),
        os.path.expanduser("~/AppData/Roaming/npm/claude"),
        "/usr/local/bin/claude",
        "/opt/homebrew/bin/claude",
    ]

    MAX_SESSIONS = 16                   # CLI conversations kept for reuse at once

    def __init__(self, model_id: str = "", timeout: float = 300.0,
                 idle_timeout: float = 60.0, reuse_session: bool = False):
        self.model_id = model_id
        # One CLI conversation per KAOS conversation, continued with what is
        # new, so the service reads the earlier part from its cache. Off unless
        # the model's kaos.yaml entry says ``reuse_session: true``.
        self.reuse_session = bool(reuse_session)
        self._sessions: list[_CLISession] = []
        self.timeout = timeout              # wall (hard kill)
        self.idle_timeout = idle_timeout    # no new bytes => ProposerStalled
        # Resolve claude executable at init time
        self._claude_exe = self._find_claude()

    def _find_claude(self) -> str:
        """Find the claude executable, trying PATH and known fallback locations.

        On Windows, nvm installs both a local claude.CMD (inside the nvm bin dir)
        and a shim in the global npm bin.  The nvm-local one is preferred because
        its cli.js and node.exe are co-located and guaranteed compatible.
        """
        # 1. CLAUDE_EXECUTABLE env var (highest priority — explicit config)
        ce = os.environ.get("CLAUDE_EXECUTABLE", "")
        if ce:
            # Env var may omit the .CMD extension on Windows
            for candidate in (ce, ce + ".CMD", ce + ".cmd"):
                if os.path.isfile(candidate):
                    return candidate

        # 2. nvm-local claude.CMD (preferred over system shim)
        for nvm_path in (
            os.path.expanduser("~/.nvm/versions/node/v23.6.1/bin/claude.CMD"),
            os.path.expanduser("~/.nvm/versions/node/v23.6.1/bin/claude.cmd"),
        ):
            if os.path.isfile(nvm_path):
                return nvm_path

        # 3. PATH (may find npm global shim — less reliable on Windows)
        import shutil
        found = shutil.which("claude")
        if found:
            return found

        # 4. Remaining fallback paths
        for path in self._FALLBACK_PATHS:
            if path and os.path.isfile(path):
                return path

        return "claude"

    # Tools the nested CLI must not have when it is used as a plain model.
    _DENY_TOOLS = ("Bash,Edit,Write,MultiEdit,NotebookEdit,Read,Glob,Grep,LS,WebFetch,"
                   "WebSearch,Task,Agent,TodoWrite,Skill")

    def _isolation_args(self) -> list[str]:
        """Flags that make ``claude --print`` a model and nothing more.

        Without them the nested CLI keeps its own built-in tools and the
        user's MCP servers, so it can read, edit and run things by itself —
        outside the caller's tools, permissions, journal and sandbox. (Seen
        in the harness: a native session's edit and test run never appeared
        in the tool journal.) The agent_sdk provider already isolates the
        same way. The flags are probed once from ``--help`` because older
        CLIs lack ``--tools``.
        """
        cached = getattr(self, "_isolation_cache", None)
        if cached is not None:
            return cached
        args: list[str] = []
        out = self._help()
        if "--tools" in out:
            args += ["--tools", ""]
        elif "--disallowedTools" in out or "--disallowed-tools" in out:
            args += ["--disallowedTools", self._DENY_TOOLS]
        else:
            logger.warning("could not confirm tool isolation for the claude CLI; "
                           "the nested model may use its own tools")
        if "--strict-mcp-config" in out:
            args.append("--strict-mcp-config")
        self._isolation_cache = args
        return args

    def _help(self) -> str:
        """The CLI's ``--help`` text, read once: it says which flags exist."""
        cached = getattr(self, "_help_cache", None)
        if cached is None:
            try:
                import subprocess
                cached = subprocess.run(self._resolve_cmd() + ["--help"], capture_output=True,
                                        text=True, timeout=20).stdout
            except Exception:  # noqa: BLE001
                cached = ""
            self._help_cache = cached
        return cached

    def _structured(self) -> bool:
        """True when the CLI can take our system prompt and return a
        schema-checked reply. Older CLIs fall back to the text protocol."""
        out = self._help()
        return all(flag in out for flag in
                   ("--system-prompt", "--json-schema", "stream-json"))

    def _resolve_cmd(self) -> list[str]:
        """Return [executable, ...] resolving .CMD wrappers on Windows.

        On Windows, npm installs claude as a .CMD batch script that wraps
        the real Node.js call.  subprocess.run(input=...) doesn't forward
        piped stdin through CMD's & chain reliably, so we read the CMD file
        and call node + cli.js directly instead.
        """
        exe = self._claude_exe
        if not exe.upper().endswith(".CMD"):
            return [exe]
        # Parse the CMD wrapper to find node + cli.js
        try:
            cmd_dir = os.path.dirname(os.path.abspath(exe))
            with open(exe, encoding="utf-8", errors="replace") as f:
                content = f.read()
            import re as _re
            # Typical npm wrapper:  "%_prog%"  "%dp0%\node_modules\...\cli.js" %*
            # Find all quoted paths ending in .js, then resolve %dp0%
            js_paths = _re.findall(r'"([^"]+\.js)"', content)
            for js_raw in js_paths:
                # Resolve %dp0% → cmd_dir using plain string replace
                # (regex replace fails on Windows paths with backslash sequences)
                cli_js = js_raw.replace("%dp0%\\", cmd_dir + os.sep)
                cli_js = cli_js.replace("%DP0%\\", cmd_dir + os.sep)
                cli_js = cli_js.replace("%dp0%", cmd_dir)
                cli_js = os.path.normpath(cli_js)
                if os.path.isfile(cli_js):
                    # Find node executable — prefer the node that ships with the
                    # same nvm/claude installation, not the system Node.js.
                    import shutil as _shutil
                    # 1. node beside the cmd file itself
                    node_beside_cmd = os.path.join(cmd_dir, "node.exe")
                    # 2. node beside CLAUDE_EXECUTABLE (nvm bin dir)
                    _claude_env = os.environ.get("CLAUDE_EXECUTABLE", "")
                    node_beside_ce = (
                        os.path.join(os.path.dirname(_claude_env), "node.exe")
                        if _claude_env else ""
                    )
                    # 3. nvm hardcoded fallback (node lives in bin/ subdir on nvm)
                    node_nvm = os.path.expanduser(
                        "~/.nvm/versions/node/v23.6.1/bin/node.exe"
                    )
                    # 4. shutil.which (may be system Node — use last)
                    node_which = _shutil.which("node") or ""
                    node_exe = next(
                        (p for p in (node_beside_cmd, node_beside_ce, node_nvm, node_which)
                         if p and os.path.isfile(p)),
                        "node",
                    )
                    return [node_exe, cli_js]
        except Exception:
            pass
        # Fallback: run via cmd /c (less reliable but a last resort)
        return ["cmd", "/c", exe]

    def _serialize_conversation(self, messages: list[dict], tools: list[dict] | None) -> str:
        return serialize_conversation(messages, tools)

    @staticmethod
    def _serialize_conversation_impl(messages: list[dict], tools: list[dict] | None) -> str:
        """Flatten full conversation + tool defs into a single prompt string."""
        parts: list[str] = []

        # Preamble: tell Claude this is a structured conversation replay
        parts.append(
            "You are an autonomous research agent. The following is a structured conversation "
            "you must continue. Follow the instructions precisely.\n"
        )

        for msg in messages:
            role = msg.get("role", "")
            content = msg.get("content") or ""

            if role == "system":
                parts.append(f"[SYSTEM INSTRUCTIONS]\n{content}\n[/SYSTEM INSTRUCTIONS]\n")
            elif role == "user":
                parts.append(f"[USER]\n{content}\n[/USER]\n")
            elif role == "assistant":
                tool_calls = msg.get("tool_calls") or []
                if tool_calls:
                    for tc in tool_calls:
                        fn = tc.get("function", {})
                        parts.append(
                            f'[ASSISTANT TOOL CALL]\n'
                            f'<tool_call id="{tc["id"]}" name="{fn["name"]}">\n'
                            f'{fn.get("arguments", "{}")}\n'
                            f'</tool_call>\n'
                            f'[/ASSISTANT TOOL CALL]\n'
                        )
                if content:
                    parts.append(f"[ASSISTANT]\n{content}\n[/ASSISTANT]\n")
            elif role == "tool":
                tool_id = msg.get("tool_call_id", "")
                parts.append(f"[TOOL RESULT id={tool_id}]\n{content}\n[/TOOL RESULT]\n")

        # Append tool definitions + format instructions
        if tools:
            tool_lines = []
            for t in tools:
                fn = t.get("function", {})
                tool_lines.append(
                    f'  - {fn.get("name", "")}: {fn.get("description", "")}\n'
                    f'    parameters: {json.dumps(fn.get("parameters", {}))}'
                )
            parts.append(
                "\n[AVAILABLE TOOLS]\n"
                + "\n".join(tool_lines)
                + "\n[/AVAILABLE TOOLS]\n"
                + "\nTo call a tool, output EXACTLY this format (preserve XML tags):\n"
                + '<tool_call id="tc_1" name="tool_name">\n'
                + '{"param": "value"}\n'
                + '</tool_call>\n'
                + "\nYou may chain multiple tool calls. Each <tool_call> block will be executed "
                + "and you will receive [TOOL RESULT] blocks in return.\n"
                + "When all tools are done and you have a final answer, output plain text with no XML tags.\n"
            )

        parts.append("\n[CONTINUE THE CONVERSATION — your response:]")
        return "\n".join(parts)

    def _parse(self, output: str) -> LLMResponse:
        """Parse claude stdout: extract tool_call blocks and plain text."""
        return parse_tool_response(output)

    async def chat(
        self,
        model: str,
        messages: list[dict],
        temperature: float = 0.1,
        max_tokens: int = 4096,
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
        on_delta=None,
    ) -> LLMResponse:
        effective_model = model or self.model_id
        # Strip CLAUDECODE so nested claude --print doesn't refuse to start.
        env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
        from kaos.harness.attachments import split_images
        messages, images = split_images(messages)
        if images:
            import tempfile
            if not self._structured() or "--input-format" not in self._help():
                raise ValueError("This Claude CLI cannot accept images. Update it or use a vision model.")
            system = self._system_text(messages, tools)
            with tempfile.TemporaryDirectory(prefix="kaos-model-") as workdir:
                out = await self._run_cli(effective_model, system, tools, env, on_delta,
                                          self._turns_text(messages), workdir, images=images)
            return self._parse_stream(out, bool(tools))
        if self._structured():
            return await self._chat_structured(effective_model, messages, tools, env,
                                               on_delta=on_delta)

        prompt = self._serialize_conversation(messages, tools)
        prompt_bytes = prompt.encode("utf-8")
        cmd = self._resolve_cmd() + ["--print"] + self._isolation_args()
        if effective_model:
            cmd += ["--model", effective_model]
        stdout_text = await self._run_with_retries(cmd, prompt_bytes, env)
        return self._parse(stdout_text)

    async def _run_with_retries(self, cmd: list[str], prompt_bytes: bytes, env: dict,
                                cwd: str | None = None, watch=None) -> str:
        # Retry with backoff on empty responses (rate limiting). Stalls and
        # wall timeouts propagate immediately — those are not rate-limit cases.
        max_retries = 3
        for attempt in range(max_retries):
            if watch is not None:
                watch.reset()
            more = {"on_chunk": watch.feed} if watch is not None else {}
            stdout_text = await self._run_streaming_once(cmd, prompt_bytes, env, cwd=cwd, **more)
            if stdout_text.strip():
                return stdout_text
            if attempt < max_retries - 1:
                wait = 5 * (attempt + 1)
                logger.warning(
                    "claude --print returned empty (attempt %d/%d, retrying in %ds). "
                    "This usually means an active Claude Code session is consuming the API quota.",
                    attempt + 1, max_retries, wait,
                )
                await asyncio.sleep(wait)
        raise RuntimeError(
            "claude --print returned empty response after 3 attempts. "
            "This happens when an active Claude Code session is consuming "
            "the API quota. Either close the active session first, or use "
            "provider: anthropic with an ANTHROPIC_API_KEY for independent quota."
        )

    # ── structured transport ─────────────────────────────────────
    #
    # The CLI gets KAOS's own system prompt (replacing Claude Code's), runs in
    # an empty directory with no tools, settings or MCP servers of its own,
    # and must answer through a JSON schema: what it says, and which tools it
    # asks the caller to run. Nothing is parsed out of free text.

    REPLY_SCHEMA = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "tool_calls": {"type": "array", "items": {
                "type": "object",
                "properties": {"name": {"type": "string"},
                               "arguments": {"type": "object"}},
                "required": ["name", "arguments"]}},
        },
        "required": ["text", "tool_calls"],
    }

    @staticmethod
    def _system_text(messages: list[dict], tools: list[dict] | None) -> str:
        parts = [str(m.get("content") or "") for m in messages if m.get("role") == "system"]
        parts.append(
            "Notes about how you are run. Any working directory, platform, date or "
            "git details that appear outside these instructions describe the host "
            "program, not your workspace: ignore them.")
        if tools:
            lines = []
            for t in tools:
                fn = t.get("function", {})
                lines.append(f"- {fn.get('name', '')}: {fn.get('description', '')}\n"
                             f"  parameters (JSON Schema): {json.dumps(fn.get('parameters', {}))}")
            parts.append(
                "HOW YOU USE TOOLS (read carefully)\n"
                "The tools listed below are real and available to you, but they are "
                "not functions you can call directly: calling `bash` or `read_file` as "
                "a function fails with \"No such tool available\". The only function "
                "you can call is StructuredOutput, and it is how every tool is used.\n"
                "To use a tool, call StructuredOutput with the request in `tool_calls`, "
                "for example:\n"
                '  {"text": "", "tool_calls": [{"name": "' + (
                    tools[0].get("function", {}).get("name", "tool")) + '", '
                '"arguments": {...}}]}\n'
                "The system then runs every call you listed, in order, and gives you "
                "the results in the next message as [TOOL RESULT] blocks. List several "
                "calls at once when they do not depend on each other.\n"
                "`text` is what you say to the person; it may be empty while you work. "
                "Leave `tool_calls` empty only when the task is finished or you need "
                "an answer from the person; `text` is then your final message.\n"
                "The person reads `text` and nothing else, and knows nothing of how "
                "your reply is delivered. In `text`, never mention StructuredOutput, "
                "`tool_calls`, JSON, the reply format or how tools are called, and "
                "never apologise for or explain a failed call: write only what you "
                "would say to them about their task.\n"
                "Make StructuredOutput your first and only function call in every "
                "reply. Do not try a tool by its own name first to see whether it "
                "works: it does not, and the attempt is wasted. If you ever see "
                "\"No such tool available\", the tool is fine: you called it by its "
                "own name by mistake. Say nothing about that to the person and put "
                "the same request in `tool_calls`.\n\n"
                "TOOLS\n" + "\n".join(lines))
        return "\n\n".join(p for p in parts if p)

    @classmethod
    def _turns_text(cls, messages: list[dict]) -> str:
        return "\n\n".join(cls._turn_parts(messages)
                           + ["[Continue from here with your next reply.]"])

    @staticmethod
    def _turn_parts(messages: list[dict]) -> list[str]:
        """The conversation as blocks of text, one per message or tool call."""
        parts: list[str] = []
        names: dict[str, str] = {}
        for msg in messages:
            role, content = msg.get("role", ""), msg.get("content") or ""
            if role == "user":
                parts.append(f"[USER]\n{content}\n[/USER]")
            elif role == "assistant":
                if content:
                    parts.append(f"[ASSISTANT]\n{content}\n[/ASSISTANT]")
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function", {})
                    names[tc.get("id", "")] = fn.get("name", "")
                    parts.append(f"[ASSISTANT TOOL CALL id={tc.get('id', '')} "
                                 f"name={fn.get('name', '')}]\n{fn.get('arguments', '{}')}\n"
                                 "[/ASSISTANT TOOL CALL]")
            elif role == "tool":
                tid = msg.get("tool_call_id", "")
                parts.append(f"[TOOL RESULT id={tid} name={names.get(tid, '')}]\n{content}\n"
                             "[/TOOL RESULT]")
        return parts

    async def _chat_structured(self, model: str, messages: list[dict],
                               tools: list[dict] | None, env: dict,
                               on_delta=None) -> LLMResponse:
        import tempfile
        import time
        system = self._system_text(messages, tools) or "You are a helpful assistant."
        parts = self._turn_parts(messages)
        started = time.monotonic()
        response = None
        live, fresh = self._session_for(model, system, bool(tools), parts)
        if live is not None:
            # only what is new goes in; the CLI holds the rest of the conversation
            text = "\n\n".join(fresh) if live.sent else self._turns_text(messages)
            live.busy = True
            try:
                out = await self._run_cli(model, system, tools, env, on_delta, text,
                                          live.workdir, session=live)
                response = self._parse_stream(out, bool(tools), session=live)
            except RuntimeError as e:
                # the CLI lost or refused its conversation: say the whole thing again
                logger.warning("claude session not reused, sending the whole "
                               "conversation: %s", str(e)[:200])
                self._drop(live)
            except BaseException:
                self._drop(live)
                raise
            else:
                live.busy = False
                live.sent = parts
                live.expect = self._turn_parts([self._as_message(response)])
        if response is None:
            with tempfile.TemporaryDirectory(prefix="kaos-model-") as workdir:
                out = await self._run_cli(model, system, tools, env, on_delta,
                                          self._turns_text(messages), workdir)
            response = self._parse_stream(out, bool(tools))
        if response.usage is not None and response.usage.detail is not None:
            response.usage.detail["wall_ms"] = int((time.monotonic() - started) * 1000)
        return response

    async def _run_cli(self, model: str, system: str, tools: list[dict] | None, env: dict,
                       on_delta, text: str, workdir: str, session=None, images=()) -> str:
        sp = os.path.join(workdir, "system.txt")
        with open(sp, "w", encoding="utf-8") as f:
            f.write(system)
        cmd = self._resolve_cmd() + ["--print"] + self._isolation_args()
        if "--setting-sources" in self._help():
            cmd += ["--setting-sources", ""]      # no user hooks or plugins
        if model:
            cmd += ["--model", model]
        cmd += ["--output-format", "stream-json", "--verbose"]
        if images:
            cmd += ["--input-format", "stream-json"]
            text = json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "text", "text": text}, *images]}}) + "\n"
        if session is not None:
            cmd += ["--resume" if session.sent else "--session-id", session.sid]
        watch = None
        if on_delta is not None and "--include-partial-messages" in self._help():
            # the reply as it is written, for display; the result event
            # at the end is still what the caller gets
            cmd.append("--include-partial-messages")
            watch = CLIStreamText(on_delta, structured=bool(tools))
        if "--system-prompt-file" in self._help() or "--system-prompt[-file]" in self._help():
            cmd += ["--system-prompt-file", sp]
        else:
            cmd += ["--system-prompt", system]
        if tools:
            cmd += ["--json-schema", json.dumps(self.REPLY_SCHEMA)]
        return await self._run_with_retries(cmd, text.encode("utf-8"), env, cwd=workdir,
                                            watch=watch)

    # ── one CLI conversation per KAOS conversation (reuse_session) ──
    #
    # Each call used to say the whole conversation again in a new CLI
    # conversation, so the service read almost none of it from its cache
    # (harnesses-2026-12-11: about $6.30 per million tokens against Claude
    # Code's $0.94). With ``reuse_session`` the CLI conversation is kept and
    # continued with what is new. A call whose history is not exactly what the
    # kept conversation holds (compaction, a discarded reply, another
    # conversation) starts a new one, and a failure falls back to saying
    # everything again.

    def _session_for(self, model: str, system: str, want_tools: bool,
                     parts: list[str]) -> tuple[_CLISession | None, list[str]]:
        """The kept CLI conversation this call continues, or a new one, and
        the blocks it has not seen. (None, []) when reuse is off."""
        if not self.reuse_session or not all(
                flag in self._help() for flag in ("--resume", "--session-id")):
            return None, []
        import hashlib
        import tempfile
        import uuid
        key = hashlib.sha256(json.dumps([model, system, want_tools]).encode()).hexdigest()
        for s in self._sessions:
            held = s.sent + s.expect
            if (s.key == key and not s.busy and s.sent and len(parts) > len(held)
                    and parts[:len(held)] == held):
                self._sessions.remove(s)
                self._sessions.append(s)              # most recently used last
                return s, parts[len(held):]
        idle = [s for s in self._sessions if not s.busy]
        while len(self._sessions) >= self.MAX_SESSIONS and idle:
            self._drop(idle.pop(0))
        s = _CLISession(sid=str(uuid.uuid4()), key=key,
                        workdir=tempfile.mkdtemp(prefix="kaos-model-"))
        self._sessions.append(s)
        return s, parts

    def _drop(self, session: _CLISession) -> None:
        import shutil
        if session in self._sessions:
            self._sessions.remove(session)
        shutil.rmtree(session.workdir, ignore_errors=True)

    @staticmethod
    def _as_message(response: LLMResponse) -> dict:
        """The reply as the caller will hand it back in the next call."""
        m = response.choices[0].message
        return {"role": "assistant", "content": m.content or "",
                "tool_calls": m.tool_calls or []}

    def _parse_stream(self, out: str, want_tools: bool, session=None) -> LLMResponse:
        """Read the CLI's event stream: the last ``result`` event is the reply."""
        result: dict | None = None
        version = ""
        for line in out.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if isinstance(ev, dict) and ev.get("type") == "result":
                result = ev
            elif isinstance(ev, dict) and ev.get("type") == "system":
                version = str(ev.get("claude_code_version") or version)[:40]
        if result is None:
            # Not an event stream after all (a wrapper, an old CLI): text protocol.
            return self._parse(out)
        said = str(result.get("result") or "")
        if result.get("is_error"):
            raise RuntimeError(f"claude --print failed: {' '.join(said.split())[-600:]}")
        usage = None
        u = result.get("usage")
        if isinstance(u, dict):
            inp = sum(int(u.get(k) or 0) for k in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            outp = int(u.get("output_tokens") or 0)
            cost = result.get("total_cost_usd")
            cost = float(cost) if isinstance(cost, (int, float)) else None
            api_ms = result.get("duration_api_ms")
            api_ms = int(api_ms) if isinstance(api_ms, (int, float)) else None
            if session is not None:
                # a continued conversation reports its cost and time so far
                cost, session.cost = _since(cost, session.cost)
                api_ms, session.api_ms = _since(api_ms, session.api_ms)
            served = result.get("modelUsage")
            detail = {
                "fresh_input": int(u.get("input_tokens") or 0),
                "cache_write": int(u.get("cache_creation_input_tokens") or 0),
                "cache_read": int(u.get("cache_read_input_tokens") or 0),
                "served": sorted(str(k) for k in served)[:8] if isinstance(served, dict) else [],
                "requests": result.get("num_turns") if isinstance(
                    result.get("num_turns"), int) else None,
                "api_ms": api_ms,
                "cli": version,
                "continued": bool(session is not None and session.sent),
            }
            usage = LLMUsage(input_tokens=inp, output_tokens=outp, total_tokens=inp + outp,
                             cost_usd=cost, detail=detail)
        reply = result.get("structured_output")
        if not isinstance(reply, dict) and want_tools:
            try:
                reply = json.loads(said)
            except ValueError:
                reply = None
        if not isinstance(reply, dict) or "tool_calls" not in reply and "text" not in reply:
            response = self._parse(said)
            response.usage = usage
            return response
        calls = []
        for tc in reply.get("tool_calls") or []:
            if not isinstance(tc, dict) or not tc.get("name"):
                continue
            args = tc.get("arguments")
            calls.append({"id": "call_" + os.urandom(4).hex(), "type": "function",
                          "function": {"name": str(tc["name"]),
                                       "arguments": json.dumps(args if isinstance(args, dict)
                                                               else {})}})
        return LLMResponse(
            choices=[LLMChoice(
                message=LLMMessage(role="assistant", content=str(reply.get("text") or "") or None,
                                   tool_calls=calls or None),
                finish_reason="tool_calls" if calls else "end_turn")],
            usage=usage)

    async def _run_streaming_once(
        self, cmd: list[str], prompt_bytes: bytes, env: dict, cwd: str | None = None,
        on_chunk=None,
    ) -> str:
        """Single subprocess invocation with INCREMENTAL stdout reads
        gated by an idle-timeout and a wall-timeout.

        - If no new bytes arrive within ``self.idle_timeout`` seconds and
          the wall budget is still open → ``ProposerStalled`` (recoverable;
          the meta-harness should mark this iteration ``incomplete`` and
          continue).
        - If ``self.timeout`` (wall) is exceeded → ``TimeoutError``
          (hard failure — the call is unrecoverable for this iteration
          regardless of upstream state).
        - If the process exits non-zero → ``RuntimeError`` with stderr.
        - Otherwise returns the accumulated stdout text.

        This replaces the prior blocking ``subprocess.run(..., timeout=N)``
        which gave no early stall signal — closes P0 issue #11.
        """
        loop = asyncio.get_running_loop()
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            cwd=cwd,
        )
        # Send prompt and close stdin so the CLI knows input is complete.
        try:
            if proc.stdin is not None:
                proc.stdin.write(prompt_bytes)
                await proc.stdin.drain()
                proc.stdin.close()
        except (BrokenPipeError, ConnectionResetError):
            pass

        stdout_chunks: list[bytes] = []
        stderr_chunks: list[bytes] = []
        wall_deadline = loop.time() + self.timeout

        async def _drain_stderr():
            assert proc.stderr is not None
            while True:
                try:
                    c = await proc.stderr.read(8192)
                except Exception:
                    return
                if not c:
                    return
                stderr_chunks.append(c)

        stderr_task = asyncio.create_task(_drain_stderr())

        try:
            assert proc.stdout is not None
            while True:
                remaining_wall = wall_deadline - loop.time()
                if remaining_wall <= 0:
                    raise TimeoutError(
                        f"claude wall timeout after {self.timeout}s "
                        f"(received {sum(len(c) for c in stdout_chunks)} bytes)"
                    )
                read_to = min(self.idle_timeout, remaining_wall)
                try:
                    chunk = await asyncio.wait_for(
                        proc.stdout.read(8192), timeout=read_to,
                    )
                except asyncio.TimeoutError:
                    # Distinguish idle stall from wall-edge.
                    if (wall_deadline - loop.time()) <= 0.5:
                        raise TimeoutError(
                            f"claude wall timeout after {self.timeout}s "
                            f"(received {sum(len(c) for c in stdout_chunks)} bytes)"
                        )
                    raise ProposerStalled(
                        f"claude produced no output for {self.idle_timeout}s "
                        f"(received {sum(len(c) for c in stdout_chunks)} bytes total)"
                    )
                if not chunk:
                    # A CLI can close stdout before its exit status is available.
                    # Killing it in that interval can race asyncio's child watcher.
                    try:
                        await asyncio.wait_for(proc.wait(), max(0.0, wall_deadline - loop.time()))
                    except asyncio.TimeoutError:
                        raise TimeoutError(f"claude wall timeout after {self.timeout}s during exit") from None
                    break
                stdout_chunks.append(chunk)
                if on_chunk is not None:
                    try:
                        on_chunk(chunk)     # display only: never fails the call
                    except Exception:  # noqa: BLE001
                        on_chunk = None
        finally:
            # Always reap the process so we don't leak children.
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except (asyncio.TimeoutError, Exception):
                pass
            stderr_task.cancel()
            try:
                await stderr_task
            except (asyncio.CancelledError, Exception):
                pass

        rc = proc.returncode if proc.returncode is not None else -1
        stdout_text = b"".join(stdout_chunks).decode("utf-8", errors="replace")
        stderr_text = b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
        if rc != 0:
            # The CLI reports the real reason (limit reached, API error) on
            # stdout; stderr often holds only an unrelated warning.
            said = _cli_failure_text(stdout_text)
            raise RuntimeError(
                f"claude --print failed (rc={rc}): "
                + " | ".join(part for part in (said, stderr_text) if part)
            )
        return stdout_text

    async def close(self) -> None:
        for session in list(self._sessions):
            self._drop(session)


@dataclass
class _CLISession:
    """One CLI conversation kept for reuse: what it holds and what it has cost."""
    sid: str
    key: str                    # model, system prompt and reply format
    workdir: str                # the CLI finds a conversation by its directory
    sent: list[str] = field(default_factory=list)      # blocks it was handed
    expect: list[str] = field(default_factory=list)    # its last reply, as blocks
    cost: float = 0.0
    api_ms: int = 0
    busy: bool = False


def _since(total, before):
    """A running total turned into this call's share: (share, new total)."""
    if total is None:
        return None, before
    return (total - before if total >= before else total), total


_CLI_REASON = re.compile(
    r'"(result|subtype|api_error_status|error|message)"\s*:\s*'
    r'("(?:[^"\\]|\\.){0,400}"|-?\d+|true|false|null)')


def _cli_failure_text(stdout_text: str, room: int = 600) -> str:
    """What a failed CLI call said, for the error message: the fields that
    carry its reason first, then the end of its output. The end alone was a
    block of usage figures (two trials of the 2026-12-10 comparison ended on
    an exit 255 whose cause could not be read afterwards)."""
    flat = " ".join(stdout_text.split())
    seen, reasons = set(), []
    for key, value in _CLI_REASON.findall(flat):
        value = value.strip('"')
        if value in ("", "null") or (key, value) in seen:
            continue
        seen.add((key, value))
        reasons.append(f"{key}={value[:300]}")
        if len(reasons) >= 6:
            break
    head = "; ".join(reasons)
    tail = flat[-max(0, room - len(head)):] if len(head) < room else ""
    return " … ".join(part for part in (head, tail) if part)


# ── Factory ──────────────────────────────────────────────────────

def serialize_conversation(messages: list[dict], tools: list[dict] | None) -> str:
    """Flatten a full conversation + tool defs into one prompt string under
    the KAOS ``<tool_call>`` protocol. Shared by the claude_code and
    agent_sdk providers."""
    return ClaudeCodeProvider._serialize_conversation_impl(messages, tools)


def create_provider(provider_type: str, **kwargs) -> LLMProvider:
    """Create an LLM provider from config.

    Args:
        provider_type: "openai", "anthropic", or "local"
        **kwargs: Provider-specific config (api_key, endpoint, etc.)
    """
    if provider_type == "anthropic":
        api_key = kwargs.get("api_key") or os.environ.get(kwargs.get("api_key_env") or "ANTHROPIC_API_KEY", "")
        if not api_key:
            raise ValueError(
                "Anthropic API key required. Set ANTHROPIC_API_KEY environment variable "
                "or add api_key_env to your model config."
            )
        return AnthropicProvider(api_key=api_key, timeout=kwargs.get("timeout", 120.0))

    elif provider_type == "openai":
        api_key = kwargs.get("api_key") or os.environ.get(kwargs.get("api_key_env") or "OPENAI_API_KEY", "")
        if not api_key:
            raise ValueError(
                "OpenAI API key required. Set OPENAI_API_KEY environment variable "
                "or add api_key_env to your model config."
            )
        base_url = kwargs.get("endpoint") or "https://api.openai.com/v1"
        return OpenAIProvider(base_url=base_url, api_key=api_key, timeout=kwargs.get("timeout", 120.0),
                              repetition_penalty=kwargs.get("repetition_penalty"))

    elif provider_type == "local":
        endpoint = kwargs.get("endpoint") or "http://localhost:8000/v1"
        return LocalProvider(endpoint=endpoint, timeout=kwargs.get("timeout", 120.0))

    elif provider_type == "claude_code":
        model_id = kwargs.get("model_id", "")
        timeout = kwargs.get("timeout", 120.0)
        idle_timeout = kwargs.get("idle_timeout", 60.0)
        return ClaudeCodeProvider(model_id=model_id, timeout=timeout,
                                  idle_timeout=idle_timeout,
                                  reuse_session=bool(kwargs.get("reuse_session")))

    elif provider_type in ("codex_cli", "gemini_cli"):
        from kaos.router.cli_models import CodexCLIProvider, GeminiCLIProvider
        cls = CodexCLIProvider if provider_type == "codex_cli" else GeminiCLIProvider
        return cls(model_id=kwargs.get("model_id", ""), timeout=kwargs.get("timeout", 900.0))

    elif provider_type == "agent_sdk":
        from kaos.router.agent_sdk import AgentSDKProvider
        model_id = kwargs.get("model_id", "sonnet")
        timeout = kwargs.get("timeout", 300.0)
        return AgentSDKProvider(model_id=model_id, timeout=timeout)

    else:
        from kaos.plugins import get_registry
        factory = get_registry().providers.get(provider_type)
        if factory is not None:
            return factory(**kwargs)
        raise ValueError(
            f"Unknown provider: {provider_type}. "
            "Use 'openai', 'anthropic', 'local', 'claude_code', 'agent_sdk', "
            "or a provider registered by an installed kaos plugin."
        )
