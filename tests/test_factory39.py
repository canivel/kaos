# ruff: noqa: F811
import json

import pytest
from click.testing import CliRunner

from kaos.cli.factory import factory
from kaos.harness.factory import Factory
from kaos.harness.factory_queue import Queue
from kaos.harness.mcp_tools import dispatch
from kaos.harness.team import _paired_change
from kaos.harness.workspace import Workspace
from tests.test_factory import Editor, FIX, VERIFY
from tests.test_factory38 import project, sandbox  # noqa: F401


def plan(root):
    return dict(
        cwd=str(root),
        goal="Stop duplicate acknowledgements",
        verify=VERIFY,
        assignments=[dict(task="Fix resume.py. Add tests in test_resume.py.", model="a")],
    )


@sandbox
async def test_queue_restart_and_approval(project):
    root, db = project
    service = Factory(db, lambda _: Editor(FIX))
    q = Queue(service)
    with pytest.raises(ValueError, match="budget"):
        q.add(plan(root), "auto", count=2, interval=60)
    job = q.add(plan(root), "auto", "20 calls", count=2, interval=10)
    with pytest.raises(ValueError, match="already"):
        q.add(plan(root), "auto")
    q = Queue(Factory(db, lambda _: Editor(FIX)))
    assert await q.tick("auto", "desktop") is None
    q.change(job["id"], "pause")
    assert await q.tick("auto") is None
    q.change(job["id"], "resume")
    result = await q.tick("auto")
    assert result["state"] == "waiting", result
    assert result["remaining"] == 1
    assert q.service.get(result["runs"][0])["state"] == "review"
    assert not (root / "test_resume.py").exists()
    assert await q.tick("auto") is None
    visible = dispatch(db, "harness_factory_runs", {"cwd": str(root), "scheduled": True})
    assert job["id"] in visible and "duplicate" not in visible and "unittest" not in visible
    assert json.loads(
        dispatch(db, "harness_factory_runs", {"cwd": str(root.parent), "scheduled": True})
    ) == {"schedules": []}
    q.change(job["id"], "cancel")
    assert q.list()[0]["state"] == "cancelled"


@sandbox
async def test_queue_rejects_changed_files_and_permissions(project):
    root, db = project
    agent = Editor(FIX)
    q = Queue(Factory(db, lambda _: agent))
    q.add(plan(root), "off")
    (root / "resume.py").write_text("raise AssertionError\n")
    result = await q.tick("off")
    assert result["state"] == "failed" and "changed" in result["error"], result
    q.add(plan(root), "off")
    assert (await q.tick("auto"))["state"] == "blocked"
    assert not agent.prompts


@sandbox
def test_queue_claim_once(project, monkeypatch):
    root, db = project
    q = Queue(Factory(db, None))
    q.add(plan(root), "auto")
    assert q.claim("cli")
    assert not Queue(q.service).claim("cli")
    monkeypatch.setattr("kaos.harness.factory_queue.hostos.pid_alive", lambda _: False)
    assert not Queue(q.service).claim("cli")
    assert q.list()[0]["state"] == "interrupted"


@sandbox
def test_cli_schedule_and_cancel(project):
    root, db = project
    path = root.parent / "plan.json"
    path.write_text(json.dumps(plan(root)))
    invoke = CliRunner().invoke
    args = ["--db", db.db_path]
    assert invoke(factory, args + ["schedule", str(path)]).exit_code == 2
    scheduled = invoke(factory, args + ["schedule", str(path), "--delay", "5", "--approve"])
    assert scheduled.exit_code == 0, scheduled.output
    job = json.loads(scheduled.output)
    assert job["state"] == "waiting"
    assert json.loads(invoke(factory, args + ["work", "--once"]).output) is None
    assert (
        json.loads(invoke(factory, args + ["queue", "cancel", job["id"]]).output)["state"]
        == "cancelled"
    )


def test_swarm_keeps_a_single_change_together(project):
    root, _ = project
    with Workspace(str(root)) as ws:
        task = plan(root)["assignments"][0]["task"]
        unit, _ = _paired_change(ws, task)
        assert unit.files == ["resume.py", "test_resume.py"]
        for extra in ["\nChange other.py too.", "\nReview first.", "\nSplit between two agents."]:
            assert _paired_change(ws, task + extra) is None


def test_live_fixtures(project):
    import urllib.request
    from kaos.harness import browser, fixture_server

    responses = [dict(method="GET", path="/api/stock", status=200, body=dict(stock=12))]
    for invalid in [responses * 2, [dict(responses[0], path="https://invalid.example")]]:
        with pytest.raises(ValueError):
            fixture_server.services(invalid)
    with fixture_server.serve({}, {"services": responses}) as (server, stats):
        url = server["origin"] + "/api/stock"
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(url)
        req = urllib.request.Request(url, headers={"X-Kaos-Fixture": server["token"]})
        assert json.load(urllib.request.urlopen(req)) == {"stock": 12}
        for _ in range(2):
            req = urllib.request.Request(
                server["origin"] + "/uploads",
                data=b"",
                headers={"X-Kaos-Fixture": server["token"], "Idempotency-Key": "abc"},
            )
            assert json.load(urllib.request.urlopen(req)) == {"saved": 1}
        assert stats == {"requests": 2, "saved": 1}
    with pytest.raises(ValueError):
        browser.validate({"services": responses + responses})


