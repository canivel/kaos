"""Temporary, project-bound DM listeners. Only a trusted Desk or paired phone can decide."""

import asyncio
import contextlib
import re
import secrets
import socket
import sqlite3

import uvicorn

from kaos.harness.message_gateway import PROVIDERS, direct_provider
from kaos.harness.message_host import Review
from kaos.harness.message_inbox import Inbox
from kaos.harness.message_listener import Listener, sender_for
from kaos.harness.message_replies import enqueue
from kaos.harness.message_report import mailbox
from kaos.harness.runner_report import _key
from kaos.harness.relay import Listener as LoopbackServer


def _field(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.:+/=-]{1,180}", value):
        raise ValueError("Check the app, sender and private conversation IDs.")
    return value


class ChatChannel(Listener):
    """One verified sender. Separate from the Factory listener, which stays read-only."""

    def __init__(self, host, data):
        self.host = host
        self.pending = self.turn = self.server = self.task = None
        self.closed = False
        name = _field(data, "provider")
        app, sender = _field(data, "app"), _field(data, "sender")
        channel = _field(data, "channel") if name in ("slack", "discord") else sender
        secret = data.get("secret")
        if name not in PROVIDERS or not isinstance(secret, str) or not 16 <= len(secret) <= 512:
            raise ValueError("Choose a supported app and enter the webhook credential.")
        self.transport = data.get("transport", "webhook")
        self.direct = self.transport == "direct"
        self.connected = asyncio.Event()
        self.offset = 0
        self.port = None
        provider = PROVIDERS[name]
        if self.direct:
            provider = direct_provider(name)
            pattern = r"xapp-[A-Za-z0-9_-]+" if name == "slack" else r"[0-9]+:[A-Za-z0-9_-]+"
            if not re.fullmatch(pattern, secret) or (
                name == "telegram" and secret.partition(":")[0] != app
            ):
                raise ValueError("Check the app token and ID.")
        elif self.transport != "webhook":
            raise ValueError("Choose a supported connection method.")
        if name == "discord" and not re.fullmatch(r"[a-fA-F0-9]{64}", secret):
            raise ValueError("Enter the Discord public key in hex.")
        verify = _field(data, "verify") if name == "whatsapp" else None
        send = None
        if name == "telegram" and not self.direct and not re.fullmatch(r"[0-9A-Za-z_-]+", secret):
            raise ValueError("Check the Telegram webhook secret.")
        if data.get("replies") is True:
            token = secret if self.direct and name == "telegram" else data.get("token")
            if not isinstance(token, str) or (
                name == "telegram" and token.partition(":")[0] != app
            ):
                raise ValueError("Check the access token and app ID.")
            version = data.get("version")
            if version is not None and not isinstance(version, str):
                raise ValueError("Check the API version.")
            send = sender_for(name, token, version)
        inbox = Inbox(mailbox())
        remaining = min(3600, int(host.deadline) - inbox._now())
        try:
            super().__init__(
                inbox,
                provider,
                app,
                sender,
                channel,
                bytes.fromhex(secret) if name == "discord" else secret.encode(),
                current=self.status,
                scope=dict(org="desk", project=_key(host.root), host=host.rid),
                approved=True,
                send=send,
                verify_token=verify,
                folder=host.root,
                lifetime=remaining,
            )
        except sqlite3.IntegrityError:
            raise ValueError("End the existing link to this private conversation first.") from None

    def status(self):
        conv = self.host.current()
        if self.pending:
            state = "review"
        elif self.host.starting:
            state = "starting"
        elif conv.busy:
            state = "permission" if any(not f.done() for f in conv.asks.values()) else "working"
        else:
            state = "ready"
            for event in reversed(conv.events):
                if event["type"] == "error":
                    state = "failed"
                    break
                if event["type"] == "note" and event["data"].get("text", "").startswith("stopped"):
                    state = "stopped"
                    break
                if event["type"] == "user":
                    state = "completed"
                    break
        return dict(chat=True, state=state)

    def _matches(self, action):
        conv = self.host.current()
        if self.host.starting or (action == "start" and len(self.host.chats) >= 20):
            return False
        return conv.busy if action == "stop" else not conv.busy

    def proposal(self):
        item = self.pending
        if not item or self.closed:
            return None
        req = item.request
        conv = self.host.current()
        if (
            self.inbox._now() >= req.deadline
            or self.turn is not conv.task
            or item.generation != conv.id
            or not self._matches(req.action)
        ):
            self.pending = self.turn = None
            with contextlib.suppress(PermissionError):
                self.inbox.confirm(self.conversation.link, req, approved=False)
            return None
        return dict(
            id=item.ticket,
            provider=self.provider.name,
            action=req.action,
            text=req.text,
            expires=req.deadline,
        )

    def receive(self, headers, raw):
        if self.closed:
            raise PermissionError
        conv = self.host.current()
        reviewing = bool(self.proposal())

        def validate(message):
            nonlocal reviewing
            action, text = message.command()
            if action in ("status", "result"):
                return
            if (
                reviewing
                or not self._matches(action)
                or text.startswith("/")
                or len(text.encode()) > 3200
            ):
                raise PermissionError
            reviewing = True

        link = self.conversation.link
        receipts = self.inbox.ingest(
            link, self.provider, self.app_id, self.credential, headers, raw, validate=validate
        )
        for item in receipts:
            if item["duplicate"]:
                continue
            req = self.inbox.take(link, **self.conversation.scope)
            if not req or req.identifier != item["id"]:
                raise PermissionError
            if req.action in ("status", "result"):
                if self.send:
                    enqueue(self.inbox, link, req, self.status())
                    self.ready.set()
                continue
            self.inbox.review(link, req, begin=True)
            self.turn = conv.task
            self.pending = Review(req, secrets.token_hex(16), conv.id)
        return "Review in Kaos." if self.pending else "Request received."

    def decide(self, ticket, approve):
        if not self.proposal() or self.pending.ticket != ticket:
            raise ValueError("The message expired or the current task changed.")
        req = self.pending.request
        self.pending = self.turn = None
        self.inbox.confirm(self.conversation.link, req, approved=approve)
        return req

    def app(self):
        if self.direct:
            raise RuntimeError("Direct bots cannot listen on HTTP.")
        return super().app()

    async def listen(self):
        if self.direct:
            from kaos.ui.direct_messages import run

            self.task = asyncio.create_task(run(self, self.credential.decode(), self.connected))
            started = asyncio.create_task(self.connected.wait())
            try:
                await asyncio.wait(
                    [self.task, started], timeout=10, return_when=asyncio.FIRST_COMPLETED
                )
                if not self.connected.is_set() or self.task.done():
                    raise ValueError(
                        "Could not connect. Check your bot token, app ID and delivery settings."
                    )
            finally:
                started.cancel()
                await asyncio.gather(started, return_exceptions=True)
            return
        # Pre-bind to loopback so server startup cannot fall back to a public interface.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
            self.server = LoopbackServer(
                uvicorn.Config(
                    self.app(),
                    access_log=False,
                    proxy_headers=False,
                    log_config=None,
                    ws="none",
                    lifespan="on",
                    timeout_graceful_shutdown=1,
                    limit_concurrency=12,
                )
            )
            # Uvicorn takes ownership of the duplicated socket.
            self.task = asyncio.create_task(self.server.serve(sockets=[sock.dup()]))
            async with asyncio.timeout(5):
                while not self.server.started:
                    if self.task.done():
                        raise RuntimeError("Could not start the private message listener.")
                    await asyncio.sleep(0.01)

    async def close(self):
        self.closed = True
        self.pending = self.turn = None
        if self.server:
            self.server.should_exit = True
        if self.task:
            if self.direct:
                self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        with contextlib.suppress(PermissionError):
            self.conversation.unlink()
