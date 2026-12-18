"""One temporary encrypted chat link to a development iPhone on the same Wi-Fi."""

import asyncio
import base64
import contextlib
from datetime import datetime, timedelta, timezone
import ipaddress
import json
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
import httpx
from starlette.applications import Starlette
from starlette.requests import ClientDisconnect
from starlette.responses import Response
from starlette.routing import Route
import uvicorn

from kaos.harness.relay import Listener

APP = "com.canivel.kaos.phonepreview"
PATH = "/v1/relay/send"


def private_address(value):
    ip = ipaddress.IPv4Address(value)
    if not any(
        ip in ipaddress.ip_network(subnet)
        for subnet in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("Choose the Mac's private Wi-Fi IPv4 address.")
    return ip


def certificate(ip, folder):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Kaos phone trial")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=2))
        .not_valid_after(now + timedelta(minutes=65))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256())
    )
    (folder / "key.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    (folder / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode("ascii")


def ingress(client, capability):
    # Bind a single client capability. Never forward caller-selected paths or headers.
    auth = "Relay " + capability

    async def send(request):
        headers = request.headers
        if (
            request.url.query
            or "origin" in headers
            or "transfer-encoding" in headers
            or headers.get("content-type") != "application/octet-stream"
            or len(headers.getlist("authorization")) != 1
            or not secrets.compare_digest(headers["authorization"].encode(), auth.encode())
        ):
            return Response(status_code=403)
        length = headers.get("content-length", "")
        if (
            not length.isascii()
            or not length.isdigit()
            or len(length) > 4
            or not 28 <= int(length) <= 5000
        ):
            return Response(status_code=413)
        try:
            data = await request.body()
            if len(data) != int(length):
                return Response(status_code=400)
            result = await client.post(
                PATH,
                content=data,
                headers={"Authorization": auth, "Content-Type": "application/octet-stream"},
            )
        except (httpx.HTTPError, ClientDisconnect):
            return Response(status_code=503)
        return Response(
            result.content,
            status_code=result.status_code,
            media_type="application/octet-stream",
            headers={"Cache-Control": "no-store"},
        )

    return Starlette(routes=[Route(PATH, send, methods=["POST"])])


def deliver(device, path):
    def run(*args):
        subprocess.run(
            [
                "xcrun",
                "devicectl",
                "device",
                *args[:2],
                "--device",
                device,
                "--timeout",
                "18",
                *args[2:],
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )

    try:
        run(
            "copy",
            "to",
            "--domain-type",
            "appDataContainer",
            "--domain-identifier",
            APP,
            "--source",
            str(path),
            "--destination",
            "Library/Caches/kaos-phone-trial.json",
        )
    finally:
        path.unlink(missing_ok=True)
    run("process", "launch", "--terminate-existing", APP)


@contextlib.asynccontextmanager
async def connect(desk, conv, address, device):
    ip = private_address(address)
    with tempfile.TemporaryDirectory(prefix="kaos-ios-") as name, socket.socket() as sock:
        folder = Path(name)
        sock.bind((str(ip), 0))
        cert = certificate(ip, folder)
        invitation = await desk.phone.command(dict(change="invite", id=conv.id, approved=True))
        try:
            token = invitation["invite"].split(".")[1]
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{invitation['port']}", trust_env=False, timeout=7
            ) as client:
                server = Listener(
                    uvicorn.Config(
                        ingress(client, token),
                        access_log=False,
                        log_level="warning",
                        lifespan="off",
                        ws="none",
                        proxy_headers=False,
                        ssl_certfile=str(folder / "cert.pem"),
                        ssl_keyfile=str(folder / "key.pem"),
                        limit_concurrency=8,
                    )
                )
                task = asyncio.create_task(server.serve(sockets=[sock]))
                try:
                    async with asyncio.timeout(5):
                        while not server.started:
                            if task.done():
                                raise RuntimeError("iPhone link failed to start.")
                            await asyncio.sleep(0.02)
                    (folder / "key.pem").unlink()
                    path = folder / "kaos-phone-trial.json"
                    path.write_text(
                        json.dumps(
                            dict(
                                host=str(ip),
                                port=sock.getsockname()[1],
                                certificate=cert,
                                code=invitation["invite"],
                                expires=time.time() + 115,
                            )
                        )
                    )
                    await asyncio.to_thread(deliver, device, path)
                    yield desk.phone.host
                finally:
                    server.should_exit = True
                    await task
        finally:
            await desk.phone.close()
