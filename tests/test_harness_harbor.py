"""KAOS-as-benchmark-agent: container-backed tools and the frozen memory arm.
Runs without Harbor: the 'environment' is a local directory."""
import asyncio
import json
from pathlib import Path
import time
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.harness.bank import MemoryBank
from kaos.harness.harbor_agent import EnvironmentTools, frozen_preface, run_task


class LocalEnv:
    """Duck-types harbor's BaseEnvironment over a local directory."""

    def __init__(self, root):
        self.root = str(root)

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        import os
        if os.name == "nt":
            # Harbor runs in a POSIX container. Use Git Bash for this local double.
            from kaos.harness.hostos import find_git_bash
            bash = find_git_bash()
            if not bash:
                pytest.skip("the local Harbor stand-in needs bash")
            import re
            # Translate Windows paths, preserving shell escapes such as printf's \n.
            command = re.sub(r"[A-Za-z]:\\[\w.\\-]+", lambda m: Path(m[0]).as_posix(), command)
            argv = [bash, "-c", 'export PATH="/usr/bin:$PATH"; ' + command]
        else:
            argv = ["/bin/sh", "-c", command]
        p = await asyncio.create_subprocess_exec(
            *argv, cwd=cwd or self.root, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env={**os.environ, **(env or {})})
        try:
            out, err = await asyncio.wait_for(p.communicate(), timeout_sec)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            # The test environment owns this subprocess and its pipes. Reap it
            # while the test's event loop is still available.
            if p.returncode is None:
                try:
                    p.kill()
                except ProcessLookupError:
                    pass
            await p.communicate()
            raise
        return SimpleNamespace(stdout=out.decode(), stderr=err.decode(),
                               return_code=p.returncode)

    async def upload_file(self, source_path, target_path):
        shutil.copy(source_path, target_path)


class ScriptedRouter:
    def __init__(self, replies):
        self.replies, self.seen, self.models = list(replies), [], {}
        self.reviews, self.review_replies = [], []
        self.tools_seen = []

    async def route(self, agent_id, messages, tools, config):
        if messages[0]["content"].startswith("You review another engineer"):
            self.reviews.append(messages[1]["content"])      # the second reader
            return reply(self.review_replies.pop(0) if self.review_replies
                         else '{"gaps": []}')
        self.seen.append(json.loads(json.dumps(messages)))
        self.tools_seen.append(json.loads(json.dumps(tools, default=str)))
        # once the script is used up, the completion check gets its answer
        return self.replies.pop(0) if self.replies else reply("TASK COMPLETE")


def reply(content="", calls=()):
    return SimpleNamespace(
        content=content, stop_reason="tool_use" if calls else "end_turn",
        usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
        tool_calls=[SimpleNamespace(id=f"c{i}", name=n, input=a)
                    for i, (n, a) in enumerate(calls)])


@pytest.fixture(autouse=True)
def _kaos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))


async def test_environment_tools_roundtrip(tmp_path):
    t = EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path))
    await t.write_file("src/app.py", "x = 1\ny = 2\n")
    assert "     2\ty = 2" in await t.read_file("src/app.py")
    await t.edit_file("src/app.py", "x = 1", "x = 41")
    assert (tmp_path / "src/app.py").read_text() == "x = 41\ny = 2\n"
    with pytest.raises(ValueError):
        await t.edit_file("src/app.py", "nope", "z")
    assert "src/app.py" in await t.glob("*.py")
    assert "app.py:1:x = 41" in await t.grep("x = 4")
    assert "[exit code 3]" in await t.bash("echo hi; exit 3")
    with pytest.raises(FileNotFoundError):
        await t.read_file("missing.txt")
    names = {x["function"]["name"] for x in t.registry(None).list_tools()}
    assert names == {"bash", "read_file", "write_file", "edit_file", "glob", "grep"}


