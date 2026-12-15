"""Run the real OpenSSH client through a temporary, forwarding-only SSH fixture.

The server and both ends of the tunnel bind to loopback. The synthetic user
exists only in the fixture. Every key and trust file lives in the temp directory.
"""

import asyncio
import contextlib
import json
import os
import platform
import shutil
import socket
import statistics
import tempfile
import time
from pathlib import Path

import asyncssh
import cryptography
import httpx

from benchmarks.factory.review_client import Device
from kaos import Kaos
from kaos.harness.companion import Review
from kaos.harness.companion_link import arguments
from kaos.harness.factory import Factory

LOCAL = "127.0.0.1"
USER = "kaos-fixture"


def free_port():
    with socket.socket() as sock:
        sock.bind((LOCAL, 0))
        return sock.getsockname()[1]


@contextlib.asynccontextmanager
async def bridge(panel, base):
    client_key = asyncssh.generate_private_key("ssh-ed25519")
    host_key = asyncssh.generate_private_key("ssh-ed25519")

    class ForwardOnly(asyncssh.SSHServer):
        def public_key_auth_supported(self):
            return True

        def validate_public_key(self, username, key):
            return username == USER and key == client_key.convert_to_public()

        def connection_requested(self, dest_host, dest_port, orig_host, orig_port):
            return dest_host == LOCAL and dest_port == panel.port

    ssh = shutil.which("ssh")
    if not ssh:
        raise RuntimeError("OpenSSH is required.")
    server = await asyncssh.create_server(ForwardOnly, LOCAL, 0, server_host_keys=[host_key])
    async with server:
        port = server.get_port()
        identity = base / "client"
        identity.touch(mode=0o600)
        client_key.write_private_key(identity)
        known = base / "hosts"

        async def launch(host):
            local = free_port()
            known.write_bytes(f"[{LOCAL}]:{port} ".encode() + host.export_public_key())
            # Isolate the fixture from the user's SSH configuration, host trust
            # and agents. The production builder still sets strict host checks.
            proc = await asyncio.create_subprocess_exec(
                ssh,
                "-p",
                str(port),
                "-i",
                str(identity),
                "-o",
                "IdentitiesOnly=yes",
                "-o",
                "IdentityAgent=none",
                "-o",
                "GlobalKnownHostsFile=" + os.devnull,
                "-o",
                "UserKnownHostsFile=" + str(known),
                *arguments(f"{USER}@{LOCAL}", panel.port, local=local),
                env={"PATH": os.defpath, "HOME": str(base)},
                stdin=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            return proc, local

        # A changed host key must close the connection, without a prompt.
        bad, _ = await launch(asyncssh.generate_private_key("ssh-ed25519"))
        try:
            _, err = await asyncio.wait_for(bad.communicate(), 5)
            assert bad.returncode != 0 and b"Host key verification failed" in err, err
        finally:
            if bad.returncode is None:
                bad.kill()
                await bad.wait()
        proc, local = await launch(host_key)
        try:
            async with httpx.AsyncClient(
                base_url=f"http://{LOCAL}:{local}", trust_env=False
            ) as client:
                async with asyncio.timeout(5):
                    while True:
                        if proc.returncode is not None:
                            raise RuntimeError((await proc.stderr.read()).decode())
                        try:
                            page = await client.get("/")
                            assert page.status_code == 200 and "Factory review" in page.text
                            assert (await client.get("/api/desk/state")).status_code == 404
                            break
                        except httpx.ConnectError:
                            await asyncio.sleep(0.025)
                yield client
        finally:
            if proc.returncode is None:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), 5)


async def run(db, base):
    rid = db.spawn("fixture")
    service = Factory(db, None)
    record = dict(
        id=rid,
        scope="demo",
        pid=os.getpid(),
        generation="one",
        state="building",
        workers=[dict(number=1, attempts=[], state="running")],
        goal="private",
        output="private",
    )
    service._save(record)
    panel = Review(service)
    samples = {"direct": [], "forwarded": []}
    try:
        offer = await panel.command(rid, dict(change="invite", approved=True))
        reviewer = Device()
        async with bridge(panel, base) as client:
            response = await client.post(
                "/v1/build",
                headers={"Authorization": "Bearer " + offer["invite"]},
                json=dict(action="pair", name="Reader", public=reviewer.public),
            )
            item = response.raise_for_status().json()
            payload = dict(device=item["device"])
            assert (await reviewer.send(client, payload)).json()["state"] == "pending"
            await panel.command(rid, dict(change="confirm", approved=True, **payload))
            async with httpx.AsyncClient(
                base_url=f"http://{LOCAL}:{panel.port}", trust_env=False
            ) as direct:
                connections = {"direct": direct, "forwarded": client}
                for i in range(210):
                    # Use the same key, payload, connection lifetime and run. Alternate
                    # order to keep the second request from favoring either path.
                    order = list(connections)
                    if i % 2:
                        order.reverse()
                    for name in order:
                        start = time.perf_counter()
                        response = await reviewer.send(connections[name], payload)
                        elapsed = (time.perf_counter() - start) * 1000
                        view = response.raise_for_status().json()
                        assert view["state"] == "building" and "private" not in response.text
                        if i >= 10:
                            samples[name].append(elapsed)
            cursor = view["timeline"]["cursor"]

        # Simulate an outage by closing both ends of the tunnel, then rebuilding
        # it against an independently pinned temporary fixture.
        record["workers"][0]["state"] = "finished"
        service._save(record)
        service._save(record, state="verifying")
        service._save(record, state="review", exit=0, patch="private", files=["private"])
        async with bridge(panel, base) as client:
            result = await reviewer.send(client, dict(payload, after=cursor))
            view = result.raise_for_status().json()
            events = view["timeline"]["events"]
            assert [e["state"] for e in events] == ["building", "verifying", "review"]
            assert "private" not in result.text and not view["timeline"]["gap"]
            await panel.command(rid, dict(change="revoke", approved=True, **payload))
            assert (await reviewer.send(client, payload)).status_code == 403
        return dict(
            **{
                label: dict(
                    samples=len(rows),
                    median_ms=round(statistics.median(rows), 3),
                    p95_ms=round(statistics.quantiles(rows, n=100)[94], 3),
                )
                for label, rows in samples.items()
            },
            host_key_mismatch="rejected",
            missed_events_recovered=len(events),
            revoked=True,
        )
    finally:
        await panel.close()


async def repeat():
    attempts = []
    for _ in range(5):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            db = Kaos(str(base / "review.db"))
            try:
                attempts.append(await run(db, base))
            except Exception as exc:
                attempts.append({"failure": type(exc).__name__})
            finally:
                db.close()
    result = dict(
        platform=platform.system(),
        arch=platform.machine(),
        python=platform.python_version(),
        cryptography=cryptography.__version__,
        asyncssh=asyncssh.__version__,
        method="Signed status. One synthetic worker. 10 warmups per path. Alternate order. Local SSH fixture.",
        attempts=attempts,
    )
    print(json.dumps(result, indent=2))
    if any("failure" in t for t in attempts):
        raise SystemExit("At least one trial failed.")


if __name__ == "__main__":
    asyncio.run(repeat())
