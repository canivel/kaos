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

import asyncio
import base64
import hashlib
import json
import os
import shlex
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import Any

from kaos.ccr.tools import ToolDefinition, ToolRegistry

MAX_OUT = 30_000

BENCH_SYSTEM_PROMPT = """\
You are an autonomous engineer working in a Linux container through a shell.
There is no human to ask and nobody reads your messages: only the final state
of the container counts. It is graded by hidden tests, pass or fail, with no
credit for partial work, for a good explanation, or for a described plan.

How to work:
1. Explore first: list files, read what is relevant, check which tools and
   versions exist. Re-read the task statement and write down every requirement,
   including exact paths, names, formats and numeric thresholds.
2. Work in small steps and read every command's output before the next one.
   Combine related commands in one call; do not repeat a command that already
   gave you its answer.
3. Each shell call is a fresh shell: `cd` and exported variables do not carry
   over. Chain with `&&`, or put longer work in a script file and run it.
4. A command that takes longer than its timeout keeps running: the result
   names its log file. Use that time for other work and check the log, instead
   of waiting idle or starting the same thing again. Stop a job you no longer
   need. Before you finish, make sure nothing you still need is half-run.
5. If a tool or package is missing, install it. If an approach fails twice,
   stop and think of several different causes before trying again; do not
   keep making small variations of the same thing.
6. Where the statement leaves open how your result will be called or read
   (positional or named arguments, a folder or a file path, upper or lower
   case), make it work under every reasonable reading instead of picking one.
7. Verify by execution, not by reasoning: for each requirement run something
   that would fail if it were not met, and look at the real output files.
8. Do not stop while a requirement is unmet, unverified, worked around or only
   approximated. "I could not" is a reason to try another way, not an ending.
   Use the time you have: a slower correct solution beats a fast partial one.
9. Leave the container in its final state: required files in place, services
   the task asks for running, no half-applied changes.
When every requirement is verified, reply with a short summary and stop
calling tools.
"""

# Sent when the model stops calling tools. A claim of completion is not
# evidence: the model has to check each requirement again, by running
# something, before the run is allowed to end.
# The "free" profile (profile="free"): what the runtime is, and nothing about
# how to work. After Freehand (arXiv 2612.02442), which reports that frontier
# models do better and cost less when the harness decides less, and worse
# models the reverse. Not Freehand's prompt: this runtime has no editable
# transcript, and the sentence asking for efficiency is left out so that a
# difference in cost is not asked for. Off by default until the registered
# comparison (benchmarks/terminal_bench/dev/) says otherwise.
FREE_SYSTEM_PROMPT = """\
You are a coding agent. You run inside a minimal framework: one loop that
sends this conversation to you, runs the tool calls you make in a Linux
container, and appends their results. Nothing else is decided for you: how you
approach the task, how you check your work and how you use your time are yours
to manage.

Tool: bash(command, timeout). Each call runs in a fresh shell in the task's
working directory and returns the combined output and the exit code. `timeout`
is how many seconds the call waits: 120 when you leave it out, any number up
to the time that is left. A command still running then is not stopped: the
result names the file its output goes on in. Long output is cut in the middle
and saved whole to a file named in the result.

After each result the framework appends one line: the call number, the size of
your context, the tokens used so far, and the time used of the task's limit.
The run is stopped at that limit.

Nobody reads your messages while you work. When you reply without calling a
tool, the run ends and the container is checked as you left it.
"""

EFFICIENT_SYSTEM_PROMPT = """\
Solve the task in the Linux container. The grader checks the final files and
behavior. Follow every constraint, including exact paths and formats.
Inspect only what you need. Combine independent observations in one shell call.
Each call starts a fresh shell. Write complete files in a single operation.
Use small, bounded probes for debugging. Verify the actual result by execution.
Run expensive checks once. Commands that exceed their wait continue in the
background. Inspect their logs and exit status before launching more work.
If a result repeats, use a different method. Leave required files and services
ready for the grader. Finish with a short summary.
"""
BLOCK_PROFILES = ("shell", "script", "sampled", "direct")
PROFILES = ("current", "free", "efficient", *BLOCK_PROFILES)

CHECK_PROMPT = """\
You stopped calling tools, but the run only ends when the task is really done.
Nobody reads your summary: hidden tests grade the container, pass or fail.

Go back to the task statement and take its requirements one by one. For each,
run a command now whose output would show a failure if the requirement were not
met (check real output files, exact paths and formats, thresholds). Do not rely
on what you remember from earlier output.

Anything unmet, unverified, worked around, approximated, or mentioned in your
last message as a caveat, limitation, assumption or "not done" is unfinished
work. Continue on it now; if the last approach failed, try a different one.
{time}
Only when every requirement has just been verified by a command, reply with
the single line: TASK COMPLETE"""

CONTINUE_PROMPT = """\
You reached the step limit for one stretch of work, not the end of the task.
Continue from where you are.{time}"""

