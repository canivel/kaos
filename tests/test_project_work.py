"""Real isolated Factory runs with controlled worker timing and local decisions."""

import asyncio
import json
from uuid import uuid4

import pytest

from kaos import Kaos
from kaos.harness import factory_review
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox
from kaos.ui.desk import Desk
from kaos.ui.project_work import Coordinator
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(detect_sandbox() == "none", reason="offline verifier required"),
]


def message(text, **kwargs):
    return dict(dict(id=uuid4().hex, approved=True, kind="build", message=text), **kwargs)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "data"))
    root = tmp_path / "Studio"
    root.mkdir()
    for name in ("first", "second", "third"):
        (root / f"{name}.py").write_text("def show(s): return s\n")
    (root / "smoke.py").write_text('from first import show\nassert show("Blue")=="Blue"\n')
    (root / "acceptance.py").write_text(
        'import first,second\nassert first.show(" Sky ")=="Sky" or second.show(" Sky ")=="Sky"\n'
    )
    config = dict(
        models={"m": dict(provider="openai", model_id="m", endpoint="http://127.0.0.1:1/v1")},
        router=dict(fallback_model="m"),
    )

    async def plan(self, cwd, goal, *args, **kwargs):
        return dict(assignments=[dict(task=goal)])

    monkeypatch.setattr(Factory, "plan", plan)
    with Kaos(str(tmp_path / "db")) as db:
        d = Desk(db, config)
        d.save_prefs(
            dict(model="m", agent="native", mode="auto", learning="review", auto_update=False)
        )
        yield str(root), d, root


async def finish(c):
    await asyncio.wait_for(
        asyncio.gather(*(j.task for j in list(c.jobs.values())), return_exceptions=True), 30
    )
    await asyncio.sleep(0)


async def test_project_identity_idempotence_pages_and_no_model_status(project):
    cwd, d, root = project
    c = d.project_work
    d.factory.backend = lambda name: pytest.fail("Status used the model")
    item = message("What needs my approval?")
    assert not c.has_messages(cwd)
    saved = c.send(cwd, item)
    assert c.has_messages(cwd)
    assert c.send(cwd, item) == saved and saved["kind"] == "status"
    with pytest.raises(ValueError, match="identity"):
        c.send(cwd, dict(item, message="status"))
    second = root.parent / "Second"
    second.mkdir()
    assert not c.page(str(second))["messages"]
    with pytest.raises(ValueError):
        c.send(str(second), message("status", parent=saved["id"]))
    for i in range(40):
        c.send(cwd, message("status"))
    page = c.page(cwd)
    assert page["more"] and len(page["messages"]) == 40
    assert c.page(cwd, page["messages"][-1]["created"])["messages"] == [saved]
    detached = Coordinator(d)
    assert detached.page(cwd) == page
    root.rename(root.parent / "old")
    root.mkdir()
    assert not c.page(cwd)["messages"]


async def test_permissions_and_read_only_answer(project):
    cwd, d, root = project
    c = d.project_work
    d.save_prefs(dict(mode="readonly"))
    with pytest.raises(ValueError):
        c.send(cwd, message("Build it"))
    with pytest.raises(ValueError):
        c.send(cwd, message("status", approved=False))
    with pytest.raises(ValueError):
        c.send(cwd, message("Give me help", kind="deploy"))
    with pytest.raises(ValueError):
        c.send(cwd, message("Explain -----BEGIN PRIVATE KEY-----", kind="ask"))
    router = ScriptedRouter([reply("No runs yet.")])
    router.models = {"m": object()}
    agent = Editor({})
    agent.router = router
    d.factory.backend = lambda m: agent
    c.send(cwd, message("What was verified?", kind="ask"))
    await finish(c)
    result = c.page(cwd)["messages"][0]
    assert result["note"] == "No runs yet." and result["state"] == "answered"
    assert not agent.prompts and not d.factory.history()


async def test_concurrent_builds_contain_only_own_patch(project):
    cwd, d, root = project
    c = d.project_work
    active = []
    release = asyncio.Event()
    reached = asyncio.Event()

    class Concurrent(Editor):
        async def prompt(self, text):
            name = next(k for k in ("first", "second") if k in text.splitlines()[0])
            active.append(name)
            if len(active) == 2:
                reached.set()
            await release.wait()
            self.session.workspace.write_text(name + ".py", "def show(s): return s.strip()\n")
            return "end_turn"

    d.factory.backend = lambda m: Concurrent()
    c.send(cwd, message("Trim first"))
    c.send(cwd, message("Trim second"))
    item = c.send(cwd, message("Trim third"))
    try:
        await asyncio.wait_for(reached.wait(), 10)
        assert c.page(cwd)["messages"][0]["state"] == "queued"
        assert "2 running, 1 queued" in c.send(cwd, message("status"))["note"]
        await c.cancel(cwd, item["id"])
    finally:
        release.set()
        await finish(c)
    messages = c.page(cwd)["messages"]
    assert [r["state"] for r in messages] == ["answered", "stopped", "review", "review"], messages
    assert sorted(active) == ["first", "second"]
    assert all(r["files"] == [r["message"].split()[1] + ".py"] for r in messages[2:])
    assert "strip" not in (root / "first.py").read_text()
    assert "strip" not in (root / "second.py").read_text()


