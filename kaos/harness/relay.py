"""Ephemeral relay service. The broker handles opaque bytes and separate capabilities.

Run on loopback for the 4.0 trial. The issuer is supplied by the local launcher.
There is deliberately no public enrollment, persistent queue or default cloud URL.
"""

import asyncio
import contextlib
from dataclasses import dataclass, field
import re
import os
from pathlib import Path
import json
import tempfile
import stat
import secrets
import socket
import time

from starlette.applications import Starlette
from starlette.requests import ClientDisconnect
from starlette.responses import Response
from starlette.routing import Route
import uvicorn


def token():
    return secrets.token_urlsafe(32)


@dataclass(eq=False)
class Slot:
    expires: float
    available: asyncio.Event = field(default_factory=asyncio.Event)
    pending: bytes | None = None
    reply: asyncio.Future | None = None
    polling: bool = False

    def close(self):
        self.available.set()
        if self.reply and not self.reply.done():
            self.reply.set_result(None)


def response(status, data=b""):
    return Response(
        data, status, headers={"Cache-Control": "no-store"}, media_type="application/octet-stream"
    )


class Broker:
    def __init__(self, issuer, *, clock=time.monotonic, limit=8):
        self.issuer, self.clock, self.limit = issuer, clock, limit
        self.clients, self.workers = {}, {}

    def remove(self, worker):
        client = self.workers.pop(worker)
        self.clients.pop(client).close()

    def prune(self):
        for worker, client in list(self.workers.items()):
            if self.clients[client].expires <= self.clock():
                self.remove(worker)

    async def route(self, request):
        op = request.path_params["op"]
        auth = request.headers.getlist("authorization")
        if (
            len(auth) != 1
            or not re.fullmatch(r"Relay [A-Za-z0-9_-]{43}", auth[0])
            or request.url.query
            or "origin" in request.headers
            or not re.fullmatch(r"127\.0\.0\.1(:\d{1,5})?", request.headers.get("host", ""))
            or "transfer-encoding" in request.headers
        ):
            return response(403)
        key = auth[0][6:]
        self.prune()
        if op == "open" and secrets.compare_digest(self.issuer, key):
            if len(self.clients) >= self.limit:
                return response(429)
            worker, client = token(), token()
            self.clients[client] = Slot(self.clock() + 3600)
            self.workers[worker] = client
            return response(200, (worker + "." + client).encode())
        slot = self.clients.get(key if op == "send" else self.workers.get(key))
        if not slot:
            return response(403)
        if op == "close":
            self.remove(key)
            return response(204)
        if op == "pull":
            if slot.polling:
                return response(409)
            slot.polling = True
            try:
                await asyncio.wait_for(slot.available.wait(), min(15, slot.expires - self.clock()))
            except TimeoutError:
                return response(204)
            finally:
                slot.polling = False
            slot.available.clear()
            if slot.expires <= self.clock() or key not in self.workers:
                return response(403)
            return response(200, slot.pending) if slot.pending else response(204)
        if op not in ("send", "reply"):
            return response(403)
        length = request.headers.get("content-length", "")
        if not re.fullmatch("[0-9]{1,7}", length) or not 28 <= int(length) <= (
            5000 if op == "send" else 4_000_020
        ):
            return response(413)
        body = bytearray()
        try:
            async for chunk in request.stream():
                if len(body) + len(chunk) > int(length):
                    return response(413)
                body.extend(chunk)
        except ClientDisconnect:
            return response(400)
        body = bytes(body)
        if (
            len(body) != int(length)
            or slot.expires <= self.clock()
            or slot not in self.clients.values()
        ):
            return response(403)
        if op == "reply":
            if not slot.pending or slot.reply.done() or body[:16] != slot.pending[:16]:
                return response(409)
            slot.reply.set_result(body[16:])
            return response(204)
        if slot.pending:
            return response(409)
        slot.pending = secrets.token_bytes(16) + body
        slot.reply = asyncio.get_running_loop().create_future()
        slot.available.set()
        try:
            data = await asyncio.wait_for(slot.reply, 5)
            return response(200, data) if data and slot.expires > self.clock() else response(403)
        except TimeoutError:
            return response(504)
        finally:
            slot.available.clear()
            slot.pending = slot.reply = None

    def app(self):
        return Starlette(routes=[Route("/v1/relay/{op}", self.route, methods=["POST"])])


