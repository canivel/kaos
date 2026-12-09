"""Child process that runs one meta-harness candidate.

Candidates are code written by a model. They are loaded and run here, in a
process of their own, never inside the search process: if a candidate hangs,
calls ``sys.exit``, corrupts interpreter state or segfaults, the parent kills
this process and carries on.

Protocol (one JSON object per line):

    parent → child   {"source": "...", "name": "..."}      first line
    child  → parent  {"op": "ready"} | {"op": "load_error", "error", "traceback"}
    parent → child   {"op": "run", "input": {...}}
    child  → parent  {"op": "llm", "prompt", "model", "max_tokens", "temperature"}
    parent → child   {"text": "..."} | {"error": "..."}
    child  → parent  {"op": "result", "value": ...} | {"op": "error", "error", "traceback"}

The protocol uses the process's original stdout; ``print`` inside a candidate
goes to stderr so it cannot corrupt it.

This is process isolation with a timeout, not a security sandbox: the child
runs with the same user and the same file and network access as KAOS.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import traceback
import types


def main() -> int:
    proto_out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)               # anything the candidate prints goes to stderr
    sys.stdout = sys.stderr
    proto_in = sys.stdin

    def send(msg: dict) -> None:
        proto_out.write(json.dumps(msg, default=str) + "\n")
        proto_out.flush()

    first = proto_in.readline()
    if not first:
        return 0
    spec = json.loads(first)
    name = spec.get("name") or "candidate"

    def llm(prompt: str, *, model: str = "", max_tokens: int = 256,
            temperature: float = 0.1) -> str:
        """Ask the parent's configured model. Returns the response text."""
        send({"op": "llm", "prompt": str(prompt), "model": model,
              "max_tokens": max_tokens, "temperature": temperature})
        line = proto_in.readline()
        if not line:
            raise RuntimeError("the search process went away")
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply.get("text", "")

    module = types.ModuleType(f"_harness_{name}")
    module.llm = llm
    try:
        exec(compile(spec["source"], f"<harness:{name}>", "exec"), module.__dict__)
        if not hasattr(module, "run"):
            raise ValueError("Harness source does not define a run() function")
    except BaseException as e:  # noqa: BLE001 — includes SystemExit at import
        send({"op": "load_error", "error": f"{type(e).__name__}: {e}",
              "traceback": traceback.format_exc()[-2000:]})
        return 0
    send({"op": "ready"})

    for line in proto_in:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        if msg.get("op") != "run":
            continue
        try:
            fn = module.run
            if asyncio.iscoroutinefunction(fn):
                value = asyncio.run(fn(msg["input"]))
            else:
                value = fn(msg["input"])
            send({"op": "result", "value": value})
        except Exception as e:  # noqa: BLE001 — reported to the parent
            send({"op": "error", "error": f"{type(e).__name__}: {e}",
                  "traceback": traceback.format_exc()[-2000:]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
