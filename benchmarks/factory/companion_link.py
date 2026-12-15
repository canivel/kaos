"""Exercise the actual OpenSSH forward against a disposable loopback-only SSH server.

Use a test environment with asyncssh and OpenSSH installed. No personal keys,
host configuration, network peers, agent access or production database required.
"""

import asyncio
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
from types import SimpleNamespace

import asyncssh
import httpx
import uvicorn

from kaos import Kaos
from kaos.harness.companion import Host
from kaos.harness.companion_link import arguments


def unused_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def main():
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        os.environ["KAOS_HOME"] = tmp
        database = Kaos(str(Path(tmp) / "test.db"))
        rid = database.spawn("example")
        run = dict(
            id=rid,
            scope="example",
            state="review",
            updated=1,
            workers=[],
            exit=0,
            patch="local example",
            files=[],
            tree="abc",
        )
        host = Host(SimpleNamespace(afs=database, get=lambda i: run), rid)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        web = uvicorn.Server(
            uvicorn.Config(host.app(), log_level="error", access_log=False, proxy_headers=False)
        )
        task = asyncio.create_task(web.serve(sockets=[sock]))
        server_key = asyncssh.generate_private_key("ssh-ed25519")
        client_key = asyncssh.generate_private_key("ssh-ed25519")

        class Fixture(asyncssh.SSHServer):
            def public_key_auth_supported(self):
                return True

            def validate_public_key(self, username, key):
                return username == "fixture" and key == client_key.convert_to_public()

            def connection_requested(self, host, dest, source, origin):
                return host == "127.0.0.1" and dest == port

        path = Path(tmp)
        identity = path / "client"
        identity.touch(mode=0o600)
        identity.write_bytes(client_key.export_private_key())
        known = path / "known_hosts"
        listener = await asyncssh.listen(
            "127.0.0.1",
            0,
            server_factory=Fixture,
            server_host_keys=[server_key],
            agent_forwarding=False,
        )
        sshport = listener.get_port()
        known.write_bytes(f"[127.0.0.1]:{sshport} ".encode() + server_key.export_public_key())
        token = host.invite("review")
        auth = {"Authorization": "Bearer " + token}
        try:
            while not web.started:
                if task.done():
                    raise RuntimeError("Companion fixture failed")
                await asyncio.sleep(0.05)
            ticket = None
            for attempt in range(2):
                local = unused_port()
                argv = arguments("fixture@127.0.0.1", port)
                assert argv[-2] == f"127.0.0.1:48731:127.0.0.1:{port}"
                argv[-2] = argv[-2].replace(":48731:", f":{local}:", 1)
                process = await asyncio.create_subprocess_exec(
                    shutil.which("ssh"),
                    "-p",
                    str(sshport),
                    "-o",
                    "IdentitiesOnly=yes",
                    "-o",
                    "GlobalKnownHostsFile=/dev/null",
                    "-o",
                    "IdentityAgent=none",
                    "-o",
                    f"UserKnownHostsFile={known}",
                    "-i",
                    str(identity),
                    *argv,
                )
                try:
                    async with httpx.AsyncClient(
                        base_url=f"http://127.0.0.1:{local}", trust_env=False, timeout=5
                    ) as c:

                        async def send(**data):
                            return await c.post("/v1/build", headers=auth, json=data)

                        for _ in range(100):
                            if process.returncode is not None:
                                raise RuntimeError("OpenSSH exited")
                            try:
                                await c.get("/health")
                                break
                            except httpx.ConnectError:
                                await asyncio.sleep(0.05)
                        if attempt == 0:
                            paired = (
                                (await send(action="pair", name="Simulator"))
                                .raise_for_status()
                                .json()
                            )
                            device = paired["device"]
                            auth = {"Authorization": "Bearer " + paired["secret"]}
                            assert (await send(device=device)).json()["state"] == "pending"
                            host.manage("confirm", device)
                        else:
                            run["updated"] = 2
                            rejected = await send(device=device, action="endorse", ticket=ticket)
                            assert rejected.status_code == 403
                        view = (await send(device=device)).raise_for_status().json()
                        ticket = view["ticket"]
                        assert view["patch"] == "local example"
                        if attempt == 1:
                            assert (
                                await send(device=device, action="endorse", ticket=ticket)
                            ).status_code == 200
                            assert (
                                await send(device=device, action="endorse", ticket=ticket)
                            ).status_code == 403
                            host.manage("revoke", device)
                            assert (await send(device=device)).status_code == 403
                finally:
                    if process.returncode is None:
                        process.terminate()
                    await asyncio.wait_for(process.wait(), 5)
            print(
                json.dumps(
                    dict(
                        forwards=2,
                        reconnect=True,
                        stale_refused=True,
                        replay_refused=True,
                        revoked=True,
                    )
                )
            )
        finally:
            listener.close()
            await listener.wait_closed()
            web.should_exit = True
            await task
            database.close()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=35))
