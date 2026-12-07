"""KAOS as a Harbor agent — the adapter for Terminal-Bench and other Harbor
datasets.

    harbor run -d terminal-bench/terminal-bench@4.1.0 \\
        -a kaos.harness.harbor_agent:KaosAgent \\
        --ak kaos_config=/path/to/kaos.yaml --ak memory=off

The KAOS loop runs on the host; its tools execute *inside the task
container* through ``environment.exec``. Every trial is journaled to its own
SQLite file (``<logs_dir>/kaos.db``) so a scored run can be published and
audited end to end.

Arms (``--ak memory=...``), matching the Terminal-Bench probe lock:

- ``off``     learning switched off: the bare harness (B0)
- ``frozen``  a memory bank snapshot is injected read-only (FULL). The
              snapshot is a database built beforehand from *development*
              tasks only; nothing is learned or written during a scored run.
- ``learn``   DEVELOPMENT TASKS ONLY: after the task the agent reflects on
              its own trace and its proposals are appended (pending) to the
              library database. Never use this arm on a held-out dataset —
              the probe lock VOIDs any run whose library cites a held-out task.

This module imports Harbor lazily so the rest of KAOS never depends on it.
"""

from __future__ import annotations

import base64
import hashlib
import json
import shlex
import tempfile
import time
from pathlib import Path
from typing import Any

from kaos.ccr.tools import ToolDefinition, ToolRegistry

MAX_OUT = 30_000

BENCH_SYSTEM_PROMPT = """\
You are an autonomous engineer working in a Linux container through a shell.
There is no human to ask: decide, act, and verify on your own.

Method:
1. Inspect before acting: list files, read what is relevant, check which tools exist.
2. Work in small steps and look at every command's output before the next one.
3. Prefer simple, observable commands. For long-running work, run it in the
   background and poll, rather than blocking past the timeout.
4. The task is graded by hidden tests on the final state of the container.
   Before finishing, re-read the task and verify each requirement by running
   something that would fail if it were not met.
5. When everything is verified, reply with a short summary and stop calling tools.
"""


def _clip(text: str) -> str:
    if len(text) <= MAX_OUT:
        return text
    half = MAX_OUT // 2
    return text[:half] + f"\n… [{len(text) - MAX_OUT} chars elided] …\n" + text[-half:]


