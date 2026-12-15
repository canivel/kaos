"""Short-lived local previews from verified Factory files, separate from the Desk origin."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import os
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import unquote, urlsplit

from kaos.harness import browser, hooks
from kaos.harness.factory import _copy, _permissions
from kaos.harness.factory_result import describe
from kaos.harness.workspace import Workspace, _seatbelt_profile

MIME = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".glb": "model/gltf-binary",
    ".wasm": "application/wasm",
}
# Fixed dependency for the optional local WebSocket preview. Never run npm or package scripts.
WS_HASH = "k8Zc7HsqpROHbKpQHKLrwhmxCjtQjinQaM0+9KTmMvwl+kKvLKS3DZWvJYcBVcc1bRX0lo9T0zgVwmmclQ9V7g=="


def _ws(dest):
    with urllib.request.urlopen(
        "https://registry.npmjs.org/ws/-/ws-8.23.2.tgz", timeout=15
    ) as response:
        data = response.read(1000000)
    if hashlib.sha512(data).digest() != base64.b64decode(WS_HASH):
        raise ValueError("Could not verify the WebSocket library. Preview stopped.")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            if member.isfile() and re.fullmatch(
                r"package/(?:lib/)?[\w.-]+\.(?:js|mjs|json)", member.name
            ):
                target = dest / member.name.removeprefix("package/")
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(archive.extractfile(member).read())


def _files(run, runtime, config):
    if run["state"] not in ("review", "applied") or run.get("error") or run.get("exit") != 0:
        raise ValueError("A verified build is required.")
    with Workspace(run["cwd"], network=False) as source:
        if source.scope != run["scope"] or not source.has_snapshot(run["base"]):
            raise ValueError("The original snapshot is unavailable.")
        with _copy(source, run["base"], []) as (ws, _):
            ws.apply_patch(run["patch"])
            rev = ws.snapshot("preview")
            if ws._shadow("rev-parse", rev + "^{tree}").stdout.strip() != run["tree"]:
                raise ValueError("The preview differs from the verified build.")
            info = describe(ws.root, run, "")
            if runtime != info["runtime"] or runtime == "none":
                raise ValueError("Choose a supported preview for this build.")
            if runtime != "static":
                from kaos.harness.permissions import denied

                command = "node " + info["server"]
                if denied("bash", command, _permissions(source).rules()["deny"]):
                    raise ValueError("Project permissions prohibit this launch.")
                policy = hooks.load(config)
                if policy and not policy.pre_tool("bash", {"command": command}, str(ws.root))[0]:
                    raise ValueError("Project policy blocked the preview.")
            assets = {}
            size = 0
            for name in run["files"]:
                path = ws.root / name
                if (
                    path.suffix.lower() not in MIME
                    and not (runtime != "static" and name == "package.json")
                ) or any(
                    part.startswith(".") or part == "node_modules" for part in Path(name).parts
                ):
                    continue
                if not path.is_relative_to(ws.root) or not path.is_file() or path.resolve() != path:
                    continue
                size += path.stat().st_size
                if size > 16000000:
                    raise ValueError("This preview exceeds 16 MB. Run it from the project folder.")
                assets[name] = path.read_bytes()
            if info["entry"] not in assets or (
                runtime != "static" and info["server"] not in assets
            ):
                raise ValueError("Required preview files are unavailable.")
            return info, assets


def _launch_node(folder, info, assets):
    if sys.platform != "darwin":
        raise ValueError(
            "Server previews currently require macOS. Use the project instructions to run this server."
        )
    node = browser._runtime("node").resolve()
    root = Path(folder).resolve()
    for name, data in assets.items():
        dest = root / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(data)
    if info["runtime"] == "node-ws":
        _ws(root / "node_modules/ws")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # Keep the application inside the preview folder and listen on loopback only.
    preload = root / ".kaos-preview.cjs"
    preload.write_text(
        """
