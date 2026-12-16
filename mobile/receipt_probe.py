"""Verify the iOS session's note behavior from a macOS development machine."""

import asyncio
import os
from pathlib import Path
import socket
import subprocess
import tempfile

import uvicorn
from probe import Interruption
from kaos import Kaos
from kaos.harness.factory import Factory
from kaos.harness.companion import Host
from tests.test_factory import Editor, FIX
from tests.test_factory39 import plan


async def verify(base, client):
    root = base / "acknowledgements"
    root.mkdir()
    (root / "resume.py").write_text("def advance(a,b): return a+b\n")
    os.environ["KAOS_HOME"] = str(base / "home")
    with Kaos(str(base / "trial.db")) as db:
        service = Factory(db, lambda _: Editor(FIX))
        run = service.start(**plan(root), mode="auto")
        await service.wait(run["id"])
        assert run["state"] == "review"
        host = Host(service, run["id"])
        network = Interruption(host.app())
        network.drop("note")
        server = uvicorn.Server(
            uvicorn.Config(network, lifespan="off", proxy_headers=False, log_level="warning")
        )
        child = None
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            serving = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(30):
                    while not server.started:
                        await asyncio.sleep(0.05)
                    child = await asyncio.create_subprocess_exec(
                        str(client), stdin=asyncio.subprocess.PIPE, cwd=base
                    )
                    child.stdin.write(f"{port}\n{host.invite('review')}\n".encode())
                    await child.stdin.drain()
                    child.stdin.close()
                    while not host.devices and child.returncode is None:
                        await asyncio.sleep(0.1)
                    key, peer = next(iter(host.devices.items()))
                    assert peer["name"] == "Kaos iOS"
                    host.manage("confirm", key)
                    while len(host.notes) < 2 and child.returncode is None:
                        await asyncio.sleep(0.1)
                    assert network.dropped.is_set()
                    assert [n["text"] for n in host.notes] == [
                        "Test the interrupted receipt",
                        "A different note",
                    ]
                    assert network.sent.count("note") == 2
                    host.manage("revoke", key)
                    assert await child.wait() == 0 and not host.devices
            finally:
                if child and child.returncode is None:
                    child.kill()
                    await child.wait()
                server.should_exit = True
                await serving


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory).resolve()
        root = Path(__file__).resolve().parent / "ios"
        client = base / "receipt"
        subprocess.run(
            [
                "swiftc",
                root / "KaosReview/Session.swift",
                root / "ReceiptChecks.swift",
                "-o",
                client,
            ],
            check=True,
        )
        asyncio.run(verify(base, client))
