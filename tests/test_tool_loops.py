from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.harness.harbor_agent import run_task
from kaos.harness.loop_guard import LoopGuard
from tests.test_harness_harbor import LocalEnv, ScriptedRouter, reply


def observe(guard, command="ls", output="a", **kw):
    return guard.observe([SimpleNamespace(name="bash", input={"command": command})],
                         [{"content": output}], **kw)


@pytest.mark.parametrize("size", [1, 2, 3, 8, 11, 27, 64])
def test_repeated_cycle_gets_one_chance_to_recover(size):
    guard = LoopGuard()
    actions = [observe(guard, str(i % size)) for i in range(size * 4)]
    assert actions.count("warn") == 1 and actions[size * 3 - 1] == "warn"
    assert actions.count("stop") == 1 and actions[-1] == "stop"


def test_changed_result_or_action_allows_progress():
    guard = LoopGuard()
    assert not any(observe(guard, output=str(i)) for i in range(20))
    assert [observe(guard) for _ in range(3)] == [None, None, "warn"]
    assert observe(guard, output="b") is None
    assert [observe(guard) for _ in range(3)] == [None, None, "warn"]
    assert observe(guard, command="pwd") is None


def test_only_ignore_the_benchmark_shell_meter():
    def run(bench):
        guard = LoopGuard()
        return [observe(guard, output=f"ok\n[time: {i} min used]", bench=bench) for i in range(4)]
    assert run(False) == [None] * 4
    assert run(True) == [None, None, "warn", "stop"]


@pytest.mark.asyncio
@pytest.mark.parametrize("recover", [False, True])
async def test_native_agent_stops_or_recovers_after_matching_batches(tmp_path, monkeypatch, recover):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    (tmp_path / "in").write_text("same")
    batch = [("read_file", {"path": "in"}), ("read_file", {"path": "in"})]
    router = ScriptedRouter([reply(calls=batch) for _ in range(3)] +
                            ([reply("done")] if recover else [reply(calls=batch)]))
    db = Kaos(str(tmp_path / "db"))
    try:
        out = await run_task(db, router, LocalEnv(tmp_path), "inspect", cwd=str(tmp_path),
                             scratch=str(tmp_path), profile="efficient", time_budget_sec=360)
        assert out["stop_reason"] == ("end_turn" if recover else "tool_loop")
        assert out["tool_calls"] == (6 if recover else 8)
        assert "Change approach" in router.seen[-1][-1]["content"]
        assert out["time_budget_sec"] == 360
        assert db.conn.execute("SELECT count(*) FROM events WHERE event_type='tool_loop'").fetchone()[0] == (
            1 if recover else 2)
    finally:
        db.close()


@pytest.mark.parametrize("summary", [
    "4 failed, 291 passed in {}s",
    "== 1 failed, 4 passed, 2 warnings in {}s ==",
    "test result: FAILED. 2 passed; 1 failed; finished in {}s",
    "Tests run: 5, Failures: 1, Errors: 0, Skipped: 0, Time elapsed: {} s -- Demo",
])
def test_varying_test_duration_does_not_hide_a_cycle(summary):
    guard = LoopGuard()
    actions = []
    for i in range(4):
        result = "FAILED test_export\n" + summary.format(1.21 + i) + "\n[exit code 1]"
        actions.append(observe(guard, "test", result))
        actions.append(observe(guard, "git status", "M file"))
    assert actions == [None] * 5 + ["warn", None, "stop"]


def test_failure_identity_and_application_timings_still_break_cycles():
    for template in ("FAILED test_{}\n1 failed in 0.50s", "latency {}s",
                     "{} failed, 2 passed in 1.3s", "1 failed in 1.2s\n[exit code {}]"):
        guard = LoopGuard()
        assert not any(observe(guard, "test", template.format(i)) for i in range(10))


def test_long_scan_with_new_evidence_can_continue():
    guard = LoopGuard()
    for lap in range(6):
        for page in range(17):
            output = str(lap) if page == 12 else "unchanged"
            assert observe(guard, f"read {page}", output) is None