async def test_run_task_executes_in_the_environment_and_journals(tmp_path):
    work = tmp_path / "container"
    work.mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply(calls=[("write_file", {"path": "hello.txt", "content": "Hello, world!\n"})]),
        reply(calls=[("bash", {"command": "cat hello.txt"})]),
        reply("Created hello.txt and verified its content."),
    ])
    out = await run_task(afs, router, LocalEnv(work), "Create hello.txt", cwd=str(work),
                         scratch=str(tmp_path / "scratch-a") if (tmp_path / "scratch-a").mkdir() is None else None)
    assert (work / "hello.txt").read_text() == "Hello, world!\n"
    assert out["tool_calls"] == 2 and out["arm"] == "off" and out["applied"] == 0
    # the whole run's tokens, not the last call's (every scripted call reports 10)
    assert out["usage"]["calls"] >= 3
    assert out["usage"]["total_tokens"] == 10 * out["usage"]["calls"]
    assert "Hello, world!" in [m for m in router.seen[-1] if m["role"] == "tool"][1]["content"]
    assert "<kaos_memory>" not in json.dumps(router.seen[0])
    row = afs.conn.execute("SELECT learning, metadata FROM harness_sessions").fetchone()
    assert row[0] == 0 and json.loads(row[1])["arm"] == "off"
    afs.close()


async def test_frozen_arm_injects_a_readonly_snapshot_and_learns_nothing(tmp_path):
    lib = str(tmp_path / "library.db")
    k = Kaos(lib)
    MemoryBank(k._get_conn).add("terminal-bench", "record",
                                "Check which package manager exists before installing",
                                kind="lesson")
    k.close()
    before = Path(lib).read_bytes()
    text, ids, sha = frozen_preface(lib, "terminal-bench")
    assert "package manager" in text and len(ids) == 1 and len(sha) == 64

    work = tmp_path / "container"
    work.mkdir()
    (tmp_path / "scratch-b").mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([reply("done")])
    out = await run_task(afs, router, LocalEnv(work), "do the task", memory="frozen",
                         bank_db=lib, cwd=str(work), scratch=str(tmp_path / "scratch-b"))
    sent = json.dumps(router.seen[0])
    assert "package manager" in sent and "do the task" in sent
    assert out["library_sha256"] == sha and out["applied"] == 1
    # a scored run never writes to the library and proposes nothing
    assert Path(lib).read_bytes() == before
    assert afs.conn.execute("SELECT COUNT(*) FROM memory_bank").fetchone()[0] == 0
    afs.close()
    with pytest.raises(ValueError):
        await run_task(None, router, LocalEnv(work), "x", memory="frozen")
    with pytest.raises(ValueError):
        await run_task(None, router, LocalEnv(work), "x", memory="learn-live")


def test_module_imports_without_harbor():
    import kaos.harness.harbor_agent as m
    assert hasattr(m, "run_task")
    subprocess.run(["true"], check=True)


# ── what a task provides: MCP servers and skills ─────────────────────

def _mcp_app(transport, seen_headers):
    """A stateful MCP server (a counter) over the given HTTP transport."""
    from mcp.server.fastmcp import FastMCP
    app = FastMCP("counter")
    state = {"n": 0}

    @app.tool()
    def bump(by: int = 1) -> str:
        """Add to the counter and return it."""
        state["n"] += by
        return f"count={state['n']}"

    inner = app.sse_app() if transport == "sse" else app.streamable_http_app()

    async def spy(scope, receive, send):
        if scope["type"] == "http":
            seen_headers.append(dict(scope["headers"]).get(b"x-task-key", b"").decode())
        return await inner(scope, receive, send)
    return spy


