import asyncio
import json

import httpx
import pytest

from benchmarks.factory.review_client import Device
from kaos.harness.factory import Factory
from kaos.harness.companion import Host, AUDIT
from tests.test_factory import Editor, FIX
from tests.test_factory38 import project, sandbox  # noqa: F401
from tests.test_factory39 import plan


def pair(host, role):
    signer = Device()
    invitation = host.invite(role)
    client = host.redeem(invitation, "Tablet", signer.public)
    with pytest.raises(ValueError):
        host.redeem(invitation, "Copy", signer.public)
    device = client["device"]

    def call(**args):
        return host.handle(*signer.sign(dict(device=device, **args)))

    assert call()["state"] == "pending"
    host.manage("confirm", device)
    return device, call


@sandbox
async def test_view_review_expiry_and_revoke(project):  # noqa: F811
    root, db = project
    service = Factory(db, lambda _: Editor(FIX))
    run = service.start(**plan(root), mode="auto")
    await service.wait(run["id"])
    assert run["state"] == "review"
    now = [100]
    host = Host(service, run["id"], lambda: now[0])
    _, view = pair(host, "observe")
    assert "patch" not in view() and str(root) not in json.dumps(view())
    with pytest.raises(ValueError):
        view(ticket=view()["ticket"], action="endorse")
    device, review = pair(host, "review")
    snap = review()
    assert snap["verified"] and snap["patch"] == run["patch"]
    now[0] += 31
    with pytest.raises(ValueError):
        review(ticket=snap["ticket"], action="endorse")
    ticket = review()["ticket"]
    assert review(ticket=ticket, action="endorse") == dict(accepted="endorse")
    assert not (root / "test_resume.py").exists()
    with pytest.raises(ValueError):
        review(ticket=ticket, action="endorse")
    assert any(p["endorsed"] for p in host.summary()["devices"])
    service._save(run, patch=run["patch"]+"\n")
    assert not any(p["endorsed"] for p in host.summary()["devices"])
    service._save(run, gates=[dict(worker=0,passed=False)])
    assert not review()["verified"] and "patch" not in review()
    host.manage("revoke", device)
    with pytest.raises(ValueError):
        review()
    invite = host.invite("observe")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=host.app()), base_url="http://127.0.0.1"
    ) as client:
        headers = {"Authorization": "Bearer " + invite}
        payload = dict(action="pair", name="Android", public=Device().public)
        blocked = await client.post(
            "/v1/build", headers=dict(headers, Origin="https://example.org"), json=payload
        )
        assert blocked.status_code == 403
        accepted = await client.post("/v1/build", headers=headers, json=payload)
        assert accepted.status_code == 200
        assert (await client.post("/v1/build", headers=headers, json=payload)).status_code == 403
        audit = str(
            db.conn.execute("SELECT payload FROM events WHERE event_type=?", (AUDIT,)).fetchall()
        )
        assert (
            invite not in audit
            and payload["public"] not in audit
            and "secret" not in accepted.json()
        )
    now[0] += 4000
    with pytest.raises(ValueError):
        view()


@sandbox
async def test_handoff_and_cancel_active_worker(project):  # noqa: F811
    root, db = project
    began = asyncio.Event()

    class Wait(Editor):
        async def prompt(self, text):
            began.set()
            await asyncio.sleep(30)

    service = Factory(db, lambda _: Wait())
    run = service.start(**plan(root), mode="auto")
    await asyncio.wait_for(began.wait(), 10)
    host = Host(Factory(db, None), run["id"])
    a, first = pair(host, "control")
    b, second = pair(host, "control")
    assert first()["actions"] == []
    host.manage("handoff", a)
    old = first()["ticket"]
    host.manage("handoff", b)
    with pytest.raises(ValueError):
        first(action="cancel", ticket=old)
    assert second(action="cancel", ticket=second()["ticket"])["accepted"] == "cancel"
    await asyncio.wait_for(service.wait(run["id"]), 10)
    assert run["state"] == "stopped"
    host.disconnect()
    with pytest.raises(ValueError):
        second()


@sandbox
async def test_discussion_visibility_and_audit(project):  # noqa: F811
    root, db = project
    f = Factory(db, lambda _: Editor(FIX))
    run = f.start(**plan(root), mode="auto")
    await f.wait(run["id"])
    host = Host(f, run["id"])
    _, observe = pair(host, "observe")
    _, review = pair(host, "review")
    device, control = pair(host, "control")
    ticket = control()["ticket"]
    control(action="note", ticket=ticket, text="Recheck duplicate acknowledgement")
    assert review()["notes"][0]["author"] == device
    assert "notes" not in observe()
    with pytest.raises(ValueError):
        control(action="note", ticket=ticket, text="Replay")
    with pytest.raises(ValueError):
        observe(action="note", ticket=observe()["ticket"], text="Unauthorized")
    audit = str(
        db.conn.execute("SELECT payload FROM events WHERE event_type=?", (AUDIT,)).fetchall()
    )
    assert "Recheck duplicate" not in audit
    host.disconnect()
    assert not host.notes


