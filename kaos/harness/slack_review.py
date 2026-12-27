"""One live Factory conversation per opted-in Slack job, confirmed in each member's DM."""

import asyncio
from kaos import Kaos
from kaos.harness.companion import Host
from kaos.harness.browser_review import Rooms
from kaos.harness.factory import Factory
from kaos.harness.slack_admin import require, audit


class Discussion:
    def __init__(self, hub, job, scope, rid):
        self.hub, self.job, self.scope = hub, job, scope
        self.db = Kaos(str(hub.engine.path(scope)))
        try:
            self.host = Host(Factory(self.db, None), rid)
        except Exception:
            self.db.close()
            raise
        self.rooms = Rooms()
        self.participants = {}
        original = self.host.receive

        async def admitted(signature, body):
            import json

            device = json.loads(body).get("device")
            for uid, room in list(self.participants.items()):
                if room.channel.device == device and device:
                    try:
                        self.valid(uid)
                    except PermissionError as exc:
                        raise ValueError("Revoked") from exc
                    return await original(signature, body)
            raise ValueError("No grant")

        self.host.receive = admitted
        self.task = asyncio.create_task(self.watch())

    def valid(self, uid):
        with self.hub.db() as db:
            require(db, uid)
            row = db.execute(
                "SELECT uid,reviewer FROM jobs WHERE id=? AND policy=? AND run=? AND state IN ('running','review','applied','failed')",
                (self.job, self.hub.version, self.host.rid),
            ).fetchone()
            if not row:
                raise PermissionError
            require(db, *row)
        return True

    async def watch(self):
        try:
            while self.host.connected:
                await asyncio.sleep(1)
                self.host.current()
                self.host.prune()
                for uid, room in list(self.participants.items()):
                    try:
                        self.valid(uid)
                    except PermissionError:
                        self.drop(uid)
                await self.rooms.prune(self.host)
                if not self.host.devices and not self.host.invites:
                    break
        except (ValueError, PermissionError):
            pass
        finally:
            self.hub.discussions.pop(self.job, None)
            try:
                self.host.disconnect()
                await self.rooms.close()
            finally:
                self.db.close()

    def drop(self, user):
        room = self.participants.pop(user, None)
        if not room:
            return
        if room.channel.device:
            if room.channel.device in self.host.devices:
                self.host.manage("revoke", room.channel.device)
        else:
            from kaos.harness.companion import digest

            self.host.invites.pop(digest(room.channel.invitation), None)

    async def command(self, user, cmd, device, reviewer):
        self.valid(user)
        if cmd == "leave":
            self.drop(user)
            return "Browser access ended."
        if cmd == "confirm":
            room = self.participants.get(user)
            if not room or not device or room.channel.device != device:
                return "Check the ID in your own browser."
            self.host.manage("confirm", device)
            with self.hub.db() as db:
                audit(db, self.hub.now(), "browser_confirmed", user, self.job)
            return "Browser connected. Type leave " + self.job + " to disconnect."
        self.drop(user)
        if self.host.invites:
            return "Another member is pairing. Try again in two minutes."
        link = await self.rooms.open(self.host, "review" if reviewer else "observe")
        self.participants[user] = self.rooms.rooms[-1]
        self.valid(user)
        return f"Personal review link · expires in two minutes. Do not forward.\n{link}\nOpen it, then type confirm {self.job} DEVICE_ID using the ID shown in your browser."


async def handle(hub, scope, spec, user, cmd, arg):
    from kaos.harness.slack_host import DENIED

    job, _, device = arg.partition(" ")
    if not spec.get("browser_review") or not scope.startswith("project:"):
        return DENIED
    async with hub.review_lock:
        with hub.db() as db:
            require(db, user)
            row = db.execute(
                "SELECT run,uid,reviewer FROM jobs WHERE id=? AND scope=? AND policy=? AND state IN ('running','review','applied','failed')",
                (job, scope, hub.version),
            ).fetchone()
            if not row or not row["run"]:
                return DENIED
            require(db, row["uid"], row["reviewer"])
        session = hub.discussions.get(job)
        if not session:
            if cmd != "watch" or len(hub.discussions) >= 32:
                return DENIED
            session = hub.discussions[job] = Discussion(hub, job, scope, row["run"])
        return await session.command(
            user, cmd, device, user in spec.get("reviewers", []) and user != row["uid"]
        )
