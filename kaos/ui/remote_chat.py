"""One explicitly paired phone, one selected Desk project, no general Desk proxy."""

import asyncio
import json
from pathlib import Path
import secrets
import time

from kaos.harness import companion_identity
from kaos.harness.companion import Host
from kaos.harness.relay_host import Bridge


def permission_card(identifier, req):
    """Keep decision material only until the original desktop future resolves."""
    kind = str(req.get("kind") or "other")
    title = str(req.get("title") or "")
    try:
        parts = [str(req.get("preview") or "")]
        if req.get("detail") is not None:
            # Native tools sometimes include their serialized arguments in the title.
            raw = json.dumps(req["detail"], ensure_ascii=False)
            if not title.endswith(raw):
                parts.append(json.dumps(req["detail"], ensure_ascii=False, indent=2))
        detail = "\n".join(part for part in parts if part)
        if not title or len(title) > 2000 or len(detail) > 12000 or kind == "parallel run":
            raise ValueError
    except (TypeError, ValueError, RecursionError):
        return dict(
            id=identifier,
            kind=kind[:60],
            title="Review this request on the computer.",
            detail="",
            canAllow=False,
        )
    return dict(id=identifier, kind=kind[:60], title=title, detail=detail, canAllow=True)


def timeline(events):
    """A bounded recent transcript, excluding tool parameters, results and host settings."""
    rows = []
    for ev in events[-600:]:
        kind, data = ev["type"], ev["data"]
        text = ""
        if kind in ("text", "user", "history"):
            role = "user" if kind == "user" or data.get("role") == "user" else "assistant"
            text = data.get("text")
            if kind == "text" and rows and rows[-1]["kind"] == "assistant" and text:
                rows[-1]["text"] = (rows[-1]["text"] + str(text))[-10000:]
                continue
        elif kind == "text_discard":
            if rows and rows[-1]["kind"] == "assistant":
                rows.pop()
            continue
        else:
            role = "activity"
            if kind == "tool_call":
                text = "Using " + str(data.get("kind") or "tool")[:80]
            elif kind == "tool_update":
                text = "Tool finished" if data.get("ok") else "Tool failed"
            elif kind == "agent_status":
                text = " · ".join(
                    str(data[k])[:90] for k in ("name", "phase", "activity") if data.get(k)
                )
            elif kind == "model":
                text = data.get("label") or data.get("name")
            elif kind == "ask_done":
                text = {
                    "allow": "Allowed once",
                    "deny": "Denied",
                    "always": "Allowed on desktop",
                }.get(data.get("decision"), "Request closed")
            elif kind == "error":
                text = "Agent error. Check the computer for details."
            elif kind == "turn_end" and data.get("file_count"):
                text = f"{data['file_count']} file(s) changed"
            elif kind == "retry":
                text = "Retrying the model request"
            elif kind == "note" and data.get("text") == "stopped":
                text = "Stopped"
        if text:
            rows.append(dict(id=ev["seq"], kind=role, text=str(text)[-10000:]))
    size = 0
    recent = []
    for row in reversed(rows[-60:]):
        size += len(row["text"])
        if size > 32000:
            break
        recent.append(row)
    return list(reversed(recent))


