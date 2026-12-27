"""Short-lived browser shares, each bound to a distinct encrypted relay room."""

import asyncio
import os
import time
from urllib.parse import urlsplit

from kaos.harness.companion import digest
from kaos.harness.cloud_bridge import CloudBridge, ticket
from kaos.harness.relay import token
from kaos.harness.relay_host import Channel


class BrowserRoom(CloudBridge):
    def __init__(self, host, url, key):
        super().__init__(host, url, key)
        # Browser tickets cannot replace a chat or saved-device socket.
        self.browser_ticket = ticket(key, self.host_ticket.split(".")[1], "browser", self.expires)

    async def notify(self, socket):
        # The viewer polls only while visible. Close the room on revocation.
        while self.host.connected:
            await asyncio.sleep(1)
            if self.channel.device:
                if self.channel.device in self.host.devices:
                    continue
            elif (
                digest(self.channel.invitation) in self.host.invites
                and time.monotonic() - self.channel.created < 120
            ):
                continue
            await socket.close()
            return

    async def invite(self, role):
        if role not in ("observe", "review", "evidence"):
            raise ValueError("Browser links can observe or review a build.")
        if self.expires - time.time() < 120:
            raise ValueError("End the current session and create a new invitation.")
        secret = token()
        code = self.host.invite(role)
        self.channel = Channel(secret, code)
        self.job = asyncio.create_task(self.run())
        await asyncio.wait_for(self.ready.wait(), 15)
        target = urlsplit(self.url)
        scheme = "https" if target.scheme == "wss" else "http"
        return f"{scheme}://{target.netloc}/review#{self.browser_ticket}.{secret}.{code}"


class Rooms:
    def __init__(self):
        self.rooms = []

    async def prune(self, host):
        for room in self.rooms.copy():
            device = room.channel.device
            if device in host.devices or (
                not device
                and digest(room.channel.invitation) in host.invites
                and not room.job.done()
            ):
                continue
            self.rooms.remove(room)
            await room.__aexit__(None, None, None)

    async def close(self):
        for room in self.rooms:
            await room.__aexit__(None, None, None)
        self.rooms.clear()

    async def open(self, host, role):
        from kaos.ui.saved_phone import issuer_key

        url = os.environ.get("KAOS_REVIEW_RELAY")
        if not url or not os.getenv("KAOS_REMOTE_ISSUER"):
            raise ValueError("Configure the private review relay and issuer on this host first.")
        await self.prune(host)
        if len(self.rooms) >= 8:
            raise ValueError("Revoke a viewer before creating another link.")
        room = BrowserRoom(host, url, issuer_key())
        await room.__aenter__()
        try:
            link = await room.invite(role)
        except BaseException:
            if hasattr(room, "channel") and room.channel.invitation:
                host.invites.pop(digest(room.channel.invitation), None)
            await room.__aexit__(None, None, None)
            raise
        self.rooms.append(room)
        return link
