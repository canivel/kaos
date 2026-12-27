"""Simple mode plans once and uses the approved Factory path for execution."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from kaos import Kaos
from kaos.harness import factory_patterns, factory_simple


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "repo"
    root.mkdir()
    db = Kaos(str(tmp_path / "db"))
    fake = SimpleNamespace(
        afs=db,
        config={},
        plan=AsyncMock(
            return_value={
                "assignments": [
                    {
                        "task": "Build a card",
                        "model": "unknown",
                        "fallback": "stale",
                        "acceptance": "stale",
                        "approved": True,
                    },
                    {"task": "Add icons"},
                ],
                "verify": "stale",
            }
        ),
        start=Mock(return_value={"id": "build"}),
    )
    try:
        yield fake, root
    finally:
        db.close()


@pytest.mark.asyncio
async def test_simple_adapts_pattern_and_uses_project_commands(service):
    f, root = service
    (root / "smoke.py").touch()
    (root / "acceptance.py").touch()
    factory_patterns.save(
        f.afs,
        "Cards",
        [dict(task="Design a {{goal}}", acceptance="private")],
        ["card"],
        approved=True,
    )
    assert await factory_simple.start(
        f, str(root), "Profile card", "local", "auto", "20 calls", approved=True
    ) == {"id": "build"}
    assert f.plan.await_args.args[1] == "Profile card"
    assert f.plan.await_args.kwargs["acceptance"] == "python acceptance.py"
    prompt = f.plan.await_args.kwargs["_guidance"]
    assert "Design a" in prompt and "private" not in prompt
    assert f.start.call_args.args == (
        str(root.resolve()),
        "Profile card",
        [
            dict(task="Build a card", model="local", after=[]),
            dict(task="Add icons", model="local", after=[]),
        ],
        "python smoke.py",
        "auto",
        "20 calls",
    )
    assert f.start.call_args.kwargs["_delivery"]["ready"]
    assert f.start.call_args.kwargs == dict(
        _delivery=f.start.call_args.kwargs["_delivery"],
        acceptance="python acceptance.py",
        _simple=dict(pattern="Cards", generated_test=False),
    )


@pytest.mark.asyncio
async def test_simple_empty_folder_generates_test_after_all_workers(service, monkeypatch):
    f, root = service
    monkeypatch.setattr(factory_simple.factory_environment, "runner_available", lambda x: x == "node")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: root))
    await factory_simple.start(f, "", "Project", "one", "off", approved=True)
    path, _, jobs, cmd, *_ = f.start.call_args.args
    assert Path(path).parent == root.resolve() / "Kaos Projects"
    assert jobs[-1]["after"] == [1] and cmd == "node kaos-smoke.cjs"
    assert f.start.call_args.kwargs["_simple"]["smoke_file"] == "kaos-smoke.cjs"
    assert f.start.call_args.kwargs["_simple"]["generated_test"]
    assert not f.start.call_args.kwargs["acceptance"]


@pytest.mark.asyncio
async def test_simple_refuses_disabled_checks_or_missing_permission(service, monkeypatch):
    f, root = service
    for approval in (1, None, False, "yes"):
        with pytest.raises(ValueError):
            await factory_simple.start(f, str(root), "Project", "one", "off", approved=approval)
    monkeypatch.setattr(
        factory_simple.verification_plan,
        "suggestion",
        lambda *args: dict(verify="", reason="Project verification is disabled"),
    )
    with pytest.raises(ValueError, match="disabled"):
        await factory_simple.start(f, str(root), "Project", "one", "off", approved=True)
    f.plan.assert_not_called()
    f.start.assert_not_called()


@pytest.mark.asyncio
async def test_simple_changed_checks_or_planner_failure_never_start(service):
    f, root = service
    (root / "smoke.py").touch()

    def change(*args, _verify):
        assert _verify == "python smoke.py"
        (root / "acceptance.py").touch()
        return {"assignments": [dict(task="One")]}

    f.plan.side_effect = change
    with pytest.raises(ValueError, match="changed"):
        await factory_simple.start(f, str(root), "App", "one", "off", approved=True)
    f.plan.side_effect = ValueError("Planning timed out")
    with pytest.raises(ValueError, match="timed out"):
        await factory_simple.start(f, str(root), "App", "one", "off", approved=True)
    f.start.assert_not_called()


@pytest.mark.asyncio
async def test_simple_api_permission_and_model(service, monkeypatch):
    httpx = pytest.importorskip("httpx")
    pytest.importorskip("starlette")
    from kaos.ui.desk import Desk, create_app

    f, root = service
    desk = Desk(f.afs, config={"models": {"b": {}}}, token="test")
    desk.save_prefs(dict(mode="ask", model="b"))
    launch = AsyncMock(return_value=dict(id="started"))
    monkeypatch.setattr(factory_simple, "start", launch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(desk)),
        base_url="http://127.0.0.1",
        headers={"X-Kaos-Token": "test"},
    ) as client:
        req = dict(
            action="simple",
            goal="Build a calculator",
            cwd=str(root),
            id="request",
            model="unknown",
            verify="ignore",
        )
        path = "/api/desk/factory"
        assert (await client.post(path, json=req)).status_code >= 400
        launch.assert_not_called()
        response = await client.post(path, json=dict(req, approved=True))
        assert response.json() == {"id": "started"}
        assert launch.await_args.args[3] == "b" and launch.await_args.kwargs == dict(approved=True)
        assert desk.plan_request is None


async def test_preview_requires_build_and_approval(service, monkeypatch):
    httpx = pytest.importorskip("httpx")
    pytest.importorskip("starlette")
    from kaos.ui.desk import Desk, create_app

    factory, root = service
    desk = Desk(factory.afs, config={"models": {"b": {}}}, token="test")
    desk.save_prefs(dict(mode="ask"))
    launch = AsyncMock()
    monkeypatch.setattr(desk.preview, "launch", launch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(desk)),
        base_url="http://127.0.0.1",
        headers={"X-Kaos-Token": "test"},
    ) as client:
        path = "/api/desk/factory"
        data = dict(action="preview_start", id="missing", cwd=str(root), runtime="static")
        assert (await client.post(path, json=data)).status_code == 400
        assert (await client.post(path, json=dict(data, approved=True))).status_code == 400
        assert (await client.post(path, json=dict(data, action="preview_status"))).json() == {
            "url": None
        }
        launch.assert_not_called()


@pytest.mark.asyncio
async def test_missing_runtime_stops_before_spending_or_creating_folder(service, monkeypatch):
    from kaos.harness import factory_environment as env

    factory, root = service
    monkeypatch.setattr(env, "tools", lambda kind, probe: ["Install Xcode."])
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: root))
    with pytest.raises(ValueError, match="Xcode"):
        await factory_simple.start(
            factory, "", "Build an iOS app", "one", "off", approved=True, preview_required=True
        )
    assert not (root / "Kaos Projects").exists()
    factory.plan.assert_not_called()
    factory.start.assert_not_called()


def test_smoke_waits_for_all_outputs_even_if_owner_comes_first():
    jobs = [dict(after=[3]), dict(after=[]), dict(after=[])]
    assert factory_simple._order_smoke(jobs) == 2
    assert jobs[1]["after"] == [1]


@pytest.mark.asyncio
async def test_unusable_split_reports_single_worker_fallback(service):
    f, root = service
    (root / "smoke.py").touch()
    f.plan.side_effect = ValueError("The planner could not separate the work.")
    await factory_simple.start(f, str(root), "Improve the map", "local", "auto", approved=True)
    jobs = f.start.call_args.args[2]
    assert len(jobs) == 1 and jobs[0]["model"] == "local"
    assert not {"role", "procedure", "outputs", "evolution"}.intersection(jobs[0])
    assert f.start.call_args.kwargs["_simple"]["single_worker_fallback"] is True