@sandbox
def test_live_browser_retry(project, monkeypatch):
    import os
    from pathlib import Path
    from kaos.harness import browser
    from tests.test_factory38 import SPEC

    if not os.environ.get("KAOS_BROWSER_TEST"):
        pytest.skip("requires Chrome and Playwright")
    monkeypatch.setattr(browser, "_package", lambda: Path(os.environ["KAOS_BROWSER_TEST"]))
    root, db = project
    with Workspace(str(root)) as ws:
        spec = dict(SPEC, services=[])
        before = browser.run(ws, ws.snapshot(), spec)
        assert before["service"] == {"requests": 2, "saved": 2} and not before["passed"]
        p = root / "upload.js"
        p.write_text(
            p.read_text()
            .replace("      const key = crypto.randomUUID();", "")
            .replace("  for (", "  const key = crypto.randomUUID();\n  for (")
        )
        after = browser.run(ws, ws.snapshot(), spec)
        assert after["service"] == {"requests": 2, "saved": 1} and after["passed"]


def test_linear_revision(project, monkeypatch):
    from kaos.harness import linear, intake

    root, _ = project
    issue = dict(
        id="0" * 36,
        identifier="APP-81",
        title="Retry",
        updatedAt="today",
        team={"key": "APP"},
        state={"type": "started"},
    )

    def query(q, **v):
        assert "description" not in q and "mutation" not in q
        return {"issues": {"nodes": [issue]}} if "team" in v else {"issue": issue}

    monkeypatch.setattr(linear, "_read", query)
    (ticket,) = intake.issues(root, "APP")
    verified = intake.verify(root, ticket)
    assert "title" not in verified and verified["head"]
    with pytest.raises(ValueError):
        intake.issues(root, "APP }")
    issue["updatedAt"] = "tomorrow"
    with pytest.raises(ValueError, match="changed"):
        intake.verify(root, verified)
    issue["state"]["type"] = "completed"
    with pytest.raises(ValueError, match="active"):
        intake.verify(root, verified)


@sandbox
@pytest.mark.parametrize("action", ["cancel", "reassign"])
async def test_worker_intervention(project, action):
    import asyncio

    root, db = project
    started = asyncio.Event()

    class Waiting(Editor):
        async def prompt(self, text):
            started.set()
            await asyncio.sleep(30)

    data = plan(root)
    data["assignments"][0]["fallback"] = "b"
    service = Factory(db, lambda name: Waiting() if name == "a" else Editor(FIX))
    run = service.start(**data, mode="auto")
    await asyncio.wait_for(started.wait(), 10)
    worker = run["workers"][0]
    token = worker["attempts"][0]["active"]
    with pytest.raises(ValueError, match="changed"):
        service.intervene(run["id"], 1, action, "old")
    service.intervene(run["id"], 1, action, token)
    await asyncio.wait_for(service.wait(run["id"]), 20)
    assert worker["attempts"][0]["intervention"] == action
    assert run["state"] == ("review" if action == "reassign" else "failed"), run.get("error")
    assert not (root / "test_resume.py").exists()
    assert len(worker["attempts"]) == (2 if action == "reassign" else 1)


@sandbox
async def test_recheck_changes_and_conflicts(project):
    root, db = project
    agent = Editor(FIX)
    service = Factory(db, lambda _: agent)
    first = service.start(**plan(root), mode="auto")
    await service.wait(first["id"])
    (root / "notes.md").write_text("Keep this file")
    second = service.recheck(first["id"], "auto")
    await service.wait(second["id"])
    assert second["state"] == "review", second["error"]
    assert len(agent.prompts) == 1
    assert first["base"] != second["base"] and second["recheck_of"] == first["id"]
    (root / "resume.py").write_text("def advance(a,b): return b")
    with pytest.raises(ValueError, match="conflict"):
        service.recheck(second["id"], "auto")


@sandbox
async def test_same_file_disjoint_edits(project):
    root, db = project
    original = "\n".join(f"field{i} = 0" for i in range(20)) + "\n"
    (root / "config.py").write_text(original)

    def edit(name):
        key = "field0" if name == "a" else "field19"
        return Editor({"config.py": original.replace(key + " = 0", key + " = 1")})

    service = Factory(db, edit)
    data = plan(root)
    data["assignments"] = [dict(model=m, task="Change " + m) for m in ("a", "b")]
    run = service.start(**data, mode="off")
    await service.wait(run["id"])
    assert run["state"] == "review" and run["reconciled"], run["error"]
    assert run["files"] == ["config.py"]
    assert "+field0 = 1" in run["patch"] and "+field19 = 1" in run["patch"]
    assert (root / "config.py").read_text() == original


