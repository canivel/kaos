"""Claude Agent SDK provider — uses the Agent SDK for LLM calls.

Runs within a Claude Code session context. No subprocess spawning,
no conversation replay, no rate limit competition with active sessions.

Usage in kaos.yaml:
    models:
      claude-sonnet:
        provider: agent_sdk
        model_id: claude-sonnet-4-6
        timeout: 120
        use_for: [trivial, moderate, complex, critical]

Requires: uv pip install claude-agent-sdk
"""

from __future__ import annotations

import asyncio
import logging

from kaos.router.providers import (
    LLMProvider, LLMResponse, serialize_conversation, parse_tool_response,
)

logger = logging.getLogger(__name__)


class AgentSDKProvider(LLMProvider):
    """LLM provider using the Claude Agent SDK.

    Unlike ClaudeCodeProvider (which shells out to `claude --print`),
    this uses the SDK directly:
    - No subprocess spawning or conversation replay
    - No rate limit competition with active Claude Code sessions
    - Native async streaming
    - System prompt support via SDK parameter
    """

    def __init__(self, model_id: str = "claude-sonnet-4-6", timeout: float = 300.0):
        self.model_id = model_id
        self.timeout = timeout

    async def chat(
        self,
        model: str,
        messages: list[dict],
        temperature: float = 0.1,
        max_tokens: int = 4096,
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
    ) -> LLMResponse:
        from kaos.harness.attachments import split_images
        if split_images(messages)[1]:
            raise ValueError("Use the Claude CLI or a vision model for image inputs.")
        try:
            from claude_agent_sdk import query, ClaudeAgentOptions, ResultMessage
        except ImportError:
            raise ImportError(
                "claude-agent-sdk not installed. Install with: uv pip install claude-agent-sdk\n"
                "Or use a different provider: claude_code, anthropic, openai, local"
            )

        # Full conversation + tool defs flattened under the shared
        # <tool_call> protocol — same mechanism as ClaudeCodeProvider, so
        # this provider is a real tool-calling provider: the model emits
        # <tool_call> blocks as TEXT, the CCR runner executes them against
        # the VFS, and no SDK-side tool round-trip (turn 2) is ever needed.
        prompt = serialize_conversation(messages, tools)
        effective_model = model or self.model_id

        result_text = ""
        result_is_error = False
        content_parts: list[str] = []

        max_retries = 2
        for attempt in range(max_retries):
            result_text = ""
            result_is_error = False
            content_parts.clear()
            try:
                async def _run():
                    nonlocal result_text, result_is_error
                    async for message in query(
                        prompt=prompt,
                        options=ClaudeAgentOptions(
                            model=effective_model,
                            max_turns=1,
                            # Session isolation — without these the SDK
                            # inherits the *user's* Claude Code config:
                            # their MCP servers (mail, calendars, ...)
                            # leaked into KAOS agents, and built-in tools
                            # (Write/Bash) made the model burn its single
                            # turn on a tool_use and die with "Reached
                            # maximum number of turns (1)".
                            tools=[],
                            allowed_tools=[],
                            mcp_servers={},
                            strict_mcp_config=True,
                            permission_mode="bypassPermissions",
                        ),
                    ):
                        if isinstance(message, ResultMessage):
                            result_text = message.result or ""
                            result_is_error = bool(
                                getattr(message, "is_error", False)
                            )
                        elif hasattr(message, "message") and hasattr(message.message, "content"):
                            for block in (message.message.content or []):
                                if hasattr(block, "text") and block.text:
                                    content_parts.append(block.text)

                await asyncio.wait_for(_run(), timeout=self.timeout)

                if result_is_error:
                    # The SDK flagged the run (e.g. max turns). If assistant
                    # text still streamed, use it; otherwise treat as a
                    # retryable failure.
                    if content_parts:
                        result_text = ""
                        break
                    raise RuntimeError(
                        f"Agent SDK error result: {result_text or 'unknown'}"
                    )
                break  # success

            except asyncio.TimeoutError:
                raise TimeoutError(f"Agent SDK call timed out after {self.timeout}s")
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning(
                        "Agent SDK attempt %d/%d failed: %s. Retrying in 3s...",
                        attempt + 1, max_retries, e,
                    )
                    await asyncio.sleep(3)
                else:
                    raise RuntimeError(f"Agent SDK error after {max_retries} attempts: {e}")

        # Prefer the final result text; fall back to streamed blocks
        final_text = result_text or "\n".join(content_parts)

        if not final_text.strip():
            raise RuntimeError(
                "Agent SDK returned empty response. "
                "Check that ANTHROPIC_API_KEY is set or Claude Code is authenticated."
            )

        # Extract <tool_call> blocks into OpenAI-style tool_calls
        return parse_tool_response(final_text)

    @staticmethod
    def _split_messages(messages: list[dict]) -> tuple[str, str]:
        """Split messages into system prompt and user prompt."""
        system_parts = []
        user_parts = []
        for msg in messages:
            role = msg.get("role", "")
            content = msg.get("content") or ""
            if role == "system":
                system_parts.append(content)
            elif role == "user":
                user_parts.append(content)
            elif role == "assistant" and content:
                user_parts.append(f"[Prior assistant response]\n{content}")
            elif role == "tool" and content:
                user_parts.append(f"[Tool result]\n{content}")
        return "\n\n".join(system_parts), "\n\n".join(user_parts)

    async def close(self) -> None:
        pass