def test_trusted_link_uses_only_companion_port():
    from kaos.harness.companion_link import arguments

    args = arguments("dev@work.example", 48739)
    assert args[-3:] == ["-L", "127.0.0.1:48731:127.0.0.1:48739", "dev@work.example"]
    assert "StrictHostKeyChecking=yes" in args and "BatchMode=yes" in args
    for destination in ("-t", "a\ncommand", "user@-bad", "http://work", "user@host:45"):
        with pytest.raises(ValueError):
            arguments(destination, 48731)


def test_frames_need_explicit_consent_and_match_reviewed_state(project):  # noqa: F811
    from types import SimpleNamespace

    _, db = project
    rid = db.spawn("test")
    step = dict(image="/9j/aaaa", target="private-selector")
    case = dict(passed=True, steps=[step])
    run = dict(
        id=rid,
        scope="sample",
        state="review",
        updated=1,
        workers=[],
        exit=0,
        patch="diff",
        files=["file"],
        browser=[dict(before=case, after=case)],
        tree="abc",
    )
    host = Host(SimpleNamespace(afs=db, get=lambda i: run), rid)
    for role in ["observe", "review", "control"]:
        _, call = pair(host, role)
        assert "frames" not in call()
    _, inspect = pair(host, "evidence")
    response = inspect()
    assert [f["stage"] for f in response["frames"]] == ["before", "after"]
    assert "private-selector" not in json.dumps(response)
    step["image"] = "/9j/bbbb"
    with pytest.raises(ValueError):
        inspect(ticket=response["ticket"], action="endorse")
    step["image"] = "file:///tmp/anything"
    assert inspect()["frames"] == []
    run["state"] = "failed"
    assert "frames" not in inspect()


def test_scope_generation_deadlines_and_one_live_code(project):  # noqa: F811
    from types import SimpleNamespace

    _, db = project
    rid = db.spawn("test")
    state = dict(
        id=rid,
        scope="example",
        generation="new",
        state="building",
        workers=[],
        updated=0,
        usage={"calls": 1, "private": 3},
    )
    now = [100]
    host = Host(SimpleNamespace(afs=db, get=lambda _: state), rid, lambda: now[0])
    old = host.invite()
    current = host.invite()
    with pytest.raises(ValueError):
        host.redeem(old, "Phone", Device().public)
    now[0] += 120
    with pytest.raises(ValueError):
        host.redeem(current, "Phone", Device().public)
    pending = host.redeem(host.invite(), "Tablet", Device().public)
    now[0] += 120
    with pytest.raises(ValueError):
        host.manage("confirm", pending["device"])
    _, view = pair(host, "observe")
    assert view()["usage"] == {"calls": 1}
    with pytest.raises(ValueError):
        view(run_id="different")
    for field in ["scope", "generation", "id"]:
        old = state[field]
        state[field] = "different"
        with pytest.raises(ValueError):
            view()
        state[field] = old
        with pytest.raises(ValueError):
            view()
        host = Host(SimpleNamespace(afs=db, get=lambda _: state), rid, lambda: now[0])
        _, view = pair(host, "observe")
    device, control = pair(host, "control")
    host.manage("handoff", device)
    ticket = control()["ticket"]
    state["updated"] += 1
    with pytest.raises(ValueError):
        control(action="pause", ticket=ticket)
    assert not db.get_state_or(rid, "factory.pause.v1")
    control(action="pause", ticket=control()["ticket"])
    assert db.get_state_or(rid, "factory.pause.v1") == "new"
    view(action="leave")
    with pytest.raises(ValueError):
        view()
    now[0] += 3600
    with pytest.raises(ValueError):
        control()


