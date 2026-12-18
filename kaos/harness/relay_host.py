"""Outbound relay connection for one local Factory review."""

import asyncio
import base64
import contextlib
import json
import os
import secrets
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import httpx

from kaos.harness.relay import grant, local_service, token


def headers(key):
    return {"Authorization": "Relay " + key}


def seal(cipher, payload, aad):
    nonce = secrets.token_bytes(12)
    return nonce + cipher.encrypt(nonce, payload, aad)


def open_box(cipher, packet, aad):
    return cipher.decrypt(packet[:12], packet[12:], aad)


class Channel:
    def __init__(self, key, invitation):
        self.cipher = AESGCM(base64.urlsafe_b64decode(key + "="))
        self.invitation = invitation
        self.device = None
        self.created = time.monotonic()

    async def dispatch(self, local, packet):
        # Preserve the exact signed bytes. Never forward paths or headers from the relay.
        try:
            plain = open_box(self.cipher, packet, b"kaos-request-v1")
            timestamp, auth, body = plain.split(b"\n", 2)
            if abs(int(timestamp) - time.time()) > 30 or not 0 < len(body) <= 4096:
                raise ValueError
            if self.device:
                if not auth.startswith(b"Device ") or json.loads(body).get("device") != self.device:
                    raise ValueError
            elif auth != ("Bearer " + self.invitation).encode():
                raise ValueError
            result = await local.post(
                "/v1/build",
                content=body,
                headers={"Content-Type": "application/json", "Authorization": auth.decode("ascii")},
            )
            if result.status_code >= 500:
                return seal(self.cipher, b"\x02", b"kaos-response-v1" + packet[:12])
            if result.status_code != 200:
                raise ValueError
            if not self.device:
                self.device = result.json()["device"]
                self.invitation = None
            output = b"\x01" + result.content
        except (InvalidTag, ValueError, AttributeError, TypeError, RecursionError, KeyError):
            output = b"\x00"
        return seal(self.cipher, output, b"kaos-response-v1" + packet[:12])


class Bridge:
    def __init__(self, host, app=None):
        self.host = host
        self.app = app or host.app()
        self.stack = contextlib.AsyncExitStack()
        self.tasks = {}

    async def __aenter__(self):
        path = os.environ.get("KAOS_RELAY_GRANT")
        if path:
            self.port, self.issuer = grant(path)
        else:
            self.port, self.issuer = await self.stack.enter_async_context(local_service())
        self.client = await self.stack.enter_async_context(
            httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{self.port}/v1/relay/", trust_env=False, timeout=20
            )
        )
        self.local = await self.stack.enter_async_context(
            httpx.AsyncClient(
                base_url="http://127.0.0.1",
                transport=httpx.ASGITransport(app=self.app),
                trust_env=False,
            )
        )
        return self

    async def retire(self, channels):
        for channel in channels:
            task = self.tasks.pop(channel)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def __aexit__(self, *args):
        try:
            await self.retire(list(self.tasks))
        finally:
            await self.stack.aclose()

    async def invite(self, role):
        await self.retire(
            [c for c, t in self.tasks.items() if t.done() or c.device not in self.host.devices]
        )
        invite = self.host.invite(role)
        key = token()
        try:
            result = await self.client.post("open", headers=headers(self.issuer), timeout=3)
        except httpx.HTTPError:
            raise ValueError(
                "The relay stopped. End this review and check the local grant."
            ) from None
        if result.status_code != 200:
            raise ValueError("Relay unavailable. Request a new invitation.")
        worker, client = result.text.split(".")
        channel = Channel(key, invite)
        self.tasks[channel] = asyncio.create_task(self.run(channel, worker))
        return ".".join(("k4", client, key, invite))

    async def run(self, channel, worker):
        auth = headers(worker)
        try:
            while self.host.connected:
                result = await self.client.post("pull", headers=auth)
                if result.status_code == 204:
                    if (channel.device and channel.device not in self.host.devices) or (
                        not channel.device and time.monotonic() - channel.created > 120
                    ):
                        break
                    continue
                if result.status_code != 200:
                    break
                packet = result.content
                reply = await channel.dispatch(self.local, packet[16:])
                await self.client.post("reply", content=packet[:16] + reply, headers=auth)
                if channel.device and channel.device not in self.host.devices:
                    break
        except httpx.HTTPError:
            pass
        finally:
            with contextlib.suppress(httpx.HTTPError):
                await self.client.post("close", headers=auth, timeout=1)


def capabilities():
    """Static contract only. No listener, account, credentials or network access."""
    from kaos.harness.message_gateway import PROVIDERS

    return dict(
        mode="local_preview",
        hosted=False,
        mobile=["ios", "android"],
        invitation_seconds=120,
        review_seconds=3600,
        remote_chat=dict(
            actions=["new", "send", "switch", "stop", "allow", "deny"],
            permissions="once",
            project="desktop_selected",
            idle_seconds=900,
        ),
        providers=sorted(PROVIDERS),
        webhook_commands=["status", "result"],
        outbound_default=False,
    )


async def check():
    """Test a complete local encrypted exchange using random disposable data."""
    async with local_service() as (port, issuer):
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}/v1/relay/", trust_env=False, timeout=6
        ) as c:
            opened = await c.post("open", headers=headers(issuer))
            opened.raise_for_status()
            worker, client = opened.text.split(".")
            cipher = Channel(token(), token()).cipher
            sample = secrets.token_bytes(32)
            packet = seal(cipher, sample, b"kaos-request-v1")
            aad = b"kaos-response-v1" + packet[:12]

            async def echo():
                data = (await c.post("pull", headers=headers(worker))).content
                decrypted = open_box(cipher, data[16:], b"kaos-request-v1")
                result = await c.post(
                    "reply",
                    headers=headers(worker),
                    content=data[:16] + seal(cipher, decrypted, aad),
                )
                result.raise_for_status()

            async with asyncio.TaskGroup() as group:
                group.create_task(echo())
                result = await c.post("send", headers=headers(client), content=packet)
                result.raise_for_status()
            if open_box(cipher, result.content, aad) != sample:
                raise RuntimeError("Relay check failed.")
            closed = await c.post("close", headers=headers(worker))
            closed.raise_for_status()
            if (await c.post("send", headers=headers(client), content=packet)).status_code != 403:
                raise RuntimeError("Revoked channel accepted a request.")
    return {**capabilities(), "exchange": "passed", "revocation": "passed"}