class ChatHost(Host):
    roles = ("chat",)

    def __init__(self, desk, conv):
        self._initialize(desk, conv.id, time.time, lambda: desk.token)
        self.root = Path(conv.cwd).resolve()
        info = self.root.stat()
        self.identity = (info.st_dev, info.st_ino)
        self.agent = conv.agent
        self.mode = conv.session.permissions.mode
        self.chats = {conv.id: conv}
        self.selected = conv.id
        self.ticket = None
        self.revision = None
        self.event_count = 0
        self.starting = False
        self.notice = ""
        self.launch = None

    def current(self):
        self._check_owner()
        conv = self.chats[self.selected]
        try:
            info = self.root.stat()
            valid = (
                not self.service.stopping
                and not self.service.updates.restart
                and (info.st_dev, info.st_ino) == self.identity
                and self.root == self.root.resolve()
                and self.service.conversations.get(conv.id) is conv
                and not conv.closed
                and not conv.finishing
                and Path(conv.cwd).resolve() == self.root
                and self.agent == conv.agent
                and self.mode in ("ask", "plan", "readonly")
                and conv.session.permissions.mode == self.mode
            )
        except OSError:
            valid = False
        if not valid:
            self.disconnect()
            raise ValueError("Reopen the chat in Ask, Plan or Read only mode and pair again.")
        return conv

    def audit(self, action, device):
        self.store.events.log(
            self.rid, "remote_chat", dict(action=action, device=device, at=self.clock())
        )
        self.store.conn.commit()

    def view(self, *, refresh):
        conv = self.current()
        pending = [key for key, fut in conv.asks.items() if not fut.done()]
        state = (
            "starting"
            if self.starting
            else "permission"
            if pending
            else "working"
            if conv.busy
            else "ready"
        )
        # Text can arrive between a poll and a tap. Rotate the display ticket
        # on the next poll, but invalidate actions immediately on a new turn,
        # task, or permission request, even if the UI still says "working".
        revision = (conv.id, conv.task, state, tuple(pending), self.notice)
        if revision != self.revision or (refresh and len(conv.events) != self.event_count):
            self.revision = revision
            self.event_count = len(conv.events)
            self.ticket = secrets.token_hex(16)
        return conv, state, pending

    async def start_task(self, device, message):
        child = None
        try:
            child = await self.service.open(str(self.root), self.agent, phone_mode=self.mode)
            parent = self.current()
            if (
                device not in self.devices
                or parent.busy
                or child.agent != self.agent
                or Path(child.cwd).resolve() != self.root
            ):
                raise ValueError
            self.chats[child.id] = child
            self.selected = child.id
            self.service.prompt(child, message, phone=True)
        except Exception:
            self.notice = "Could not start the task. Check the project and agent on your computer."
        finally:
            self.starting = False
            if child and child.id not in self.chats:
                await self.service.finish(child)

    async def receive(self, signature, body):
        data = json.loads(body)
        if not isinstance(data, dict) or set(data) - {
            "action",
            "device",
            "sequence",
            "text",
            "ticket",
            "after",
        }:
            raise ValueError
        device = data.get("device")
        self.prune()
        peer = self.devices.get(device)
        if not peer:
            raise ValueError
        companion_identity.verify(peer, signature, body, data.get("sequence"))
        self.current()
        action = data["action"]
        if action == "leave":
            self.manage("revoke", device)
            return {"accepted": "leave"}
        if not peer["confirmed"]:
            return dict(state="pending", device=device)
        peer["expires"] = min(self.started + 3600, self.clock() + 900)
        conv, state, waiting = self.view(refresh=action == "status")
        if action == "status":
            if data.get("after") == self.ticket:
                return dict(version=1, state="unchanged", role="chat")
            return dict(
                version=1,
                role="chat",
                state=state,
                ticket=self.ticket,
                project=self.root.name,
                agent=self.agent,
                mode=self.mode,
                conversation=conv.id,
                tasks=[
                    dict(id=c.id, title=c.title or "New conversation")
                    for c in self.chats.values()
                    if not c.closed
                ],
                messages=timeline(conv.events),
                notice=self.notice,
                permission=conv.phone_requests[waiting[0]] if waiting else None,
                pendingCount=len(waiting),
            )
        stale = {"accepted": "stale"}
        text = data.get("text", "")
        if (
            not isinstance(text, str)
            or not self.ticket
            or data.get("ticket") != self.ticket
            or self.starting
        ):
            return stale
        if action in ("allow", "deny"):
            if not waiting or text != waiting[0]:
                return stale
            if action == "allow" and not conv.phone_requests[text]["canAllow"]:
                return stale
            conv.asks[text].set_result(action == "allow")
        elif action in ("send", "new"):
            if (
                state != "ready"
                or not text.strip()
                or text.lstrip().startswith("/")
                or len(text.encode()) > 3200
            ):
                return stale
            self.notice = ""
            if action == "new":
                if len(self.chats) >= 20:
                    return stale
                self.starting = True
                self.launch = asyncio.create_task(self.start_task(device, text.strip()))
            else:
                self.service.prompt(conv, text.strip(), phone=True)
        elif action == "switch":
            other = self.chats.get(text)
            if (
                state != "ready"
                or not other
                or other.closed
                or other.finishing
                or other.session.permissions.mode != self.mode
            ):
                return stale
            self.selected = text
            self.notice = ""
        elif action == "stop" and conv.busy:
            conv.stopped = True
            task = conv.task
            await conv.session.cancel()
            if task and not task.done():
                task.cancel()
        else:
            return stale
        self.revision = None
        self.ticket = None
        self.audit(action, device)
        return {"accepted": action}


class RemoteChat:
    def __init__(self, desk):
        self.desk = desk
        self.lock = asyncio.Lock()
        self.host = self.bridge = self.timer = None

    async def _end(self):
        if self.timer and self.timer is not asyncio.current_task():
            self.timer.cancel()
        self.timer = None
        host, self.host = self.host, None
        if host:
            host.disconnect()
            if host.launch and not host.launch.done():
                host.launch.cancel()
                await asyncio.gather(host.launch, return_exceptions=True)
        if self.bridge:
            await self.bridge.__aexit__(None, None, None)
            self.bridge = None

    async def close(self):
        async with self.lock:
            await self._end()

    async def watch(self):
        while True:
            await asyncio.sleep(2)
            async with self.lock:
                try:
                    self.host.current()
                    self.host.prune()
                    if self.host.devices or self.host.invites:
                        continue
                except ValueError:
                    pass
                await self._end()
                return

    async def command(self, data, *, bridge_factory=Bridge):
        async with self.lock:
            change = data.get("change", "status")
            if change != "status" and data.get("approved") is not True:
                raise ValueError("Confirm on the computer.")
            if change == "disconnect":
                await self._end()
                return {}
            result = {}
            if change == "invite":
                if self.host:
                    raise ValueError("End the current phone session first.")
                conv = self.desk.conversations.get(data.get("id"))
                if not data.get("id") and data.get("cwd"):
                    mode = self.desk.prefs()["mode"]
                    if mode not in ("ask", "readonly", "plan"):
                        raise ValueError("Choose Ask, Plan or Read only before connecting.")
                    conv = await self.desk.open(data["cwd"], phone_mode=mode)
                if not conv:
                    raise ValueError("Select a live conversation first.")
                host = ChatHost(self.desk, conv)
                host.current()
                self.host = host
                try:
                    self.bridge = await bridge_factory(host).__aenter__()
                    result["invite"] = await self.bridge.invite("chat")
                    result["port"] = self.bridge.port
                    self.timer = asyncio.create_task(self.watch())
                except BaseException:
                    await self._end()
                    raise
            elif change == "confirm" and self.host:
                self.host.manage(change, data.get("device"))
            elif change != "status":
                raise ValueError("Invalid phone session.")
            if not self.host:
                return {}
            host = self.host
            host.prune()
            conv = host.current()
            result.update(
                id=conv.id,
                title=conv.title,
                project=host.root.name,
                agent=host.agent,
                devices=[
                    dict(device=k, name=v["name"], confirmed=v["confirmed"])
                    for k, v in host.devices.items()
                ],
                expires=host.started + 3600,
            )
            return result
