"""Opt-in loopback webhook for a single private conversation and a single build."""

import asyncio
import contextlib
import hmac
import http.client
import json
import re

from cryptography.exceptions import InvalidSignature
from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from kaos.harness.message_gateway import verify_discord, verify_slack
from kaos.harness.message_host import Conversation
from kaos.harness.message_replies import Refused, deliver


def sender_for(name, token, version=None):
    """Use only fixed HTTPS destinations. Telegram embeds a token in the path.
    Avoid request logging, redirects, proxies, implicit retries and raw errors.
    """
    if not re.fullmatch(r"[A-Za-z0-9_.:=-]{12,2048}", token):
        raise ValueError("Invalid bot credential.")
    if name == "whatsapp" and not re.fullmatch(r"v[0-9]{1,3}\.0", version or ""):
        raise ValueError("Provide the Graph API version configured for your app.")
    if name not in ("telegram", "slack", "whatsapp", "discord"):
        raise ValueError("Unsupported provider.")

    def send(app, sender, channel, receipt):
        if receipt.get("chat") is True:
            text = "Kaos · " + {
                "review": "Review a message in Kaos.",
                "permission": "Permission needed. Open Kaos to review.",
                "ready": "Ready for a task.",
                "working": "The agent is working.",
                "starting": "Starting a task.",
                "stopped": "Task stopped.",
                "failed": "Task failed. Open Kaos for details.",
                "completed": "Turn finished. Review the result in Kaos.",
            }.get(receipt["state"], "Status unavailable.")
        else:
            text = (
                "Kaos · {state}\n{finished}/{assignments} assignments complete\n"
                "{passed}/{checks} checks passed"
            ).format(**receipt)
        headers = {"Content-Type": "application/json"}
        if name == "telegram":
            domain, path = "api.telegram.org", "/bot" + token + "/sendMessage"
            body = dict(chat_id=channel, text=text)
        elif name == "slack":
            domain, path = "slack.com", "/api/chat.postMessage"
            headers["Authorization"] = "Bearer " + token
            body = dict(
                channel=channel, text=text, mrkdwn=False, unfurl_links=False, unfurl_media=False
            )
        elif name == "discord":
            if not channel.isascii() or not channel.isdecimal():
                return Refused()
            domain, path = "discord.com", "/api/v10/channels/" + channel + "/messages"
            headers["Authorization"] = "Bot " + token
            body = dict(content=text, allowed_mentions=dict(parse=[]))
        else:
            if not app.isascii() or not app.isdecimal():
                return Refused()
            domain, path = "graph.facebook.com", f"/{version}/{app}/messages"
            headers["Authorization"] = "Bearer " + token
            body = dict(messaging_product="whatsapp", to=sender, type="text", text=dict(body=text))
        conn = http.client.HTTPSConnection(domain, timeout=5)
        try:
            conn.request("POST", path, json.dumps(body).encode(), headers)
            reply = conn.getresponse()
            if reply.status == 429:
                delay = reply.getheader("Retry-After", "")
                return Refused(int(delay) if re.fullmatch("[0-9]{1,3}", delay) else None)
            if reply.status in (400, 401, 403, 404):
                return Refused()
            if reply.status != 200:
                return None
            data = json.loads(reply.read(65536))
            if name in ("telegram", "slack"):
                if data.get("ok") is False:
                    return Refused()
                return True if data.get("ok") is True else None
            if name == "discord":
                return True if data.get("id") and data.get("channel_id") == channel else None
            return True if data["messages"][0]["id"] else None
        except Exception:
            return None
        finally:
            conn.close()

    return send