# The model that did the work is a poor judge of it (development set, 30
# tasks: five of six failures had been confirmed by the model itself, four
# with a caveat in its own summary). A second reader with a fresh context gets
# the task and the record of what was run, and names what was not shown.
REVIEW_SYSTEM = """\
You review another engineer's work on a terminal task before hidden tests grade
it, pass or fail. You get the task statement and the record: the commands that
were run with their output, and the engineer's own messages. You cannot run
anything. The engineer's claim that the work is done is not evidence.

Report a gap only when you can point at the words it rests on. There are four
kinds:
1. Mismatch: the task statement says one thing (quote it) and the record shows
   something else was built, or it was only tested another way: a different
   path, name, argument form, version, format, number or way of invoking it.
2. Admitted: the engineer's own words (quote them) say something was assumed,
   not checked, approximated, a placeholder, skipped, or run once where the
   result can vary.
3. Ambiguous interface: the statement can be read in more than one reasonable
   way for how the result is called or where output goes (for example
   positional or named arguments, a folder or a file), and the work handles
   only one reading.
4. Unfinished state: something the task needs at the end is missing, still
   running, or was removed after it was checked.

Do not report anything else. In particular: no guesses about what the tests
"may" do beyond the task statement; no requests for more robustness, more
seeds or more inputs than the statement asks for, unless the engineer admitted
a doubt; no style or design comments; and a "…" where the record was cut is
not a gap. Most finished work has zero to two gaps. If earlier points are
listed, repeat one only if the record after it still does not settle it.

Each gap is one sentence: the quoted words, then what to run or change.
Reply with JSON only: {"gaps": ["..."]} with at most 3 gaps, or {"gaps": []}."""

REVIEW_PROMPT = """\
A reviewer who read the task statement and the record of your commands found
these points not demonstrated:

{gaps}

Take each one now. Run a command that settles it on the real final state, the
way the task statement literally describes it. If it fails, fix the work and
check again. You may only set a point aside by showing command output that
proves it wrong.
{time}
Only when every point is settled, reply with the single line: TASK COMPLETE"""

DONE_MARK = "TASK COMPLETE"
MAX_REVIEWS = 2                # reviews by a second reader per trial
MAX_CHECK_ROUNDS = 8           # completion checks per trial
MAX_CONTINUES = 20             # fresh stretches of work after a step limit
MAX_STALLS = 2                 # checks in a row answered without running anything
RESERVE = 0.06                 # share of the time budget kept back at the end
# The last stretch of the working time, in which results say to wrap up. It
# was a fixed ten minutes, which on a 15-minute task began four minutes in and
# contradicted "use your time" (found by an independent reader, 2026-12-10).
FINAL_SHARE, FINAL_MIN, FINAL_MAX = 0.15, 60.0, 600.0
OUTPUT_DIR = "/tmp/kaos-output"   # in the task container: full text of long outputs
MAX_WAIT = 300                 # seconds one shell call may hold the turn; the command runs on


def says_done(text: str | None) -> bool:
    """True when the reply's last line is the completion mark and nothing
    else. "I am not replying TASK COMPLETE" is not a confirmation."""
    lines = [ln.strip(" \t*`_#>.!") for ln in (text or "").splitlines() if ln.strip()]
    return bool(lines) and lines[-1] == DONE_MARK


