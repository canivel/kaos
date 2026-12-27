"""Exercise the actual loopback webhooks with synthetic provider events and a disposable Desk."""

import asyncio
import time

import httpx
import pytest

from benchmarks.factory.review_client import Device
from kaos.harness.message_report import report
from kaos.ui import chat_channels
from tests.test_message_inbox import packet
from tests.test_remote_chat import make_desk, wait

pytestmark = pytest.mark.asyncio


def config(provider):
    _, app, key, _, _ = packet(provider, "status", int(time.time()))
    return dict(
        provider=provider,
        app=app,
        sender="team:23" if provider == "slack" else "23",
        channel="23",
        secret=key.hex() if provider == "discord" else key.decode(),
        verify="local-test-only-verification",
    )


@pytest.fixture
async def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("KAOS_RELAY_GRANT", raising=False)
    desk, root = make_desk(tmp_path)
    try:
        conv = await desk.open(str(root))
        async with httpx.AsyncClient(trust_env=False, timeout=5) as client:

            async def link(name, **extra):
                result = await desk.phone.command(
                    dict(change="link", id=conv.id, approved=True, **config(name), **extra)
                )
                assert config(name)["secret"] not in str(result)
                port = next(c["port"] for c in result["channels"] if c["provider"] == name)
                start = int(time.time())

                async def post(text, n=1, *, invalid=False, **kw):
                    _, _, _, headers, body = packet(name, text, start + n, number=n, **kw)
                    if invalid:
                        headers = {}
                    result = await client.post(
                        f"http://127.0.0.1:{port}/webhook",
                        content=body,
                        headers={**headers, "content-type": "application/json"},
                    )
                    return result.status_code

                return post

            yield desk, root, conv, link
    finally:
        await desk.shutdown()
        desk.afs.close()


def pair(host):
    client = Device()
    device = host.redeem(host.invite("chat"), "Phone", client.public)["device"]

    async def send(action="status", **kwargs):
        sig, body = client.sign(dict(device=device, action=action, **kwargs))
        return await host.receive(sig, body)

    return device, send


@pytest.mark.parametrize("name", ["slack", "discord", "telegram", "whatsapp"])
async def test_private_message_requires_both_reviews(project, name):
    desk, root, conv, link = project
    post = await link(name)
    host = desk.phone.host
    device, send = pair(host)
    for text, kw in [
        ("start Edit the greeting", dict(invalid=True)),
        ("start Edit the greeting", dict(user="24")),
        ("start Edit the greeting", dict(edit=True)),
        ("update /mode auto", {}),
        ("allow", {}),
        ("stop", {}),
        ("start " + "a" * 3201, {}),
    ]:
        assert await post(text, **kw) in (401, 403)
    assert not host.proposals()
    for _ in range(2):
        assert await post("start Edit the greeting") == 200
    assert await post("start Surprise", 2) == 403
    assert report(root)[0]["review"]["count"] == 1
    assert "incoming" not in await send()
    host.manage("confirm", device)
    current = await send()
    item = current["incoming"]
    assert item["provider"] == name and item["text"] == "Edit the greeting"
    assert len(host.chats) == 1 and not conv.busy
    args = dict(text=item["id"], ticket=current["ticket"])
    assert (await send("accept_message", **args))["accepted"] == "accept_message"
    assert (await send("accept_message", **args))["accepted"] == "stale"
    view = await wait(send, "permission")
    assert len(host.chats) == 2 and not (root / "greeting.txt").exists()
    assert await post("start Edit the greeting") == 200
    assert not host.proposals()
    assert (await send("deny", ticket=view["ticket"], text=view["permission"]["id"]))[
        "accepted"
    ] == "deny"
    await wait(send, "ready")
    assert not (root / "greeting.txt").exists()
    assert await post("update Follow up", 3) == 200
    state = await send()
    assert (await send("decline_message", ticket=state["ticket"], text=state["incoming"]["id"]))[
        "accepted"
    ] == "decline_message"
    assert not host.proposals() and not host.current().busy
    assert "Follow up" not in str((await send())["messages"])
    await desk.phone.command(dict(change="unlink", provider=name, approved=True))
    assert report(root) == [] and (await send())["state"] == "ready"
    with pytest.raises(httpx.ConnectError):
        await post("status", 4)