const net=require('node:net'),listen=net.Server.prototype.listen;
net.Server.prototype.listen=function(...args){
 const cb=typeof args.at(-1)==='function'?[args.at(-1)]:[];
 return listen.call(this,Number(process.env.PORT),'127.0.0.1',...cb);
};
""",
        encoding="utf-8",
    )
    profile = _seatbelt_profile([], False)
    profile += f'\n(allow network-bind network-inbound (local ip "localhost:{port}"))'
    child = subprocess.Popen(
        [
            "/usr/bin/sandbox-exec",
            "-p",
            profile,
            str(node),
            "--permission",
            "--allow-fs-read=" + str(root),
            "--allow-net",
            "--require",
            str(preload),
            info["server"],
        ],
        env={"PORT": str(port), "HOME": str(root), "PATH": os.defpath},
        cwd=root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(80):
            if child.poll() is not None:
                break
            conn = HTTPConnection("127.0.0.1", port, timeout=0.25)
            try:
                conn.request("GET", "/")
                reply = conn.getresponse()
                if (
                    reply.status == 200
                    and reply.getheader("Content-Type", "").startswith("text/html")
                    and reply.read(1)
                ):
                    return child, port
            except OSError:
                pass
            finally:
                conn.close()
            time.sleep(0.1)
        raise ValueError(
            "The server did not return a web page. Check Node 26+ and the project's start instructions."
        )
    except BaseException:
        child.kill()
        child.wait()
        raise


class Preview:
    def __init__(self, config=None):
        self.config = config or {}
        self.lock = asyncio.Lock()
        self.reset()

    def reset(self):
        self.rid = self.url = self.server = self.child = self.folder = self.expiry = None

    def status(self, rid):
        alive = self.server or (self.child and self.child.poll() is None)
        return {"url": self.url if alive and self.rid == rid else None}

    async def close(self, rid=None):
        async with self.lock:
            if not rid or rid == self.rid:
                await self._close()

    async def _close(self):
        if self.expiry:
            self.expiry.cancel()
        if self.server:
            self.server.close()
            await self.server.wait_closed()
        if self.child:
            if self.child.poll() is None:
                self.child.kill()
            await asyncio.to_thread(self.child.wait)
        if self.folder:
            self.folder.cleanup()
        self.reset()

    async def launch(self, run, runtime):
        async with self.lock:
            info, assets = await asyncio.to_thread(_files, run, runtime, self.config)
            await self._close()
            try:
                if runtime == "static":
                    self.server = await asyncio.start_server(
                        lambda r, w: _serve(r, w, assets), "127.0.0.1", 0
                    )
                    port = self.server.sockets[0].getsockname()[1]
                    entry = info["entry"]
                else:
                    self.folder = tempfile.TemporaryDirectory(prefix="kaos-preview-")
                    pending = asyncio.create_task(
                        asyncio.to_thread(_launch_node, self.folder.name, info, assets)
                    )
                    try:
                        self.child, port = await asyncio.shield(pending)
                    except asyncio.CancelledError:
                        self.child, port = await pending
                        raise
                    entry = ""
                self.rid = run["id"]
                self.url = f"http://127.0.0.1:{port}/{entry}"
                self.expiry = asyncio.get_running_loop().call_later(
                    3600, lambda: asyncio.create_task(self.close(run["id"]))
                )
                return self.status(self.rid)
            except BaseException:
                await self._close()
                raise


async def _serve(reader, writer, assets):
    try:
        data = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 4)
        request, *headers = data.decode("ascii").split("\r\n")
        host = "127.0.0.1:" + str(writer.get_extra_info("sockname")[1])
        method, target, _ = request.split()
        name = unquote(urlsplit(target).path[1:])
        if (
            method != "GET"
            or name not in assets
            or "host: " + host not in [h.lower() for h in headers]
        ):
            writer.write(b"HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n")
        else:
            body = assets[name]
            mime = MIME[Path(name).suffix.lower()]
            policy = (
                "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; media-src 'self'; font-src 'self'; connect-src 'self'; "
                "base-uri 'none'; form-action 'none'; object-src 'none'; worker-src 'none'"
            )
            writer.write(
                (
                    f"HTTP/1.1 200 OK\r\nContent-Type: {mime}\r\nContent-Length: {len(body)}\r\n"
                    f"Content-Security-Policy: {policy}\r\nX-Content-Type-Options: nosniff\r\n"
                    "Cache-Control: no-store\r\nConnection: close\r\n\r\n"
                ).encode()
                + body
            )
        await writer.drain()
    except (
        ValueError,
        OSError,
        TimeoutError,
        asyncio.IncompleteReadError,
        asyncio.LimitOverrunError,
    ):
        pass
    finally:
        writer.close()