def _record(afs, agent_id: str, room: int = 90_000) -> str:
    """What was run and what the agent said, oldest first, cut to ``room``
    characters from the end (the final state matters most)."""
    def mid(text: str, n: int) -> str:
        text = str(text or "")
        return text if len(text) <= n else text[:n // 2] + "\n…\n" + text[-n // 2:]
    def plain(raw, drop=()) -> str:
        """The stored JSON of a call, as a person would read it."""
        try:
            data = json.loads(raw)
        except Exception:  # noqa: BLE001
            return str(raw or "")
        if not isinstance(data, dict):
            return str(data)
        data = {k: v for k, v in data.items() if k not in drop}
        if len(data) == 1:
            return str(next(iter(data.values())))
        return "\n".join(f"{k}: {v}" for k, v in data.items())
    items: list[tuple[str, str]] = []
    try:
        for when, name, inp, out in afs.conn.execute(
                "SELECT started_at, tool_name, input, output FROM tool_calls "
                "WHERE agent_id = ? ORDER BY started_at", (agent_id,)):
            items.append((when or "", f"$ [{name}] {mid(plain(inp, ('title',)), 1500)}\n"
                                       f"{mid(plain(out), 1800)}"))
        for when, payload in afs.conn.execute(
                "SELECT timestamp, payload FROM events WHERE agent_id = ? AND "
                "event_type = 'assistant_message' ORDER BY event_id", (agent_id,)):
            said = json.loads(payload).get("text") if payload else ""
            if said:
                items.append((when or "", f"[engineer] {mid(said, 3000)}"))
    except Exception:  # noqa: BLE001 — no record, no review
        return ""
    items.sort(key=lambda x: x[0].replace("Z", "").replace(" ", "T")[:23])
    return "\n\n".join(t for _, t in items)[-room:]


def parse_gaps(text: str | None) -> list[str]:
    """The reviewer's gaps. Anything that is not the asked-for JSON means no
    gaps: a broken review must never hold a finished run back."""
    text = text or ""
    a, b = text.find("{"), text.rfind("}")
    try:
        gaps = json.loads(text[a:b + 1]).get("gaps") if a != -1 and b > a else None
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(gaps, list):
        return []
    return [" ".join(str(g).split())[:600] for g in gaps if str(g).strip()][:3]


async def find_gaps(router, afs, agent_id: str, instruction: str, config: dict,
                    timeout: float = 240.0, account=None, earlier: list[str] | None = None,
                    ) -> list[str]:
    record = _record(afs, agent_id)
    if not record:
        return []
    ask = [{"role": "system", "content": REVIEW_SYSTEM},
           {"role": "user", "content": f"<task>\n{instruction}\n</task>\n\n"
                                       f"<record>\n{record}\n</record>"
                                       + ("\n\n<earlier_points>\n" + "\n".join(
                                           f"- {g}" for g in earlier) + "\n</earlier_points>"
                                          if earlier else "")}]
    try:
        response = await asyncio.wait_for(
            router.route(agent_id=agent_id, messages=ask, tools=[], config=config), timeout)
    except Exception:  # noqa: BLE001 — a failed review is no review
        return []
    if account is not None:
        account(response)                  # the reviewer's tokens count like any other
    return parse_gaps(getattr(response, "content", ""))


def _clip(text: str, saved: str = "") -> str:
    if len(text) <= MAX_OUT:
        return text
    half = MAX_OUT // 2
    where = f"; the full output is in {saved}" if saved else ""
    return (text[:half] + f"\n… [{len(text) - MAX_OUT} characters cut from the middle{where}] …\n"
            + text[-half:])


def _minutes(seconds: float) -> str:
    m = int(max(0, seconds) // 60)
    return f"{m // 60} h {m % 60} min" if m >= 90 else f"{m} min"


def task_time_budget(environment: Any) -> float | None:
    """The wall-clock limit the task gives its agent (``[agent] timeout_sec``
    in the task's own task.toml), or None when it cannot be read. Only that
    one number is read; the agent is told how long it has, as a person given
    the task would be."""
    try:
        import tomllib
        env_dir = Path(str(getattr(environment, "environment_dir", "") or ""))
        for cand in (env_dir.parent / "task.toml", env_dir / "task.toml"):
            if cand.is_file():
                data = tomllib.loads(cand.read_text(encoding="utf-8"))
                value = (data.get("agent") or {}).get("timeout_sec")
                return float(value) if value and float(value) > 0 else None
    except Exception:  # noqa: BLE001
        pass
    return None


class EnvironmentTools:
    """The workspace coding tools, executed inside a Harbor environment
    (anything with ``async exec(command, cwd, env, timeout_sec)`` and
    ``async upload_file(source, target)``)."""

    REPEAT_LIMIT = 3      # the same command with the same result this often gets a note

    def __init__(self, environment: Any, cwd: str | None = None,
                 deadline: float | None = None, budget: float | None = None,
                 free: bool = False):
        # ``deadline``: wall-clock time (time.time()) by which the working time
        # ends. ``budget``: that working time in seconds; with it every result
        # carries a clock (used of total), so the model can pace itself.
        # ``free``: the free profile. The shell is the only tool, a call waits
        # as long as the model asked (up to the time left), and each result
        # ends in a meter line that states figures and gives no advice.
        self.deadline = deadline
        self.budget = budget
        self.last_exit: int | None = None
        self.free = free
        self.meter = None         # () -> {"context": tokens, "tokens": total so far}
        self._jobs = 0
        self._nonce = os.urandom(4).hex()
        self._last: tuple[str, str] | None = None
        self._repeats = 0
        self._init(environment, cwd)

    def _init(self, environment: Any, cwd: str | None = None):
        self.env = environment
        self.cwd = cwd

    async def _sh(self, command: str, timeout: int = 120) -> tuple[int, str]:
        r = await self.env.exec(command, cwd=self.cwd, timeout_sec=timeout)
        out = (r.stdout or "")
        if r.stderr:
            out += ("\n" if out and not out.endswith("\n") else "") + r.stderr
        return r.return_code, out

    def _meter_line(self) -> str:
        """The free profile's line after every result: where the run stands,
        never what to do about it."""
        parts = [f"call {self._jobs}"]
        try:
            m = self.meter() if self.meter else {}
        except Exception:  # noqa: BLE001 — a missing figure must not fail a command
            m = {}
        if m.get("context") is not None:
            parts.append(f"context {int(m['context']):,} tokens")
        if m.get("tokens") is not None:
            parts.append(f"{int(m['tokens']):,} tokens used so far")
        if self.deadline is not None:
            left = self.deadline - time.time()
            if self.budget:
                used = max(0.0, self.budget - max(left, 0.0))
                parts.append(f"{int(used // 60)} of {_minutes(self.budget)} used")
            else:
                parts.append(f"about {_minutes(max(left, 0.0))} left")
        return "\n[" + " | ".join(parts) + "]"

    def _time_note(self) -> str:
        if self.free:
            return self._meter_line()
        if self.deadline is None:
            return ""
        left = self.deadline - time.time()
        if left <= 0:
            return ("\n[time: the task's budget is used up. Make sure the container is in "
                    "a valid final state right now and stop.]")
        if not self.budget:                # only the end is known: say so near it
            return (f"\n[time: about {_minutes(left)} left. Finish what is in progress and "
                    f"leave the container in a valid final state.]") if left <= FINAL_MAX else ""
        used = f"{int(max(0.0, self.budget - left) // 60)} of {_minutes(self.budget)} used"
        if left <= max(FINAL_MIN, min(FINAL_MAX, FINAL_SHARE * self.budget)):
            return (f"\n[time: {used}. Finish what is in progress and leave the container "
                    f"in a valid final state.]")
        return f"\n[time: {used}]"

    def _job_script(self, command: str, job: str, wait: int, mark: str) -> str:
        """One shell line that starts ``command`` detached from this call,
        waits up to ``wait`` seconds for it, and prints what it wrote so far.
        The last line says how it ended (an exit code, or ``running``) and how
        much it wrote. POSIX sh only: task images do not all have bash."""
        keep = MAX_OUT * 2
        return (
            f"mkdir -p {OUTPUT_DIR} && J={job} && rm -f $J.rc && "
            f"cat > $J.sh <<'{mark}'\n{command}\n{mark}\n"
            "S=$(command -v bash || command -v sh); R=$(command -v setsid || true)\n"
            # its own session when setsid exists, so the whole tree can be stopped
            "$R sh -c 'echo $$ > \"$2.pid\"; \"$1\" \"$2.sh\"; echo $? > \"$2.rc\"' "
            "_ \"$S\" \"$J\" > $J.log 2>&1 < /dev/null &\n"
            f"E=$(( $(date +%s) + {int(wait)} ))\n"
            "while [ ! -s $J.rc ] && [ $(date +%s) -lt $E ]; do "
            "sleep 0.05 2>/dev/null || sleep 1; done\n"
            "N=$(wc -c < $J.log | tr -d ' ')\n"
            f"if [ \"$N\" -gt {keep * 2} ]; then head -c {keep} $J.log; "
            f"printf '\\n{mark}CUT\\n'; tail -c {keep} $J.log; else cat $J.log; fi\n"
            f"printf '\\n{mark} %s %s\\n' \"$(cat $J.rc 2>/dev/null || echo running)\" \"$N\"\n"
            # a finished command with little output leaves nothing behind
            f"if [ -s $J.rc ]; then rm -f $J.sh $J.pid $J.rc; "
            f"[ \"$N\" -le {MAX_OUT} ] && rm -f $J.log; fi; true")

    async def bash(self, command: str, timeout: int = 120) -> str:
        """Run a command and wait for it up to ``timeout`` seconds. A command
        that takes longer is NOT stopped: it keeps running in the container
        with its output in a log file, and the model gets control back."""
        self.last_exit = None
        if self.free:
            # the model decides how long this command deserves; only the task's
            # own limit bounds it
            wait = max(1, int(timeout or 120))
            if self.deadline is not None:
                wait = max(1, min(wait, int(max(self.deadline - time.time(), 0)) + 5))
        else:
            wait = max(1, min(int(timeout or 120), MAX_WAIT))
            if self.deadline is not None:
                # never sit on one command for more than a quarter of what is left
                left = self.deadline - time.time()
                wait = max(5, min(wait, int(max(left, 0) / 4) + 5))
        self._jobs += 1
        job = f"{OUTPUT_DIR}/job-{self._jobs:04d}"
        mark = f"KAOS_{self._nonce}_{self._jobs}"
        try:
            rc, raw = await self._sh(self._job_script(command, job, wait, mark), wait + 60)
        except Exception as e:  # noqa: BLE001 — a failure to run is information for the model
            return (f"[the shell call itself failed after {wait}s ({type(e).__name__}). "
                    f"If the command was started, its output is in {job}.log.]"
                    + self._time_note())
        head, sep, tail = raw.rpartition(f"\n{mark} ")
        if not sep:                        # the shell line did not run to its end
            return (_clip(raw) or "[no output]") + f"\n[exit code {rc}]" + self._time_note()
        state, _, size = tail.strip().partition(" ")
        out = head.replace(f"\n{mark}CUT\n", "\n… [cut] …\n")
        big = size.isdigit() and int(size) > MAX_OUT
        if state == "running":
            shown = _clip(out, f"{job}.log")
            if self.free:
                return ((shown + "\n" if shown else "")
                        + f"[still running after {wait}s; it was not stopped. Its output "
                          f"goes on in {job}.log, {job}.rc will hold its exit code and "
                          f"{job}.pid holds its process group.]" + self._time_note())
            return ((shown + "\n" if shown else "")
                    + f"[still running after {wait}s; it was NOT stopped. Its output goes on "
                      f"in {job}.log, and {job}.rc will hold the exit code when it ends. "
                      f"Do other work, or check with: tail -n 40 {job}.log; cat {job}.rc. "
                      f"To stop it: kill -- -$(cat {job}.pid) 2>/dev/null || "
                      f"kill $(cat {job}.pid)]" + self._time_note())
        rc = int(state) if state.lstrip("-").isdigit() else rc
        if state.lstrip("-").isdigit():
            self.last_exit = rc
        saved = f"{job}.log" if big else ""
        shown = _clip(out, saved)
        if rc != 0:
            shown += f"\n[exit code {rc}]"
        shown = shown or "[no output]"
        key = (command.strip(), shown)
        self._repeats = self._repeats + 1 if key == self._last else 1
        self._last = key
        if self._repeats >= self.REPEAT_LIMIT and not self.free:
            shown += (f"\n[you have run this exact command {self._repeats} times with the "
                      f"same result. Running it again will not change anything: step back "
                      f"and try a different approach.]")
        return shown + self._time_note()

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
        parent = str(PurePosixPath(path).parent)
        if parent not in ("", "."):
            await self._sh(f"mkdir -p {shlex.quote(parent)}")
        target = path
        if not path.startswith("/") and self.cwd:
            target = f"{self.cwd.rstrip('/')}/{path}"
        with tempfile.NamedTemporaryFile("w", suffix=".kaos", delete=False,
                                         encoding="utf-8", newline="") as f:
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

        if self.free:
            add("bash", "Run a shell command in the task container.",
                p(command={"type": "string"},
                  timeout={"type": "integer", "description": "Seconds to wait (default 120)"}),
                ["command"], self.bash, timeout=int(self.budget or 86_400) + 300)
            return reg

        add("bash", "Run a shell command in the task container. Output is the "
            "combined stdout/stderr plus the exit code when non-zero. Every call is a "
            "fresh shell: cd and exported variables do not carry over, so chain with && "
            "or run a script. Long output is cut in the middle and the full text saved "
            "to a file named in the result. A command that takes longer than the "
            "timeout is not stopped: it keeps running, the result names its log file "
            "and how to check on it or stop it, and you can do other work meanwhile.",
            p(command={"type": "string"},
              timeout={"type": "integer",
                       "description": f"Seconds to wait for it (default 120, max {MAX_WAIT})"}),
            ["command"], self.bash, timeout=MAX_WAIT + 120)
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


BRIDGE_TARGET = "/tmp/kaos_mcp_bridge.py"
BRIDGE_START_SECONDS = 60


class EnvironmentConnectors:
    """A task's MCP servers, reached from inside the task environment.

    The servers a task declares usually answer only on the environment's own
    network, so the session is held by a small relay copied into the
    environment (``kaos/harness/mcp_bridge.py``) and each call is one
    ``environment.exec``. ``servers`` are objects or dicts with ``name``,
    ``transport`` (``sse`` | ``streamable-http`` | ``stdio``), ``url`` or
    ``command``/``args``, and optionally ``headers``.
    """

    def __init__(self, environment: Any, servers: list, headers: dict | None = None):
        self.env = environment
        self.servers = [s if isinstance(s, dict) else {
            "name": s.name, "transport": getattr(s, "transport", "sse"),
            "url": getattr(s, "url", None), "command": getattr(s, "command", None),
            "args": list(getattr(s, "args", None) or [])} for s in servers]
        self.headers = headers or {}          # {server name: {header: value}}, resolved
        self._tools: dict[str, list[dict]] = {}
        self._status: list[dict] = []

    def _port_file(self, name: str) -> str:
        return f"/tmp/kaos-mcp-{name}.port"

    async def _request(self, name: str, method: str, params: dict | None = None,
                       timeout: int = 300) -> dict:
        body = json.dumps({"method": method, "params": params or {}, "timeout": timeout})
        encoded = base64.b64encode(body.encode()).decode()
        r = await self.env.exec(
            f"printf %s {shlex.quote(encoded)} | base64 -d | python3 {BRIDGE_TARGET} "
            f"call --port-file {shlex.quote(self._port_file(name))}",
            timeout_sec=timeout + 30)
        if r.return_code != 0:
            return {"error": {"message": _clip((r.stderr or r.stdout or "").strip())
                              or f"exit code {r.return_code}"}}
        try:
            return json.loads(r.stdout or "")
        except ValueError:
            return {"error": {"message": "the relay did not answer with JSON: "
                              + _clip(r.stdout or "")[:300]}}

    async def start(self) -> list[dict]:
        """Start one relay per server and list its tools. Never raises: a
        server that cannot be reached is reported in the status."""
        if not self.servers:
            return []
        try:
            await self.env.upload_file(
                str(Path(__file__).with_name("mcp_bridge.py")), BRIDGE_TARGET)
            have = await self.env.exec("command -v python3", timeout_sec=30)
            problem = "" if have.return_code == 0 else \
                "python3 is not available in the task environment"
        except Exception as e:  # noqa: BLE001
            problem = f"could not copy the relay into the environment: {e}"
        for s in self.servers:
            name = s["name"]
            info = {"name": name, "ok": False, "tools": [], "error": problem}
            self._status.append(info)
            if problem:
                continue
            port, q = self._port_file(name), shlex.quote
            where = (f"--command {q(s.get('command') or '')} --args {q(json.dumps(s.get('args') or []))}"
                     if s.get("transport") == "stdio" else
                     f"--url {q(s.get('url') or '')} --headers-env KAOS_MCP_AUTH_HEADERS")
            # Header values (credentials) travel in the exec environment, never
            # on the command line, so they stay out of command logs.
            await self.env.exec(
                f"rm -f {q(port)}; (nohup python3 {BRIDGE_TARGET} serve "
                f"--transport {q(s.get('transport') or 'sse')} {where} --port-file {q(port)} "
                f"> /tmp/kaos-mcp-{name}.log 2>&1 < /dev/null & echo $! > {q(port + '.pid')}) ; "
                f"for i in $(seq {BRIDGE_START_SECONDS * 2}); do "
                f"[ -s {q(port)} ] && break; "
                f"kill -0 $(cat {q(port + '.pid')}) 2>/dev/null || break; "   # it gave up
                f"sleep 0.5; done; [ -s {q(port)} ]",
                env={"KAOS_MCP_AUTH_HEADERS": json.dumps(self.headers.get(name) or {})},
                timeout_sec=BRIDGE_START_SECONDS + 30)
            listed = await self._request(name, "tools/list", timeout=60)
            if "result" not in listed:
                log = await self.env.exec(f"tail -c 400 /tmp/kaos-mcp-{name}.log", timeout_sec=30)
                info["error"] = ((listed.get("error") or {}).get("message", "no answer")
                                 + (" | " + log.stdout.strip() if log.stdout else ""))[:500]
                continue
            self._tools[name] = listed["result"].get("tools") or []
            info.update(ok=True, tools=[t["name"] for t in self._tools[name]])
        return self._status

    def status(self) -> list[dict]:
        return self._status

    async def call(self, name: str, tool: str, arguments: dict) -> str:
        answer = await self._request(name, "tools/call",
                                     {"name": tool, "arguments": arguments or {}})
        if "result" not in answer:
            return "Error: " + str((answer.get("error") or {}).get("message", "no answer"))
        result = answer["result"]
        parts = [str(c.get("text")) if c.get("text") is not None
                 else f"[{c.get('type', 'content')} omitted]"
                 for c in result.get("content") or []]
        if not parts and result.get("structuredContent") is not None:
            parts.append(json.dumps(result["structuredContent"]))
        text = _clip("\n".join(parts) or "(no output)")
        return ("Error: " + text) if result.get("isError") else text

    def tools(self) -> list[ToolDefinition]:
        out = []
        for name, tools in self._tools.items():
            for t in tools:
                async def handler(_n=name, _t=t["name"], **kwargs):
                    return await self.call(_n, _t, kwargs)
                out.append(ToolDefinition(
                    name=f"mcp__{name}__{t['name']}",
                    description=f"[connector: {name}] " + " ".join(
                        str(t.get("description") or t["name"]).split())[:1000],
                    parameters=t.get("inputSchema") or {"type": "object", "properties": {}},
                    handler=handler, is_async=True, timeout_seconds=360))
        return out


async def skills_note(environment: Any, skills_dir: str | None) -> str:
    """Tell the agent which skills the task ships and where to read them.
    A skill is a folder with a ``SKILL.md`` whose first lines name and
    describe it."""
    if not skills_dir:
        return ""
    d = shlex.quote(skills_dir.rstrip("/"))
    r = await environment.exec(
        f"for f in {d}/*/SKILL.md; do [ -f \"$f\" ] || continue; echo \"@@ $f\"; "
        "head -n 12 \"$f\" | grep -E '^(name|description):' ; done", timeout_sec=60)
    skills, current = [], None
    for line in (r.stdout or "").splitlines():
        if line.startswith("@@ "):
            current = {"path": line[3:].strip(), "name": "", "description": ""}
            skills.append(current)
        elif current is not None and ":" in line:
            key, _, value = line.partition(":")
            current[key.strip()] = value.strip().strip("\"'")[:300]
    if not skills:
        return ""
    lines = [f"- {s['name'] or Path(s['path']).parent.name}: {s['description']} "
             f"(read {s['path']})" for s in skills[:40]]
    return ("\n\nSkills are available for this task in " + skills_dir + ". Each is a "
            "folder with instructions. Before you start, read the SKILL.md of every "
            "skill that fits the task and follow it:\n" + "\n".join(lines))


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
                   model: str | None = None, max_iterations: int = 500,
                   cwd: str | None = None, scratch: str | None = None,
                   task_name: str = "", mcp_servers: list | None = None,
                   mcp_headers: dict | None = None, skills_dir: str | None = None,
                   time_budget_sec: float | None = None,
                   completion_check: bool = False, review: bool = False,
                   report: bool = True, profile: str = "current") -> dict:
    """One benchmark trial. Framework-agnostic so it can be tested without
    Harbor; ``KaosAgent.run`` is a thin wrapper around it.

    ``profile="free"`` hands the model the runtime's description, the shell as
    its only tool with its own timeouts, and a meter (``FREE_SYSTEM_PROMPT``).
    ``"current"`` is the agent as it was."""
    from kaos.harness.session import NativeBackend, Permissions, Session
    from kaos.harness.workspace import Workspace

    if memory not in ("off", "frozen", "learn"):
        raise ValueError("memory must be 'off', 'frozen' or 'learn'")
    if profile not in PROFILES:
        raise ValueError(f"profile must be one of {', '.join(PROFILES)}")
    if profile in BLOCK_PROFILES and (memory != "off" or completion_check or review or mcp_servers):
        raise ValueError("shell requires memory off and no extra tools, review or completion check")
    free = profile == "free"
    preface, applied, library_sha = "", [], None
    if memory in ("frozen", "learn"):
        if not bank_db:
            raise ValueError(f"memory={memory} needs bank_db (the library database)")
    if memory == "frozen":
        preface, applied, library_sha = frozen_preface(bank_db, bank_scope)

    t0 = time.time()
    budget = time_budget_sec if time_budget_sec and time_budget_sec > 0 \
        else task_time_budget(environment)
    # work stops a little before the task's own limit, so the last thing that
    # happens is the agent tidying up and not the harness being cut off
    deadline = t0 + budget * (1 - RESERVE) if budget else None
    env_tools = EnvironmentTools(environment, cwd, deadline,
                                 budget * (1 - RESERVE) if budget else None, free=free)
    tools = env_tools.registry(afs)
    # Nobody watches a trial: the agent can say what is wrong with its task or
    # surroundings (kaos.harness.reports). Read back into kaos_run.json. The
    # free profile has the shell and nothing else.
    holder: dict = {}
    if report and not free and profile not in BLOCK_PROFILES:
        from kaos.harness import reports
        tools.register(reports.tool_definition(
            lambda kind, payload: holder["session"]._journal(kind, payload),
            scope=bank_scope))
    # What the task itself provides, the same in every arm: its MCP servers
    # (as tools) and its skills (named in the instruction).
    task_connectors = EnvironmentConnectors(environment, mcp_servers or [], mcp_headers)
    connector_status = await task_connectors.start()
    for td in task_connectors.tools():
        tools.register(td)
    instruction = instruction + await skills_note(environment, skills_dir)
    if profile in BLOCK_PROFILES:
        from kaos.harness.harbor_shell import ShellBackend, output_path, preview
        target = await output_path(env_tools, instruction) if profile == "direct" else None
        backend = ShellBackend(router, shell=env_tools, model=model, max_iterations=max_iterations,
                               tools=tools, script=profile == "script", sampled=profile == "sampled",
                               direct=profile == "direct", target=target)
        if profile in ("script", "sampled", "direct"):
            instruction += await preview(env_tools, instruction)
    else:
        prompt = {"current": BENCH_SYSTEM_PROMPT, "free": FREE_SYSTEM_PROMPT,
                  "efficient": EFFICIENT_SYSTEM_PROMPT}[profile]
        backend = NativeBackend(router, model=model, max_iterations=max_iterations,
                                tools=tools, system_prompt=prompt)
    tmp = scratch or tempfile.mkdtemp(prefix="kaos-bench-")
    session = Session(afs, Workspace(tmp, sandbox="none"), backend,
                      name="terminal-bench", permissions=Permissions("auto"),
                      learning=memory == "learn",   # scored arms never learn
                      skills=False,                 # arms are as the lock describes them
                      metadata={"bench": True, "arm": memory, "task": task_name,
                                "library_sha256": library_sha})
    session.scope = bank_scope
    holder["session"] = session
    env_tools.meter = lambda: {
        "context": backend.context_used()["tokens"],
        "tokens": session.usage_total["input"] + session.usage_total["output"]}
    await session.start()
    if connector_status:
        session._connectors_ready(connector_status)        # journaled with the trial
    session.preface = preface                  # read-only injection for the FULL arm
    session.applied_entries = applied
    proposals = checks = stalls = continues = reviews = 0
    task_statement = instruction
    gaps_found: list[str] = []
    confirmed = False
    try:
        def time_line() -> str:
            if deadline is None:
                return ""
            return (f"\nTime: about {_minutes(deadline - time.time())} of the task's "
                    f"{_minutes(budget)} are left. Use them; there is no reward for "
                    f"finishing early.\n")

        def out_of_time() -> bool:
            return deadline is not None and time.time() >= deadline

        async def ask(prompt: str):
            """One turn, stopped at the hard limit: the benchmark kills an agent
            that runs over, and a killed run is not graded on what it had."""
            if deadline is None:
                return await session.prompt(prompt)
            turn = asyncio.ensure_future(session.prompt(prompt))
            hard = t0 + budget * (1 - RESERVE / 3)
            try:
                done, _ = await asyncio.wait({turn}, timeout=max(0.0, hard - time.time()))
                if not done:
                    await session.cancel()
                return await turn
            except asyncio.CancelledError:
                # Harbor may expire before the timeout from task.toml. asyncio.wait
                # leaves the turn running, so drain it before the verifier starts.
                turn.cancel()
                await asyncio.gather(turn, return_exceptions=True)
                raise

        first = instruction
        if budget and free:
            first += f"\n\n[The task's time limit is about {_minutes(budget * (1 - RESERVE))}.]"
        elif budget:
            first += (f"\n\n[You have about {_minutes(budget * (1 - RESERVE))} of wall-clock "
                      f"time for this task. Plan for it: use the time to get it fully right.]")
        result = await ask(first)
        language = "python" if profile == "script" else "bash"
        # One fresh attempt on a rejected generation or an unchanged cycle.
        # Never concatenate or execute a truncated command.
        if (profile in BLOCK_PROFILES and not out_of_time()
                and result.stop_reason in ("max_tokens", "invalid_command", "tool_loop")):
            continues += 1
            result = await ask(
                "Send one shorter, complete fenced code block. No extra text." if profile == "direct" else
                "The last response was incomplete, incorrectly formatted or looping. "
                f"Send one new short fenced {language} block. Use a different approach. "
                "Include implementation and checks, then DONE after the closing fence.")
        stop, text = result.stop_reason, result.text
        # By default the run ends when the model ends its turn. Two independent
        # switches, both off by default, can send it back to work (four arms):
        #   completion_check  the model is sent back to verify every requirement
        #                     by running something, until it replies with the mark
        #   review            a second reader with a fresh context reads the task
        #                     and the record; what it finds not shown becomes work
        # With either on, the run ends when nothing is left to do, when the
        # model has no more to give, or when the time is used up. Neither was
        # shown to help (benchmarks/terminal_bench/dev/ablation-2026-12-10.results.json:
        # 96 trials, Sonnet, check -1 and review +1 passing trials of 48 against
        # 48, at 67% and 30% more list-price cost), so do not turn one on by
        # default without a new registered comparison.
        reviewed_done = False
        while (completion_check or review) and not out_of_time():
            if result.stop_reason == "max_turn_requests":
                continues += 1
                if continues > MAX_CONTINUES:
                    break
                result = await ask(CONTINUE_PROMPT.format(time=time_line()))
                stop, text = result.stop_reason, result.text or text
                continue
            if result.stop_reason != "end_turn":
                break
            if completion_check and not reviewed_done:
                if checks >= MAX_CHECK_ROUNDS:
                    break
                checks += 1
                before = session.tool_calls
                result = await ask(CHECK_PROMPT.format(time=time_line()))
                stop, text = result.stop_reason, result.text or text
                worked = session.tool_calls - before
                if not (result.stop_reason == "end_turn" and says_done(result.text)
                        and (worked or checks > 1)):
                    stalls = stalls + 1 if worked == 0 else 0
                    if stalls >= MAX_STALLS:
                        break              # asked twice, ran nothing: no more to give
                    continue
            # the model says it is done: with the mark after a check, or, when
            # there is no check, by ending its turn
            reviewed_done = False
            confirmed = True
            if not review or reviews >= MAX_REVIEWS or out_of_time():
                break
            reviews += 1
            gaps = await find_gaps(
                router, afs, session.agent_id, task_statement, backend._config(),
                timeout=max(30.0, min(240.0, deadline - time.time()))
                if deadline is not None else 240.0, account=session._add_usage,
                earlier=gaps_found)
            session._journal("bench_review", {"round": reviews, "gaps": gaps})
            if not gaps:
                break
            gaps_found.extend(gaps)
            confirmed = False
            result = await ask(REVIEW_PROMPT.format(
                gaps="\n".join(f"{i}. {g}" for i, g in enumerate(gaps, 1)),
                time=time_line()))
            stop, text = result.stop_reason, result.text or text
            # settled by the model's account: straight to the next review, not
            # through another round of self-checking
            reviewed_done = result.stop_reason == "end_turn" and (
                says_done(result.text) or not completion_check)
        if memory == "learn":
            proposals = await _learn_into_library(session, bank_db, bank_scope, task_name)
    finally:
        await session.close()
    total = session.usage_total
    usage = {"prompt_tokens": total["input"], "completion_tokens": total["output"],
             "total_tokens": total["input"] + total["output"], "calls": total["calls"]}
    if total.get("cost") is not None:
        usage["cost_usd"] = total["cost"]
    problems = []
    try:
        for (payload,) in afs.conn.execute(
                "SELECT payload FROM events WHERE agent_id = ? AND event_type = "
                "'problem_report' ORDER BY event_id", (session.agent_id,)):
            data = json.loads(payload or "{}")
            problems.append({"kind": data.get("kind"), "summary": data.get("summary")})
    except Exception:  # noqa: BLE001 — reading the reports back is a convenience
        pass
    loop = ("check+review" if completion_check and review else
            "check" if completion_check else "review" if review else "bare")
    return {"session_id": session.agent_id, "stop_reason": stop, "reply": text,
            "loop": loop, "profile": profile, "problems": problems,
            "tool_calls": session.tool_calls, "tool_errors": session.tool_errors,
            "arm": memory, "library_sha256": library_sha, "applied": len(applied),
            "proposals": proposals, "task": task_name,
            "connectors": connector_status,
            "seconds": round(time.time() - t0, 1), "usage": usage,
            "checks": checks, "continues": continues, "confirmed": confirmed,
            "reviews": reviews, "gaps": len(gaps_found), "time_budget_sec": budget}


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

    try:
        from harbor.agents.capabilities import AgentCapabilities
        declared = {"capabilities": AgentCapabilities(skills=True, mcp_servers=True)}
    except ImportError:          # an older Harbor without declared capabilities
        declared = {}

    class KaosAgent(BaseAgent):
        """Harbor entry point: ``-a kaos.harness.harbor_agent:KaosAgent``."""

        # The task's MCP servers become tools (through a relay inside the
        # environment) and its skills are named in the instruction.
        locals().update(declared)

        def __init__(self, logs_dir, model_name=None, *args, kaos_config: str | None = None,
                     memory: str = "off", bank_db: str | None = None,
                     bank_scope: str = "terminal-bench", max_iterations: int | str = 500,
                     time_budget_sec: float | str | None = None,
                     completion_check: bool | str = False, review: bool | str = False,
                     report: bool | str = True, profile: str = "current", **kwargs):
            super().__init__(logs_dir, model_name, *args, skip_model_parsing=True, **kwargs)
            self._kaos_config = kaos_config
            self._memory = memory
            self._bank_db = bank_db
            self._bank_scope = bank_scope
            self._max_iterations = int(max_iterations)
            self._time_budget = float(time_budget_sec) if time_budget_sec else None
            # both are off unless asked for (`--ak completion_check=true`): the
            # registered comparison of 2026-12-10 found neither changed how many
            # trials passed, and each cost more
            self._completion_check = str(completion_check).lower() in ("true", "1", "yes")
            self._review = str(review).lower() in ("true", "1", "yes")
            self._report = str(report).lower() not in ("false", "0", "no")
            self._profile = str(profile or "current").lower()

        @staticmethod
        def name() -> str:
            return "kaos"

        def version(self) -> str | None:
            from kaos.harness.acp import _version
            return _version()

        async def setup(self, environment) -> None:
            return None

        def _kaos_mcp_headers(self) -> dict:
            """Headers for the task's HTTP MCP servers, resolved by Harbor
            from the run's environment. Shape differs between Harbor
            versions, so anything unexpected means no extra headers."""
            try:
                resolved = self.mcp_header_env
                return {server: {header: resolved.env[var] for header, var in refs.items()}
                        for server, refs in resolved.refs.items()}
            except Exception:  # noqa: BLE001
                return {}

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
                    task_name=str(getattr(environment, "environment_name", "") or ""),
                    mcp_servers=list(getattr(self, "mcp_servers", None) or []),
                    mcp_headers=self._kaos_mcp_headers(),
                    skills_dir=getattr(self, "skills_dir", None),
                    time_budget_sec=self._time_budget,
                    completion_check=self._completion_check, review=self._review,
                    report=self._report, profile=self._profile)
            finally:
                afs.close()
                for client in router.clients.values():
                    if hasattr(client, "close"):
                        await client.close()
            (Path(self.logs_dir) / "kaos_run.json").write_text(json.dumps(out, indent=2))
            usage = out.get("usage") or {}
            context.n_input_tokens = usage.get("prompt_tokens")
            context.n_output_tokens = usage.get("completion_tokens")
            context.metadata = {**(getattr(context, "metadata", None) or {}),
                                "kaos": {k: out[k] for k in (
                                    "session_id", "arm", "library_sha256", "applied",
                                    "tool_calls", "tool_errors", "stop_reason",
                                    "checks", "confirmed", "reviews", "gaps", "loop",
                                    "profile", "problems")}}

    return KaosAgent


def __getattr__(name: str):
    # Harbor resolves "kaos.harness.harbor_agent:KaosAgent"; build the class
    # only then, so importing this module never requires Harbor.
    if name == "KaosAgent":
        cls = _make_agent_class()
        globals()["KaosAgent"] = cls
        return cls
    raise AttributeError(name)