async def test_listener_and_scoped_audit(project):  # noqa: F811
    from kaos.harness.companion import Review
    from kaos.harness.factory import KEY
    from kaos.harness.mcp_tools import dispatch
    from kaos.harness.workspace import scope_key
    from kaos.cli.factory import factory
    from click.testing import CliRunner

    root, db = project
    rid = db.spawn("test")
    state = dict(
        id=rid,
        scope=scope_key(str(root)),
        generation="a",
        workers=[],
        state="failed",
        updated=12,
        usage={},
        candidates=[],
        patch="private",
        goal="secret",
    )
    db.set_state(rid, KEY, state)
    panel = Review(Factory(db, None))
    with pytest.raises(ValueError):
        await panel.command(rid, dict(change="invite"))
    invite = await panel.command(rid, dict(change="invite", approved=True))
    try:
        assert (await panel.command("different", {}))["other"] == rid
        url = "http://127.0.0.1:" + str(invite["port"])
        async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
            assert (await c.get("/desk")).status_code == 404
            page = await c.get("/")
            assert page.status_code == 200 and "nonce-" in page.headers["content-security-policy"]
            headers = {"Authorization": "Bearer " + invite["invite"]}
            signer = Device()
            data = {"action": "pair", "name": "Reviewer", "public": signer.public}
            for bad in ({"Host": "invalid.local"}, {"Origin": "null"}, {"Origin": url + "2"}):
                assert (
                    await c.post("/v1/build", headers={**headers, **bad}, json=data)
                ).status_code == 403
            peer = (await c.post("/v1/build", headers=headers, json=data)).json()
            payload = {"device": peer["device"]}

            async def status(**kw):
                return await signer.send(c, {**payload, **kw}, url)

            assert (await status()).json()["state"] == "pending"
            await panel.command(rid, dict(change="confirm", approved=True, **payload))
            result = await status()
            assert result.headers["cache-control"] == "no-store"
            assert result.json()["state"] == "failed" and result.json()["role"] == "observe"
            assert "private" not in result.text and "secret" not in result.text
            assert (await status(action="apply")).status_code == 403
            await panel.command(rid, dict(change="revoke", approved=True, **payload))
            assert (await status()).status_code == 403
        args = dict(cwd=str(root), run_id=rid, remote_audit=True)
        actions = json.loads(dispatch(db, "harness_factory_show", args))["remote_audit"]
        assert [a["action"] for a in actions] == ["revoke", "confirm", "requested_observe"]
        assert all(set(a) == {"action", "at"} for a in actions)
        with pytest.raises(ValueError):
            dispatch(db, "harness_factory_show", dict(args, cwd=str(root.parent)))
        path = db.conn.execute("PRAGMA database_list").fetchone()[2]
        audit = CliRunner().invoke(factory, ["--db", path, "audit", rid])
        assert audit.exit_code == 0 and json.loads(audit.output) == actions
    finally:
        await panel.close()
    assert panel.host is None


async def test_desk_authentication_and_shutdown(project):  # noqa: F811
    from kaos.harness.factory import KEY
    from kaos.ui.desk import Desk, create_app

    _, db = project
    rid = db.spawn("desk")
    db.set_state(
        rid,
        KEY,
        dict(id=rid, generation="one", state="failed", scope="local", workers=[], updated=0),
    )
    desk = Desk(db, {}, token="test")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(desk)), base_url="http://127.0.0.1"
    ) as client:
        path = "/api/desk/factory"
        args = dict(action="remote_review", change="invite", id=rid, approved=True)
        assert (await client.post(path, json=args)).status_code == 403
        client.headers["X-Kaos-Token"] = "test"
        assert (await client.post(path, json=dict(args, approved=False))).status_code == 400
        assert (await client.post(path, json=dict(args, role="apply"))).status_code == 400
        assert desk.review.host is None
        offer = (await client.post(path, json=args)).raise_for_status().json()
        assert offer["inviting"] and len(offer["invite"]) == 43
        assert "invite" not in (await client.post(path, json=dict(args, change="status"))).json()
        await desk.shutdown()
        assert desk.review.host is None
        assert (await client.post(path, json=args)).status_code == 400


@pytest.fixture
def running(project):  # noqa: F811
    import os

    _, db = project
    service = Factory(db, None)
    run = dict(
        id=db.spawn("fixture"),
        scope="example",
        generation="gen",
        pid=os.getpid(),
        state="building",
        workers=[dict(number=1, state="running", attempts=[], task="private")],
        goal="private",
    )
    service._save(run)
    return service, run


def test_proof_binds_device_and_body_with_no_reuse(running):
    service, run = running
    host = Host(service, run["id"])
    signer = Device()
    invite = host.invite()
    with pytest.raises(ValueError):
        host.redeem(invite, "Unknown", "04" + "00" * 64)
    client = host.redeem(invite, "Phone", signer.public)
    assert set(client) == {"device", "role"}
    data = {"device": client["device"]}
    host.manage("confirm", data["device"])
    packet = signer.sign(data)
    assert host.handle(*packet)["state"] == "building"
    with pytest.raises(ValueError):
        host.handle(*packet)
    wrong = Device()
    wrong.sequence = signer.sequence
    with pytest.raises(ValueError):
        host.handle(*wrong.sign(data))
    sig, body = signer.sign(dict(data, action="status"))
    with pytest.raises(ValueError):
        host.handle(sig, body.replace(b"status", b"leave"))
    assert host.handle(sig, body)["role"] == "observe"
    third = signer.sign(data)
    fourth = signer.sign(data)
    assert host.handle(*fourth)["role"] == "observe"
    with pytest.raises(ValueError):
        host.handle(*third)
    audit = json.dumps(service.afs.events.get_events(run["id"], event_type=AUDIT))
    assert invite not in audit and signer.public not in audit and sig not in audit
    host.disconnect()
    replacement = Host(service, run["id"])
    with pytest.raises(ValueError):
        replacement.handle(*signer.sign(data))


