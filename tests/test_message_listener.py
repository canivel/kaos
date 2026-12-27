"""Test HTTP and provider-specific delivery without network credentials."""

import hashlib
import hmac
import json
from unittest.mock import Mock

import httpx
import pytest

from kaos.harness.message_inbox import Inbox
from kaos.harness.message_listener import Listener, sender_for
from kaos.harness.message_replies import Refused
from tests.test_message_inbox import KEY, PROVIDERS, SCOPE, SECRET, packet
from tests.test_message_replies import PRIVATE, PUBLIC


def create(tmp_path, name):
    now = [999]
    box = Inbox(tmp_path / "listener.db", clock=lambda: now[0])
    provider, app, credential, _, _ = packet(name, "status", 1000)
    listener = Listener(
        box,
        provider,
        app,
        "team:23" if name == "slack" else "23",
        "23",
        credential,
        current=lambda: PRIVATE,
        scope=SCOPE,
        approved=True,
        send=Mock(return_value=True),
        verify_token="example-only",
    )
    now[0] = 1000
    return listener


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(PROVIDERS))
async def test_signed_webhook_duplicates_unlink_and_no_write(tmp_path, name):
    listener = create(tmp_path, name)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=listener.app()), base_url="http://127.0.0.1"
    ) as c:

        async def post(text, user="23", bad=False):
            _, _, _, headers, raw = packet(name, text, 1000, user=user)
            if bad:
                headers = {}
            return await c.post(
                "/webhook", content=raw, headers={**headers, "content-type": "application/json"}
            )

        assert (await post("status", bad=True)).status_code in (401, 403)
        assert (await post("result", "22")).status_code in (401, 403)
        assert (await post("start something")).status_code == 403
        assert (await post("stop")).status_code == 403
        assert (await post("status")).status_code == 200
        assert (await post("status")).status_code == 200
        assert listener.flush() == "accepted"
        listener.send.assert_called_once()
        assert listener.send.call_args.args[-1] == PUBLIC
        assert "sensitive" not in str(listener.send.call_args)
        listener.conversation.unlink()
        assert (await post("status")).status_code in (401, 403)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["slack", "discord", "whatsapp"])
async def test_challenges(tmp_path, name):
    listener = create(tmp_path, name)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=listener.app()), base_url="http://127.0.0.1"
    ) as c:
        if name == "whatsapp":
            q = "/webhook?hub.mode=subscribe&hub.challenge=123&hub.verify_token="
            assert (await c.get(q + "wrong")).status_code == 403
            assert (await c.get(q + "example-only")).text == "123"
            return
        if name == "discord":
            raw = b'{"type":1}'
            h = {
                "x-signature-timestamp": "1000",
                "x-signature-ed25519": KEY.sign(b"1000" + raw).hex(),
            }
            expected = {"type": 1}
        else:
            raw = b'{"type":"url_verification","challenge":"challenge"}'
            h = {
                "x-slack-request-timestamp": "1000",
                "x-slack-signature": "v0="
                + hmac.new(SECRET, b"v0:1000:" + raw, hashlib.sha256).hexdigest(),
            }
            expected = {"challenge": "challenge"}
        h["Content-Type"] = "application/json"
        assert (await c.post("/webhook", headers=h, content=raw + b" ")).status_code in (401, 403)
        assert (await c.post("/webhook", headers=h, content=raw)).json() == expected
        listener.send.assert_not_called()


@pytest.mark.parametrize(
    "name,domain",
    [
        ("slack", "slack.com"),
        ("discord", "discord.com"),
        ("telegram", "api.telegram.org"),
        ("whatsapp", "graph.facebook.com"),
    ],
)
def test_send_fixed_destination_and_no_blind_retry(name, domain, monkeypatch):
    conn = Mock()
    factory = Mock(return_value=conn)
    monkeypatch.setattr("http.client.HTTPSConnection", factory)
    response = conn.getresponse.return_value
    response.status = 200
    response.read.return_value = b'{"ok":true,"channel_id":"23","id":"1","messages":[{"id":"2"}]}'
    send = sender_for(name, "test-token-123456", "v24.0")
    assert send("314", "23", "23", PUBLIC) is True
    factory.assert_called_once_with(domain, timeout=5)
    method, path, payload, headers = conn.request.call_args.args
    assert method == "POST" and "test-token" not in str(payload)
    assert "review" in str(json.loads(payload))
    response.status = 429
    response.getheader.return_value = "3"
    assert send("314", "23", "23", PUBLIC) == Refused(3)
    response.status = 307
    assert send("314", "23", "23", PUBLIC) is None
    conn.request.side_effect = TimeoutError
    assert send("314", "23", "23", PUBLIC) is None
    assert conn.request.call_count == 4
    conn.request.side_effect = None
    response.status = 200
    for state, expected in [
        ("permission", "Permission needed"),
        ("private task", "Status unavailable"),
    ]:
        send("314", "23", "23", {"chat": True, "state": state, "text": "private instructions"})
        body = json.loads(conn.request.call_args.args[2])
        assert expected in str(body) and "private" not in str(body)


@pytest.mark.asyncio
async def test_background_delivery_and_shutdown(tmp_path):
    import asyncio

    listener = create(tmp_path, "telegram")
    app = listener.app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as c:
            *_, headers, raw = packet("telegram", "result", 1000)
            assert (
                await c.post(
                    "/webhook", content=raw, headers={**headers, "content-type": "application/json"}
                )
            ).status_code == 200
            async with asyncio.timeout(3):
                while not listener.send.called:
                    await asyncio.sleep(0.01)
    listener.send.assert_called_once()
    with pytest.raises(PermissionError):
        listener.flush()
