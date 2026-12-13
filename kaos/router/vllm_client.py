"""Lightweight async vLLM client using raw httpx. No openai SDK needed."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from kaos._extras import require

httpx = require("httpx", "router", "The vLLM client")

logger = logging.getLogger(__name__)


@dataclass
class ChatMessage:
    role: str
    content: str | None = None
    tool_calls: list[dict] | None = None
    tool_call_id: str | None = None


@dataclass
class ChatChoice:
    message: ChatMessage
    finish_reason: str | None = None


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass
class ChatCompletion:
    choices: list[ChatChoice] = field(default_factory=list)
    usage: Usage | None = None


async def read_chat_stream(response, on_delta) -> dict:
    """Read an OpenAI-style ``chat/completions`` SSE stream into the same dict
    a non-streamed call returns, calling ``on_delta(text)`` for each piece of
    reply text. A server that ignored ``stream`` and answered with one JSON
    body is read as that body."""
    content: list[str] = []
    calls: dict[int, dict] = {}
    role, finish, usage = "assistant", None, None
    plain: list[str] = []
    events = 0
    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            if line.strip() and not line.startswith((":", "event:", "id:", "retry:")):
                plain.append(line)
            continue
        raw = line[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        try:
            chunk = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(chunk, dict):
            continue
        events += 1
        if chunk.get("error"):
            err = chunk["error"]
            raise RuntimeError("model stream error: " + str(
                err.get("message") if isinstance(err, dict) else err))
        if chunk.get("usage"):
            usage = chunk["usage"]
        for choice in chunk.get("choices") or []:
            if choice.get("index", 0) != 0:
                continue
            delta = choice.get("delta") or {}
            role = delta.get("role") or role
            piece = delta.get("content")
            if isinstance(piece, str) and piece:
                content.append(piece)
                on_delta(piece)
            for tc in delta.get("tool_calls") or []:
                slot = calls.setdefault(tc.get("index", 0), {
                    "id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                if tc.get("id"):
                    slot["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["function"]["name"] += fn["name"]
                if fn.get("arguments"):
                    slot["function"]["arguments"] += fn["arguments"]
            if choice.get("finish_reason"):
                finish = choice["finish_reason"]
    if not events and plain:
        data = json.loads("\n".join(plain))
        if isinstance(data, dict):
            return data
    message: dict[str, Any] = {"role": role, "content": "".join(content) or None}
    if calls:
        message["tool_calls"] = [calls[i] for i in sorted(calls)]
        for tc in message["tool_calls"]:
            tc["function"]["arguments"] = tc["function"]["arguments"] or "{}"
    return {"choices": [{"message": message, "finish_reason": finish}], "usage": usage}


async def post_chat(client, url: str, payload: dict, on_delta=None) -> dict:
    """POST a chat completion and return the response dict; with ``on_delta``
    the reply is streamed (SSE) and its text handed over as it arrives."""
    if on_delta is not None:
        body = {**payload, "stream": True, "stream_options": {"include_usage": True}}
        async with client.stream("POST", url, json=body) as response:
            if response.status_code < 400:
                return await read_chat_stream(response, on_delta)
            await response.aread()          # so the error carries the server's reason
            if response.status_code not in (400, 422) or "stream" not in response.text.lower():
                response.raise_for_status()
        # this server refused the streaming fields: ask the plain way
    response = await client.post(url, json=payload)
    response.raise_for_status()
    return response.json()


class VLLMClient:
    """
    Async HTTP client for vLLM's OpenAI-compatible /v1/chat/completions endpoint.

    Pure httpx — no openai SDK, no litellm, no dspy.
    """

    def __init__(self, base_url: str, timeout: float = 120.0,
                 repetition_penalty: float | None = None):
        self.repetition_penalty = repetition_penalty
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def chat(
        self,
        model: str,
        messages: list[dict],
        temperature: float = 0.1,
        max_tokens: int = 4096,
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
        on_delta=None,
    ) -> ChatCompletion:
        """Send a chat completion request to vLLM."""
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

        url = f"{self.base_url}/chat/completions"
        return self._parse(await post_chat(client, url, payload, on_delta))

    @staticmethod
    def _parse(data: dict) -> ChatCompletion:
        """Parse raw JSON into a ChatCompletion dataclass."""
        choices = []
        for c in data.get("choices", []):
            msg_data = c.get("message", {})

            # Parse tool calls if present
            tool_calls = None
            raw_tc = msg_data.get("tool_calls")
            if raw_tc:
                tool_calls = [
                    {
                        "id": tc.get("id", ""),
                        "type": tc.get("type", "function"),
                        "function": {
                            "name": tc.get("function", {}).get("name", ""),
                            "arguments": tc.get("function", {}).get("arguments", "{}"),
                        },
                    }
                    for tc in raw_tc
                ]

            message = ChatMessage(
                role=msg_data.get("role", "assistant"),
                content=msg_data.get("content"),
                tool_calls=tool_calls,
                tool_call_id=msg_data.get("tool_call_id"),
            )
            choices.append(ChatChoice(
                message=message,
                finish_reason=c.get("finish_reason"),
            ))

        usage = None
        usage_data = data.get("usage")
        if usage_data:
            usage = Usage(
                prompt_tokens=usage_data.get("prompt_tokens", 0),
                completion_tokens=usage_data.get("completion_tokens", 0),
                total_tokens=usage_data.get("total_tokens", 0),
            )

        return ChatCompletion(choices=choices, usage=usage)

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
