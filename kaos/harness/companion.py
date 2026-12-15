"""Opt-in, single-build companion for loopback clients on a trusted host."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

AUDIT = "factory.companion.v1"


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
        verified=run.get("exit") == 0 and run["state"] in ("review", "applied"),
        tests=[dict(worker=g["worker"], passed=g["passed"]) for g in run.get("gates", [])],
        browser=[
            dict(passed=x["after"]["passed"], steps=len(x["after"]["steps"]))
            for x in run.get("browser", [])
        ],
        pausing=bool(run.get("pausing")),
        usage={k: v for k, v in run.get("usage", {}).items() if isinstance(v, (int, float))},
    )
    if review and result["verified"]:
        result.update(patch=run["patch"], files=run["files"])
        if images:
            result["frames"] = list(_frames(run))
    return result


class Host:
    """Device secrets stay in memory. Restarting the host disconnects all peers."""

    def __init__(self, service, rid, clock=time.time):
        self.service = service
        self.rid = rid
        self.clock = clock
        self.scope = service.get(rid)["scope"]
        self.notes = []
        self.devices = {}
        self.controller = None
        self.invites = {}
        self.started = clock()
        self.connected = True

    def audit(self, action, device):
        self.service.afs.events.log(
            self.rid, AUDIT, dict(action=action, device=device, at=self.clock())
        )
        self.service.afs.conn.commit()

    def invite(self, role):
        if role not in ("observe", "control", "review", "evidence") or not self.connected:
            raise ValueError("Choose observe, control, review or evidence on a running host.")
        token = secrets.token_urlsafe(32)
        self.invites[digest(token)] = (self.clock() + 120, role)
        return token

    def redeem(self, token, name):
        if not isinstance(name, str) or not re.fullmatch("[a-zA-Z0-9 ._-]{1,32}", name):
            raise ValueError("Invalid name")
        expires, role = self.invites.pop(digest(token), (0, None))
        if not self.connected or expires <= self.clock():
            raise ValueError("Expired invitation")
        key = secrets.token_urlsafe(32)
        device = secrets.token_hex(8)
        self.devices[device] = dict(
            name=name,
            role=role,
            key=digest(key),
            confirmed=False,
            expires=self.clock() + 120,
            receipt=None,
        )
        self.audit("requested_" + role, device)
        return dict(device=device, secret=key, role=role)

    def manage(self, action, device):
        peer = self.devices.get(device)
        if not self.connected or not peer or self.clock() >= peer["expires"]:
            raise ValueError("Device unavailable")
        if action == "confirm" and not peer["confirmed"]:
            peer.update(confirmed=True, expires=self.clock() + 3600)
        elif action == "revoke":
            self.devices.pop(device)
            if self.controller == device:
                self.controller = None
        elif action == "handoff" and peer["role"] == "control" and peer["confirmed"]:
            self.controller = device
            for d in self.devices.values():
                d["receipt"] = None
        else:
            raise ValueError("Invalid device operation")
        self.audit(action, device)

    def disconnect(self):
        self.connected = False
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

    def handle(self, token, data):
        device = data.get("device")
        if not isinstance(device, str):
            raise ValueError("Missing device")
        peer = self.devices.get(device)
        if (
            not self.connected
            or not peer
            or not secrets.compare_digest(peer["key"], digest(token))
            or peer["expires"] <= self.clock()
        ):
            raise ValueError("Invalid device")
        if not peer["confirmed"]:
            return {"state": "pending", "device": device}
        run = self.service.get(self.rid)
        if run["scope"] != self.scope:
            raise ValueError("Project changed")
        reviewer = peer["role"] in ("review", "evidence")
        view = public(run, reviewer, peer["role"] == "evidence")
        if (
            peer["role"] == "control"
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
        action = data.get("action", "status")
        if peer["role"] in ("review", "evidence", "control"):
            view["notes"] = self.notes.copy()
        if action == "status":
            ticket = secrets.token_urlsafe(24)
            peer["receipt"] = (ticket, revision, self.clock() + 30)
            return dict(view, role=peer["role"], actions=actions, ticket=ticket)
        if action == "note":
            receipt = peer.pop("receipt", None)
            if not receipt or receipt[0] != data.get("ticket") or receipt[2] <= self.clock():
                raise ValueError("Refresh required")
            self.say(device, data.get("text"))
            return {"accepted": "note"}
        receipt = peer.pop("receipt", None)
        if (
            not receipt
            or receipt[2] <= self.clock()
            or action not in actions
            or receipt[:2] != (data.get("ticket"), revision)
        ):
            raise ValueError("Refresh required")
        if action == "pause":
            self.service.pause(self.rid)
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
                    at=self.clock(),
                ),
            )
        self.audit(action, device)
        return {"accepted": action}

    def app(self):
        async def api(request: Request):
            headers = {"Cache-Control": "no-store"}
            try:
                if (
                    request.headers.get("origin") is not None
                    or request.headers.get("content-type") != "application/json"
                    or not 0 < int(request.headers.get("content-length", "0")) <= 4096
                    or request.headers.get("transfer-encoding")
                ):
                    raise ValueError()
                key = request.headers.get("authorization", "")
                if not re.fullmatch("Bearer [a-zA-Z0-9_-]{43}", key):
                    raise ValueError()
                data = await request.json()
                if not isinstance(data, dict):
                    raise ValueError()
                if data.get("action") == "pair":
                    result = self.redeem(key[7:], data.get("name"))
                else:
                    result = self.handle(key[7:], data)
                return JSONResponse(result, headers=headers)
            except (KeyError, TypeError, ValueError):
                return JSONResponse(
                    {"error": "Pair again or refresh the build."}, status_code=403, headers=headers
                )

        return Starlette(routes=[Route("/v1/build", api, methods=["POST"])])
