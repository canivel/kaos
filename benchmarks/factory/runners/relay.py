"""Offline relay experiment. No listener, account enrollment or remote commands.

The trusted fixture provisions a fresh link *after* existing device confirmation.
The untrusted transport receives an opaque route and fixed-size frames only.
"""

from dataclasses import dataclass, field
import json
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kaos.harness.message_inbox import summary

SIZE = 768
LIFETIME = 15
PREFIX = b"kaos-observe-v1"


@dataclass(frozen=True)
class Link:
    route: bytes
    device: str = field(repr=False)
    request: bytes = field(repr=False)
    reply: bytes = field(repr=False)


def _active(host, device):
    host.current()
    host.prune()
    peer = host.devices.get(device)
    if not peer or not peer["confirmed"] or peer["role"] != "observe":
        raise PermissionError("Confirm an observation link first.")


def provision(host, device):
    _active(host, device)
    return Link(secrets.token_bytes(24), device, secrets.token_bytes(32), secrets.token_bytes(32))


def _seal(link, obj, *, reply=False):
    direction, key = (b"reply", link.reply) if reply else (b"request", link.request)
    raw = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > SIZE:
        raise ValueError("Frame too large.")
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, raw.ljust(SIZE), PREFIX + direction + link.route)


def _open(link, packet, *, reply=False):
    if type(packet) is not bytes or len(packet) != SIZE + 28:
        raise ValueError("Invalid frame.")
    direction, key = (b"reply", link.reply) if reply else (b"request", link.request)
    try:
        raw = AESGCM(key).decrypt(packet[:12], packet[12:], PREFIX + direction + link.route)
    except InvalidTag:
        raise ValueError("Invalid frame.") from None
    return json.loads(raw)


class Viewer:
    def __init__(self, link, signer, clock):
        self.link, self.signer, self.clock = link, signer, clock
        self.pending = None

    def request(self):
        signature, body = self.signer.sign(dict(device=self.link.device, action="status"))
        start = int(self.clock())
        packet = _seal(self.link, [start, signature, body.decode()])
        self.pending = (start, signature)
        return packet

    def receive(self, packet):
        start, signature, result = _open(self.link, packet, reply=True)
        if self.pending != (start, signature) or not start <= self.clock() < start + LIFETIME:
            raise ValueError("No matching live request.")
        self.pending = None
        return result


def respond(host, link, packet):
    _active(host, link.device)
    start, signature, text = _open(link, packet)
    if type(start) is not int or not start <= host.clock() < start + LIFETIME:
        raise ValueError("Expired request.")
    data = json.loads(text)
    if (
        type(data) is not dict or set(data) != {"device", "action", "sequence"}
        or data["device"] != link.device or data["action"] != "status"
    ):
        raise PermissionError("Observation only.")
    # Reuse the host's device signature, sequence, session and generation checks.
    host.handle(signature, text.encode())
    return _seal(link, [start, signature, summary(host.current())], reply=True)
