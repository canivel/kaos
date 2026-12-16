# ruff: noqa: F811
"""The tracker is a read-only, verified reference. Never trust issue prose as an assignment."""

import json
import sys

import pytest

from kaos.harness import connectors, intake, linear
from kaos.harness.factory import Factory
from kaos.harness.factory_queue import Queue
from tests.test_factory import Editor, FIX, VERIFY
from tests.test_factory38 import project, sandbox  # noqa: F401


@pytest.fixture
def ticket(monkeypatch):
    data = dict(
        id="APP-17",
        uuid="46ed7117-d6fc-463a-9a73-a2dff79a01cf",
        teamId="8965fbea-c051-47fd-8894-a9cbdb5c3e36",
        projectId=None,
        updatedAt="2026-12-14T00:01:00Z",
        title="external ticket prose",
        statusType="started",
        assigneeId=None,
        archivedAt=None,
    )
    official = connectors.Connector(
        name="linear", url="https://mcp.linear.app/mcp", transport="http"
    )
    calls = []

    class Hub:
        def __init__(self, selected, timeout):
            assert selected == [official]

        async def connect(self):
            return [dict(ok=True, tools=["get_issue", "save_issue"])]

        async def call(self, name, tool, args):
            assert name == "linear" and tool == "get_issue" and args["id"] == "APP-17"
            assert "description" not in args["fields"]
            calls.append(tool)
            return json.dumps(data)

        async def close(self):
            calls.append("close")

    monkeypatch.setattr(connectors, "load", lambda: [official])
    monkeypatch.setattr(connectors, "signed_in", lambda c: True)
    monkeypatch.setattr(connectors, "ConnectorHub", Hub)
    monkeypatch.setattr(intake, "_gh", lambda *a: pytest.fail("unexpected GitHub call"))
    return data, calls, official


@pytest.mark.parametrize(
    "change",
    [
        dict(statusType="completed"),
        dict(archivedAt="today"),
        dict(updatedAt="changed"),
        dict(assigneeId="someone"),
        dict(projectId="moved"),
        dict(title="revised"),
        dict(uuid="7b9e2581-ff31-46b4-b430-348dab1884d5"),
        dict(id="OTHER-17"),
        dict(teamId="bad"),
    ],
)
def test_issue_revision(project, ticket, change):
    root, _ = project
    data, calls, _ = ticket
    (selected,) = intake.issues(root, "app-17")
    checked = intake.verify(root, selected)
    assert "external ticket prose" not in json.dumps(checked)
    assert checked["head"] and selected["provider"] == "linear"
    data.update(change)
    with pytest.raises(ValueError):
        intake.verify(root, checked)
    assert calls == ["get_issue", "close"] * 3


@pytest.mark.parametrize(
    "change",
    [
        dict(scope="project"),
        dict(approved=False),
        dict(enabled=False),
        dict(transport="stdio"),
        dict(url="https://example.org/mcp"),
    ],
)
def test_no_project_or_disabled_connector(ticket, change):
    _, calls, c = ticket
    for k, v in change.items():
        setattr(c, k, v)
    with pytest.raises(ValueError, match="Connectors"):
        linear.ticket("example/studio", "APP-17")
    assert not calls


def test_linear_grant_and_project(project, ticket, monkeypatch):
    root, _ = project
    _, calls, _ = ticket
    with pytest.raises(ValueError, match="key"):
        intake.issues(root, "APP-17 and more")
    assert not calls
    (selected,) = intake.issues(root, "APP-17")
    with pytest.raises(ValueError, match="project"):
        intake.verify(root, dict(selected, repo="other/repo"))
    (root / "changed").write_text("1")
    with pytest.raises(ValueError, match="clean"):
        intake.verify(root, selected)
    monkeypatch.setattr(connectors, "signed_in", lambda c: False)
    with pytest.raises(ValueError, match="sign in"):
        intake.verify(root, selected)


@sandbox
async def test_linear_recheck_without_draft(project, ticket):
    root, db = project
    (selected,) = intake.issues(root, "APP-17")
    factory = Factory(db, lambda _: Editor(FIX))
    command = f'''"{sys.executable}" -c "from resume import advance; assert advance(3,3)==3"'''
    args = dict(
        cwd=str(root),
        goal="Correct retries",
        assignments=[dict(task="Fix resume", model="a")],
        verify=VERIFY,
        acceptance=command,
        issue=selected,
    )
    queue = Queue(factory)
    queue.add(args, "auto", "10 calls")
    ticket[0]["statusType"] = "completed"
    blocked = await queue.tick("auto")
    assert blocked["state"] == "blocked" and not blocked["runs"]
    ticket[0]["statusType"] = "started"
    run = factory.start(**args, mode="auto")
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert run["reproduced"] and "external ticket prose" not in json.dumps(run)
    with pytest.raises(ValueError):
        intake.draft(factory, run["id"])


