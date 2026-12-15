import asyncio
import json

import httpx
import pytest

from kaos.harness.factory import Factory
from kaos.harness.companion import Host, AUDIT
from tests.test_factory import Editor, FIX
from tests.test_factory38 import project, sandbox  # noqa: F401
from tests.test_factory39 import plan


def pair(host, role):
    invitation = host.invite(role)
    client = host.redeem(invitation, "Tablet")
    with pytest.raises(ValueError):
        host.redeem(invitation, "Copy")
    device = client["device"]

    def call(**args):
        return host.handle(client["secret"], dict(device=device, **args))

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
    host.manage("revoke", device)
    with pytest.raises(ValueError):
        review()
    invite = host.invite("observe")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=host.app()), base_url="http://127.0.0.1"
    ) as client:
        headers = {"Authorization": "Bearer " + invite}
        payload = dict(action="pair", name="Android")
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
        assert invite not in audit and accepted.json()["secret"] not in audit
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
