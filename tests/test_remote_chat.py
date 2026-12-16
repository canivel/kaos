"""Exercise real Desk sessions with disposable local model responses."""

import asyncio
import json
import httpx
import pytest

from benchmarks.factory.review_client import Device
from kaos import Kaos
from kaos.harness.session import Backend, Event
from kaos.ui.desk import Desk, create_app
from kaos.ui.remote_chat import ChatHost, permission_card, timeline


class Demo(Backend):
    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        s = self.session
        s._emit(Event("text", dict(text="Checking ")))
        s._emit(Event("text", dict(text="the project.")))
        s._emit(Event("agent_status", dict(name="Builder", phase="editing")))
        allowed = False
        if "wait" in text.lower():
            await asyncio.sleep(30)
        elif "edit" in text.lower():
            s._emit(Event("tool_call", dict(id="1", kind="edit", input="HIDDEN")))
            allowed = await s.permissions.decide(
                "Edit greeting.txt",
                "edit",
                {"path": "greeting.txt", "content": "Welcome to Kaos\n"},
                tool="write_file",
            )
            if allowed:
                s.workspace.write_text("greeting.txt", "Welcome to Kaos\n")
            s._emit(Event("tool_update", dict(id="1", ok=allowed, output="HIDDEN")))
            s._emit(
                Event("text", dict(text="Saved greeting.txt." if allowed else "No files changed."))
            )
        else:
            s._emit(Event("text", dict(text=" Ready for the next change.")))
        s._turn_text.append("Saved greeting.txt." if allowed else "Ready.")
        return "end_turn"


def make_desk(base):
    root = base / "sample-project"
    root.mkdir()
    db = Kaos(str(base / "sessions.db"))
    desk = Desk(db, {})
    desk.backend_factory = lambda _: Demo()
    desk.save_prefs(
        dict(onboarded=True, auto_update=False, mode="ask", learning="off", agent="native")
    )
    desk._remember_folder(str(root))
    return desk, root


@pytest.fixture
async def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("KAOS_RELAY_GRANT", raising=False)
    desk, root = make_desk(tmp_path)
    try:
        chat = await desk.open(str(root))
        host = ChatHost(desk, chat)
        client = Device()
        device = host.redeem(host.invite("chat"), "Phone", client.public)["device"]

        async def send(action="status", **kw):
            sig, body = client.sign(dict(device=device, action=action, **kw))
            return await host.receive(sig, body)

        assert (await send()) == dict(state="pending", device=device)
        host.manage("confirm", device)
        yield desk, root, host, send, device
    finally:
        await desk.shutdown()
        desk.afs.close()


async def wait(send, state):
    async with asyncio.timeout(6):
        while True:
            result = await send()
            if result["state"] == state:
                return result
            await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_chat_new_permission_and_followup(setup):
    desk, root, host, send, dev = setup
    initial = await send()
    assert (await send(after=initial["ticket"]))["state"] == "unchanged"
    assert (await send("new", ticket=initial["ticket"], text="Edit the greeting"))[
        "accepted"
    ] == "new"
    assert (await send("new", ticket=initial["ticket"], text="Again"))["accepted"] == "stale"
    view = await wait(send, "permission")
    assert view["conversation"] != initial["conversation"] and len(view["tasks"]) == 2
    assert "HIDDEN" not in json.dumps(view)
    assert any(m["text"] == "Checking the project." for m in view["messages"])
    assert "greeting.txt" in view["permission"]["detail"]
    args = dict(text=view["permission"]["id"], ticket=view["ticket"])
    assert (await send("always", **args))["accepted"] == "stale"
    assert (await send("allow", **args))["accepted"] == "allow"
    assert (await send("deny", **args))["accepted"] == "stale"
    done = await wait(send, "ready")
    assert (root / "greeting.txt").read_text() == "Welcome to Kaos\n"
    assert "Saved greeting.txt." in str(done["messages"])
    assert (await send("send", ticket=done["ticket"], text="Another edit"))["accepted"] == "send"
    second = await wait(send, "permission")
    assert (await send("allow", ticket=second["ticket"], text=args["text"]))["accepted"] == "stale"
    assert (await send("deny", ticket=second["ticket"], text=second["permission"]["id"]))[
        "accepted"
    ] == "deny"
    result = await wait(send, "ready")
    assert "No files changed" in str(result["messages"])
    await send("switch", ticket=result["ticket"], text=initial["conversation"])
    assert (await send())["conversation"] == initial["conversation"]
    host.manage("revoke", dev)
    with pytest.raises(ValueError):
        await send()


@pytest.mark.asyncio
async def test_chat_desktop_wins_race_and_scope(setup):
    desk, root, host, send, dev = setup
    ticket = (await send())["ticket"]
    for text in ("", " /mode auto", "x" * 3300):
        assert (await send("send", ticket=ticket, text=text))["accepted"] == "stale"
    with pytest.raises(ValueError):
        await send("send", ticket=ticket, text="hi", cwd="/")
    await send("send", ticket=ticket, text="Edit the greeting")
    state = await wait(send, "permission")
    key = state["permission"]["id"]
    host.current().asks[key].set_result(False)
    assert (await send("allow", ticket=state["ticket"], text=key))["accepted"] == "stale"
    await wait(send, "ready")
    assert not (root / "greeting.txt").exists()
    host.current().session.permissions.mode = "auto"
    with pytest.raises(ValueError):
        await send()


@pytest.mark.asyncio
async def test_stop_and_local_api(setup):
    desk, root, host, send, dev = setup
    await send("send", ticket=(await send())["ticket"], text="Wait")
    await asyncio.sleep(0.05)
    snap = await wait(send, "working")
    host.current().emit("text", {"text": "Streaming while you tap Stop"})
    assert (await send("stop", ticket=snap["ticket"]))["accepted"] == "stop"
    await wait(send, "ready")
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1", transport=httpx.ASGITransport(app=create_app(desk))
    ) as c:
        path = "/api/desk/phone"
        assert (await c.post(path, json={})).status_code == 403
        c.headers["X-Kaos-Token"] = desk.token
        payload = dict(change="invite", id=host.rid)
        assert (await c.post(path, json=payload)).status_code == 400
        response = await c.post(path, json=dict(payload, approved=True))
        assert response.json()["invite"].startswith("k4.")
        assert "invite" not in (await c.post(path, json={})).json()
        assert (await c.post(path, json=dict(change="disconnect", approved=True))).json() == {}


def test_clip():
    assert not permission_card("a", dict(title="edit", preview="a" * 13000))["canAllow"]
    assert not permission_card("a", dict(title="run", kind="parallel run"))["canAllow"]
    assert not timeline([dict(type="thought", seq=1, data={"text": "private"})])


@pytest.mark.asyncio
async def test_stop_is_bound_to_the_turn_seen_on_the_phone(setup):
    desk, root, host, send, dev = setup
    conv = host.current()
    desk.prompt(conv, "Wait")
    await asyncio.sleep(0.05)
    old = await wait(send, "working")
    conv.task.cancel()
    await asyncio.gather(conv.task, return_exceptions=True)
    desk.prompt(conv, "Wait again")
    await asyncio.sleep(0.05)
    assert (await send("stop", ticket=old["ticket"]))["accepted"] == "stale"
    assert conv.busy
    latest = await wait(send, "working")
    assert (await send("stop", ticket=latest["ticket"]))["accepted"] == "stop"
    await wait(send, "ready")