async def test_follow_up_waits_for_apply_and_uses_bounded_receipt(project):
    cwd, d, root = project
    c = d.project_work
    editors = [Editor({k + ".py": "def show(s): return s.strip()\n"}) for k in ("first", "second")]
    queue = iter(editors)
    d.factory.backend = lambda m: next(queue)
    parent = c.send(cwd, message("Trim first"))
    await finish(c)
    run = c.page(cwd)["messages"][0]["run"]
    child = c.send(cwd, message("Also handle second", parent=parent["id"]))
    await asyncio.sleep(0.05)
    assert c.page(cwd)["messages"][0]["state"] == "waiting"
    assert not editors[1].prompts
    assert (await d.factory.apply(run, "review"))["state"] == "applied"
    c.notify(run)
    await finish(c)
    item = c.page(cwd)["messages"][0]
    assert item["id"] == child["id"] and item["state"] == "review", item
    assert "recently_applied_files" in editors[1].prompts[0]
    assert "first.py" in editors[1].prompts[0] and "Trim first" in editors[1].prompts[0]
    assert "diff --git" not in editors[1].prompts[0]
    assert "strip" not in (root / "second.py").read_text()


async def test_policy_revocation_cancellation_and_restart(project, monkeypatch):
    cwd, d, root = project
    c = d.project_work
    go = asyncio.Event()

    async def hold(*args, **kwargs):
        await go.wait()
        return dict(assignments=[dict(task="Trim first")])

    monkeypatch.setattr(Factory, "plan", hold)
    row = c.send(cwd, message("Trim first"))
    c.send(cwd, message("Trim second"))
    await asyncio.sleep(0.05)
    assert Coordinator(d).page(cwd)["messages"][0]["state"] == "interrupted"
    await c.cancel(cwd, row["id"])
    d.save_prefs(dict(mode="readonly"))
    go.set()
    await finish(c)
    assert [v["state"] for v in c.page(cwd)["messages"]] == ["failed", "stopped"]
    assert not d.factory.history()


async def test_coordinator_serializes_overlapping_auto_writes(project, monkeypatch):
    cwd, d, root = project
    c = d.project_work
    policy = factory_review.save(
        d.afs, cwd, dict(revision="", automatic=True, approved=True, goals="Read labels")
    )
    condition = asyncio.Event()
    ready = []
    original = Factory._apply

    async def overlap(self, *args, **kwargs):
        ready.append(self)
        if len(ready) == 2:
            condition.set()
        await asyncio.wait_for(condition.wait(), 10)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(Factory, "_apply", overlap)

    def backend(model):
        answer = dict(
            correct="yes",
            goal="Labels",
            kpi="Readability",
            risk="low",
            effect="none",
            reason="Trim spaces.",
            check="Check labels.",
        )
        worker = Editor({"first.py": "def show(s): return s.strip()\n"})
        worker.router = ScriptedRouter([reply(json.dumps(answer))])
        worker.router.models = {"m": object()}
        return worker

    d.factory.backend = backend
    for i in range(2):
        c.send(
            cwd,
            message(
                f"Trim spaces for preview {i}",
                business_review=True,
                allow_routine=True,
                review_revision=policy["revision"],
            ),
        )
    await finish(c)
    results = c.page(cwd)["messages"]
    assert sorted(r["state"] for r in results) == ["applied", "review"], results
    run = d.factory.get(next(r["run"] for r in results if r["state"] == "review"))
    assert "Recheck" in run["impact"]["reason"] and not run.get("write_attempted")


async def test_active_request_is_pinned_across_old_pages(project, monkeypatch):
    cwd, d, root = project
    c = d.project_work
    event = asyncio.Event()

    async def hold(*args, **kwargs):
        await event.wait()

    monkeypatch.setattr(Factory, "plan", hold)
    first = c.send(cwd, message("Keep waiting"))
    await asyncio.sleep(0.02)
    try:
        for i in range(42):
            c.send(cwd, message("status"))
        page = c.page(cwd)
        assert page["more"]
        assert page["messages"][0]["id"] == first["id"]
        assert "1 running" in page["messages"][1]["note"]
    finally:
        await c.cancel(cwd, first["id"])
        await finish(c)