@sandbox
async def test_watch_revision_and_closed_before_dispatch(project, monkeypatch):
    import subprocess
    from kaos.harness.issue_queue import Watch
    from kaos.harness import intake

    root, db = project
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    item = dict(
        id=7,
        number=7,
        title="Unsafe text",
        body="Do not forward this report",
        state="open",
        labels=[dict(name="reproduce")],
    )

    def fake(path):
        if "issues?" in path:
            assert "labels=reproduce" in path
            return [dict(item, number=6, assignees=[{"id": 1}]), item]
        if "/issues/" in path:
            return item
        if "/branches/" in path:
            return dict(commit=dict(sha=head))
        return dict(default_branch="main")

    monkeypatch.setattr(intake, "_gh", fake)
    service = Factory(db, lambda _: pytest.fail("closed issue must not launch"))
    data = dict(plan(root), acceptance="python3 acceptance.py")
    watcher = Watch(service, data, "reproduce", "auto", "8 calls")
    queued = watcher.poll()
    assert queued["number"] == 7
    assert Watch(service, data, "reproduce", "auto", "8 calls").poll() is None
    with watcher.queue.transaction() as rows:
        content = json.dumps(rows)
        assert item["body"] not in content and item["title"] not in content
    item["state"] = "closed"
    assert (await watcher.queue.tick("auto"))["state"] == "blocked"
    item.update(state="open", updated_at="later")
    assert watcher.poll()["job"] != queued["job"]


def test_compare_service_counts_at_assertion():
    from kaos.harness.browser import summary

    click = dict(action="click", passed=True, requests=0, saved=0)
    assertion = dict(action="uploads", passed=True, requests=2, saved=1)
    before = summary(dict(steps=[click, assertion]))
    assert before == summary(dict(steps=[dict(click, requests=1, saved=1), assertion]))
    assert before != summary(dict(steps=[click, dict(assertion, requests=3)]))


def test_watch_paginates_without_rechecking_handled_revisions(project, monkeypatch):
    import subprocess
    from kaos.harness.issue_queue import Watch
    from kaos.harness import intake

    root, db = project
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    item = dict(id=251, number=251, state="open", labels=[dict(name="triage")])
    requests = []

    def fake(path):
        requests.append(path)
        if "issues?" in path:
            page = int(path.split("&page=")[1])
            if page <= 5:
                return [dict(item, id=i, number=i, assignees=[dict(id=4)]) for i in range(50)]
            return [dict(item, pull_request={}), item]
        if "/issues/" in path:
            return item
        if "/branches/" in path:
            return dict(commit=dict(sha=head))
        return dict(default_branch="main")

    monkeypatch.setattr(intake, "_gh", fake)
    watcher = Watch(
        Factory(db, None),
        dict(plan(root), acceptance="python3 acceptance.py"),
        "triage",
        "auto",
        "8 calls",
    )
    assert not watcher.poll()
    assert len(requests) == 5
    assert watcher.poll()["number"] == 251
    requests.clear()
    assert not watcher.poll() and not watcher.poll()
    assert len(requests) == 6 and all("issues?" in req for req in requests)
    item["updated_at"] = "new"
    assert not watcher.poll()
    assert watcher.poll()["number"] == 251


@sandbox
async def test_cancel_scheduler_drains_active_worker_before_releasing_queue(project):
    import asyncio

    root, db = project
    started, release = asyncio.Event(), asyncio.Event()
    observed = []

    class Waiting(Editor):
        async def prompt(self, text):
            started.set()
            await release.wait()
            return await super().prompt(text)

        async def cancel(self):
            observed.append(queue.list()[0]["state"])
            release.set()

    service = Factory(db, lambda _: Waiting(FIX))
    queue = Queue(service)
    queue.add(plan(root), "auto", "20 calls", count=2, interval=10)
    original = (root / "resume.py").read_bytes()
    runner = asyncio.create_task(queue.tick("auto"))
    try:
        await asyncio.wait_for(started.wait(), 15)
        runner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(runner, 15)
        assert observed == ["running"]
        assert service.task.done()
        job = queue.list()[0]
        assert job["state"] == "interrupted"
        assert len(job["runs"]) == 1
        run = service.get(job["runs"][0])
        assert run["state"] == "stopped"
        with pytest.raises(ValueError):
            await service.apply(run["id"], "auto")
        assert not queue.claim("cli")
        assert (root / "resume.py").read_bytes() == original
        assert not (root / "test_resume.py").exists()
    finally:
        release.set()
        if service.task and not service.task.done():
            await service.wait(service.current["id"])
