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


def android_launcher(device):
    # Use the same launcher intent at startup and when restoring the original task.
    return (
        "adb",
        "-s",
        device,
        "shell",
        "am",
        "start",
        "-W",
        "-a",
        "android.intent.action.MAIN",
        "-c",
        "android.intent.category.LAUNCHER",
        "-f",
        "0x10200000",
        "-n",
        "com.canivel.kaos.localreview/.MainActivity",
    )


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
        command(*android_launcher(device))


def press(device, label, attempts=2):
    adb = ("adb", "-s", device, "shell")
    command(*adb, "uiautomator", "dump", "/data/local/tmp/kaos-qa.xml")
    tree = ElementTree.fromstring(command(*adb, "cat", "/data/local/tmp/kaos-qa.xml"))
    command(*adb, "rm", "-f", "/data/local/tmp/kaos-qa.xml")
    controls = [n for n in tree.iter("node") if n.get("package") == "com.canivel.kaos.localreview"]
    # Alert titles can have the same text as the confirmation button.
    for n in sorted(controls, key=lambda item: item.get("clickable") != "true"):
        if label.casefold() in {
            n.get(key, "").casefold() for key in ("text", "content-desc", "hint")
        }:
            x, y, r, b = map(int, re.findall(r"\d+", n.get("bounds")))
            command(*adb, "input", "tap", str((x + r) // 2), str((y + b) // 2))
            return
    if attempts and controls:
        _, _, width, height = map(int, re.findall(r"\d+", controls[0].get("bounds")))
        command(
            *adb,
            "input",
            "swipe",
            str(width // 2),
            str(height * 3 // 4),
            str(width // 2),
            str(height // 4),
        )
        return press(device, label, attempts - 1)
    raise AssertionError("Missing control " + label)


class Interruption:
    """Fail one outbound response after the disposable host processes the action."""

    def __init__(self, app):
        self.app = app
        self.next = None
        self.dropped = asyncio.Event()
        self.sent = []

    def drop(self, action):
        self.next = action
        self.dropped.clear()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = await receive()
        while request.get("more_body"):
            chunk = await receive()
            if chunk["type"] != "http.request":
                return
            request = {**chunk, "body": request["body"] + chunk.get("body", b"")}
        action = json.loads(request["body"])["action"]
        self.sent.append(action)

        async def replay():
            return request

        if action != self.next:
            return await self.app(scope, replay, send)
        self.next = None

        async def discard(response):
            pass

        await self.app(scope, replay, discard)
        await send({"type": "http.response.start", "status": 503, "headers": []})
        await send({"type": "http.response.body", "body": b""})
        self.dropped.set()


async def probe(
    platform,
    device,
    shots,
    interact=False,
    interrupt=False,
    denied=False,
    away=False,
    relay=False,
    ios_ui_build=None,
):
    if platform == "ios" and interact and not (interrupt and ios_ui_build):
        raise ValueError("iOS interaction requires --interrupt and --ios-ui-build.")
    if denied and (not interact or platform != "android" or not device.startswith("emulator-")):
        raise ValueError(
            "The denied speech test needs --interact on a disposable Android emulator."
        )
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
            network = Interruption(host.app())
            server = uvicorn.Server(
                uvicorn.Config(network, lifespan="off", proxy_headers=False, log_level="warning")
            )
            from contextlib import AsyncExitStack
            from kaos.harness.relay_host import Bridge

            async with AsyncExitStack() as stack:
                sock = stack.enter_context(socket.socket())
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
                serving = asyncio.create_task(server.serve(sockets=[sock]))
                try:
                    async with asyncio.timeout(130):
                        while not server.started:
                            await asyncio.sleep(0.05)
                        if relay:
                            bridge = await stack.enter_async_context(Bridge(host, network))
                            token = await bridge.invite("review")
                            port = bridge.port
                        else:
                            token = host.invite("review")
                        await asyncio.to_thread(launch, platform, device, port, token)
                        while not host.devices:
                            await asyncio.sleep(0.1)
                        key, peer = next(iter(host.devices.items()))
                        assert (
                            peer["name"] == {"ios": "Kaos iOS", "android": "Kaos Android"}[platform]
                        )

                        def capture(name):
                            target = shots / (platform + "-" + name + ".png")
                            if platform == "ios":
                                command("xcrun", "simctl", "io", device, "screenshot", str(target))
                            else:
                                target.write_bytes(
                                    command("adb", "-s", device, "exec-out", "screencap", "-p")
                                )

                        if relay:
                            await asyncio.sleep(1)
                            await asyncio.to_thread(capture, "pending")
                        host.manage("confirm", key)
                        host.say("host", "The duplicate acknowledgement test passed.")
                        while peer["sequence"] < 2 or not peer.get("receipt"):
                            await asyncio.sleep(0.1)
                        await asyncio.sleep(1)

                        await asyncio.to_thread(capture, "review")
                        if interrupt:
                            network.drop("status")
                            await network.dropped.wait()
                            previous = peer["sequence"]
                            await asyncio.sleep(0.7)
                            await asyncio.to_thread(capture, "interrupted")
                            while peer["sequence"] <= previous:
                                await asyncio.sleep(0.2)
                            await asyncio.sleep(0.8)
                            await asyncio.to_thread(capture, "recovered")
                            assert set(network.sent) == {"pair", "status"}
                            print("Recovered after a lost status response with no other action.")
                        if interact and platform == "ios":
                            network.drop("note")
                            await asyncio.to_thread(
                                subprocess.run,
                                [
                                    "xcodebuild",
                                    "-project",
                                    str(Path(__file__).parent / "ios/KaosReview.xcodeproj"),
                                    "-scheme",
                                    "KaosReceiptProbe",
                                    "-destination",
                                    "id=" + device,
                                    "-derivedDataPath",
                                    str(ios_ui_build),
                                    "-parallel-testing-enabled",
                                    "NO",
                                    "test-without-building",
                                ],
                                check=True,
                                timeout=90,
                            )
                            assert network.dropped.is_set()
                            actions = [a for a in network.sent if a != "status"]
                            assert actions == ["pair", "endorse", "note"], actions
                            assert peer.get("endorsement")
                            assert [n["text"] for n in host.notes if n["author"] == key] == [
                                "Reviewed"
                            ]
                            await asyncio.to_thread(capture, "declined")
                            print(
                                "Retained the draft. Declined a duplicate. One note and one endorsement."
                            )
                        if interact and platform == "android":
                            if interrupt:
                                await asyncio.to_thread(press, device, "Endorse changes")
                                adb = ("adb", "-s", device, "shell")
                                await asyncio.to_thread(
                                    command, *adb, "input", "keyevent", "KEYCODE_HOME"
                                )
                                await asyncio.sleep(1)
                                previous = peer["sequence"]
                                await asyncio.to_thread(command, *android_launcher(device))
                                while peer["sequence"] <= previous:
                                    await asyncio.sleep(0.2)
                                assert "endorse" not in network.sent
                                print("Resumed with a fresh status and no pending decision.")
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
                            if denied:
                                adb = ("adb", "-s", device, "shell")

                                def check_denied():
                                    result = command(
                                        *adb, "dumpsys", "package", "com.canivel.kaos.localreview"
                                    )
                                    assert re.search(
                                        rb"android.permission.RECORD_AUDIO: granted=false,[^\n]*USER_FIXED",
                                        result,
                                    )

                                await asyncio.to_thread(check_denied)
                                await asyncio.to_thread(press, device, "Dictate")
                                await asyncio.sleep(2)
                                await asyncio.to_thread(capture, "denied")
                                await asyncio.to_thread(check_denied)
                                assert not network.sent.count("note")
                                print("Dictation denied. No note sent.")
                            if interrupt:
                                network.drop("note")
                            await asyncio.to_thread(press, device, "Send note")
                            while not any(
                                n["author"] == key and n["text"] == "Reviewed" for n in host.notes
                            ):
                                await asyncio.sleep(0.2)
                            await asyncio.sleep(1)
                            if interrupt:
                                await network.dropped.wait()
                                previous = peer["sequence"]
                                while peer["sequence"] <= previous:
                                    await asyncio.sleep(0.2)
                                await asyncio.sleep(1)
                                assert (
                                    network.sent.count("endorse") == network.sent.count("note") == 1
                                )
                                assert len([n for n in host.notes if n["author"] == key]) == 1
                                # Trying to resend the retained text must open a dialog.
                                # Dismiss it and check the host did not receive a duplicate.
                                await asyncio.to_thread(press, device, "Send note")
                                await asyncio.sleep(0.5)
                                await asyncio.to_thread(capture, "resend")
                                await asyncio.to_thread(press, device, "Back")
                                await asyncio.sleep(1)
                                assert network.sent.count("note") == 1
                                assert len([n for n in host.notes if n["author"] == key]) == 1
                                print(
                                    "Retained the draft. Declined a duplicate. One note and one endorsement."
                                )
                            await asyncio.to_thread(capture, "discussion")
                            print("Verified endorsement and signed discussion.")
                        if away:
                            # Put just this test client in the background. Keep its process alive.
                            package = "com.canivel.kaos.localreview"
                            if platform == "ios":
                                switch = (
                                    "xcrun",
                                    "simctl",
                                    "launch",
                                    device,
                                    "com.apple.Preferences",
                                )
                                back = ("xcrun", "simctl", "launch", device, package)
                            else:
                                shell = ("adb", "-s", device, "shell")
                                switch = (*shell, "input", "keyevent", "KEYCODE_HOME")
                                back = android_launcher(device)
                            await asyncio.to_thread(command, *switch)
                            await asyncio.sleep(2)
                            quiet = len(network.sent)
                            await asyncio.sleep(6)
                            assert len(network.sent) == quiet, "Unexpected traffic while inactive"
                        host.manage("revoke", key)
                        if away:
                            await asyncio.to_thread(command, *back)
                        await asyncio.sleep(6)
                        if away:
                            assert network.sent[quiet:] == ["status"], network.sent[quiet:]
                            print("No inactive requests. One status check after return.")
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
    parser.add_argument("--relay", action="store_true")
    parser.add_argument("--denied", action="store_true")
    parser.add_argument("--ios-ui-build", type=Path)
    parser.add_argument("--interact", action="store_true")
    parser.add_argument("--interrupt", action="store_true")
    parser.add_argument(
        "--away",
        action="store_true",
        help="Revoke while a disposable test client is in the background.",
    )
    args = parser.parse_args()
    asyncio.run(probe(**vars(args)))