class EnvironmentTools:
    """The workspace coding tools, executed inside a Harbor environment
    (anything with ``async exec(command, cwd, env, timeout_sec)`` and
    ``async upload_file(source, target)``)."""

    def __init__(self, environment: Any, cwd: str | None = None):
        self.env = environment
        self.cwd = cwd

    async def _sh(self, command: str, timeout: int = 120) -> tuple[int, str]:
        r = await self.env.exec(command, cwd=self.cwd, timeout_sec=timeout)
        out = (r.stdout or "")
        if r.stderr:
            out += ("\n" if out and not out.endswith("\n") else "") + r.stderr
        return r.return_code, out

    async def bash(self, command: str, timeout: int = 120) -> str:
        timeout = max(1, min(int(timeout or 120), 3600))
        try:
            rc, out = await self._sh(command, timeout)
        except Exception as e:  # noqa: BLE001 — a timeout is information for the model
            return f"[command failed or timed out after {timeout}s: {type(e).__name__}: {e}]"
        out = _clip(out)
        if rc != 0:
            out += f"\n[exit code {rc}]"
        return out or "[no output]"

    async def read_file(self, path: str, offset: int = 1, limit: int = 2000) -> str:
        start = max(1, int(offset or 1))
        end = start + int(limit or 2000) - 1
        rc, out = await self._sh(
            f"awk 'NR>={start} && NR<={end} {{printf \"%6d\\t%s\\n\", NR, $0}}' "
            f"{shlex.quote(path)}")
        if rc != 0:
            raise FileNotFoundError(out.strip() or f"cannot read {path}")
        return _clip(out) or "[empty file]"

    async def _read_raw(self, path: str) -> str:
        # stdin redirect works with both GNU and BSD base64; stdout only, so a
        # warning on stderr cannot corrupt the payload
        r = await self.env.exec(f"base64 < {shlex.quote(path)} | tr -d '\\n'",
                                cwd=self.cwd, timeout_sec=120)
        if r.return_code != 0:
            raise FileNotFoundError((r.stderr or "").strip() or f"cannot read {path}")
        return base64.b64decode((r.stdout or "").strip()).decode("utf-8", errors="replace")

    async def write_file(self, path: str, content: str) -> str:
        parent = str(Path(path).parent)
        if parent not in ("", "."):
            await self._sh(f"mkdir -p {shlex.quote(parent)}")
        target = path
        if not path.startswith("/") and self.cwd:
            target = f"{self.cwd.rstrip('/')}/{path}"
        with tempfile.NamedTemporaryFile("w", suffix=".kaos", delete=False,
                                         encoding="utf-8") as f:
            f.write(content)
            tmp = f.name
        try:
            await self.env.upload_file(tmp, target)
        finally:
            Path(tmp).unlink(missing_ok=True)
        return f"wrote {len(content.encode())} bytes to {path}"

    async def edit_file(self, path: str, old_string: str, new_string: str,
                        replace_all: bool = False) -> str:
        text = await self._read_raw(path)
        count = text.count(old_string)
        if old_string == new_string:
            raise ValueError("old_string and new_string are identical")
        if count == 0:
            raise ValueError(f"old_string not found in {path}; read the file and copy it exactly")
        if count > 1 and not replace_all:
            raise ValueError(f"old_string occurs {count} times in {path}; add context "
                             "or pass replace_all=true")
        new = text.replace(old_string, new_string) if replace_all \
            else text.replace(old_string, new_string, 1)
        await self.write_file(path, new)
        return f"edited {path} ({count if replace_all else 1} replacement(s))"

    async def glob(self, pattern: str, path: str = ".") -> str:
        name = pattern.split("/")[-1] or "*"
        rc, out = await self._sh(
            f"find {shlex.quote(path)} -type f -name {shlex.quote(name)} "
            "-not -path '*/.git/*' -not -path '*/node_modules/*' 2>/dev/null | head -500")
        return out.strip() or "[no matches]"

    async def grep(self, pattern: str, path: str = ".", include: str = "",
                   ignore_case: bool = False) -> str:
        flags = "-rnE" + ("i" if ignore_case else "")
        inc = f" --include={shlex.quote(include)}" if include else ""
        rc, out = await self._sh(
            f"grep {flags}{inc} --exclude-dir=.git --exclude-dir=node_modules "
            f"-e {shlex.quote(pattern)} {shlex.quote(path)} 2>/dev/null | head -200")
        return _clip(out).strip() or "[no matches]"

    def registry(self, afs) -> ToolRegistry:
        reg = ToolRegistry(afs)
        reg._tools.clear()
        p = lambda **props: props  # noqa: E731

        def add(name, desc, props, required, handler, timeout=300):
            reg.register(ToolDefinition(
                name=name, description=desc,
                parameters={"type": "object", "properties": props, "required": required},
                handler=handler, is_async=True, timeout_seconds=timeout))

        add("bash", "Run a shell command in the task container. Output is the "
            "combined stdout/stderr plus the exit code when non-zero.",
            p(command={"type": "string"},
              timeout={"type": "integer", "description": "Seconds (default 120, max 3600)"}),
            ["command"], self.bash, timeout=3700)
        add("read_file", "Read a text file with line numbers.",
            p(path={"type": "string"}, offset={"type": "integer"}, limit={"type": "integer"}),
            ["path"], self.read_file)
        add("write_file", "Create or overwrite a file.",
            p(path={"type": "string"}, content={"type": "string"}),
            ["path", "content"], self.write_file)
        add("edit_file", "Replace an exact string in a file (must be unique unless "
            "replace_all is true).",
            p(path={"type": "string"}, old_string={"type": "string"},
              new_string={"type": "string"}, replace_all={"type": "boolean"}),
            ["path", "old_string", "new_string"], self.edit_file)
        add("glob", "Find files by name pattern.",
            p(pattern={"type": "string"}, path={"type": "string"}), ["pattern"], self.glob)
        add("grep", "Search file contents with an extended regular expression.",
            p(pattern={"type": "string"}, path={"type": "string"},
              include={"type": "string"}, ignore_case={"type": "boolean"}),
            ["pattern"], self.grep)
        return reg


def frozen_preface(bank_db: str, scope: str) -> tuple[str, list[str], str]:
    """Render the read-only memory snapshot for a scored run. Returns the
    preface, the entry ids, and a sha256 of the rendered text so the exact
    library used is recorded with the result."""
    import sqlite3

    from kaos.harness.bank import MemoryBank
    conn = sqlite3.connect(f"file:{bank_db}?mode=ro", uri=True)
    try:
        bank = MemoryBank(conn)
        text = bank.render(scope)
        ids = [e["entry_id"] for e in bank.lessons(scope)] + \
              [e["entry_id"] for e in bank.entries(scope, layer="state", kind="fact")]
    finally:
        conn.close()
    return text, ids, hashlib.sha256(text.encode()).hexdigest()


