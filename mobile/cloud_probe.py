"""Exercise an explicitly selected relay with an isolated scripted Desk session."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import tempfile
import time

from cryptography.hazmat.primitives import serialization
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from benchmarks.factory.review_client import Device
from kaos.harness.relay_host import Channel, seal, open_box
from mobile.cloud_trial import ticket, CloudBridge
from tests.test_remote_chat import make_desk


async def probe(base, url, key):
    os.environ["KAOS_HOME"] = str(base / "home")
    desk, root = make_desk(base)

    def dial(grant):
        return connect(
            url,
            additional_headers={"Authorization": "Bearer " + grant},
            proxy=None,
            compression=None,
            close_timeout=2,
            open_timeout=10,
        )

    try:
        for bad in ["wrong", ticket(key, "0" * 32, "phone", int(time.time()) - 1)]:
            try:
                async with dial(bad):
                    raise AssertionError("unauthorized socket")
            except InvalidStatus as exc:
                assert exc.response.status_code in [401, 403, 404], exc.response.status_code
        conv = await desk.open(str(root))
        inv = await desk.phone.command(
            dict(change="invite", id=conv.id, approved=True),
            bridge_factory=lambda h: CloudBridge(h, url, key),
        )
        bridge = desk.phone.bridge
        _, _, aes, invite = inv["invite"].split(".")
        signer = Device()
        cipher = Channel(aes, invite).cipher

        async def exchange(ws, auth, body):
            packet = seal(
                cipher, f"{int(time.time())}\n{auth}\n".encode() + body, b"kaos-request-v1"
            )
            await ws.send(packet)
            async with asyncio.timeout(12):
                while True:
                    reply = await ws.recv()
                    if reply != b"!":
                        break
            plain = open_box(cipher, reply, b"kaos-response-v1" + packet[:12])
            assert plain[0] == 1
            return json.loads(plain[1:])

        async with dial(bridge.phone_ticket) as ws:
            pair = await exchange(
                ws,
                "Bearer " + invite,
                json.dumps(dict(action="pair", name="Trial", public=signer.public)).encode(),
            )
            device = pair["device"]

            async def command(action="status", **kw):
                sig, body = signer.sign(dict(action=action, device=device, **kw))
                return await exchange(ws, "Device " + sig, body)

            assert (await command())["state"] == "pending"
            await desk.phone.command(dict(change="confirm", approved=True, device=device))
            snap = await command()
            assert snap["state"] == "ready"
            print("Authenticated pair. Waiting idle.", flush=True)
            await asyncio.sleep(13)
            assert (await command("new", ticket=snap["ticket"], text="Edit the greeting"))[
                "accepted"
            ] == "new"
            for _ in range(25):
                snap = await command()
                if snap["state"] == "permission":
                    break
                await asyncio.sleep(0.2)
            assert snap["state"] == "permission"
        async with dial(bridge.phone_ticket) as ws:
            snap = await command()
            assert snap["state"] == "permission"
            args = dict(ticket=snap["ticket"], text=snap["permission"]["id"])
            assert (await command("allow", **args))["accepted"] == "allow"
            assert (await command("allow", **args))["accepted"] == "stale"
            for _ in range(20):
                snap = await command()
                if snap["state"] == "ready":
                    break
                await asyncio.sleep(0.25)
            assert snap["state"] == "ready"
            assert (root / "greeting.txt").read_text() == "Welcome to Kaos\n"
            assert len(desk.phone.host.chats) == 2
            await desk.phone.command(dict(change="disconnect", approved=True))
            await asyncio.wait_for(ws.wait_closed(), 6)
            print(
                "Passed bad and expired ticket rejection, pairing, idle wake, reconnect, edit, stale approval and revocation."
            )
    finally:
        await desk.shutdown()
        desk.afs.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("key", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(
            probe(
                Path(tmp),
                args.url,
                serialization.load_pem_private_key(args.key.read_bytes(), password=None),
            )
        )
