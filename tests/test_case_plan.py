"""A suggestion does not count as evidence or give permission to edit."""

import json
import os
import sys

from click.testing import CliRunner
import pytest

from kaos.cli.factory import factory
from kaos.harness.case_plan import brief, suggestions
from kaos.harness.factory import preflight
from kaos.harness.mcp_tools import dispatch
from tests.test_component_agents import build, env, proposal, OK  # noqa: F401
from tests.test_harness_session import reply


# The Windows isolation runner can only read the dedicated test interpreter.
PYTHON = ("& " if os.name == "nt" else "") + f'"{os.getenv("KAOS_TEST_PYTHON", sys.executable)}"'
VERIFY = f'{PYTHON} -B -c "import core;assert core.value()>=1"'
ACCEPT = f'{PYTHON} -B -c "import core;assert core.value()==2"'


def test_independent_signals_and_custom_contract():
    goal = "Sort unordered arrivals by latest timestamp. Handle duplicates. Keep at most ten."
    result = suggestions(goal)
    assert [r["kind"] for r in result] == ["upper", "order", "repeat"]
    assert "Review cases" in brief(goal, {"task": "Adjust retention"}, single=True)
    assert not brief(goal, {"task": "Adjust retention"}, single=False)
    assert not brief(
        goal, {"task": "Handle duplicates", "criteria": "A different contract"}, single=True
    )
    assert not suggestions("Update the logo, keeping the layout.")
    assert [c["kind"] for c in suggestions("Retry on expiry for each tenant")] == [
        "repeat",
        "interval",
        "scope",
    ]


def test_preflight_cli_and_mcp_agree_without_reading_tests(env, tmp_path):  # noqa: F811
    root, db = env
    goal = "Charge at least four credits, including empty loads. PRIVATE DATA"
    data = dict(
        cwd=str(root), goal=goal, assignments=[dict(task="Edit only core.py. Compute charges.")]
    )
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(data))
    report = preflight(**data)
    assert report["clear"] and {r["kind"] for r in report["suggestions"]} == {"lower", "empty"}
    assert "PRIVATE" not in str(report)
    assert json.loads(dispatch(db, "harness_factory_preflight", data)) == report
    response = CliRunner().invoke(
        factory, ["--db", str(tmp_path / "cli.db"), "preflight", str(plan)]
    )
    assert response.exit_code == 0 and json.loads(response.output) == report


def test_multi_worker_cases_match_local_tasks(tmp_path):
    result = preflight(
        tmp_path,
        [dict(task="Set a minimum"), dict(task="Handle duplicate events")],
        "Support missing fields",
    )
    assert [(row["worker"], row["kind"]) for row in result["suggestions"]] == [
        (1, "lower"),
        (2, "repeat"),
    ]


@pytest.mark.asyncio
async def test_repair_keeps_first_failure_without_sending_diagnostics(env):  # noqa: F811
    root, db = env
    (root / "smoke.py").write_text("import core\nassert core.value() == 2, 'PRIVATE_LOG'\n")
    verify = f"{PYTHON} -B smoke.py"
    run, seen = await build(
        env,
        [
            proposal("def value():return missing()\n"),
            proposal("def value():return 0\n"),
            reply(calls=[("write_file", dict(path="core.py", content=OK))]),
        ],
        verify=verify,
        accept=ACCEPT,
    )
    assert run["state"] == "review", run["error"]
    assert len(seen) == 3
    assert "Check imports" in seen[2][-1]["content"]
    assert "PRIVATE_LOG" not in str(seen)
    assert "core.value()==2" not in str(seen)


@pytest.mark.asyncio
async def test_abort_on_budget_still_leaves_project_intact(env):  # noqa: F811
    run, seen = await build(
        env, [proposal("def value():return 0\n")] * 2, limit="2 calls", verify=VERIFY, accept=ACCEPT
    )
    assert run["state"] == "failed" and len(seen) == 2 and not run["files"]


def test_context_for_levels_respects_expiry_and_window(monkeypatch):
    from kaos.harness import evolution_policy as policy

    monkeypatch.setattr(policy.time, "time", lambda: 2 * policy.MAX_AGE)
    good = dict(at=policy.MAX_AGE, verdict="verified")
    expired = dict(good, at=good["at"] - 1)
    bad = dict(good, verdict="failed")
    assert policy.window_summary([expired], 0)["pass_percent"] is None
    result = policy.window_summary([bad, expired, good, good], 1)
    assert result["one_result_points"] == 33.3 and result["pass_percent"] == 66.7
    assert result["next_level"] == dict(level=2, verified=12, score=75)
    full = policy.window_summary([good] * 50 + [bad], 5)
    assert full["deliveries"] == 50 and full["verified"] == 50 and full["next_level"] is None


def test_worker_closes_executor_connections_before_cleanup(tmp_path):
    import sqlite3
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from kaos.harness.factory import _WorkerDB

    path = tmp_path / "worker.db"
    db = _WorkerDB(str(path))
    barrier = threading.Barrier(3)

    def handle():
        conn = db.conn
        barrier.wait(timeout=10)
        return conn

    with ThreadPoolExecutor(max_workers=3) as pool:
        connections = [db.conn, *pool.map(lambda _: handle(), range(3))]
        assert len(set(connections)) == 4
        db.shutdown()
        for conn in connections:
            with pytest.raises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")
        with pytest.raises(RuntimeError, match="closed"):
            pool.submit(lambda: db.conn).result()
        path.unlink()


def test_repeat_position_is_separate_from_reinsertion():
    for subject in ("Preserve order for duplicate updates", "Replay with a stable position"):
        repeat = next(row for row in suggestions(subject) if row["kind"] == "repeat")
        assert "A, B, A" in repeat["text"] and "remove A" in repeat["text"]
    assert "remove A" not in suggestions("Retry the operation")[0]["text"]
