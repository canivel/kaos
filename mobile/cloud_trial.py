"""Temporary, single-project phone session via a hibernating Worker."""

import asyncio
import base64
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
import httpx

from kaos.harness.relay import token
from kaos.harness.relay_host import Channel
from mobile.phone_trial import deliver


def encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def create_key(path):
    """Write the issuer key once on the Mac, return only its public half."""
    if os.name != "posix":
        raise OSError("Create the trial key on a Mac with owner-only file permissions.")
    private = ec.generate_private_key(ec.SECP256R1())
    with path.open("xb") as file:
        path.chmod(0o600)
        file.write(
            private.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
    return encode(
        private.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )


def ticket(key, room, role, expires):
    message = f"kaos1.{room}.{role}.{expires}"
    r, s = utils.decode_dss_signature(key.sign(message.encode(), ec.ECDSA(hashes.SHA256())))
    return message + "." + encode(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


class CloudBridge:
    port = 443

    def __init__(self, host, url, key):
        parsed = urlsplit(url)
        if not (
            re.fullmatch(r"wss://[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev/v1/link", url)
            or re.fullmatch(r"ws://127\.0\.0\.1:[0-9]+/v1/link", url)
        ):
            raise ValueError("Invalid trial endpoint")
        self.url = url
        self.hostname = parsed.hostname
        self.host = host
        self.expires = int(host.started) + 3600
        room = secrets.token_hex(16)
        self.host_ticket = ticket(key, room, "host", self.expires)
        self.phone_ticket = ticket(key, room, "phone", self.expires)
        self.ready = asyncio.Event()
        self.job = None

    async def __aenter__(self):
        # Only this optional trial opens a WebSocket. Validate dependencies
        # before opening a local client, issuing an invitation or starting tasks.
        try:
            from websockets import __version__
            from websockets.asyncio.client import connect
            from websockets.exceptions import WebSocketException
        except ImportError as exc:
            raise RuntimeError("The phone relay trial requires websockets >= 15.") from exc
        if int(__version__.split(".", 1)[0]) < 15:
            raise RuntimeError("The phone relay trial requires websockets >= 15.")
        self.dial = connect
        self.socket_error = WebSocketException
        self.local = httpx.AsyncClient(
            base_url="http://127.0.0.1",
            transport=httpx.ASGITransport(app=self.host.app()),
            trust_env=False,
        )
        return self

    async def __aexit__(self, *args):
        if self.job:
            self.job.cancel()
            await asyncio.gather(self.job, return_exceptions=True)
        await self.local.aclose()

    async def invite(self, role):
        assert role == "chat" and self.job is None
        invite = self.host.invite(role)
        key = token()
        self.channel = Channel(key, invite)
        self.job = asyncio.create_task(self.run())
        await asyncio.wait_for(self.ready.wait(), 20)
        return ".".join(("k4", token(), key, invite))

    async def run(self):
        delay = 1
        while self.host.connected and time.time() < self.expires:
            try:
                async with self.dial(
                    self.url,
                    additional_headers={"Authorization": "Bearer " + self.host_ticket},
                    compression=None,
                    proxy=None,
                    max_size=5000,
                    max_queue=4,
                    open_timeout=9,
                    close_timeout=2,
                    ping_interval=30,
                    ping_timeout=15,
                ) as socket:
                    self.ready.set()
                    delay = 1
                    notifier = asyncio.create_task(self.notify(socket))
                    try:
                        async for packet in socket:
                            if not self.host.connected or time.time() >= self.expires:
                                return
                            if isinstance(packet, bytes) and 28 <= len(packet) <= 5000:
                                reply = await self.channel.dispatch(self.local, packet)
                                await socket.send(reply)
                    finally:
                        notifier.cancel()
                        await asyncio.gather(notifier, return_exceptions=True)
            except (OSError, self.socket_error, TimeoutError):
                pass
            self.ready.clear()
            await asyncio.sleep(delay)
            delay = min(30, delay * 2)

    async def notify(self, socket):
        # A hint has no authority. The phone fetches a signed, encrypted snapshot.
        # Never send prompts or other Desk events on the control channel.
        previous = None
        while self.host.connected:
            await asyncio.sleep(0.6)
            if not self.channel.device:
                continue
            peer = self.host.devices.get(self.channel.device)
            if not peer or not peer["confirmed"]:
                continue
            conv = self.host.current()
            revision = (conv.id, len(conv.events), conv.busy, tuple(conv.asks), self.host.starting)
            if revision != previous:
                previous = revision
                await socket.send(b"!")


@contextlib.asynccontextmanager
async def connect(desk, conv, url, key_path, device):
    if not url.startswith("wss://") or key_path.stat().st_mode & 0o077:
        raise ValueError("Use WSS and a private signing key.")
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    invitation = await desk.phone.command(
        dict(change="invite", id=conv.id, approved=True),
        bridge_factory=lambda h: CloudBridge(h, url, key),
    )
    try:
        bridge = desk.phone.bridge
        with tempfile.TemporaryDirectory(prefix="kaos-cell-") as tmp:
            path = Path(tmp) / "kaos-phone-trial.json"
            path.write_text(
                json.dumps(
                    dict(
                        host=bridge.hostname,
                        port=443,
                        certificate="",
                        code=invitation["invite"],
                        expires=time.time() + 115,
                        access=bridge.phone_ticket,
                    )
                )
            )
            await asyncio.to_thread(deliver, device, path)
        yield desk.phone.host
    finally:
        await desk.phone.close()
