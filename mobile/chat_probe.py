"""Exercise an isolated, encrypted mobile conversation using the real Desk permissions."""

import argparse
import asyncio
import os
from pathlib import Path
import tempfile

from mobile.probe import command, launch, press
from tests.test_remote_chat import make_desk


async def android(device, host, root):
    async def tap(label):
        await asyncio.to_thread(press, device, label)

    async with asyncio.timeout(65):
        await asyncio.sleep(1)
        await tap("New task")
        await tap("Describe the new task")
        shell = ("adb", "-s", device, "shell", "input")
        await asyncio.to_thread(command, *shell, "text", "Edit%sthe%sgreeting")
        await asyncio.to_thread(command, *shell, "keyevent", "KEYCODE_BACK")
        await tap("Start task")
        while not host.current().asks:
            await asyncio.sleep(0.1)
        await asyncio.sleep(2)
        await tap("Review request")
        await tap("Allow once")
        while not (root / "greeting.txt").exists() or host.current().busy:
            await asyncio.sleep(0.2)
        assert len(host.chats) == 2
        assert (root / "greeting.txt").read_text() == "Welcome to Kaos\n"
        print("Verified Android task creation and edit approval.")


async def exercise(device, build):
    is_android = device.startswith("emulator-")
    if not is_android and build is None:
        raise ValueError("Pass the iOS test build directory.")

    with tempfile.TemporaryDirectory(prefix="kaos-phone-") as temp:
        base = Path(temp)
        os.environ["KAOS_HOME"] = str(base / "home")
        desk, root = make_desk(base)
        try:
            conv = await desk.open(str(root))
            inv = await desk.phone.command(dict(change="invite", id=conv.id, approved=True))
            await asyncio.to_thread(
                launch, "android" if is_android else "ios", device, inv["port"], inv["invite"]
            )
            host = desk.phone.host
            async with asyncio.timeout(20):
                while not host.devices:
                    await asyncio.sleep(0.1)
            identifier, peer = next(iter(host.devices.items()))
            assert peer["name"] == ("Kaos Android" if is_android else "Kaos iOS")
            await desk.phone.command(dict(change="confirm", approved=True, device=identifier))
            async with asyncio.timeout(15):
                while not host.ticket:
                    await asyncio.sleep(0.1)
            if is_android:
                await android(device, host, root)
                return
            proc = await asyncio.create_subprocess_exec(
                "xcodebuild",
                "-project",
                "mobile/ios/KaosReview.xcodeproj",
                "-scheme",
                "KaosChatProbe",
                "-destination",
                "id=" + device,
                "-derivedDataPath",
                str(build),
                "-parallel-testing-enabled",
                "NO",
                "test-without-building",
            )
            if await proc.wait():
                raise AssertionError("Mobile UI exercise failed")
            assert len(host.chats) == 2 and host.selected != conv.id
            assert (root / "greeting.txt").read_text() == "Welcome to Kaos\n"
            live = host.current()
            assert not live.busy and not live.asks
            assert [e["data"]["decision"] for e in live.events if e["type"] == "ask_done"] == [
                "allow",
                "deny",
            ]
            assert [e["data"]["text"] for e in live.events if e["type"] == "user"] == [
                "Edit the greeting",
                "Edit it again",
                "Wait here",
            ]
            assert any(
                e["type"] == "note" and e["data"].get("text") == "stopped" for e in live.events
            )
            print("Verified task creation, one edit, one denial, follow-up and stop.")
            await desk.phone.command(dict(change="disconnect", approved=True))
        finally:
            await desk.shutdown()
            desk.afs.close()
            if is_android and "inv" in locals():
                command("adb", "-s", device, "reverse", "--remove", "tcp:" + str(inv["port"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("device")
    parser.add_argument("build", type=Path, nargs="?")
    args = parser.parse_args()
    asyncio.run(exercise(args.device, args.build))