@pytest.mark.parametrize("transport", ["sse", "streamable-http"])
@pytest.mark.skipif(not shutil.which("pkill"), reason="local relay cleanup needs POSIX pkill")
async def test_task_mcp_server_reaches_the_agent_through_the_relay(tmp_path, transport, monkeypatch):
    """The relay holds one MCP session inside the environment, so state
    survives between one-shot calls; credentials travel in the exec env."""
    pytest.importorskip("mcp")
    uvicorn = pytest.importorskip("uvicorn")
    import socket
    import threading
    import time

    from kaos.harness import harbor_agent as H

    monkeypatch.setattr(H, "BRIDGE_TARGET", str(tmp_path / "bridge.py"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    seen = []
    server = uvicorn.Server(uvicorn.Config(_mcp_app(transport, seen), host="127.0.0.1",
                                           port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)

    env = LocalEnv(tmp_path)
    commands = []
    real_exec = env.exec

    async def recording_exec(command, **kw):
        commands.append(command)
        return await real_exec(command, **kw)
    env.exec = recording_exec
    url = f"http://127.0.0.1:{port}/" + ("sse" if transport == "sse" else "mcp")
    (tmp_path / "scratch").mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply(calls=[("mcp__counter__bump", {"by": 2})]),
        reply(calls=[("mcp__counter__bump", {"by": 3})]),
        reply("done"),
    ])
    try:
        out = await run_task(
            afs, router, env, "count", scratch=str(tmp_path / "scratch"),
            mcp_servers=[SimpleNamespace(name="counter", transport=transport, url=url,
                                         command=None, args=[]),
                         {"name": "dead", "transport": "sse", "url": "http://127.0.0.1:9/sse"}],
            mcp_headers={"counter": {"X-Task-Key": "s3cret-value"}})
    finally:
        afs.close()
        await real_exec("pkill -f " + str(tmp_path / "bridge.py"))
        server.should_exit = True
        thread.join(5)

    status = {c["name"]: c for c in out["connectors"]}
    assert status["counter"]["ok"] and status["counter"]["tools"] == ["bump"]
    assert not status["dead"]["ok"] and status["dead"]["error"]     # reported, not fatal
    results = [m["content"] for m in router.seen[-1] if m.get("role") == "tool"]
    assert results == ["count=2", "count=5"]                        # one session, state kept
    assert "s3cret-value" in seen                                   # the header arrived
    assert not any("s3cret-value" in c for c in commands)           # but never on a command line


async def test_task_skills_are_named_in_the_instruction(tmp_path):
    skills = tmp_path / "skills"
    (skills / "perf").mkdir(parents=True)
    (skills / "perf" / "SKILL.md").write_text(
        "---\nname: web-perf\ndescription: Measure and fix layout shift.\n---\n\nSteps...\n")
    (skills / "empty").mkdir()
    (tmp_path / "scratch").mkdir()
    (tmp_path / "scratch2").mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([reply("done")])
    try:
        await run_task(afs, router, LocalEnv(tmp_path), "fix the page",
                       scratch=str(tmp_path / "scratch"), skills_dir=str(skills))
        plain = ScriptedRouter([reply("done")])
        await run_task(afs, plain, LocalEnv(tmp_path), "fix the page",
                       scratch=str(tmp_path / "scratch2"))
    finally:
        afs.close()
    sent = [m["content"] for m in router.seen[0] if m.get("role") == "user"][0]
    assert sent.startswith("fix the page")
    assert "web-perf: Measure and fix layout shift." in sent
    assert (skills / "perf" / "SKILL.md").as_posix() in sent
    assert [m["content"] for m in plain.seen[0] if m.get("role") == "user"] == ["fix the page"]


# ── the run ends when the work is done, not when the model first stops ──

async def test_a_model_that_stops_early_is_sent_back_until_the_work_is_checked(tmp_path):
    from kaos.harness import harbor_agent as H
    work = tmp_path / "work"
    work.mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply(calls=[("write_file", {"path": "out.txt", "content": "half\n"})]),
        reply("Wrote out.txt. Not done: the second half is missing."),      # gives up
        reply(calls=[("bash", {"command": "echo rest >> out.txt && cat out.txt"})]),
        reply("Now both halves are there."),                                 # stops again
        reply("TASK COMPLETE"),                                              # checked, nothing left
    ])
    out = await H.run_task(afs, router, LocalEnv(work), "Write both halves to out.txt",
                           cwd=str(work), scratch=str(tmp_path),
                           completion_check=True, review=True)
    assert (work / "out.txt").read_text() == "half\nrest\n"
    assert out["checks"] == 2 and out["confirmed"] is True and out["tool_calls"] == 2
    sent = [m["content"] for m in router.seen[-1] if m["role"] == "user"]
    assert sent[0].startswith("Write both halves") and "TASK COMPLETE" in sent[1]
    assert "caveat, limitation" in sent[1] and "hidden tests" in sent[1]
    afs.close()


