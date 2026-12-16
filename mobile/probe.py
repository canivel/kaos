"""On a disposable simulator only, validate a native app against a real local Factory build.

The invitation belongs to this process and one disposable project. It never
connects to a user Desk, a cloud account or a production channel.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path
import socket
import re
from xml.etree import ElementTree
import subprocess
import tempfile
import uvicorn

from kaos import Kaos
from kaos.harness.factory import Factory
from kaos.harness.companion import Host
from tests.test_factory import Editor, FIX
from tests.test_factory39 import plan


def command(*args, body=None):
    return subprocess.run(args, check=True, input=body, stdout=subprocess.PIPE, timeout=40).stdout


def launch(platform, device, port, token):
    package = "com.canivel.kaos.localreview"
    invitation = json.dumps(dict(port=str(port), code=token)).encode()
    if platform == "ios":
        sim = ("xcrun", "simctl")
        home = Path(command(*sim, "get_app_container", device, package, "data").decode().strip())
        trial = home / "Documents" / "local-pilot.json"
        trial.write_bytes(invitation)
        try:
            command(*sim, "launch", "--terminate-running-process", device, package)
        except Exception:
            trial.unlink(missing_ok=True)
            raise
    else:
        if not device.startswith("emulator-"):
            raise ValueError("Use a disposable emulator only.")
        adb = ("adb", "-s", device)
        command(*adb, "reverse", f"tcp:{port}", f"tcp:{port}")
        command(*adb, "shell", "am", "force-stop", package)
        command(*adb, "shell", "run-as", package, "mkdir", "-p", "files")
        command(*adb, "shell", "run-as", package, "tee", "files/local-pilot.json", body=invitation)
        command(*adb, "shell", "am", "start", "-W", "-n", package + "/.MainActivity")


def press(device, label):
    adb = ("adb", "-s", device, "shell")
    command(*adb, "uiautomator", "dump", "/data/local/tmp/kaos-qa.xml")
    tree = ElementTree.fromstring(command(*adb, "cat", "/data/local/tmp/kaos-qa.xml"))
    command(*adb, "rm", "-f", "/data/local/tmp/kaos-qa.xml")
    controls = [n for n in tree.iter("node") if n.get("package") == "com.canivel.kaos.localreview"]
    for n in controls:
        if label.casefold() in (n.get("text", "").casefold(), n.get("content-desc", "").casefold()):
            x, y, r, b = map(int, re.findall(r"\d+", n.get("bounds")))
            command(*adb, "input", "tap", str((x + r) // 2), str((y + b) // 2))
            return
    raise AssertionError("Missing control " + label)


async def probe(platform, device, shots, interact=False):
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        root = base / "acknowledgements"
        root.mkdir()
        (root / "resume.py").write_text("def advance(a,b): return a+b\n")
        os.environ["KAOS_HOME"] = str(base / "home")
        with Kaos(str(base / "trial.db")) as db:
            service = Factory(db, lambda _: Editor(FIX))
            run = service.start(**plan(root), mode="auto")
            await service.wait(run["id"])
            assert run["state"] == "review", run.get("error")
            host = Host(service, run["id"])
            server = uvicorn.Server(
                uvicorn.Config(host.app(), lifespan="off", proxy_headers=False, log_level="warning")
            )
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
                serving = asyncio.create_task(server.serve(sockets=[sock]))
                try:
                    async with asyncio.timeout(75):
                        while not server.started:
                            await asyncio.sleep(0.05)
                        token = host.invite("review")
                        await asyncio.to_thread(launch, platform, device, port, token)
                        while not host.devices:
                            await asyncio.sleep(0.1)
                        key, peer = next(iter(host.devices.items()))
                        assert (
                            peer["name"] == {"ios": "Kaos iOS", "android": "Kaos Android"}[platform]
                        )
                        host.manage("confirm", key)
                        host.say("host", "The duplicate acknowledgement test passed.")
                        while peer["sequence"] < 2 or not peer.get("receipt"):
                            await asyncio.sleep(0.1)
                        await asyncio.sleep(1)

                        def capture(name):
                            target = shots / (platform + "-" + name + ".png")
                            if platform == "ios":
                                command("xcrun", "simctl", "io", device, "screenshot", str(target))
                            else:
                                target.write_bytes(
                                    command("adb", "-s", device, "exec-out", "screencap", "-p")
                                )

                        await asyncio.to_thread(capture, "review")
                        if interact and platform == "android":
                            await asyncio.to_thread(press, device, "Endorse changes")
                            await asyncio.to_thread(press, device, "Confirm")
                            while not peer.get("endorsement"):
                                await asyncio.sleep(0.2)
                            await asyncio.sleep(0.8)
                            await asyncio.to_thread(press, device, "Add a note")
                            await asyncio.to_thread(
                                command, "adb", "-s", device, "shell", "input", "text", "Reviewed"
                            )
                            await asyncio.to_thread(
                                command,
                                "adb",
                                "-s",
                                device,
                                "shell",
                                "input",
                                "keyevent",
                                "KEYCODE_BACK",
                            )
                            await asyncio.to_thread(press, device, "Send note")
                            while not any(
                                n["author"] == key and n["text"] == "Reviewed" for n in host.notes
                            ):
                                await asyncio.sleep(0.2)
                            await asyncio.sleep(1)
                            await asyncio.to_thread(capture, "discussion")
                            print("Verified endorsement and signed discussion.")
                        host.manage("revoke", key)
                        await asyncio.sleep(6)
                        await asyncio.to_thread(capture, "revoked")
                        assert not host.devices and run["state"] == "review"
                        print(
                            platform,
                            "verified pairing, signature sequence, review and host revocation",
                        )
                finally:
                    server.should_exit = True
                    await serving
                    if platform == "android":
                        subprocess.run(
                            ["adb", "-s", device, "reverse", "--remove", f"tcp:{port}"], timeout=10
                        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("platform", choices=["ios", "android"])
    parser.add_argument("device")
    parser.add_argument("shots", type=Path)
    parser.add_argument("--interact", action="store_true")
    args = parser.parse_args()
    asyncio.run(probe(**vars(args)))
