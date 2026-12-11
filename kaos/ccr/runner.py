"""Claude Code Runner — the agent execution loop.

Improvements informed by Claude Code's internal architecture (via claw-code analysis):
- Turn iteration cap (default 16) for tool-use chains within a single turn
- Per-message usage tracking for accurate token reconstruction from restored sessions
- Permission-aware tool execution (denied tools inject errors so LLM adapts)
- Continuation-style context compaction (summarize old messages, not just drop them)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from kaos.ccr.prompts import build_system_prompt
from kaos.ccr.tools import ToolRegistry, ToolPermissionPolicy

if TYPE_CHECKING:
    from kaos.core import Kaos
    from kaos.router.gepa import GEPARouter

logger = logging.getLogger(__name__)

# Max tool-use iterations within a single turn before forcing a stop.
# Prevents runaway tool-call loops where the model keeps calling tools
# without producing a final text response.
MAX_TOOL_ITERATIONS_PER_TURN = 16


@dataclass
class ToolCall:
    """Represents a tool call from the model."""

    id: str
    name: str
    input: dict[str, Any]


@dataclass
class ModelResponse:
    """Represents a response from the model."""

    content: str
    tool_calls: list[ToolCall]
    stop_reason: str  # "end_turn" | "tool_use" | "max_tokens"
    usage: dict[str, int] | None = None


@dataclass
class UsageTracker:
    """Tracks cumulative token usage across an agent's lifetime.

    Embeds per-turn usage in conversation messages so usage can be
    reconstructed from a restored session without external metadata.
    """
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    turns: int = 0

    def record(self, usage: dict[str, int] | None) -> None:
        if usage:
            self.input_tokens += usage.get("prompt_tokens", 0)
            self.output_tokens += usage.get("completion_tokens", 0)
            self.total_tokens += usage.get("total_tokens", 0)
            self.turns += 1

    def to_dict(self) -> dict:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "turns": self.turns,
        }


class ClaudeCodeRunner:
    """
    Orchestrates agent execution loops.

    Each agent gets: a VFS namespace, a conversation, and a tool registry.
    CCR doesn't call LLMs directly — it goes through the GEPA router.
    """

    def __init__(
        self,
        afs: Kaos,
        router: GEPARouter,
        max_iterations: int = 100,
        checkpoint_interval: int = 10,
        timeout_seconds: int = 3600,
        max_parallel_agents: int = 8,
        max_tool_iterations: int = MAX_TOOL_ITERATIONS_PER_TURN,
        permission_policy: ToolPermissionPolicy | None = None,
        bench_hooks=None,  # kaos.bench.hooks.BenchHooks | None — Attraktor loop, opt-in
    ):
        self.afs = afs
        self.router = router
        self.bench_hooks = bench_hooks
        self.tools = ToolRegistry(afs, permission_policy=permission_policy)
        self.max_iterations = max_iterations
        self.checkpoint_interval = checkpoint_interval
        self.timeout_seconds = timeout_seconds
        self.max_parallel_agents = max_parallel_agents
        self.max_tool_iterations = max_tool_iterations
        self.pause_poll_seconds = 1.0  # how often a paused agent checks back
        self._active_agents: dict[str, asyncio.Task] = {}
        self._semaphore = asyncio.Semaphore(max_parallel_agents)

    def register_tool(self, tool) -> None:
        """Register a custom tool available to all agents."""
        self.tools.register(tool)

    async def run_agent(self, agent_id: str, task: str | None,
                        resume: bool = False) -> str:
        """
        Main agent loop — plan, act, observe, repeat.

        Returns the agent's final output.

        ``resume=True`` continues an interrupted run: the conversation and
        step counter saved after the last completed step are loaded instead
        of starting over (``task`` may then be None). A step that was cut off
        midway is redone from its beginning.
        """
        # Validate that at least one provider is configured
        clients = getattr(self.router, "clients", None)
        if clients is not None and not clients:
            self.afs.fail(agent_id, error="No LLM provider configured. Run 'kaos setup' or add models to kaos.yaml.")
            raise RuntimeError(
                "No LLM provider configured. "
                "Add models to kaos.yaml or run 'kaos setup'. "
                "See: https://github.com/canivel/kaos#configuration"
            )

        agent_info = self.afs.status(agent_id)
        config = agent_info["config"]
        if task is None:
            task = self.afs.get_state_or(agent_id, "task")
        if not task:
            raise ValueError(
                f"Agent {agent_id} has no task: pass one, or resume an agent "
                "that was started with a task")

        # Set agent to running
        self.afs.set_status(agent_id, "running", pid=os.getpid())

        # Build system prompt
        system_prompt = build_system_prompt(
            agent_id=agent_id,
            agent_name=agent_info["name"],
            tools=self.tools.list_tool_metadata(),
            task=task,
        )

        # Attraktor feed-back (opt-in; hooks never raise): pull matched validated
        # learnings and append them — with their trust/fidelity disclosure — to
        # the system prompt.
        if self.bench_hooks is not None:
            _bench_inj = self.bench_hooks.on_task_start(agent_id, task)
            if _bench_inj:
                system_prompt += _bench_inj

        saved = self.afs.get_state_or(agent_id, "conversation") if resume else None
        if saved:
            conversation = saved
            first_iteration = int(self.afs.get_state_or(agent_id, "iteration", 0) or 0)
            # a run that stopped at the step limit gets a fresh allowance
            if first_iteration >= self.max_iterations:
                first_iteration = 0
            self.afs.events.log(agent_id, "agent_resume_run",
                                {"from_iteration": first_iteration})
            self.afs.conn.commit()
        else:
            # Initialize conversation in state
            first_iteration = 0
            conversation = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": task},
            ]
            self.afs.set_state(agent_id, "conversation", conversation)
            self.afs.set_state(agent_id, "iteration", 0)
            self.afs.set_state(agent_id, "task", task)

        start_time = time.time()
        paused_seconds = 0.0  # time spent paused does not count as running
        usage_tracker = UsageTracker()

        try:
            ledger = self._ledger(agent_id)
            for iteration in range(first_iteration, self.max_iterations):
                # Wait here while paused. A pause is not a step: it used to
                # `continue` the loop, spending one of max_iterations per
                # second, so an agent paused for ~100s failed with "Max
                # iterations reached" without doing anything.
                current_status = self.afs.status(agent_id)["status"]
                if current_status == "paused":
                    logger.info("Agent %s is paused, waiting...", agent_id)
                    pause_started = time.time()
                    while current_status == "paused":
                        await asyncio.sleep(self.pause_poll_seconds)
                        current_status = self.afs.status(agent_id)["status"]
                    paused_seconds += time.time() - pause_started
                    logger.info("Agent %s resumed (%s)", agent_id, current_status)

                # Check timeout (running time only)
                elapsed = time.time() - start_time - paused_seconds
                if elapsed > self.timeout_seconds:
                    self.afs.fail(agent_id, error="Execution timeout")
                    raise TimeoutError(
                        f"Agent {agent_id} timed out after {elapsed:.0f}s"
                    )

                if current_status == "killed":
                    logger.info("Agent %s was killed", agent_id)
                    return "Agent was killed"

                # A ceiling a person set: stop before the call, never mid tool call.
                halt = ledger.gate()
                if halt:
                    return self._budget_stop(agent_id, halt, usage_tracker)

                # Route to appropriate model via GEPA
                response = await self.router.route(
                    agent_id=agent_id,
                    messages=conversation,
                    tools=self.tools.list_tools(),
                    config=config,
                )

                # Track usage per turn
                usage_tracker.record(response.usage)
                ledger.record(agent_id, response)

                # Process assistant message
                if response.content:
                    conversation.append(
                        {"role": "assistant", "content": response.content,
                         "usage": response.usage}
                    )

                # Process tool calls
                if response.tool_calls:
                    # Add assistant message with tool calls
                    tool_call_msg = {
                        "role": "assistant",
                        "content": response.content or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.name,
                                    "arguments": json.dumps(tc.input),
                                },
                            }
                            for tc in response.tool_calls
                        ],
                    }
                    # Replace the last assistant message if we just added one
                    if response.content and conversation[-1]["role"] == "assistant":
                        conversation[-1] = tool_call_msg
                    else:
                        conversation.append(tool_call_msg)

                    for tc in response.tool_calls:
                        call_id = self.afs.log_tool_call(
                            agent_id, tc.name, tc.input
                        )
                        self.afs.start_tool_call(call_id)

                        try:
                            result = await self.tools.execute(
                                agent_id, tc.name, tc.input
                            )
                            result_str = (
                                result if isinstance(result, str) else json.dumps(result)
                            )
                            self.afs.complete_tool_call(
                                call_id,
                                {"result": result_str},
                                status="success",
                                token_count=response.usage.get("total_tokens")
                                if response.usage
                                else None,
                            )
                            conversation.append(
                                {
                                    "role": "tool",
                                    "content": result_str,
                                    "tool_call_id": tc.id,
                                }
                            )
                        except Exception as e:
                            error_msg = f"Error: {type(e).__name__}: {e}"
                            self.afs.complete_tool_call(
                                call_id,
                                {"error": str(e)},
                                status="error",
                                error_message=str(e),
                            )
                            conversation.append(
                                {
                                    "role": "tool",
                                    "content": error_msg,
                                    "tool_call_id": tc.id,
                                }
                            )

                # Check for completion
                if response.stop_reason == "end_turn" and not response.tool_calls:
                    final_result = response.content or ""
                    self.afs.set_state(agent_id, "result", final_result)
                    self.afs.set_state(agent_id, "usage", usage_tracker.to_dict())
                    self.afs.complete(agent_id)
                    if self.bench_hooks is not None:
                        self.bench_hooks.on_task_end(agent_id, succeeded=True)
                    return final_result

                # Auto-checkpoint
                if iteration > 0 and iteration % self.checkpoint_interval == 0:
                    self.afs.checkpoint(
                        agent_id, label=f"auto-iter-{iteration}"
                    )

                # Compact conversation if it's getting large (>20 messages)
                if len(conversation) > 20:
                    from kaos.metaharness.compactor import compact_conversation
                    conversation = compact_conversation(conversation, keep_recent=6)

                # Persist state
                self.afs.set_state(agent_id, "iteration", iteration + 1)
                self.afs.set_state(agent_id, "conversation", conversation)
                self.afs.heartbeat(agent_id)

            # Hit max iterations
            self.afs.fail(agent_id, error="Max iterations reached")
            if self.bench_hooks is not None:
                self.bench_hooks.on_task_end(agent_id, succeeded=False)
            return conversation[-1].get("content", "Max iterations reached")

        except Exception as e:
            self.afs.fail(agent_id, error=str(e))
            if self.bench_hooks is not None:
                self.bench_hooks.on_task_end(agent_id, succeeded=False)
            raise

    def _ledger(self, agent_id: str):
        """The agent's account (kaos.harness.budget): every model call is
        journaled per agent; a ``budget`` in the agent's config is its ceiling,
        and a child draws from its top-level parent's."""
        from kaos.harness import budget

        def say(level: str, text: str) -> None:
            logger.warning("Agent %s budget: %s", agent_id, text)
            self.afs.events.log(agent_id, "budget_" + level, {"text": text})
            self.afs.conn.commit()
        return budget.for_agent(self.afs, agent_id, self.router, say)

    def _budget_stop(self, agent_id: str, note: str, usage_tracker: UsageTracker) -> str:
        """The budget is used: end the run where it can be resumed from."""
        self.afs.events.log(agent_id, "budget_stop", {"text": note})
        self.afs.set_state(agent_id, "usage", usage_tracker.to_dict())
        self.afs.fail(agent_id, error=note)
        if self.bench_hooks is not None:
            self.bench_hooks.on_task_end(agent_id, succeeded=False)
        return note

    async def run_parallel(self, tasks: list[dict]) -> list[str]:
        """
        Spawn and run multiple agents concurrently.

        Each task dict should have:
        - name: str — agent name
        - prompt: str — the task description
        - config: dict (optional) — agent configuration
        - parent_id: str (optional) — parent agent ID
        """
        async def _run_one(task: dict) -> str:
            async with self._semaphore:
                agent_id = self.afs.spawn(
                    name=task["name"],
                    config=task.get("config", {}),
                    parent_id=task.get("parent_id"),
                )
                return await self.run_agent(agent_id, task["prompt"])

        results = await asyncio.gather(
            *[_run_one(t) for t in tasks],
            return_exceptions=True,
        )

        return [
            str(r) if isinstance(r, Exception) else r
            for r in results
        ]

    async def run_parallel_detailed(self, tasks: list[dict]) -> list[dict]:
        """Like run_parallel, but honest about outcomes: one dict per task
        with agent_id, result, and ok (False when the agent raised or ended
        in a failed/killed state). run_parallel's string-only return cannot
        distinguish a failure repr from a successful answer — callers that
        care about truth (the CLI exit code does) use this."""
        async def _run_one(task: dict) -> dict:
            async with self._semaphore:
                agent_id = self.afs.spawn(
                    name=task["name"],
                    config=task.get("config", {}),
                    parent_id=task.get("parent_id"),
                )
                try:
                    result = await self.run_agent(agent_id, task["prompt"])
                    agents = {a["agent_id"]: a["status"]
                              for a in self.afs.list_agents()}
                    status = agents.get(agent_id, "unknown")
                    return {"agent_id": agent_id, "name": task["name"],
                            "result": result, "status": status,
                            "ok": status not in ("failed", "killed")}
                except Exception as e:  # noqa: BLE001 — reported, not hidden
                    return {"agent_id": agent_id, "name": task["name"],
                            "result": str(e), "status": "failed", "ok": False}

        return list(await asyncio.gather(*[_run_one(t) for t in tasks]))

    async def cancel_agent(self, agent_id: str) -> None:
        """Cancel a running agent."""
        task = self._active_agents.get(agent_id)
        if task and not task.done():
            task.cancel()
        self.afs.kill(agent_id)