async def test_desktop_expiry_races_stops_and_unlink(project):
    desk, root, conv, link = project
    slack = await link("slack")
    telegram = await link("telegram")
    host = desk.phone.host

    async def accept(item):
        return await desk.phone.command(
            dict(change="accept_message", ticket=item["id"], approved=True)
        )

    assert await slack("update Old message") == 200
    old = host.proposals()[0]
    channel = host.channels["slack"]
    clock = channel.inbox.clock
    channel.inbox.clock = lambda: old["expires"]
    with pytest.raises(ValueError):
        await accept(old)
    channel.inbox.clock = clock
    assert await slack("update Wait here", 2) == 200
    assert await telegram("update Ignore this") == 200
    first, second = host.proposals()
    await accept(first)
    with pytest.raises(ValueError):
        await accept(second)
    assert conv.busy and not host.proposals()
    assert await telegram("stop", 2) == 200
    stop = host.proposals()[0]
    assert conv.busy
    await accept(stop)
    async with asyncio.timeout(4):
        while conv.busy:
            await asyncio.sleep(0.02)
    assert not (root / "greeting.txt").exists()
    assert await telegram("start Edit", 3) == 200
    item = host.proposals()[0]
    await desk.phone.command(dict(change="unlink", provider="telegram", approved=True))
    with pytest.raises(ValueError):
        await accept(item)
    assert len(host.chats) == 1
    await desk.phone.command(dict(change="disconnect", approved=True))
    assert not host.channels and not report(root)


async def test_status_replies_are_opt_in_and_bounded(project, monkeypatch):
    desk, root, conv, link = project
    replies = []

    def send(app, sender, channel, receipt):
        replies.append(receipt)
        return True

    monkeypatch.setattr(chat_channels, "sender_for", lambda *_: send)
    mute = await link("discord")
    post = await link("slack", replies=True, token="offline_status_only")
    assert await mute("status") == 200
    assert await post("start Keep this private") == 200
    for _ in range(2):
        assert await post("result", 2) == 200
    async with asyncio.timeout(5):
        while not replies:
            await asyncio.sleep(0.02)
    assert replies == [{"chat": True, "state": "review"}]
    assert not conv.busy
    assert "Keep this private" not in str(report(root))
    assert "offline_status_only" not in str(await desk.phone.command({}))


async def test_project_access_is_required(project):
    desk, root, conv, link = project
    with pytest.raises(ValueError):
        await desk.phone.command(dict(change="link", id=conv.id, **config("slack")))
    post = await link("discord")
    assert await post("start Edit the greeting") == 200
    item = desk.phone.host.proposals()[0]
    conv.session.permissions.mode = "auto"
    with pytest.raises(ValueError):
        await desk.phone.command(dict(change="accept_message", ticket=item["id"], approved=True))
    assert not conv.busy and not (root / "greeting.txt").exists()


async def test_message_cannot_be_replayed_after_relink(project):
    desk, root, conv, link = project
    post = await link("discord")
    assert await post("update Original") == 200
    await desk.phone.command(dict(change="unlink", provider="discord", approved=True))
    fresh = await link("discord")
    assert await fresh("update Original") == 403
    assert not desk.phone.host.proposals()
    assert await fresh("update Fresh", 2) == 200


async def test_revoke_phone_independently_and_fail_closed_on_wrong_target(project):
    desk, root, conv, link = project
    post = await link("telegram")
    host = desk.phone.host
    with pytest.raises(ValueError):
        await desk.phone.command(
            dict(change="link", cwd=str(root), approved=True, **config("discord"))
        )
    device, send = pair(host)
    host.manage("confirm", device)
    assert await post("start Edit") == 200
    item = (await send())["incoming"]
    state = await desk.phone.command(dict(change="revoke", approved=True, device=device))
    assert not state["devices"] and state["incoming"] == [item]
    with pytest.raises(ValueError):
        await send()
    await desk.phone.command(dict(change="decline_message", ticket=item["id"], approved=True))
    assert not conv.busy and not host.proposals()