async def test_the_check_gives_up_on_a_model_that_only_talks_and_is_off_unless_asked_for(tmp_path):
    from kaos.harness import harbor_agent as H
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([reply("I think it is fine.")] * 6)
    out = await H.run_task(afs, router, LocalEnv(tmp_path), "do it", cwd=str(tmp_path),
                           scratch=str(tmp_path), completion_check=True, review=True)
    assert out["checks"] == H.MAX_STALLS and out["confirmed"] is False
    assert len(router.seen) == 1 + H.MAX_STALLS
    # Neither the check nor the reviewer runs unless asked for: the registered
    # comparison of 2026-12-10 found no more passing trials with either, at a
    # higher cost. The run ends when the model ends its turn.
    plain = ScriptedRouter([reply("done")])
    out = await H.run_task(afs, plain, LocalEnv(tmp_path), "do it", cwd=str(tmp_path),
                           scratch=str(tmp_path))
    assert out["loop"] == "bare" and out["checks"] == 0 and out["reviews"] == 0
    assert len(plain.seen) == 1 and not plain.reviews
    afs.close()


async def test_the_agent_is_told_its_time_and_is_not_sent_back_when_it_is_used_up(tmp_path):
    from kaos.harness import harbor_agent as H
    task = tmp_path / "task"
    (task / "environment").mkdir(parents=True)
    (task / "task.toml").write_text("[agent]\ntimeout_sec = 7200.0\n")
    env = LocalEnv(tmp_path)
    env.environment_dir = task / "environment"
    assert H.task_time_budget(env) == 7200.0 and H.task_time_budget(LocalEnv(tmp_path)) is None
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([reply("stopped early")])
    out = await H.run_task(afs, router, env, "do it", cwd=str(tmp_path), scratch=str(tmp_path),
                           completion_check=True, review=True)
    first = [m["content"] for m in router.seen[0] if m["role"] == "user"][0]
    assert "1 h 52 min of wall-clock" in first and out["time_budget_sec"] == 7200.0
    assert "of the task's 2 h 0 min are left" in \
        [m["content"] for m in router.seen[1] if m["role"] == "user"][1]
    # with the time used up there is no check: the state is what it is
    spent = ScriptedRouter([reply("stopped")])
    out = await H.run_task(afs, spent, env, "do it", cwd=str(tmp_path), scratch=str(tmp_path),
                           time_budget_sec=0.001, completion_check=True, review=True)
    assert out["checks"] == 0 and len(spent.seen) == 1
    afs.close()


async def test_shell_results_say_what_to_do_next(tmp_path, monkeypatch):
    from kaos.harness import harbor_agent as H
    monkeypatch.setattr(H, "MAX_OUT", 400)
    monkeypatch.setattr(H, "OUTPUT_DIR", str(tmp_path / "saved"))
    t = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path))
    long = await t.bash("seq 1 2000")
    assert "characters cut from the middle; the full output is in" in long
    saved = long.split("full output is in ")[1].split("]")[0]
    assert Path(saved).read_text().split()[-1] == "2000" and long.startswith("1\n2\n")
    # the same command with the same result, three times: a note, not a wall
    for _ in range(2):
        again = await t.bash("echo same")
    assert "exact command" not in again
    assert "run this exact command 3 times" in await t.bash("echo same")
    assert "exact command" not in await t.bash("echo different")
    # near the end of the budget every result says so; a blocked call explains itself
    late = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path), deadline=time.time() + 300)
    assert "left. Finish what is in progress" in await late.bash("echo hi")
    # with the working time known, every result carries a clock, and the call
    # to wrap up comes in the last 15% (at most ten minutes), not from the
    # first minutes of a short task
    short = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path),
                               deadline=time.time() + 600, budget=840)
    out = await short.bash("echo hi")
    assert out.endswith("[time: 4 of 14 min used]") and "Finish" not in out
    ending = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path),
                                deadline=time.time() + 100, budget=840)
    assert "[time: 12 of 14 min used. Finish what is in progress" in await ending.bash("echo hi")
    long = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path),
                              deadline=time.time() + 700, budget=7200)
    assert "Finish" not in await long.bash("echo hi")          # ten minutes at most
    over = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path), deadline=time.time() - 1)
    assert "budget is used up" in await over.bash("echo hi")

    class Broken(LocalEnv):
        async def exec(self, command, cwd=None, env=None, timeout_sec=None):
            raise TimeoutError("too slow")
    out = await H.EnvironmentTools(Broken(tmp_path)).bash("sleep 999", timeout=1)
    assert "shell call itself failed" in out and "job-0001.log" in out


