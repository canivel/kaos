"""Real Ed25519 signatures, local release fixtures and the Desk API."""
import asyncio
import io
import json
import zipfile

import pytest

from kaos import _updates as boot
from kaos.ui import updates

pytest.importorskip("cryptography")
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402


@pytest.fixture
def signer(monkeypatch, tmp_path):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    monkeypatch.setattr(boot, "PUBLIC_KEY", key.public_key().public_bytes_raw())
    monkeypatch.setattr(boot, "RUNTIME", "runtime")
    monkeypatch.setattr(boot, "_trial", None)
    monkeypatch.setattr(boot, "_temp", None)
    monkeypatch.setattr(updates, "__version__", "3.5.0")
    monkeypatch.setattr(boot.sys, "dont_write_bytecode", True)

    def make(number="3.6.0", runtime="runtime", extra=None):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("_build.json", json.dumps({"version": number, "runtime": runtime}))
            for path in ["core.py", "cli/main.py", "ui/static/desk.html"]:
                z.writestr(path, "sample")
            if extra:
                z.writestr(extra, "outside")
        return key.sign(boot.DOMAIN + data.getvalue()) + data.getvalue()
    return make


def source(monkeypatch, blob, number="3.6.0", asset=True):
    calls = []

    async def fetch(url, limit):
        calls.append(url)
        if url == updates.LATEST:
            return json.dumps({"tag_name": "desktop-v" + number, "assets": [
                {"name": f"Kaos-{number}-runtime.kupdate", "state": "uploaded",
                 "size": len(blob)}] if asset else []}).encode()
        assert url == updates.DOWNLOAD + f"desktop-v{number}/Kaos-{number}-runtime.kupdate"
        return blob
    monkeypatch.setattr(updates, "fetch", fetch)
    return calls


@pytest.fixture
def manager(signer):
    from kaos.ui.desk import Desk
    return Desk(None).updates


def test_rejects_tamper_mismatched_version_wrong_runtime_and_unsafe_paths(signer):
    blob = signer()
    for bad in [blob[:-1], b"x" + blob, signer("3.7.0"), signer(runtime="new"),
                signer(extra="../escape.py"), signer(extra="cli/../../escape.py"),
                signer(extra="bad.pyd"), signer(extra="C:\\evil.py"), signer(extra="_updates.py")]:
        with pytest.raises(ValueError):
            boot.verify(bad, "3.6.0")


def test_version_order_and_releases():
    assert boot.version("3.10.0") > boot.version("3.9.9")
    for value in ["dev", "3.0", "../2.0.0", "4.0.0-rc1", None, "3.05.4"]:
        with pytest.raises(ValueError):
            boot.version(value)
    for bad in [{"draft": True}, {"prerelease": True}, {"tag_name": "v9.0.0"}]:
        with pytest.raises(ValueError):
            updates.release({"tag_name": "desktop-v9.0.0", **bad})


@pytest.mark.asyncio
async def test_stage_confirm_and_recover(signer, manager, monkeypatch):
    from pathlib import Path
    blob = signer()
    source(monkeypatch, blob)
    await manager.check("background", 0)
    assert manager.status()["phase"] == "ready"
    root = boot.directory()
    assert (root / "pending").read_bytes() == blob
    assert boot.activate("3.5.0", False, []) == "3.5.0"
    paths = []
    assert boot.activate("3.5.0", True, paths) == "3.6.0"
    assert (Path(paths[0]) / "core.py").read_text() == "sample"
    assert not (root / "active").exists()
    boot.confirm()
    assert boot.installed("active") == "3.6.0"
    assert boot.activate("3.5.0", False, []) == "3.6.0"
    boot.atomic(root / "pending", signer("3.5.1"))
    assert boot.activate("3.5.0", True, []) == "3.6.0"
    boot.atomic(root / "pending", signer("3.7.0"))
    assert boot.activate("3.5.0", True, []) == "3.7.0"
    # Simulate a process exit before the new UI calls confirm.
    monkeypatch.setattr(boot, "_trial", None)
    assert boot.activate("3.5.0", True, []) == "3.6.0"
    calls = source(monkeypatch, signer("3.7.0"), "3.7.0")
    await manager.check("background", 0)
    assert manager.status()["phase"] == "reverted" and len(calls) == 1
    assert boot.activate("4.0.0", True, []) == "4.0.0"


@pytest.mark.asyncio
async def test_bad_signature_never_staged(signer, manager, monkeypatch):
    source(monkeypatch, signer()[:-1])
    await manager.check("background", 0)
    assert manager.status()["phase"] == "error"
    assert not (boot.directory() / "pending").exists()


@pytest.mark.asyncio
async def test_manual_off_badge_and_cancel(signer, manager, monkeypatch):
    assert manager.status()["automatic"]
    manager.configure(False)
    calls = source(monkeypatch, signer())
    await manager.check("background", manager.generation)
    assert manager.status()["phase"] == "available" and calls == [updates.LATEST]
    await manager.check("install", manager.generation)
    assert boot.installed("pending") == "3.6.0"
    manager.configure(False)
    assert not (boot.directory() / "pending").exists()
    old = manager.generation
    manager.configure(False)
    await manager.check("install", old)
    assert not (boot.directory() / "pending").exists()


@pytest.mark.asyncio
async def test_fallback_and_no_downgrade(signer, manager, monkeypatch):
    for v, expected in [("3.4.3", "current"), ("3.5.0", "current"), ("4.0.0", "installer")]:
        calls = source(monkeypatch, signer(), number=v, asset=False)
        await manager.check("background", 0)
        assert manager.status()["phase"] == expected and len(calls) == 1