class Pool:
    """One bounded allocation per temporary workspace. Only the launcher enrolls owners."""

    def __init__(self, count=1, *, limit=8):
        if type(count) is not int or not 1 <= count <= 4:
            raise ValueError("Choose one to four test workspaces.")
        self.workspaces = {}
        for _ in range(count):
            issuer = token()
            self.workspaces[issuer] = Broker(issuer, limit=limit)

    def revoke(self, issuer):
        broker = self.workspaces.pop(issuer)
        for worker in list(broker.workers):
            broker.remove(worker)

    async def route(self, request):
        auth = request.headers.get("authorization", "")
        key = auth.removeprefix("Relay ")
        for broker in self.workspaces.values():
            if key == broker.issuer or key in broker.workers or key in broker.clients:
                return await broker.route(request)
        return response(403)

    def app(self):
        return Starlette(routes=[Route("/v1/relay/{op}", self.route, methods=["POST"])])


class Listener(uvicorn.Server):
    def capture_signals(self):
        return contextlib.nullcontext()

    def install_signal_handlers(self):
        pass


@contextlib.asynccontextmanager
async def loopback(app, concurrency=32):
    server = Listener(
        uvicorn.Config(
            app,
            access_log=False,
            proxy_headers=False,
            log_config=None,
            ws="none",
            lifespan="off",
            timeout_graceful_shutdown=1,
            limit_concurrency=concurrency,
        )
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Local relay failed to start.")
                    await asyncio.sleep(0.01)
            yield sock.getsockname()[1]
        finally:
            server.should_exit = True
            await task


@contextlib.asynccontextmanager
async def serve(pool):
    async with loopback(pool.app(), 32 * len(pool.workspaces)) as port:
        try:
            yield port
        finally:
            for issuer in list(pool.workspaces):
                pool.revoke(issuer)


@contextlib.asynccontextmanager
async def local_service():
    pool = Pool()
    async with serve(pool) as port:
        yield port, next(iter(pool.workspaces))


@contextlib.asynccontextmanager
async def trial(workspaces):
    """Provision one private file per local test host. Only paths go to the terminal."""
    if os.name != "posix":
        raise ValueError("Use the embedded relay on this system.")
    pool = Pool(workspaces)
    async with serve(pool) as port:
        with tempfile.TemporaryDirectory(prefix="kaos-relay-") as folder:
            grants = []
            for index, issuer in enumerate(pool.workspaces, 1):
                path = Path(folder) / f"workspace-{index}.json"
                with os.fdopen(
                    os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
                ) as stream:
                    json.dump(dict(port=port, issuer=issuer), stream)
                grants.append(path)
            yield grants


def grant(path):
    try:
        if os.name != "posix" or not Path(path).is_absolute():
            raise ValueError
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_mode & 0o077
                or info.st_size > 512
            ):
                raise ValueError
            data = json.loads(stream.read(513))
        port, issuer = data["port"], data["issuer"]
        if (
            type(port) is int
            and 1024 <= port <= 65535
            and re.fullmatch("[A-Za-z0-9_-]{43}", issuer)
        ):
            return port, issuer
    except (ValueError, KeyError, TypeError, OSError):
        pass
    raise ValueError("Use a private grant from the running local relay.")


async def run_trial(count, output):
    async with trial(count) as paths:
        for path in paths:
            output("KAOS_RELAY_GRANT=" + str(path))
        output("Private local trial active for one hour. Ctrl+C revokes all grants.")
        await asyncio.sleep(3600)