def _wait_for_test_cleanup(seconds):
    # Keep cleanup local to this job. Matching command lines can kill unrelated processes.
    return (f"n={seconds}; while [ $n -gt 0 ] && [ ! -e stop-wait ]; do "
            "sleep 1; n=$((n-1)); done")


async def test_a_slow_command_keeps_running_and_hands_back_control(tmp_path, monkeypatch):
    """A command that outlives its wait is not killed: the model gets what it
    wrote so far, the log to follow, and can pick up the result later."""
    from kaos.harness import harbor_agent as H
    monkeypatch.setattr(H, "OUTPUT_DIR", (tmp_path / "jobs").as_posix())
    t = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path))
    t0 = time.time()
    out = await t.bash("echo started; sleep 3; echo finished > done.txt; echo end; exit 7",
                       timeout=1)
    assert time.time() - t0 < 3
    assert out.startswith("started") and "still running after 1s" in out
    assert "NOT stopped" in out and "job-0001.log" in out and "job-0001.rc" in out
    assert not (tmp_path / "done.txt").exists()
    later = await t.bash("sleep 3; cat done.txt; cat %s/job-0001.log; cat %s/job-0001.rc"
                         % (H.OUTPUT_DIR, H.OUTPUT_DIR), timeout=20)
    assert later.split() == ["finished", "started", "end", "7"]
    # a finished command: exit code, output in order, nothing left behind
    out = await t.bash("echo one; echo two >&2; echo three; exit 3")
    assert out == "one\ntwo\nthree\n\n[exit code 3]"
    assert sorted(x.name for x in (tmp_path / "jobs").iterdir()) == [
        "job-0001.log", "job-0001.pid", "job-0001.rc", "job-0001.sh"]
    # quoting, heredocs and a fresh shell each time survive the wrapper
    out = await t.bash("cat <<'EOF'\n$HOME \"q\" 'x' \\n\nEOF\ncd / && pwd")
    assert out == "$HOME \"q\" 'x' \\n\n/\n"
    # Git Bash prints /c/... on Windows. Compare the native absolute path.
    pwd = 'cygpath -w "$PWD"' if os.name == "nt" else "pwd"
    assert Path((await t.bash(pwd)).strip()).resolve() == tmp_path.resolve()
    # the wait is cut to a share of what is left of the task's time
    late = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path), deadline=time.time() + 8)
    t0 = time.time()
    assert "still running after" in await late.bash(_wait_for_test_cleanup(30), timeout=200)
    assert time.time() - t0 < 12
    (tmp_path / "stop-wait").touch()


def test_only_the_mark_on_its_own_last_line_confirms():
    from kaos.harness import harbor_agent as H
    assert H.says_done("TASK COMPLETE")
    assert H.says_done("All eight checks passed.\n\n**TASK COMPLETE**\n")
    assert not H.says_done("The task is not complete, so I am not replying TASK COMPLETE. "
                           "The budget is used up.")
    assert not H.says_done("TASK COMPLETE\nexcept for the reverse primer, which is unverified")
    assert not H.says_done("") and not H.says_done(None)