class Listener:
    def __init__(
        self,
        inbox,
        provider,
        app,
        sender,
        channel,
        credential,
        *,
        current,
        scope,
        approved,
        send=None,
        verify_token=None,
        folder=None,
        lifetime=3600,
    ):
        self.ready = asyncio.Event()
        self.expires = inbox._now() + lifetime
        self.inbox, self.provider, self.app_id = inbox, provider, app
        self.sender, self.channel, self.credential = sender, channel, credential
        self.send, self.verify_token = send, verify_token
        if len(credential) < 16 or (provider.name == "discord" and len(credential) != 32):
            raise ValueError("Check the webhook credential.")
        link = inbox.pair(
            provider,
            app,
            sender,
            channel,
            **scope,
            approved=approved,
            display_folder=folder,
            lifetime=lifetime,
        )
        self.conversation = Conversation(inbox, link, **scope, current=current, replies=bool(send))

    def flush(self):
        return deliver(
            self.inbox,
            self.conversation.link,
            self.provider,
            self.app_id,
            self.sender,
            self.channel,
            self.send,
        )

    def has_waiting(self):
        with self.inbox._db() as db:
            return (
                db.execute(
                    "SELECT 1 FROM outbox WHERE handle=? AND state='waiting' AND deadline>? LIMIT 1",
                    (self.conversation.link.handle, self.inbox._now()),
                ).fetchone()
                is not None
            )

    @contextlib.asynccontextmanager
    async def lifespan(self, app):
        async def outbound():
            while self.send:
                await self.ready.wait()
                self.ready.clear()
                while True:
                    try:
                        state = await asyncio.to_thread(self.flush)
                    except PermissionError:
                        return
                    if state is None and not self.has_waiting():
                        break
                    await asyncio.sleep(1)

        task = asyncio.create_task(outbound())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            with contextlib.suppress(PermissionError):
                self.conversation.unlink()

    def receive(self, headers, raw):
        receipts = self.inbox.ingest(
            self.conversation.link,
            self.provider,
            self.app_id,
            self.credential,
            headers,
            raw,
            allowed=("status", "result"),
        )
        for receipt in receipts:
            if not receipt["duplicate"]:
                self.conversation.poll()
                self.ready.set()
        return "Status requested." if self.send else "Local test received."

    async def webhook(self, request):
        deny = Response(status_code=403)
        if self.inbox._now() >= self.expires:
            return deny
        name = self.provider.name
        if "origin" in request.headers or not re.fullmatch(
            r"127\.0\.0\.1(:[0-9]{1,5})?", request.headers.get("host", "")
        ):
            return deny
        if request.method == "GET":
            q = request.query_params
            if (
                name == "whatsapp"
                and self.verify_token
                and q.get("hub.mode") == "subscribe"
                and hmac.compare_digest(
                    q.get("hub.verify_token", "").encode(), self.verify_token.encode()
                )
                and re.fullmatch("[0-9]{1,128}", q.get("hub.challenge", ""))
            ):
                return PlainTextResponse(q["hub.challenge"])
            return deny
        if (
            request.url.query
            or request.headers.get("content-type", "").split(";")[0].strip() != "application/json"
        ):
            return deny
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 65536:
                return Response(status_code=413)
            body.extend(chunk)
        raw = bytes(body)
        headers = request.headers
        now = self.inbox._now()
        signed = False
        try:
            if name == "slack":
                data = verify_slack(self.credential, headers, raw, now)
                if data.get("type") == "url_verification":
                    return JSONResponse({"challenge": data["challenge"]})
            if name == "discord":
                data = verify_discord(self.credential, headers, raw, now)
                signed = True
                if data.get("type") == 1 and data.get("application_id", self.app_id) == self.app_id:
                    return JSONResponse({"type": 1})
            acknowledgement = self.receive(headers, raw)
            if name == "discord":
                return JSONResponse(
                    {
                        "type": 4,
                        "data": {
                            "content": acknowledgement,
                            "flags": 64,
                        },
                    }
                )
            return Response(status_code=200)
        except (
            InvalidSignature,
            ValueError,
            KeyError,
            AttributeError,
            PermissionError,
            TypeError,
            RecursionError,
        ):
            return Response(status_code=401 if name == "discord" and not signed else 403)

    def app(self):
        return Starlette(
            routes=[Route("/webhook", self.webhook, methods=["GET", "POST"])],
            lifespan=self.lifespan,
        )
