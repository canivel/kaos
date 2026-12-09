"""Background commands, interrupting a foreground command, and Workspace.close()."""
import os
import sys
import threading
import time

import pytest

from kaos.harness import workspace as wsmod
from kaos.harness.tools import WorkspaceTools
from kaos.harness.workspace import Workspace, WorkspaceError

PY = sys.executable
TICK = f"{PY} -u -c \"import time\nfor i in range(1000): print('tick', i); time.sleep(0.05)\""


@pytest.fixture(autouse=True)
def _kaos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    w = Workspace(root, sandbox="none")
    yield w
    w.close()


def wait_for(cond, seconds=10.0):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


# ── background ──────────────────────────────────────────────────────


def test_background_returns_at_once_and_output_is_read_in_pieces(ws):
    t0 = time.time()
    bid = ws.start_background(TICK)
    assert time.time() - t0 < 2 and bid == "bg1"
    assert wait_for(lambda: "tick 2" in ws._background[bid]._buf)
    first = ws.background_output(bid)
    assert first["running"] and first["returncode"] is None and "tick 0" in first["output"]
    assert wait_for(lambda: ws._background[bid]._buf != "")
    second = ws.background_output(bid)
    assert "tick 0\n" not in second["output"] and "tick" in second["output"]   # only what is new
    stopped = ws.stop_background(bid)
    assert stopped["was_running"] and not stopped["running"]
    assert ws.background() == []
    with pytest.raises(WorkspaceError, match="no background command"):
        ws.background_output(bid)


def test_a_finished_background_command_reports_its_exit_code(ws):
    bid = ws.start_background("echo done; exit 3")
    assert wait_for(lambda: not ws.background()[0]["running"])
    out = ws.background_output(bid)
    assert out == {"id": bid, "command": "echo done; exit 3", "running": False,
                   "returncode": 3, "output": "done\n", "dropped": 0}


def test_close_kills_every_background_process_and_its_children(ws, tmp_path):
    pidfile = tmp_path / "child.pid"
    # a shell that starts a child: both must die
    ws.start_background(f"sleep 300 & echo $! > {pidfile}; wait")
    ws.start_background("sleep 300")
    assert wait_for(lambda: pidfile.exists() and pidfile.read_text().strip())
    child = int(pidfile.read_text())
    leaders = [b.proc.pid for b in ws._background.values()]
    assert alive(child) and all(alive(p) for p in leaders)
    ws.close()
    assert wait_for(lambda: not alive(child))
    assert not any(alive(p) for p in leaders)
    ws.close()                                                  # idempotent
    with pytest.raises(WorkspaceError, match="closed"):
        ws.start_background("sleep 1")
    assert ws.run("echo still usable").output.strip() == "still usable"


def test_close_with_nothing_running_is_fine(tmp_path):
    with Workspace(tmp_path, sandbox="none") as w:
        assert w.interrupt() == 0
    w.close()


def test_background_count_and_buffer_are_capped(ws, monkeypatch):
    monkeypatch.setattr(wsmod, "MAX_BACKGROUND", 2)
    monkeypatch.setattr(wsmod, "MAX_BACKGROUND_OUTPUT", 1000)
    a = ws.start_background("sleep 300")
    done = ws.start_background("true")
    assert wait_for(lambda: not ws._background[done].running())
    b = ws.start_background("sleep 300")                        # the finished one made room
    assert done not in ws._background
    with pytest.raises(WorkspaceError, match="bash_stop"):
        ws.start_background("sleep 300")
    ws.stop_background(a)
    noisy = ws.start_background(f"{PY} -c \"print('x' * 5000)\"")
    assert wait_for(lambda: not ws._background[noisy].running())
    out = ws.background_output(noisy)
    assert len(out["output"]) == 1000 and out["dropped"] == 4001
    assert {x["id"] for x in ws.background()} == {b, noisy}


def test_background_runs_inside_the_sandbox(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    w = Workspace(root)
    if w.sandbox == "none":
        pytest.skip("no sandbox mechanism on this machine")
    target = os.path.expanduser("~/.kaos_bg_probe_should_not_exist")
    try:
        bid = w.start_background(f"echo x > {target}; echo inside > ok.txt")
        assert wait_for(lambda: not w.background()[0]["running"])
        assert not os.path.exists(target)
        assert (root / "ok.txt").read_text().strip() == "inside"
        assert w.background_output(bid)["returncode"] == 0
    finally:
        w.close()


# ── interrupt ───────────────────────────────────────────────────────


def test_interrupt_stops_the_foreground_command_from_another_thread(ws, tmp_path):
    pidfile = tmp_path / "child.pid"
    box = {}

    def work():
        box["r"] = ws.run(f"echo started; sleep 300 & echo $! > {pidfile}; wait", timeout=120)
    t = threading.Thread(target=work)
    t0 = time.time()
    t.start()
    assert wait_for(lambda: pidfile.exists() and pidfile.read_text().strip())
    child = int(pidfile.read_text())
    assert ws.interrupt() == 1
    t.join(timeout=15)
    assert not t.is_alive() and time.time() - t0 < 20
    r = box["r"]
    assert r.returncode == 130 and r.interrupted and not r.timed_out
    assert r.output == "started\n[interrupted]\n"
    assert r.render() == "started\n[interrupted]\n"
    assert wait_for(lambda: not alive(child))                   # the whole tree, not just the shell
    assert ws.interrupt() == 0
    assert ws.run("echo next").output.strip() == "next"         # the workspace is still usable


def test_interrupt_leaves_background_commands_running(ws):
    bid = ws.start_background("sleep 300")
    assert ws.interrupt() == 0
    assert ws.background_output(bid)["running"]


def test_timeout_still_reports_124_and_kills_the_tree(ws, tmp_path):
    pidfile = tmp_path / "child.pid"
    t0 = time.time()
    r = ws.run(f"echo before; sleep 300 & echo $! > {pidfile}; wait", timeout=1)
    assert r.timed_out and r.returncode == 124 and not r.interrupted
    assert "before" in r.output and "[command timed out]" in r.render()
    assert time.time() - t0 < 15
    assert wait_for(lambda: not alive(int(pidfile.read_text())))


# ── the tools ───────────────────────────────────────────────────────


def test_bash_tool_background_output_and_stop(ws):
    t = WorkspaceTools(ws)
    started = t.bash(TICK, background=True)
    assert started.startswith("Started in the background as bg1.")
    assert wait_for(lambda: "tick 1" in ws._background["bg1"]._buf)
    out = t.bash_output("bg1")
    assert out.startswith("[bg1 running]") and "tick 0" in out
    stopped = t.bash_stop("bg1")
    assert stopped.startswith("[bg1 stopped]")
    with pytest.raises(WorkspaceError, match="Known ids: none"):
        t.bash_output("bg1")
    quick = t.bash("echo hi; exit 2", background=True).split()[5].rstrip(".")
    assert wait_for(lambda: not ws.background()[0]["running"])
    assert t.bash_output(quick) == "[bg2 exited with code 2]\nhi\n"
    assert t.bash_output(quick) == "[bg2 exited with code 2]\n[no new output]"
