"""Outbound-only subscriptions for dedicated bots. No public message endpoint."""

import asyncio
import contextlib
import http.client
import json
import logging
from urllib.parse import urlsplit


def _post(domain, path, body, token=None):
    # Never log provider endpoints (Telegram includes the token) or follow redirects.
    conn = http.client.HTTPSConnection(domain, timeout=25)
    try:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        conn.request("POST", path, json.dumps(body).encode(), headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ConnectionError
        data = json.loads(response.read(1048577))
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise ConnectionError
        return data
    finally:
        conn.close()


def _deliver(channel, event):
    # Direct channels have no HTTP server. Use the same private-message parser,
    # replay protection and review queue as signed webhooks.
    with contextlib.suppress(PermissionError, ValueError):
        channel.receive({}, json.dumps(event, separators=(",", ":")).encode())


async def _slack(channel, key, ready, *, on_event=None):
    from websockets.asyncio.client import connect

    response = await asyncio.to_thread(_post, "slack.com", "/api/apps.connections.open", {}, key)
    url = response["url"]
    info = urlsplit(url)
    if (
        info.scheme != "wss"
        or not info.hostname
        or not info.hostname.endswith(".slack.com")
        or info.username is not None
        or info.port not in (443, None)
    ):
        raise ConnectionError
    # The URL holds an ephemeral ticket. Suppress protocol tracing, even in debug mode.
    logger = logging.Logger("kaos.slack")
    logger.disabled = True
    async with connect(url, proxy=None, compression=None, logger=logger, close_timeout=1) as ws:
        hello = json.loads(await ws.recv())
        if hello.get("type") != "hello" or hello["connection_info"]["app_id"] != channel.app_id:
            raise ConnectionError
        ready.set()
        async for frame in ws:
            item = json.loads(frame)
            if item.get("type") == "disconnect":
                return
            if not isinstance(item.get("envelope_id"), str):
                continue
            is_event = item.get("type") == "events_api"
            if is_event and on_event:
                await asyncio.to_thread(on_event, item.get("payload"))
            await ws.send(json.dumps({"envelope_id": item["envelope_id"]}))
            if is_event and not on_event:
                _deliver(channel, item.get("payload"))


async def _telegram(channel, key, ready):
    async def request(method, **params):
        response = await asyncio.to_thread(
            _post, "api.telegram.org", "/bot" + key + "/" + method, params
        )
        return response["result"]

    bot = await request("getMe")
    if not bot["is_bot"] or str(bot["id"]) != channel.app_id:
        raise ConnectionError
    if (await request("getWebhookInfo"))["url"]:
        raise ConnectionError
    while not channel.closed:
        updates = await request(
            "getUpdates", offset=channel.offset, limit=10, timeout=15 if ready.is_set() else 0
        )
        ready.set()
        for update in updates:
            if type(update.get("update_id")) is not int:
                raise ConnectionError
            _deliver(channel, update)
            channel.offset = update["update_id"] + 1
        if not updates:
            await asyncio.sleep(0.2)


async def run(channel, key, ready):
    listen = _slack if channel.provider.name == "slack" else _telegram
    async with channel.lifespan(None):
        delay = 1
        first = True
        while not channel.closed:
            try:
                await listen(channel, key, ready)
            except Exception:
                # URLs and exception messages can contain credentials.
                if first and not ready.is_set():
                    return
            finally:
                if ready.is_set():
                    first = False
                    delay = 1
                ready.clear()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)
