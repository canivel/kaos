"""Exercise an encrypted QR bootstrap, key proof and revocation using disposable Desk instances."""

import base64
import json
import os
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pytest

from benchmarks.factory.review_client import Device
from kaos.harness.cloud_bridge import CloudBridge
from kaos.harness.relay_host import seal, open_box
from kaos.ui.saved_phone import Registry
from mobile.cloud_trial import create_key
from tests.test_remote_chat import make_desk

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def desk_pair(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("KAOS_REMOTE_RELAY", "ws://127.0.0.1:37923/v1/link")
    monkeypatch.setenv("KAOS_REMOTE_ISSUER", str(tmp_path / "key.pem"))
    if os.name == "posix":
        create_key(tmp_path / "key.pem")
    else:
        # The trial key writer intentionally requires owner-only POSIX modes.
        # Keep exercising enrollment and replay with a real ephemeral test key.
        from cryptography.hazmat.primitives.asymmetric import ec
        from kaos.ui import saved_phone

        with pytest.raises(OSError, match="owner-only"):
            create_key(tmp_path / "key.pem")
        assert not (tmp_path / "key.pem").exists()
        issuer = ec.generate_private_key(ec.SECP256R1())
        monkeypatch.setattr(saved_phone, "issuer_key", lambda: issuer)

    async def ready(bridge):
        bridge.ready.set()

    monkeypatch.setattr(CloudBridge, "run", ready)
    desk, root = make_desk(tmp_path)
    try:
        conv = await desk.open(str(root))
        yield desk, conv
    finally:
        await desk.shutdown()
        desk.afs.close()


async def enroll(desk, conv, client):
    r = await desk.phone.command(dict(change="register", approved=True, id=conv.id))
    assert r["qr"].startswith("data:image/png;base64,") and "invite" not in r
    host = desk.phone.host
    invite = desk.phone.bridge.channel.invitation
    dev = host.redeem(invite, "iPhone", client.public)["device"]
    with pytest.raises(ValueError):
        host.redeem(invite, "imposter", Device().public)
    sig, body = client.sign(dict(action="status", device=dev))
    assert (await host.receive(sig, body))["state"] == "pending"
    assert not Registry(desk).path.exists()
    result = await desk.phone.command(dict(change="confirm", approved=True, device=dev))
    sig, body = client.sign(dict(action="status", device=dev))
    saved = (await host.receive(sig, body))["enrollment"]
    assert saved["access"].startswith("kaos2.")
    for value in [saved["secret"], saved["access"], saved["room"]]:
        assert value not in json.dumps(result)
        assert value.encode() not in Registry(desk).path.read_bytes()
    return saved


class Remote:
    def __init__(self, phone, saved):
        self.phone = phone
        self.saved = saved
        self.key = AESGCM(base64.urlsafe_b64decode(saved["secret"] + "="))

    async def call(self, auth, body):
        packet = seal(self.key, f"{int(time.time())}\n{auth}\n".encode() + body, b"kaos-request-v1")
        bridge = self.phone.host.saved
        reply = await bridge.channel.dispatch(bridge.local, packet)
        plain = open_box(self.key, reply, b"kaos-response-v1" + packet[:12])
        if plain == b"\x00":
            return None
        assert plain[0] == 1
        return json.loads(plain[1:])

    async def challenge(self, client):
        nonce = (await self.call("Challenge", b"{}"))["challenge"]
        return self.sign(client, nonce)

    def sign(self, client, nonce):
        from cryptography.hazmat.primitives.asymmetric import ec, utils
        from cryptography.hazmat.primitives import hashes

        body = json.dumps(dict(action="resume", room=self.saved["room"], challenge=nonce)).encode()
        r, s = utils.decode_dss_signature(client.key.sign(body, ec.ECDSA(hashes.SHA256())))
        return "Resume " + f"{r:064x}{s:064x}", body

    async def send(self, client, device, action="status", **data):
        signature, body = client.sign(dict(device=device, action=action, **data))
        return await self.call("Device " + signature, body)


async def test_resume_rotates_session_and_survives_restart(desk_pair):
    desk, conv = desk_pair
    client = Device()
    saved = await enroll(desk, conv, client)
    remote = Remote(desk.phone, saved)
    assert await remote.call(*await remote.challenge(Device())) is None
    proof = await remote.challenge(client)
    first = (await remote.call(*proof))["device"]
    assert await remote.call(*proof) is None
    snap = await remote.send(client, first)
    assert snap["state"] == "ready" and snap["enrollment"] is None
    second = (await remote.call(*await remote.challenge(client)))["device"]
    assert first != second
    assert (
        await remote.send(client, first, "send", ticket=snap["ticket"], text="edit a file") is None
    )
    assert not conv.busy
    assert (await remote.send(client, second))["state"] == "ready"
    await desk.phone.close()
    await desk.phone.restore()
    assert desk.phone.host and desk.phone.host.current().cwd == conv.cwd
    assert await remote.call(*proof) is None
    third = (await remote.call(*await remote.challenge(client)))["device"]
    assert (await remote.send(client, third))["project"] == "sample-project"
    await desk.phone.command(dict(change="disconnect", approved=True))
    assert not Registry(desk).path.exists()
    await desk.phone.restore()
    assert desk.phone.host is None


async def test_reject_changed_project_and_tampered_record(desk_pair):
    desk, conv = desk_pair
    await enroll(desk, conv, Device())
    await desk.phone.close()
    registry = Registry(desk)
    blob = registry.path.read_bytes()
    registry.path.write_bytes(blob[:-1] + bytes([blob[-1] ^ 1]))
    await desk.phone.restore()
    assert not desk.phone.host and desk.phone.restore_error
    registry.path.write_bytes(blob)
    from pathlib import Path

    root = Path(conv.cwd)
    root.rename(root.with_name("old"))
    root.mkdir()
    await desk.phone.restore()
    assert not desk.phone.host and desk.phone.restore_error
    await desk.phone.command(dict(change="disconnect", approved=True))
    assert not registry.path.exists()


async def test_expired_registration_and_stale_nonce(desk_pair):
    desk, conv = desk_pair
    client = Device()
    saved = await enroll(desk, conv, client)
    remote = Remote(desk.phone, saved)
    proof = await remote.challenge(client)
    desk.phone.host.saved.channel.until = 0
    assert await remote.call(*proof) is None
    await desk.phone.close()
    registry = Registry(desk)
    registry.save(dict(registry.load(), expires=time.time() - 1))
    await desk.phone.restore()
    assert desk.phone.host is None and not registry.path.exists()


async def test_invalidated_project_cannot_resume_on_restart(desk_pair):
    import asyncio

    desk, conv = desk_pair
    await enroll(desk, conv, Device())
    timer = desk.phone.timer
    conv.session.permissions.mode = "auto"
    await asyncio.wait_for(timer, 5)
    assert not Registry(desk).path.exists()
    await desk.phone.restore()
    assert desk.phone.host is None
