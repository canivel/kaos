"""One revocable iPhone per opted-in Desk. The issuer never leaves the host."""

import asyncio
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import socket
import tempfile
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from kaos.harness import companion_identity
from kaos.harness.cloud_bridge import CloudBridge, ticket
from kaos.harness.relay import token
from kaos.harness.relay_host import Channel, open_box, seal
from kaos.harness.workspace import _kaos_home

LIFETIME = 90 * 86400


def configured():
    return bool(os.getenv("KAOS_REMOTE_RELAY") and os.getenv("KAOS_REMOTE_ISSUER"))


def invitation(bridge, code):
    import segno

    payload = dict(
        host=bridge.hostname,
        code=code,
        access=bridge.phone_ticket,
        expires=int(time.time()) + 120,
    )
    out = BytesIO()
    segno.make("kaos-pair-v1:" + json.dumps(payload, separators=(",", ":")), error="m").save(
        out, kind="png", scale=6, border=4
    )
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def identity(path):
    st = Path(path).stat()
    return [st.st_dev, st.st_ino, st.st_uid]


def issuer_key():
    key_path = Path(os.environ["KAOS_REMOTE_ISSUER"])
    if (
        not key_path.is_absolute()
        or key_path.is_symlink()
        or (
            os.name == "posix"
            and (key_path.stat().st_mode & 0o077 or key_path.stat().st_uid != os.getuid())
        )
    ):
        raise ValueError("Use a private, owner-only issuer key outside the project.")
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(
        key.curve, ec.SECP256R1
    ):
        raise ValueError("Select the P-256 issuer for this relay.")
    return key


class Registry:
    def __init__(self, desk):
        self.url = os.environ["KAOS_REMOTE_RELAY"]
        key = issuer_key()
        self.issuer = key
        self.path = _kaos_home() / "remote-phone.v1"
        self.binding = json.dumps(
            [self.url, identity(desk.afs.db_path), str(self.path.resolve())]
        ).encode()
        raw = key.private_numbers().private_value.to_bytes(32, "big")
        self.cipher = AESGCM(
            HKDF(
                algorithm=hashes.SHA256(), length=32, salt=None, info=b"kaos-remote-registry-v1"
            ).derive(raw)
        )

    def save(self, record):
        encrypted = seal(self.cipher, json.dumps(record).encode(), self.binding)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as f:
            f.write(encrypted)
        try:
            os.replace(f.name, self.path)
        finally:
            Path(f.name).unlink(missing_ok=True)

    def load(self):
        if not self.path.exists():
            return None
        try:
            record = json.loads(open_box(self.cipher, self.path.read_bytes(), self.binding))
        except (ValueError, InvalidTag) as e:
            raise ValueError(
                "The saved computer or relay identity changed. Remove and pair again."
            ) from e
        if record["expires"] <= time.time():
            self.path.unlink(missing_ok=True)
            return None
        if identity(record["root"]) != record["identity"]:
            raise ValueError("The approved project folder changed. Pair again.")
        return record

    def create(self, host, device):
        peer = host.devices[device]
        return dict(
            root=str(host.root),
            identity=list(identity(host.root)),
            mode=host.mode,
            agent=host.agent,
            room=secrets.token_hex(16),
            secret=token(),
            expires=int(time.time()) + LIFETIME,
            name=socket.gethostname().split(".")[0][:48] or "Computer",
            phone=peer["name"],
            public=peer["public"]
            .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            .hex(),
        )


class SavedChannel(Channel):
    """Each reconnect must sign a fresh nonce. A new session ID retires all old requests."""

    def __init__(self, host, record):
        super().__init__(record["secret"], None)
        self.host = host
        self.record = record
        self.challenge = None
        self.public = companion_identity.public_key(record["public"])

    async def dispatch(self, local, packet):
        try:
            data = open_box(self.cipher, packet, b"kaos-request-v1")
            stamp, auth, body = data.split(b"\n", 2)
            if abs(int(stamp) - time.time()) > 30 or len(body) > 4096:
                raise ValueError
            if auth.startswith(b"Device ") and self.device:
                return await super().dispatch(local, packet)
            self.host.current()
            if auth == b"Challenge" and body == b"{}":
                self.challenge = secrets.token_hex(32)
                self.until = time.monotonic() + 30
                answer = {"challenge": self.challenge}
            elif auth.startswith(b"Resume "):
                if not self.challenge or time.monotonic() >= self.until:
                    raise ValueError
                if json.loads(body) != {
                    "action": "resume",
                    "challenge": self.challenge,
                    "room": self.record["room"],
                }:
                    raise ValueError
                peer = dict(public=self.public, sequence=0)
                companion_identity.verify(peer, auth[7:].decode("ascii"), body, 1)
                self.challenge = None
                self.host.devices.clear()
                self.host.ticket = self.host.revision = None
                self.device = secrets.token_hex(8)
                self.host.devices[self.device] = dict(
                    public=self.public,
                    sequence=0,
                    confirmed=True,
                    role="chat",
                    name=self.record["phone"],
                    expires=min(self.record["expires"], time.time() + 900),
                )
                self.host.audit("reconnect", self.device)
                answer = {"device": self.device}
            else:
                raise ValueError
            payload = b"\x01" + json.dumps(answer).encode()
        except (ValueError, KeyError, InvalidTag, TypeError, RecursionError):
            payload = b"\x00"
        return seal(self.cipher, payload, b"kaos-response-v1" + packet[:12])


class SavedBridge(CloudBridge):
    def __init__(self, host, registry, record):
        super().__init__(host, registry.url, registry.issuer)
        self.record = record
        self.expires = record["expires"]
        self.host_ticket = ticket(registry.issuer, record["room"], "host", self.expires, saved=True)
        self.phone_ticket = ticket(
            registry.issuer, record["room"], "phone", self.expires, saved=True
        )
        self.channel = SavedChannel(host, record)

    async def start(self):
        await self.__aenter__()
        self.job = asyncio.create_task(self.run())

    def enrollment(self):
        return dict(
            name=self.record["name"],
            host=self.hostname,
            room=self.record["room"],
            expires=self.expires,
            access=self.phone_ticket,
            secret=self.record["secret"],
        )