async def test_a_turn_that_runs_over_is_stopped_before_the_benchmark_kills_it(tmp_path, monkeypatch):
    """Found on the development set: the model kept working past its time and
    the benchmark killed the agent. The run now ends by itself, with a result."""
    from kaos.harness import harbor_agent as H

    from kaos.harness.session import Session

    # Measure the deadline independently of committing the final Git snapshot.
    cancelled = []
    cancel = Session.cancel

    async def record_cancel(session):
        cancelled.append(time.monotonic())
        await cancel(session)

    monkeypatch.setattr(Session, "cancel", record_cancel)

    class Forever(ScriptedRouter):
        async def route(self, agent_id, messages, tools, config):
            # Distinct output keeps this a deadline test, not a loop test.
            return reply("", [("bash", {"command": f"sleep 0.3; echo {len(messages)}"})])
    afs = Kaos(str(tmp_path / "trial.db"))
    t0 = time.monotonic()
    out = await H.run_task(afs, Forever([]), LocalEnv(tmp_path), "do it", cwd=str(tmp_path),
                           scratch=str(tmp_path), time_budget_sec=4)
    assert cancelled and 3 < cancelled[0] - t0 < 6
    assert out["stop_reason"] == "cancelled" and out["tool_calls"] >= 2
    assert out["confirmed"] is False and out["checks"] == 0
    afs.close()


async def test_a_second_reader_sends_the_agent_back_to_what_was_not_shown(tmp_path):
    """Found on the development set: the model confirmed its own work with a
    caveat in its summary. A reviewer with a fresh context reads the task and
    the record, and its gaps become work."""
    from kaos.harness import harbor_agent as H
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply("", [("bash", {"command": "echo hi > out.txt"})]),
        reply("Wrote out.txt. I did not check the exact wording."),
        reply("", [("bash", {"command": "cat out.txt"})]),
        reply("TASK COMPLETE"),
        reply("", [("bash", {"command": "echo 'Hi there' > out.txt && cat out.txt"})]),
        reply("TASK COMPLETE")])
    router.review_replies = ['Here: {"gaps": ["The task asks for \'Hi there\'; the record '
                             'shows out.txt holding \'hi\'. Run cat out.txt."]}']
    out = await H.run_task(afs, router, LocalEnv(tmp_path), "Write 'Hi there' to out.txt",
                           cwd=str(tmp_path), scratch=str(tmp_path),
                           completion_check=True, review=True)
    assert (tmp_path / "out.txt").read_text() == "Hi there\n"
    assert out["confirmed"] and out["reviews"] == 2 and out["gaps"] == 1 and out["checks"] == 1
    # the reviewer saw the task, the commands with their output, and the agent's words
    first = router.reviews[0]
    assert "<task>\nWrite 'Hi there' to out.txt" in first and "echo hi > out.txt" in first
    assert "did not check the exact wording" in first and "\nhi\n" in first
    assert "Hi there" in router.reviews[1].split("<record>")[1]
    assert "<earlier_points>\n- The task asks for" in router.reviews[1]
    assert "<earlier_points>" not in first
    sent = [m["content"] for m in router.seen[-1] if m["role"] == "user"][-1]
    assert sent.startswith("A reviewer who read the task") and "1. The task asks for" in sent
    # switched off, or a reviewer that answers nonsense: the run ends as before
    off = ScriptedRouter([reply("done")])
    out = await H.run_task(afs, off, LocalEnv(tmp_path), "x", cwd=str(tmp_path),
                           scratch=str(tmp_path), completion_check=True, review=False)
    assert out["reviews"] == 0 and not off.reviews
    assert H.parse_gaps("no json here") == [] and H.parse_gaps('{"gaps": "all"}') == []
    assert H.parse_gaps('{"gaps": ["a", "", "b", "c", "d", "e", "f"]}') == list("abc")
    afs.close()


