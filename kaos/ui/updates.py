"""Background checks for stable Kaos Desktop releases. Never install from a URL supplied by the UI."""
from __future__ import annotations

import asyncio
import json
import time

from kaos import __version__, _updates as boot

LATEST = "https://api.github.com/repos/canivel/kaos/releases/latest"
DOWNLOAD = "https://github.com/canivel/kaos/releases/download/"
INTERVAL = 6 * 60 * 60


async def fetch(url, limit):
    import httpx
    chunks = bytearray()
    async with httpx.AsyncClient(timeout=12, follow_redirects=True, max_redirects=5) as client:
        async with client.stream("GET", url, headers={"User-Agent": "Kaos-Desktop"}) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes(65536):
                if len(chunks) + len(chunk) > limit:
                    raise ValueError("Oversized response")
                chunks.extend(chunk)
    return bytes(chunks)


def release(data):
    tag = data["tag_name"]
    if data.get("draft") or data.get("prerelease") or not tag.startswith("desktop-v"):
        raise ValueError("Not a stable desktop release")
    number = tag.removeprefix("desktop-v")
    if boot.version(number) <= boot.version(__version__):
        return None, 0
    name = f"Kaos-{number}-{boot.RUNTIME}.kupdate"
    for asset in data["assets"]:
        if asset["name"] == name and asset["state"] == "uploaded" and 64 < asset["size"] <= boot.LIMIT:
            return number, asset["size"]
    return number, 0


class Updates:
    def __init__(self, desk):
        self.desk = desk
        self.state = {"phase": "idle", "current": __version__, "packaged": bool(boot.RUNTIME),
                      "latest": None, "size": 0}
        self.job = None
        self.generation = 0
        self.restart = None
        self.resume = None

    def status(self):
        from kaos.ui.restart import available
        return {**self.state, "native": available(self.desk), "automatic": self.desk.prefs()["auto_update"]}

    async def schedule(self):
        if not boot.RUNTIME:
            return
        await asyncio.sleep(8)
        while True:
            self.start("background")
            await asyncio.sleep(INTERVAL)

    def start(self, action):
        if self.restart or (self.job and not self.job.done()):
            return
        self.state.update(phase="checking")
        self.job = asyncio.create_task(self.check(action, self.generation))

    async def close(self, timer):
        # Multiple ASGI lifespans may share Desk while owning different loops.
        # Only the lifespan that created a task can cancel and await it.
        tasks = [timer]
        if self.job is not None and self.job.get_loop() is asyncio.get_running_loop():
            tasks.append(self.job)
            self.job = None
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def configure(self, enabled):
        if not isinstance(enabled, bool):
            raise ValueError("Expected an on or off setting.")
        if not enabled:
            self.generation += 1
            if boot.RUNTIME:
                (boot.directory() / "pending").unlink(missing_ok=True)
            if self.state["phase"] == "ready":
                self.state.update(phase="available")
        self.desk.save_prefs({"auto_update": enabled})
        if enabled and boot.RUNTIME:
            self.start("background")

    async def check(self, action, generation):
        try:
            async with asyncio.timeout(30):
                data = json.loads(await fetch(LATEST, 1024 * 1024))
            number, size = release(data)
            self.state.update(latest=number, size=size, checked=int(time.time()))
            if not number:
                self.state.update(phase="current")
                return
            if not size or not boot.RUNTIME:
                self.state.update(phase="installer")
                return
            if await asyncio.to_thread(boot.installed, "pending") == number:
                self.state.update(phase="ready")
                return
            attempted = boot.directory() / "attempted"
            if action != "install":
                if attempted.exists() and attempted.read_bytes() == number.encode():
                    self.state.update(phase="reverted")
                    return
                if not self.desk.prefs()["auto_update"]:
                    self.state.update(phase="available")
                    return
            self.state.update(phase="downloading")
            url = f"{DOWNLOAD}desktop-v{number}/Kaos-{number}-{boot.RUNTIME}.kupdate"
            async with asyncio.timeout(120):
                blob = await fetch(url, size)
            if len(blob) != size:
                raise ValueError("Incomplete update")
            await asyncio.to_thread(boot.verify, blob, number)
            if generation != self.generation:
                self.state.update(phase="available")
                return
            # No await between the preference check and the atomic rename.
            boot.atomic(boot.directory() / "pending", blob)
            self.state.update(phase="ready")
        except Exception:
            self.state.update(phase="error")