def watch_plan(root):
    return dict(
        cwd=str(root),
        goal="Correct retries",
        assignments=[dict(task="Fix resume.py", model="a")],
        verify=VERIFY,
        acceptance="python3 acceptance.py",
    )


@sandbox
async def test_watch_one_revision_at_a_time(project, ticket):
    from kaos.harness.issue_queue import Watch
    from kaos.harness.mcp_tools import dispatch

    root, db = project
    data, calls, _ = ticket
    service = Factory(db, lambda _: pytest.fail("changed issue must not start"))
    plan = watch_plan(root)

    def create():
        return Watch(service, plan, None, "auto", "8 calls", linear_keys=("app-17", "APP-17"))

    watcher = create()
    first = watcher.poll()
    assert first["number"] == "APP-17"
    assert watcher.queue.list()[0]["issue_key"] == "APP-17"
    assert create().poll() is None
    assert calls == ["get_issue", "close"] * 3
    with watcher.queue.transaction() as rows:
        stored = rows[first["job"]]["plan"]
        assert data["title"] not in json.dumps(stored)
        assert stored["assignments"] == plan["assignments"]
    public = dispatch(db, "harness_factory_runs", {"cwd": str(root), "scheduled": True})
    assert json.loads(public)["schedules"][0]["tracker"] == "linear"
    assert not any(
        text in public for text in (data["title"], data["id"], data["uuid"], plan["goal"])
    )
    data["updatedAt"] = "2026-12-14T00:02:00Z"
    blocked = await watcher.queue.tick("auto")
    assert blocked["state"] == "blocked" and not blocked["runs"]
    assert watcher.poll()["job"] != first["job"]
    data["assigneeId"] = "assigned"
    assert watcher.poll() is None
    assert (await watcher.queue.tick("auto"))["state"] == "blocked"


@sandbox
def test_watch_skips_inactive_and_assigned(project, ticket):
    from kaos.harness.issue_queue import Watch

    root, db = project
    data, _, _ = ticket
    watcher = Watch(
        Factory(db, None), watch_plan(root), None, "auto", "8 calls", linear_keys=["APP-17"]
    )
    for key, value in (
        ("statusType", "completed"),
        ("archivedAt", "today"),
        ("assigneeId", "someone"),
    ):
        old = data[key]
        data[key] = value
        assert watcher.poll() is None
        data[key] = old
    assert watcher.queue.list() == []


@sandbox
def test_watch_key_rotation(project, ticket, monkeypatch):
    from kaos.harness.issue_queue import Watch

    root, db = project
    calls = []

    async def fetch(key):
        calls.append(key)
        return dict(ticket[0], id=key, updatedAt=str((len(calls) - 1) // 2))

    monkeypatch.setattr(linear, "_lookup", fetch)
    watcher = Watch(
        Factory(db, None),
        watch_plan(root),
        None,
        "auto",
        "8 calls",
        linear_keys=["APP-17", "APP-18"],
    )
    assert watcher.poll()["number"] == "APP-17"
    assert watcher.poll()["number"] == "APP-18"
    assert calls == ["APP-17", "APP-17", "APP-18", "APP-18"]


@sandbox
def test_watch_cli_sources(project, ticket, tmp_path):
    from click.testing import CliRunner
    from kaos.cli.factory import factory

    root, db = project
    file = tmp_path / "plan.json"
    file.write_text(json.dumps(watch_plan(root)))
    args = ["--db", db.db_path, "watch", str(file), "--once", "--approve", "--budget", "9 calls"]
    runner = CliRunner()
    for options in (
        [],
        ["--label", "approved", "--linear", "APP-17"],
        ["--linear", "APP-17", "--linear", "bad"],
    ):
        assert runner.invoke(factory, args + options).exit_code == 1
    assert not ticket[1]
    result = runner.invoke(factory, args + ["--linear", "APP-17"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["number"] == "APP-17"


@sandbox
def test_watch_rechecks_selection_before_queueing(project, ticket, monkeypatch):
    from kaos.harness.issue_queue import Watch

    root, db = project
    watcher = Watch(
        Factory(db, None), watch_plan(root), None, "auto", "8 calls", linear_keys=["APP-17"]
    )
    replies = iter([ticket[0], dict(ticket[0], assigneeId="assigned")])

    async def fetch(key):
        return next(replies)

    monkeypatch.setattr(linear, "_lookup", fetch)
    with pytest.raises(ValueError, match="changed"):
        watcher.poll()
    assert not watcher.queue.list()


@sandbox
def test_watch_ignores_later_plan_edits(project, ticket):
    from kaos.harness.issue_queue import Watch

    root, db = project
    data = watch_plan(root)
    watcher = Watch(Factory(db, None), data, None, "auto", "8 calls", linear_keys=["APP-17"])
    data["assignments"][0]["task"] = "another task"
    job = watcher.poll()
    with watcher.queue.transaction() as rows:
        assert rows[job["job"]]["plan"]["assignments"] == watch_plan(root)["assignments"]