async def test_check_and_review_are_separate_switches(tmp_path):
    """Four arms, so each mechanism can be measured by itself: with no check
    the reviewer reads the record as soon as the model ends its turn."""
    from kaos.harness import harbor_agent as H
    afs = Kaos(str(tmp_path / "trial.db"))

    def script():
        r = ScriptedRouter([
            reply("", [("bash", {"command": "echo hi > out.txt"})]),
            reply("Wrote out.txt."),
            reply("", [("bash", {"command": "echo 'Hi there' > out.txt"})]),
            reply("Fixed the wording.")])
        r.review_replies = ['{"gaps": ["The task says \'Hi there\'; out.txt holds \'hi\'."]}']
        return r
    review_only = script()
    out = await H.run_task(afs, review_only, LocalEnv(tmp_path), "Write 'Hi there' to out.txt",
                           cwd=str(tmp_path), scratch=str(tmp_path),
                           completion_check=False, review=True)
    assert out["loop"] == "review" and out["checks"] == 0
    assert out["reviews"] == 2 and out["gaps"] == 1 and out["confirmed"]
    assert (tmp_path / "out.txt").read_text() == "Hi there\n"
    said = [m["content"] for m in review_only.seen[-1] if m["role"] == "user"]
    assert not any(m.startswith("You stopped calling tools") for m in said)   # no self-check
    assert any(m.startswith("A reviewer who read the task") for m in said)

    bare = script()
    out = await H.run_task(afs, bare, LocalEnv(tmp_path), "Write 'Hi there' to out.txt",
                           cwd=str(tmp_path), scratch=str(tmp_path),
                           completion_check=False, review=False)
    assert out["loop"] == "bare" and out["checks"] == 0 and out["reviews"] == 0
    assert len(bare.seen) == 2 and not bare.reviews and not out["confirmed"]

    check_only = ScriptedRouter([reply("done")])
    out = await H.run_task(afs, check_only, LocalEnv(tmp_path), "x", cwd=str(tmp_path),
                           scratch=str(tmp_path), completion_check=True, review=False)
    assert out["loop"] == "check" and out["checks"] >= 1 and not check_only.reviews
    both = ScriptedRouter([reply("done")])
    out = await H.run_task(afs, both, LocalEnv(tmp_path), "x", cwd=str(tmp_path),
                           scratch=str(tmp_path), completion_check=True, review=True)
    assert out["loop"] == "check+review" and out["reviews"] == 1
    afs.close()


async def test_a_trial_can_report_what_is_wrong_with_its_surroundings(tmp_path):
    """Nobody watches a trial. What the agent reports is journaled as data and
    read back into the run's summary; it changes nothing else."""
    from kaos.harness import harbor_agent as H
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply("", [("report_problem", {"summary": "The task needs /data/train.csv and it "
                                                  "is not in the container.",
                                       "kind": "missing_file"})]),
        reply("", [("report_problem", {"summary": "x"})]),
        reply("Carried on without it.")])
    out = await H.run_task(afs, router, LocalEnv(tmp_path), "Train on /data/train.csv",
                           cwd=str(tmp_path), scratch=str(tmp_path),
                           completion_check=False, review=False)
    assert out["problems"] == [{"kind": "missing_file",
                                "summary": "The task needs /data/train.csv and it is not "
                                           "in the container."}]
    results = [m["content"] for m in router.seen[-1] if m["role"] == "tool"]
    assert "Recorded" in results[0] and "one sentence" in results[1]
    names = {t["function"]["name"] if "function" in t else t["name"]
             for t in router.tools_seen[0]}
    assert "report_problem" in names
    off = ScriptedRouter([reply("done")])
    await H.run_task(afs, off, LocalEnv(tmp_path), "x", cwd=str(tmp_path),
                     scratch=str(tmp_path), completion_check=False, review=False, report=False)
    assert "report_problem" not in {t["function"]["name"] if "function" in t else t["name"]
                                    for t in off.tools_seen[0]}
    afs.close()


