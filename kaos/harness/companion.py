"""Opt-in, single-build companion for loopback clients on a trusted host."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
import secrets
import socket
import time
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from kaos.harness import companion_identity
from kaos.harness.companion_link import AUDIT
from kaos.harness.companion_progress import Progress


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _frames(run):
    # Final frame on each side of the first replay only. Never forward raw
    # page responses, service fixtures, assertions or arbitrary file names.
    for scenario in run.get("browser", [])[:1]:
        for side in ("before", "after"):
            steps = scenario.get(side, {}).get("steps", [])
            if steps:
                image = steps[-1].get("image")
                if (
                    isinstance(image, str)
                    and len(image) <= 160000
                    and re.fullmatch(r"/9j/[A-Za-z0-9+/]+={0,2}", image)
                ):
                    yield dict(stage=side, image=image)


def public(run, review=False, images=False):
    result = dict(
        version=1,
        run=run["id"],
        state=run["state"],
        updated=run["updated"],
        workers=[
            dict(
                number=w["number"],
                state=w["state"],
                dependencies=w.get("after", []),
                attempts=len(w["attempts"]),
                violations=w.get("hits", 0),
            )
            for w in run["workers"]
        ],
        verified=(
            run.get("exit") == 0
            and run["state"] in ("review", "applied")
            and not run.get("unconfirmed")
            and not run.get("error")
            and all(g.get("passed") is True for g in run.get("gates", []))
            and all(b.get("after", {}).get("passed") is True for b in run.get("browser", []))
            and (
                not run.get("acceptance") or any(g.get("worker") == 0 for g in run.get("gates", []))
            )
        ),
        tests=[dict(worker=g["worker"], passed=g["passed"]) for g in run.get("gates", [])],
        browser=[
            dict(passed=x["after"]["passed"], steps=len(x["after"]["steps"]))
            for x in run.get("browser", [])
        ],
        pausing=bool(run.get("pausing")),
        usage={
            k: v
            for k, v in run.get("usage", {}).items()
            if k in ("input", "output", "tokens", "calls", "usd", "plan_calls")
            and type(v) in (int, float)
        },
    )
    if review and result["verified"]:
        result.update(patch=run["patch"], files=run["files"])
        if images:
            result["frames"] = list(_frames(run))
    return result


class Host:
    """Device secrets stay in memory. Restarting the host disconnects all peers."""

    roles = ("observe", "control", "review", "evidence")

    def __init__(self, service, rid, clock=time.time, session=lambda: None):
        self._initialize(service, rid, clock, session)
        run = service.get(rid)
        self.scope = run["scope"]
        self.generation = run.get("generation")

    def _initialize(self, service, rid, clock, session):
        self.service = service
        self.rid = rid
        self.clock = clock
        self.session = session
        self.owner = companion_identity.owner(service.afs, session)
        self.store = service.afs
        self.progress = Progress()
        self.notes = []
        self.devices = {}
        self.controller = None
        self.invites = {}
        self.started = self.last = clock()
        self.deadline = self.started + 3600
        self.connected = True

    def capture(self, run):
        if (
            self.connected
            and run["id"] == self.rid
            and run["scope"] == self.scope
            and run.get("generation") == self.generation
        ):
            self.progress.record(run)

    def _check_owner(self):
        now = self.clock()
        try:
            if (
                not self.connected
                or companion_identity.owner(self.service.afs, self.session) != self.owner
                or now < self.last
                or now >= self.deadline
            ):
                raise ValueError("The local account or review session changed.")
        except Exception:
            self.disconnect()
            raise
        self.last = now

    def current(self):
        self._check_owner()
        run = self.service.get(self.rid)
        if (
            not self.connected
            or run["scope"] != self.scope
            or run["id"] != self.rid
            or run.get("generation") != self.generation
            or not self.started <= self.clock() < self.started + 3600
        ):
            self.disconnect()
            raise ValueError("Build changed or review expired. Pair again.")
        self.capture(run)
        return run

    def prune(self):
        now = self.clock()
        self.invites = {k: v for k, v in self.invites.items() if v[0] > now}
        for device, peer in list(self.devices.items()):
            if peer["expires"] <= now:
                del self.devices[device]
                if device == self.controller:
                    self.controller = None
                self.audit("expired", device)

    def _view(self, device, peer, run):
        reviewer = peer["role"] in ("review", "evidence")
        view = public(run, reviewer, peer["role"] == "evidence")
        if (
            peer["role"] == "control"
            and self.generation
            and self.controller == device
            and run["state"] in ("preparing", "building")
        ):
            actions = ["pause", "cancel"]
        elif reviewer and view["verified"] and run["state"] == "review":
            actions = ["endorse"]
        else:
            actions = []
        revision = digest(
            json.dumps(
                [
                    device,
                    self.scope,
                    self.rid,
                    run.get("generation"),
                    run.get("tree"),
                    run["state"],
                    run["updated"],
                    digest(run.get("patch", "")),
                    digest(
                        json.dumps(
                            [view.get(k) for k in ("tests", "browser", "frames")], sort_keys=True
                        )
                    ),
                    actions,
                ],
                sort_keys=True,
            )
        )
        return view, actions, revision

    def summary(self):
        self.prune()
        if any(p.get("endorsement") for p in self.devices.values()):
            run = self.current()
            for key, peer in self.devices.items():
                if peer.get("endorsement") and peer["endorsement"] != self._view(key, peer, run)[2]:
                    peer.pop("endorsement")
        return dict(
            id=self.rid,
            inviting=bool(self.invites),
            expires=self.started + 3600,
            notes=self.notes,
            devices=[
                dict(
                    device=k,
                    name=p["name"],
                    role=p["role"],
                    confirmed=p["confirmed"],
                    controller=k == self.controller,
                    endorsed=bool(p.get("endorsement")),
                )
                for k, p in self.devices.items()
            ],
        )

    def audit(self, action, device):
        self.store.events.log(self.rid, AUDIT, dict(action=action, device=device, at=self.clock()))
        self.store.conn.commit()

    def invite(self, role="observe"):
        self.current()
        self.prune()
        if len(self.devices) >= 8:
            raise ValueError("Revoke another device first.")
        if role not in self.roles or not self.connected:
            raise ValueError("Choose observe, control, review or evidence on a running host.")
        token = secrets.token_urlsafe(32)
        self.invites = {digest(token): (self.clock() + 120, role)}
        return token

    def redeem(self, token, name, public):
        self.current()
        if (
            not isinstance(name, str)
            or not name.strip()
            or not re.fullmatch("[a-zA-Z0-9 ._-]{1,32}", name)
        ):
            raise ValueError("Invalid name")
        key = companion_identity.public_key(public)
        expires, role = self.invites.pop(digest(token), (0, None))
        if not self.connected or expires <= self.clock():
            raise ValueError("Expired invitation")
        device = secrets.token_hex(8)
        self.audit("requested_" + role, device)
        self.devices[device] = dict(
            name=name,
            role=role,
            public=key,
            sequence=0,
            confirmed=False,
            expires=self.clock() + 120,
            receipt=None,
        )
        return dict(device=device, role=role)

    def manage(self, action, device):
        self.current()
        peer = self.devices.get(device)
        if not self.connected or not peer or self.clock() >= peer["expires"]:
            raise ValueError("Device unavailable")
        if action == "confirm" and not peer["confirmed"]:
            self.audit(action, device)
            peer.update(
                confirmed=True,
                expires=min(self.started + 3600, self.clock() + 90),
                first=self.progress.cursor,
            )
        elif action == "revoke":
            self.devices.pop(device)
            self.audit(action, device)
            if self.controller == device:
                self.controller = None
        elif action == "handoff" and peer["role"] == "control" and peer["confirmed"]:
            self.audit(action, device)
            self.controller = device
            for d in self.devices.values():
                d["receipt"] = None
        else:
            raise ValueError("Invalid device operation")

    def disconnect(self):
        if not self.connected:
            return
        self.connected = False
        self.progress = Progress()
        self.notes.clear()
        self.devices.clear()
        self.invites.clear()
        self.controller = None
        self.audit("disconnect", "host")

    def say(self, device, text):
        if (
            not self.connected
            or not isinstance(text, str)
            or not text.strip()
            or len(text) > 480
            or not text.isprintable()
        ):
            raise ValueError("Enter one line of up to 480 characters.")
        if device != "host":
            peer = self.devices.get(device)
            if (
                not peer
                or not peer["confirmed"]
                or peer["expires"] <= self.clock()
                or peer["role"] not in ("review", "evidence", "control")
            ):
                raise ValueError("This role cannot discuss the build.")
        self.audit("note", device)
        sequence = self.notes[-1]["id"] + 1 if self.notes else 1
        self.notes = (self.notes + [dict(id=sequence, author=device, text=text.strip())])[-40:]

    def handle(self, signature, body):
        data = json.loads(body)
        if not isinstance(data, dict) or set(data) - {
            "sequence",
            "after",
            "action",
            "device",
            "ticket",
            "text",
        }:
            raise ValueError("Unknown field")
        device = data.get("device")
        if not isinstance(device, str):
            raise ValueError("Missing device")
        peer = self.devices.get(device)
        if not self.connected or not peer or peer["expires"] <= self.clock():
            raise ValueError("Invalid device")
        companion_identity.verify(peer, signature, body, data.get("sequence"))
        run = self.current()
        if data.get("action") == "leave":
            self.manage("revoke", device)
            return {"accepted": "leave"}
        if not peer["confirmed"]:
            return {"state": "pending", "device": device}
        peer["expires"] = min(self.started + 3600, self.clock() + 90)
        view, actions, revision = self._view(device, peer, run)
        if peer.get("endorsement") and peer["endorsement"] != revision:
            peer.pop("endorsement")
        if "endorse" in actions and peer.get("endorsement") == revision:
            actions.remove("endorse")
            view["endorsed"] = True
        action = data.get("action", "status")
        if peer["role"] in ("review", "evidence", "control"):
            view["notes"] = self.notes.copy()
        if action == "status":
            view["timeline"] = self.progress.since(data.get("after", 0), peer["first"])
            ticket = secrets.token_urlsafe(24)
            peer["receipt"] = (ticket, revision, self.clock() + 30)
            return dict(view, role=peer["role"], actions=actions, ticket=ticket)
        if peer["role"] != "observe":
            actions.append("note")
        receipt = peer.pop("receipt", None)
        if (
            not receipt
            or receipt[2] <= self.clock()
            or action not in actions
            or receipt[:2] != (data.get("ticket"), revision)
        ):
            raise ValueError("Refresh required")
        if action == "note":
            self.say(device, data.get("text"))
            return {"accepted": "note"}
        self.audit(action + "_requested", device)
        if action == "pause":
            from kaos.harness.factory import PAUSE

            self.service.afs.set_state(self.rid, PAUSE, self.generation)
        elif action == "cancel":
            self.service.afs.set_state(self.rid, "factory.stop.v1", run["generation"])
        else:
            self.service.afs.set_state(
                self.rid,
                "factory.endorsement." + device,
                dict(
                    device=device,
                    revision=revision,
                    tree=run["tree"],
                    patch=digest(run["patch"]),
                    expires=self.started + 3600,
                    generation=self.generation,
                    at=self.clock(),
                ),
            )
            peer["endorsement"] = revision
        self.audit(action, device)
        return {"accepted": action}

    async def receive(self, signature, body):
        return self.handle(signature, body)

    def app(self):
        headers = {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; connect-src 'self'; img-src data:; "
            "style-src 'unsafe-inline'; script-src 'nonce-REPLACE'; frame-ancestors 'none'; "
            "form-action 'none'; base-uri 'none'",
        }

        def check(request):
            host = request.headers.get("host", "")
            return (
                re.fullmatch(r"127\.0\.0\.1(?::[0-9]{1,5})?", host)
                and request.headers.get("origin", f"http://{host}") == f"http://{host}"
                and not request.url.query
            )

        def reject():
            return JSONResponse(
                {"error": "Reconnect or refresh."}, status_code=403, headers=headers
            )

        async def viewer(request: Request):
            if not check(request):
                return reject()
            nonce = secrets.token_urlsafe(24)
            html = (Path(__file__).parents[1] / "ui/static/companion.html").read_text(
                encoding="utf-8"
            )
            return HTMLResponse(
                html.replace("REPLACE", nonce),
                headers={k: v.replace("REPLACE", nonce) for k, v in headers.items()},
            )

        async def api(request: Request):
            try:
                if (
                    not check(request)
                    or request.headers.get("content-type") != "application/json"
                    or not 0 < int(request.headers.get("content-length", "0")) <= 4096
                    or request.headers.get("transfer-encoding")
                ):
                    return reject()
                key = request.headers.get("authorization", "")
                body = await request.body()
                if re.fullmatch("Bearer [a-zA-Z0-9_-]{43}", key):
                    data = json.loads(body)
                    if (
                        not isinstance(data, dict)
                        or data.get("action") != "pair"
                        or set(data) != {"action", "name", "public"}
                    ):
                        return reject()
                    result = self.redeem(key[7:], data["name"], data["public"])
                elif key.startswith("Device "):
                    result = await self.receive(key[7:], body)
                else:
                    return reject()
                return JSONResponse(result, headers=headers)
            except (KeyError, TypeError, ValueError, RecursionError):
                return reject()

        return Starlette(routes=[Route("/", viewer), Route("/v1/build", api, methods=["POST"])])


class Review:
    """Owned by one Desk event loop. Only the viewer is reachable through SSH."""

    def __init__(self, service, session=lambda: None):
        self.service = service
        self.session = session
        self.host = None
        self.lock = asyncio.Lock()
        from kaos.harness.browser_review import Rooms

        self.rooms = Rooms()

    async def _listen(self, rid):
        import uvicorn

        class Listener(uvicorn.Server):
            # The outer Desk server owns process signal handling.
            def capture_signals(self):
                return contextlib.nullcontext()

            def install_signal_handlers(self):
                pass

        host = Host(self.service, rid, session=self.session)
        server = Listener(
            uvicorn.Config(
                host.app(),
                host="127.0.0.1",
                access_log=False,
                proxy_headers=False,
                log_config=None,
                ws="none",
                lifespan="off",
                timeout_graceful_shutdown=2,
                limit_concurrency=32,
            )
        )
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
            self.host, self.server = host, server
            self.bridge = None
            self.service.on_progress = host.capture
            self.task = asyncio.create_task(self._serve(host, server, sock))
            async with asyncio.timeout(5):
                while not server.started:
                    if self.task.done():
                        await self.task
                        raise RuntimeError("Review listener did not start.")
                    await asyncio.sleep(0.02)
        except BaseException:
            server.should_exit = True
            sock.close()
            self.host = None
            raise

    async def _serve(self, host, server, sock):
        async def watch():
            idle = 0
            while not server.should_exit:
                await asyncio.sleep(1)
                try:
                    host.current()
                    host.prune()
                    await self.rooms.prune(host)
                    # Give the final viewer two polls to learn access was revoked.
                    idle = idle + 1 if not host.devices and not host.invites else 0
                    if idle >= 5:
                        break
                except Exception:
                    break
            server.should_exit = True
            host.disconnect()

        timer = asyncio.create_task(watch())
        try:
            await server.serve(sockets=[sock])
        finally:
            timer.cancel()
            await asyncio.gather(timer, return_exceptions=True)
            await self.rooms.close()
            if self.bridge:
                await self.bridge.__aexit__(None, None, None)
                self.bridge = None
            sock.close()
            if self.service.on_progress == host.capture:
                self.service.on_progress = None
            if self.host is host:
                self.host = None
            host.disconnect()

    async def _close(self):
        if self.host:
            self.server.should_exit = True
            try:
                self.host.disconnect()
            finally:
                await self.task

    async def close(self):
        async with self.lock:
            await self._close()

    async def command(self, rid, data):
        async with self.lock:
            action = data.get("change", "status")
            if action != "status" and data.get("approved") is not True:
                raise ValueError("Confirm this action on the host.")
            if action == "disconnect":
                if self.host and rid == self.host.rid:
                    await self._close()
                return {}
            if self.host and self.host.rid != rid:
                if action == "status":
                    return {"other": self.host.rid}
                raise ValueError("Close the other review first.")
            if action == "invite" and not self.host:
                if data.get("role", "observe") not in ("observe", "review", "evidence", "control"):
                    raise ValueError("Unknown role.")
                await self._listen(rid)
            host = self.host
            if not host:
                if action == "status":
                    return {}
                raise ValueError("Start a review first.")
            host.current()
            result = {"port": self.port}
            if action == "invite":
                role = data.get("role", "observe")
                if data.get("transport", "direct") == "relay":
                    from kaos.harness.relay_host import Bridge

                    if self.bridge is None:
                        self.bridge = await Bridge(host).__aenter__()
                    result["invite"] = await self.bridge.invite(role)
                    result["relay_port"] = self.bridge.port
                elif data.get("transport") == "browser":
                    try:
                        result["invite"] = await self.rooms.open(host, role)
                    except (TimeoutError, OSError, RuntimeError) as exc:
                        raise ValueError(
                            "Review relay unavailable. Check the private host configuration."
                        ) from exc
                elif data.get("transport", "direct") == "direct":
                    result["invite"] = host.invite(role)
                else:
                    raise ValueError("Unknown review transport.")
            elif action == "note":
                host.say("host", data.get("text"))
            elif action != "status":
                host.manage(action, data.get("device"))
            return dict(result, **host.summary())