async def test_socket_ack_sender_scope_review_and_unlink(project, monkeypatch):
    import json

    import websockets.asyncio.client
    from kaos.ui import direct_messages

    desk, root, conv, _ = project
    frames = asyncio.Queue()
    acks = asyncio.Queue()
    key = "xapp-test-example-app-token"

    class Socket:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def recv(self):
            return json.dumps(dict(type="hello", connection_info=dict(app_id="app")))

        def __aiter__(self):
            return self

        async def __anext__(self):
            return await frames.get()

        async def send(self, text):
            acks.put_nowait(json.loads(text))

    def open_connection(domain, path, body, token):
        assert domain == "slack.com" and path == "/api/apps.connections.open"
        assert token == key and body == {}
        return dict(url="wss://wss-primary.slack.com/link")

    monkeypatch.setattr(direct_messages, "_post", open_connection)
    monkeypatch.setattr(websockets.asyncio.client, "connect", lambda *a, **k: Socket())
    data = dict(
        config("slack"), transport="direct", secret=key, change="link", approved=True, id=conv.id
    )
    status = await desk.phone.command(data)
    assert key not in str(status)
    assert status["channels"][0]["online"] and status["channels"][0]["port"] is None
    host = desk.phone.host
    channel = host.channels["slack"]
    with pytest.raises(RuntimeError):
        channel.app()
    for index, user in enumerate(("24", "23", "23")):
        payload = json.loads(
            packet("slack", "start Edit the greeting", int(time.time()) + 2, user=user)[4]
        )
        frames.put_nowait(
            json.dumps(dict(type="events_api", envelope_id=str(index), payload=payload))
        )
        assert await asyncio.wait_for(acks.get(), 2) == {"envelope_id": str(index)}
        assert len(host.proposals()) == int(index > 0)
    assert not conv.busy and not (root / "greeting.txt").exists()
    await desk.phone.command(dict(change="unlink", approved=True, provider="slack"))
    assert channel.task.done() and not report(root)


async def test_dedicated_telegram_polling(project, monkeypatch):
    import json
    from kaos.ui import direct_messages

    desk, root, conv, _ = project
    methods = []
    running_webhook = True
    key = "1234:test-example-private-token"

    def post(host, path, body):
        assert host == "api.telegram.org"
        assert path.startswith("/bot" + key + "/")
        method = path.split("/")[-1]
        methods.append(method)
        if method == "getMe":
            return dict(result=dict(id=1234, is_bot=True))
        if method == "getWebhookInfo":
            return dict(result=dict(url="https://example.org" if running_webhook else ""))
        assert method == "getUpdates"
        if body["offset"] == 0:
            return dict(
                result=[
                    json.loads(
                        packet("telegram", "start Edit the greeting", int(time.time()) + 2)[4]
                    )
                ]
            )
        assert body["offset"] == 2
        return dict(result=[])

    monkeypatch.setattr(direct_messages, "_post", post)
    data = dict(
        config("telegram"),
        app="1234",
        secret=key,
        transport="direct",
        change="link",
        approved=True,
        id=conv.id,
    )
    with pytest.raises(ValueError, match="Could not connect"):
        await desk.phone.command(data)
    assert not report(root) and methods == ["getMe", "getWebhookInfo"]
    running_webhook = False
    result = await desk.phone.command(data)
    assert key not in str(result)
    assert result["incoming"][0]["text"] == "Edit the greeting"
    assert not conv.busy
    await desk.phone.command(dict(change="unlink", approved=True, provider="telegram"))
    assert not report(root)


async def test_reject_untrusted_socket_redirect(project, monkeypatch):
    from kaos.ui import direct_messages

    desk, root, conv, _ = project
    data = dict(
        config("slack"),
        transport="direct",
        secret="xapp-test-example-app-token",
        change="link",
        approved=True,
        id=conv.id,
    )
    monkeypatch.setattr(
        direct_messages, "_post", lambda *args: dict(url="wss://slack.com.example.org/link")
    )
    with pytest.raises(ValueError, match="Could not connect"):
        await desk.phone.command(data)
    assert not report(root)