async def run_task(afs, router, environment, instruction: str, *, memory: str = "off",
                   bank_db: str | None = None, bank_scope: str = "terminal-bench",
                   model: str | None = None, max_iterations: int = 120,
                   cwd: str | None = None, scratch: str | None = None,
                   task_name: str = "") -> dict:
    """One benchmark trial. Framework-agnostic so it can be tested without
    Harbor; ``KaosAgent.run`` is a thin wrapper around it."""
    from kaos.harness.session import NativeBackend, Permissions, Session
    from kaos.harness.workspace import Workspace

    if memory not in ("off", "frozen", "learn"):
        raise ValueError("memory must be 'off', 'frozen' or 'learn'")
    preface, applied, library_sha = "", [], None
    if memory in ("frozen", "learn"):
        if not bank_db:
            raise ValueError(f"memory={memory} needs bank_db (the library database)")
    if memory == "frozen":
        preface, applied, library_sha = frozen_preface(bank_db, bank_scope)

    tools = EnvironmentTools(environment, cwd).registry(afs)
    backend = NativeBackend(router, model=model, max_iterations=max_iterations,
                            tools=tools, system_prompt=BENCH_SYSTEM_PROMPT)
    tmp = scratch or tempfile.mkdtemp(prefix="kaos-bench-")
    session = Session(afs, Workspace(tmp, sandbox="none"), backend,
                      name="terminal-bench", permissions=Permissions("auto"),
                      learning=memory == "learn",   # scored arms never learn
                      skills=False,                 # arms are as the lock describes them
                      metadata={"bench": True, "arm": memory, "task": task_name,
                                "library_sha256": library_sha})
    session.scope = bank_scope
    t0 = time.time()
    await session.start()
    session.preface = preface                  # read-only injection for the FULL arm
    session.applied_entries = applied
    proposals = 0
    try:
        result = await session.prompt(instruction)
        stop, text = result.stop_reason, result.text
        if memory == "learn":
            proposals = await _learn_into_library(session, bank_db, bank_scope, task_name)
    finally:
        await session.close()
    usage = session._usage or {}
    return {"session_id": session.agent_id, "stop_reason": stop, "reply": text,
            "tool_calls": session.tool_calls, "tool_errors": session.tool_errors,
            "arm": memory, "library_sha256": library_sha, "applied": len(applied),
            "proposals": proposals, "task": task_name,
            "seconds": round(time.time() - t0, 1), "usage": usage}


async def _learn_into_library(session, bank_db: str, scope: str, task_name: str) -> int:
    """Development-only: reflect on the finished trial and append the
    proposals to the shared library as *pending* lessons tagged with the task
    they came from (the tag is what the leakage gate checks)."""
    from kaos.core import Kaos
    from kaos.harness.bank import MemoryBank
    from kaos.harness.learning import reflect
    session.preface = ""
    cards = await reflect(session)
    lessons = [c for c in cards if c["accepted"] and c["kind"] == "lesson"]
    if not lessons:
        return 0
    lib = Kaos(bank_db)
    try:
        bank = MemoryBank(lib._get_conn)
        n = 0
        for c in lessons:
            res = bank.add(scope, "record", c["text"], kind="lesson", status="pending",
                           subject=f"task:{task_name}")
            n += 1 if res.accepted else 0
        return n
    finally:
        lib.close()


def _harbor_base():
    from harbor.agents.base import BaseAgent
    return BaseAgent


def _make_agent_class():
    BaseAgent = _harbor_base()

    class KaosAgent(BaseAgent):
        """Harbor entry point: ``-a kaos.harness.harbor_agent:KaosAgent``."""

        def __init__(self, logs_dir, model_name=None, *args, kaos_config: str | None = None,
                     memory: str = "off", bank_db: str | None = None,
                     bank_scope: str = "terminal-bench", max_iterations: int | str = 120,
                     **kwargs):
            super().__init__(logs_dir, model_name, *args, skip_model_parsing=True, **kwargs)
            self._kaos_config = kaos_config
            self._memory = memory
            self._bank_db = bank_db
            self._bank_scope = bank_scope
            self._max_iterations = int(max_iterations)

        @staticmethod
        def name() -> str:
            return "kaos"

        def version(self) -> str | None:
            from kaos.harness.acp import _version
            return _version()

        async def setup(self, environment) -> None:
            return None

        async def run(self, instruction: str, environment, context) -> None:
            from kaos.core import Kaos
            from kaos.router.gepa import GEPARouter
            if not self._kaos_config:
                raise ValueError("pass --ak kaos_config=/path/to/kaos.yaml (model providers)")
            router = GEPARouter.from_config(self._kaos_config)
            afs = Kaos(str(Path(self.logs_dir) / "kaos.db"))
            try:
                out = await run_task(
                    afs, router, environment, instruction, memory=self._memory,
                    bank_db=self._bank_db, bank_scope=self._bank_scope,
                    model=self.model_name if self.model_name in router.models else None,
                    max_iterations=self._max_iterations,
                    task_name=str(getattr(environment, "environment_name", "") or ""))
            finally:
                afs.close()
            (Path(self.logs_dir) / "kaos_run.json").write_text(json.dumps(out, indent=2))
            usage = out.get("usage") or {}
            context.n_input_tokens = usage.get("prompt_tokens")
            context.n_output_tokens = usage.get("completion_tokens")
            context.metadata = {**(getattr(context, "metadata", None) or {}),
                                "kaos": {k: out[k] for k in (
                                    "session_id", "arm", "library_sha256", "applied",
                                    "tool_calls", "tool_errors", "stop_reason")}}

    return KaosAgent


def __getattr__(name: str):
    # Harbor resolves "kaos.harness.harbor_agent:KaosAgent"; build the class
    # only then, so importing this module never requires Harbor.
    if name == "KaosAgent":
        cls = _make_agent_class()
        globals()["KaosAgent"] = cls
        return cls
    raise AttributeError(name)