def test_missed_changes_are_ordered_scoped_and_bounded(running):
    service, run = running
    host = Host(service, run["id"])
    service.on_progress = host.capture
    _, read = pair(host, "observe")
    start = read()["timeline"]
    assert not start["events"]
    service._save(run)
    service._save(dict(run, id=service.afs.spawn("other"), state="other"))
    host.capture(dict(run, generation="other", state="other"))
    host.capture(dict(run, scope="other", state="other"))
    assert read(after=start["cursor"])["timeline"] == start
    run["workers"][0]["state"] = "finished"
    service._save(run)
    service._save(run, state="verifying")
    service._save(run, gates=[dict(worker=1, passed=True, output="private")])
    _, late = pair(host, "observe")
    service._save(run, state="review", exit=0, files=["private"], patch="private")
    events = read(after=start["cursor"])["timeline"]
    assert [e["state"] for e in events["events"]] == [
        "building",
        "verifying",
        "verifying",
        "review",
    ]
    assert [e["cursor"] for e in events["events"]] == list(
        range(start["cursor"] + 1, events["cursor"] + 1)
    )
    assert "private" not in json.dumps(events)
    assert not read(after=events["cursor"])["timeline"]["events"]
    assert late(after=0)["timeline"]["events"] == events["events"][-1:]
    for invalid in (-1, True, 99, "0", None):
        with pytest.raises(ValueError):
            read(after=invalid)
    for n in range(132):
        service._save(run, pausing=bool((n + 1) % 2))
    latest = read(after=events["cursor"])["timeline"]
    assert latest["gap"] and len(latest["events"]) == 128
    assert not read(after=latest["cursor"])["timeline"]["gap"]
    host.disconnect()
    assert not host.progress.events


@pytest.mark.parametrize("change", ["identity", "store", "profile", "clock", "console"])
def test_host_account_change_invalidates_all_peers(running, change, monkeypatch):
    from kaos.harness import companion_identity
    from kaos import Kaos
    from types import SimpleNamespace

    service, run = running
    now = [100]
    session = ["first"]
    host = Host(service, run["id"], clock=lambda: now[0], session=lambda: session[0])
    _, viewer = pair(host, "observe")
    device, control = pair(host, "control")
    host.manage("handoff", device)
    ticket = control()["ticket"]
    original = service.afs
    other = Kaos(":memory:")
    try:
        if change == "identity":
            session[0] = "second"
        elif change == "store":
            service.afs = other
        elif change == "profile":
            monkeypatch.setenv("KAOS_HOME", "other-profile")
        elif change == "console":
            monkeypatch.setattr(companion_identity, "sys", SimpleNamespace(platform="darwin"))
            monkeypatch.setattr(
                companion_identity,
                "Path",
                lambda _: SimpleNamespace(stat=lambda: SimpleNamespace(st_uid=-1)),
            )
        else:
            now[0] -= 1
        with pytest.raises(ValueError):
            control(ticket=ticket, action="cancel")
        assert not host.connected and not host.devices and not host.controller
        assert not original.get_state_or(run["id"], "factory.stop.v1")
        assert not other.events.get_events(run["id"])
        with pytest.raises(ValueError):
            viewer()
    finally:
        service.afs = original
        other.close()


def test_idle_resume_revocation_and_repairing(running):
    service, run = running
    now = [500]
    host = Host(service, run["id"], clock=lambda: now[0])
    old, controller = pair(host, "control")
    host.manage("handoff", old)
    first = controller()
    now[0] += 35
    with pytest.raises(ValueError):
        controller(ticket=first["ticket"], action="pause")
    recent = controller()
    now[0] += 90
    with pytest.raises(ValueError):
        controller(ticket=recent["ticket"], action="cancel")
    host.prune()
    assert not host.devices and host.controller is None
    assert not service.afs.get_state_or(run["id"], "factory.stop.v1")
    fresh, second = pair(host, "control")
    assert fresh != old and second()["actions"] == []
    with pytest.raises(ValueError):
        controller()
    for _ in range(44):
        now[0] += 80
        if now[0] >= host.started + 3600:
            break
        assert second()["role"] == "control"
    with pytest.raises(ValueError):
        second()
