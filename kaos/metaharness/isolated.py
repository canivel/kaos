"""Run a meta-harness candidate in its own process (parent side).

See ``kaos.metaharness._harness_child`` for the protocol and for what this
isolation is — a separate process with a hard timeout — and is not (a
security sandbox).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any, Callable

_LINE_LIMIT = 64 * 1024 * 1024  # one protocol line may carry a large result


class HarnessLoadError(ValueError):
    """The candidate's source could not be loaded (syntax error, no run())."""


class HarnessCrashed(RuntimeError):
    """The candidate's process ended before answering."""


class HarnessRunError(Exception):
    """The candidate's run() raised. ``traceback`` is the child's traceback."""

    def __init__(self, message: str, traceback: str = ""):
        super().__init__(message)
        self.traceback = traceback


class HarnessProcess:
    """One candidate, loaded in one child process, run problem by problem."""

    def __init__(self, source: str, name: str = "candidate",
                 llm: Callable[..., str] | None = None):
        self.source = source
        self.name = name
        self.llm = llm
        self._proc: asyncio.subprocess.Process | None = None

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def start(self, timeout: float = 60.0) -> None:
        """Start the child and load the source. Raises HarnessLoadError."""
        env = dict(os.environ)
        # the candidate could import whatever the search process could
        env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
        self._proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "kaos.metaharness._harness_child",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=None, env=env, limit=_LINE_LIMIT,
        )
        await self._send({"source": self.source, "name": self.name})
        try:
            msg = await asyncio.wait_for(self._recv(), timeout=timeout)
        except asyncio.TimeoutError:
            await self.kill()
            raise HarnessLoadError(
                f"Harness took more than {timeout:.0f}s to load") from None
        except HarnessCrashed as e:
            raise HarnessLoadError(f"Harness could not be loaded: {e}") from None
        if msg.get("op") == "load_error":
            await self.kill()
            err = msg.get("error", "load error")
            # keep the message callers and stored traces already know
            if "does not define a run() function" in err:
                err = "Harness source does not define a run() function"
            raise HarnessLoadError(err)

    async def run(self, problem_input: Any) -> Any:
        """Run the candidate on one input. The caller applies the timeout and
        calls ``kill()`` when it expires."""
        if not self.alive:
            raise HarnessCrashed("harness process is not running")
        await self._send({"op": "run", "input": problem_input})
        while True:
            msg = await self._recv()
            op = msg.get("op")
            if op == "result":
                return msg.get("value")
            if op == "error":
                raise HarnessRunError(msg.get("error", "error"),
                                      msg.get("traceback", ""))
            if op == "llm":
                await self._send(await self._answer_llm(msg))

    async def _answer_llm(self, msg: dict) -> dict:
        if self.llm is None:
            return {"error": "no model is configured for this evaluation"}
        try:
            text = await asyncio.to_thread(
                self.llm, msg.get("prompt", ""), model=msg.get("model") or "",
                max_tokens=int(msg.get("max_tokens") or 256),
                temperature=float(msg.get("temperature", 0.1)),
            )
            return {"text": text}
        except Exception as e:  # noqa: BLE001 — handed to the candidate
            return {"error": f"{type(e).__name__}: {e}"}

    async def _send(self, msg: dict) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        try:
            self._proc.stdin.write((json.dumps(msg, default=str) + "\n").encode())
            await self._proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            raise HarnessCrashed(await self._exit_reason()) from None

    async def _recv(self) -> dict:
        assert self._proc is not None and self._proc.stdout is not None
        line = await self._proc.stdout.readline()
        if not line:
            raise HarnessCrashed(await self._exit_reason())
        return json.loads(line)

    async def _exit_reason(self) -> str:
        assert self._proc is not None
        try:
            code = await asyncio.wait_for(self._proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            code = None
        return f"harness process exited (code {code}) before answering"

    async def kill(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            pass

    close = kill
