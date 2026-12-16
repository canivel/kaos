import json

import pytest
from click.testing import CliRunner

from kaos.cli.factory import factory
from kaos.harness.factory import Factory, preflight
from kaos.harness.factory_queue import Queue
from kaos.harness.mcp_tools import dispatch
from kaos.harness.plan_checks import edit_targets
from tests.test_factory38 import project  # noqa: F401
from tests.test_harness_desk import client, desk, repo, _kaos_home  # noqa: F401

PATH = "tests/test_chat_recap.py"
BAD = "Add a regression test in tests/test_chat_recap.py."
GOOD = "Read tests/test_chat_recap.py. Add a test in tests/test_chat_ack.py."


def fixture(root, task=BAD):
    (root / "tests").mkdir(exist_ok=True)
    (root / PATH).write_text("PRIVATE TEST DATA")
    return dict(
        cwd=str(root),
        goal="Clarify the chat recap",
        verify="python -m pytest -q",
        assignments=[dict(model="unused", task=task)],
    )


@pytest.mark.parametrize(
    "task",
    [
        BAD,
        "Edit only tests/test_chat_recap.py. Fix the assertion.",
        r"Add a unittest in tests\test_chat_recap.py.",
        "Add a unit test to tests/test_chat_recap.py.",
        "Append to `tests/test_chat_recap.py`.",
        "Modify ./tests/test_chat_recap.py",
        "Add coverage to tests/test_chat_recap.py.",
        "Add tests in tests/test_chat_recap.py.",
        "Update the file 'tests/test_chat_recap.py'.",
    ],
)
def test_matching_plan_is_rejected_before_a_run_or_schedule(project, task):  # noqa: F811
    root, db = project
    plan = fixture(root, task)
    service = Factory(db, lambda _: pytest.fail("no model should start"))
    for action in (
        lambda: service.start(**plan, mode="off"),
        lambda: Queue(service).add(plan, "auto"),
    ):
        with pytest.raises(ValueError, match="Worker 1.*new test file"):
            action()
    assert not service.history() and not Queue(service).list()


@pytest.mark.parametrize(
    "task",
    [
        GOOD,
        "Update resume.py. Do not edit tests/test_chat_recap.py.",
        "Never update tests/test_chat_recap.py.",
        "Run pytest tests/test_chat_recap.py",
        "Check that we don't edit tests/test_chat_recap.py.",
        "Avoid editing tests/test_chat_recap.py",
        "Run the code without modifying tests/test_chat_recap.py.",
        "Update tests/test_chat_recap.py.bak2",
        "Edit ../tests/test_chat_recap.py",
        "Edit tests/" + "a" * 500 + ".py",
        "Update https://example.org/tests/test_chat_recap.py",
    ],
)
def test_new_tests_and_references_are_allowed(project, task):  # noqa: F811
    root, _ = project
    plan = fixture(root, task)
    assert preflight(root, plan["assignments"])["clear"]


def test_consistent_feedback_without_running_a_command(project, tmp_path):  # noqa: F811
    root, db = project
    p = fixture(root)
    p["assignments"].insert(0, dict(task="Review the issue", model="a"))
    p["verify"] = "touch should_not_exist"
    spec = tmp_path / "input.json"
    spec.write_text(json.dumps(p))
    report = json.loads(dispatch(db, "harness_factory_preflight", p))
    assert report["issues"][0]["worker"] == 2 and report["issues"][0]["path"] == PATH
    assert "PRIVATE" not in json.dumps(report)
    result = CliRunner().invoke(factory, ["--db", str(tmp_path / "cmd.db"), "preflight", str(spec)])
    assert result.exit_code == 1 and json.loads(result.output) == report
    p["assignments"][1]["task"] = GOOD
    spec.write_text(json.dumps(p))
    result = CliRunner().invoke(factory, ["--db", str(tmp_path / "cmd.db"), "preflight", str(spec)])
    assert result.exit_code == 0 and json.loads(result.output)["clear"]
    assert not (root / "should_not_exist").exists()


def test_desk_check_is_read_only(client, desk, repo):  # noqa: F811
    p = fixture(repo)
    resp = client.post("/api/desk/factory", json={"action": "preflight", **p})
    assert resp.status_code == 200 and not resp.json()["clear"]
    assert not desk.factory.history()


def test_do_not_probe_outside_project(project, tmp_path):  # noqa: F811
    root, _ = project
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "a.py").write_text("private")
    try:
        (root / "tests").symlink_to(other, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    assert preflight(root, [dict(task="edit tests/a.py")])["clear"]
    assert not edit_targets("edit /tmp/tests/test_a.py")


def test_lone_assignment_keeps_protected_file_checks_in_long_goals(project):  # noqa: F811
    root, db = project
    plan = fixture(root, "Implement the full project goal above.")
    plan["goal"] = "Build an accessible reader. ".ljust(3999 - len(BAD), "x") + " " + BAD
    assert not preflight(root, plan["assignments"], plan["goal"])["clear"]
    service = Factory(db, lambda _: pytest.fail("no model should start"))
    with pytest.raises(ValueError, match="Worker 1.*new test file"):
        service.start(**plan, mode="off")
    with pytest.raises(ValueError, match="Worker 1.*new test file"):
        Queue(service).add(plan, "auto")
    assert not service.history() and not Queue(service).list()


def test_goal_path_check_matches_across_cli_and_mcp(project, tmp_path):  # noqa: F811
    root, db = project
    plan = fixture(root, "Implement the requested change.")
    plan["goal"] = "Fix the limit. ".ljust(3999 - len(BAD), "x") + " " + BAD
    spec = tmp_path / "goal.json"
    spec.write_text(json.dumps(plan))
    result = CliRunner().invoke(factory, ["--db", str(tmp_path / "cli.db"), "preflight", str(spec)])
    assert result.exit_code == 1
    report = json.loads(dispatch(db, "harness_factory_preflight", plan))
    assert not report["clear"] and json.loads(result.output) == report
    assert "PRIVATE TEST DATA" not in result.output and plan["goal"] not in result.output


def test_dependency_review_is_local_and_does_not_echo_tasks(tmp_path):
    from kaos import Kaos
    from kaos.harness.mcp_tools import dispatch

    db = Kaos(str(tmp_path / "local.db"))
    try:
        jobs = [dict(task=f"PRIVATE change {n}", after=[]) for n in range(6)]
        jobs[-1]["after"] = [1, 3]
        data = dict(cwd=str(tmp_path), assignments=jobs)
        text = dispatch(db, "harness_factory_preflight", data)
        assert "PRIVATE" not in text
        assert json.loads(text)["dependencies"][-1] == dict(worker=6, after=[1, 3])
        jobs[0]["after"] = [6]
        with pytest.raises(ValueError, match="Circular"):
            dispatch(db, "harness_factory_preflight", data)
        jobs[0]["after"] = []
        jobs.append(dict(task="another"))
        with pytest.raises(ValueError, match="six"):
            dispatch(db, "harness_factory_preflight", data)
    finally:
        db.close()