async def test_the_free_profile_describes_the_runtime_and_decides_nothing(tmp_path, monkeypatch):
    """After Freehand (arXiv 2612.02442): the shell is the only tool, a call
    waits as long as the model asked, and every result ends in a line of
    figures with no advice. Off unless asked for."""
    from kaos.harness import harbor_agent as H
    monkeypatch.setattr(H, "OUTPUT_DIR", (tmp_path / "jobs").as_posix())
    task = tmp_path / "task"
    (task / "environment").mkdir(parents=True)
    (task / "task.toml").write_text("[agent]\ntimeout_sec = 1800.0\n")
    env = LocalEnv(tmp_path)
    env.environment_dir = task / "environment"
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply("", [("bash", {"command": "echo hi > out.txt && cat out.txt"})]),
        reply("", [("bash", {"command": "cat out.txt"})]),
        reply("", [("bash", {"command": "cat out.txt"})]),
        reply("", [("bash", {"command": "cat out.txt"})]),
        reply("Wrote out.txt.")])
    out = await H.run_task(afs, router, env, "Write hi to out.txt", cwd=str(tmp_path),
                           scratch=str(tmp_path), profile="free")
    assert out["profile"] == "free" and out["loop"] == "bare" and out["tool_calls"] == 4
    assert [t["function"]["name"] if "function" in t else t["name"]
            for t in router.tools_seen[0]] == ["bash"]
    system = router.seen[0][0]["content"]
    assert system.startswith("You are a coding agent. You run inside a minimal framework")
    assert "How to work" not in system and "Verify by execution" not in system
    first = [m["content"] for m in router.seen[0] if m["role"] == "user"][0]
    assert "[The task's time limit is about 28 min.]" in first and "Plan for it" not in first
    results = [m["content"] for m in router.seen[-1] if m["role"] == "tool"]
    # figures only: no wrap-up sentence, and no note after the same command three times
    assert results[0].startswith("hi\n\n[call 1 | context ")
    assert " tokens used so far | 0 of 28 min used]" in results[0]
    assert "call 4 |" in results[3] and "exact command" not in results[3]
    assert not any("Finish what is in progress" in r for r in results)
    # the default is the agent as it was
    plain = ScriptedRouter([reply("done")])
    out = await H.run_task(afs, plain, env, "x", cwd=str(tmp_path), scratch=str(tmp_path))
    assert out["profile"] == "current" and len(plain.tools_seen[0]) == 7
    assert plain.seen[0][0]["content"] == H.BENCH_SYSTEM_PROMPT
    with pytest.raises(ValueError, match="profile"):
        await H.run_task(afs, plain, env, "x", profile="lean")
    afs.close()


async def test_the_free_profile_waits_as_long_as_the_model_asks(tmp_path, monkeypatch):
    """The current profile holds a call for at most MAX_WAIT seconds and a
    quarter of the time left, after which the model has to poll. The free
    profile honours the model's own timeout up to the task's limit."""
    from kaos.harness import harbor_agent as H
    monkeypatch.setattr(H, "OUTPUT_DIR", (tmp_path / "jobs").as_posix())
    waits = []
    real = H.EnvironmentTools._job_script

    def spy(self, command, job, wait, mark):
        waits.append(wait)
        return real(self, command, job, min(wait, 2), mark)
    monkeypatch.setattr(H.EnvironmentTools, "_job_script", spy)
    far = time.time() + 7200
    free = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path), deadline=far,
                              budget=7200, free=True)
    current = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path), deadline=far,
                                 budget=7200)
    await free.bash("true", timeout=3000)
    await current.bash("true", timeout=3000)
    await free.bash("true")
    assert waits == [3000, H.MAX_WAIT, 120]
    # never past the task's own limit
    near = H.EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path),
                              deadline=time.time() + 60, budget=600, free=True)
    await near.bash("true", timeout=3000)
    assert waits[-1] <= 66
    # a command that outlives even that is left running, said as a fact
    out = await free.bash("echo started; " + _wait_for_test_cleanup(5), timeout=1)
    assert "still running after 1s; it was not stopped" in out and "job-0003.log" in out
    assert "Do other work" not in out and out.rstrip().endswith("used]")
    (tmp_path / "stop-wait").touch()


async def test_external_timeout_drains_the_turn_before_verification(tmp_path):
    """Harbor can stop an agent before the task's own deadline."""
    started = asyncio.Event()
    stopped = asyncio.Event()

    class Blocked(ScriptedRouter):
        async def route(self, agent_id, messages, tools, config):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

    afs = Kaos(str(tmp_path / "trial.db"))
    try:
        trial = asyncio.create_task(run_task(
            afs, Blocked([]), LocalEnv(tmp_path), "inspect", cwd=str(tmp_path),
            scratch=str(tmp_path), time_budget_sec=900))
        await asyncio.wait_for(started.wait(), timeout=10)
        trial.cancel()
        with pytest.raises(asyncio.CancelledError):
            await trial
        assert stopped.is_set(), "a model request outlived the agent phase"
    finally:
        afs.close()