@pytest.mark.asyncio
async def test_cancel_running_download(signer, manager, monkeypatch):
    source(monkeypatch, signer())
    fetch = updates.fetch
    started = asyncio.Event()
    resume = asyncio.Event()

    async def wait(url, limit):
        if url != updates.LATEST:
            started.set()
            await resume.wait()
        return await fetch(url, limit)
    monkeypatch.setattr(updates, "fetch", wait)
    manager.start("background")
    await asyncio.wait_for(started.wait(), 3)
    job = manager.job
    manager.start("check")
    assert manager.job is job
    manager.configure(False)
    resume.set()
    await job
    assert not (boot.directory() / "pending").exists()


def test_update_endpoint_is_local_and_preferences_persist(signer):
    from starlette.testclient import TestClient
    from kaos import Kaos
    from kaos.ui.desk import Desk, create_app
    db = Kaos(":memory:")
    try:
        with TestClient(create_app(Desk(db, token="test"))) as client:
            url = "/api/desk/updates"
            assert client.get(url).status_code == 403
            client.headers["X-Kaos-Token"] = "test"
            assert client.get(url).json()["automatic"]
            assert client.post(url, json={"action": "install-file"}).status_code == 400
            pref = "/api/desk/prefs"
            assert client.post(pref, json={"auto_update": "false"}).status_code == 400
            assert not client.post(pref, json={"auto_update": False}).json()["auto_update"]
            assert not Desk(db).prefs()["auto_update"]
    finally:
        db.close()


def test_nested_app_lifespans_own_their_update_timers(signer):
    from starlette.testclient import TestClient
    from kaos.ui.desk import Desk, create_app
    desk = Desk(None, token="test")
    with TestClient(create_app(desk), headers={"X-Kaos-Token": "test"}) as first:
        with TestClient(create_app(desk)) as second:
            assert second.get("/api/desk/updates").status_code == 403
        assert first.get("/api/desk/updates").status_code == 200


def test_native_restart_returns_to_the_draft_and_activates_the_signed_package(signer, monkeypatch):
    from types import SimpleNamespace

    from starlette.testclient import TestClient

    from kaos import Kaos
    from kaos.ui import restart
    from kaos.ui.desk import Desk, create_app

    db = Kaos(":memory:")
    desk = Desk(db, token="test")
    closed = []
    record = dict(conversation="c123", first="unused", input="draft ✨", cwd="/project",
                  panel=True, tab="learning", scroll=107, build="run-22")
    request = dict(action="restart", version="3.6.0", view={**record, "command": "ignored"})
    url = "/api/desk/updates"
    try:
        with TestClient(create_app(desk)) as client:
            assert client.post(url, json=request).status_code == 403
            client.headers["X-Kaos-Token"] = "test"
            desk.updates.state.update(phase="ready", latest="3.6.0")
            monkeypatch.setattr(boot.sys, "_kaos_desk_launch", True, raising=False)
            assert client.post(url, json=request).status_code == 409  # web browser
            desk.window = SimpleNamespace(destroy=lambda: closed.append(True))
            boot.atomic(boot.directory() / "pending", b"corrupt")
            assert client.post(url, json=request).status_code == 409
            boot.atomic(boot.directory() / "pending", signer())
            assert client.post(url, json=dict(request, version="3.7.0")).status_code == 409
            desk.factory.planning = True
            assert client.post(url, json=request).status_code == 409
            desk.factory.planning = False
            desk.preview.rid = "preview"
            assert client.post(url, json=request).status_code == 409
            desk.preview.rid = None
            desk.conversations["c123"] = SimpleNamespace(closed=False, busy=True)
            try:
                assert client.post(url, json=request).status_code == 409
            finally:
                desk.conversations.clear()
            assert not closed
            assert client.post(url, json=request).json() == {"restarting": True}
            assert client.post(url, json=request).status_code == 409
            assert closed == [True]
        token = desk.updates.restart
        assert boot.activate("3.5.0", True, []) == "3.6.0"
        other = Desk(db, token="new")
        monkeypatch.setenv("KAOS_DESK_RESUME", token)
        other.updates.resume = restart.receive()
        monkeypatch.setenv("KAOS_DESK_RESUME", token)
        assert restart.receive() is None
        with TestClient(create_app(other)) as client:
            client.headers["X-Kaos-Token"] = "new"
            assert "resume" not in client.get(url).json()
            assert client.post(url, json={"action": "confirm"}).json()["resume"] == record
            assert client.post(url, json={"action": "confirm"}).json()["resume"] is None
            assert boot.installed("active") == "3.6.0"
    finally:
        db.close()


def test_restart_runs_only_the_current_native_app(monkeypatch):
    import sys
    from kaos.ui import restart
    commands = []
    monkeypatch.setattr(restart.subprocess, "Popen", lambda args, **kw: commands.append((args, kw)))
    restart.launch("token", "/tmp/project db", {"_path": "custom.yml"})
    args, kw = commands[0]
    assert args == [sys.executable, "app", "--db", "/tmp/project db", "--config-file", "custom.yml"]
    assert kw["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert kw["env"]["KAOS_DESK_RESUME"] == "token"
    for data in (None, {"build":"../x"}, {"conversation":"/"}, {"input":"x" * 550000}):
        with pytest.raises(ValueError):
            restart.view(data)
