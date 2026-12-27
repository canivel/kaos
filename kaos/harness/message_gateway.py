"""Private message authentication shared by fixtures and the loopback listener.

Accept only explicit, original commands in a verified private conversation.
A credential and the provider installation are chosen by the trusted host.
Message data cannot choose a project, grant permission, or be used as a plan.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import time
from typing import Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


@dataclass(frozen=True)
class Incoming:
    sender: str
    conversation: str
    event: str
    created: int
    text: str

    def command(self):
        name, _, body = self.text.strip().partition(" ")
        body = body.strip()
        if name not in ("start", "update", "status", "result", "stop") or (
            (name in ("start", "update")) != bool(body)
        ):
            raise ValueError("Use start, update, status, result or stop.")
        return name, body


def _require(valid):
    if not valid:
        raise PermissionError("Unverified message.")


def _unique(pairs):
    d = dict(pairs)
    _require(len(d) == len(pairs))
    return d


def _id(value):
    _require(type(value) in (int, str) and re.fullmatch(r"[a-zA-Z0-9_.:+/=-]{1,180}", str(value)))
    return str(value)


def _time(value):
    _require(type(value) in (int, str) and re.fullmatch(r"[0-9]{1,12}", str(value)))
    return int(value)


def verify_slack(secret, headers, raw, now):
    timestamp = headers["x-slack-request-timestamp"]
    _require(abs(now - _time(timestamp)) <= 300)
    mac = hmac.new(secret, b"v0:" + timestamp.encode() + b":" + raw, hashlib.sha256)
    _require(hmac.compare_digest(headers["x-slack-signature"], "v0=" + mac.hexdigest()))
    return json.loads(raw, object_pairs_hook=_unique)


def _slack(app, secret, headers, raw, now):
    return _slack_event(app, verify_slack(secret, headers, raw, now))


def _slack_event(app, data):
    event = data["event"]
    _require(
        data["api_app_id"] == app
        and data["type"] == "event_callback"
        and event.get("channel_type") == "im"
        and event["type"] == "message"
        and not any(
            k in event for k in ("bot_id", "subtype", "thread_ts", "edited", "files", "attachments")
        )
        and not data.get("is_ext_shared_channel")
    )
    _require(re.fullmatch(r"[0-9]{1,12}\.[0-9]{1,9}", event["ts"]))
    sender = _id(data["team_id"]) + ":" + _id(event["user"])
    return [
        Incoming(
            sender,
            _id(event["channel"]),
            _id(data["event_id"]),
            int(event["ts"].split(".")[0]),
            event["text"],
        )
    ]


def _telegram(app, secret, headers, raw, now):
    _require(hmac.compare_digest(headers["x-telegram-bot-api-secret-token"].encode(), secret))
    return _telegram_event(json.loads(raw, object_pairs_hook=_unique))


def _telegram_event(data):
    _require(set(data) == {"update_id", "message"})
    m = data["message"]
    _require(
        m["chat"]["type"] == "private"
        and m["from"]["is_bot"] is False
        and m["chat"]["id"] == m["from"]["id"]
        and not any(
            k.startswith("forward")
            or k
            in (
                "via_bot",
                "reply_to_message",
                "edit_date",
                "external_reply",
                "sender_chat",
                "business_connection_id",
            )
            for k in m
        )
    )
    return [
        Incoming(
            _id(m["from"]["id"]),
            _id(m["chat"]["id"]),
            _id(data["update_id"]),
            _time(m["date"]),
            m["text"],
        )
    ]


def _whatsapp(app, secret, headers, raw, now):
    sig = "sha256=" + hmac.new(secret, raw, hashlib.sha256).hexdigest()
    _require(hmac.compare_digest(headers["x-hub-signature-256"], sig))
    data = json.loads(raw, object_pairs_hook=_unique)
    _require(data["object"] == "whatsapp_business_account")
    events = []
    for entry in data["entry"]:
        for change in entry["changes"]:
            value = change["value"]
            _require(
                change["field"] == "messages"
                and value["metadata"]["phone_number_id"] == app
                and value["messaging_product"] == "whatsapp"
            )
            for m in value.get("messages", []):
                _require(m["type"] == "text" and "context" not in m and "group_id" not in m)
                sender = _id(m["from"])
                events.append(
                    Incoming(sender, sender, _id(m["id"]), _time(m["timestamp"]), m["text"]["body"])
                )
    return events


def verify_discord(public, headers, raw, now):
    timestamp = headers["x-signature-timestamp"]
    _require(abs(now - _time(timestamp)) <= 300)
    Ed25519PublicKey.from_public_bytes(public).verify(
        bytes.fromhex(headers["x-signature-ed25519"]), timestamp.encode() + raw
    )
    return json.loads(raw, object_pairs_hook=_unique)


def _discord(app, public, headers, raw, now):
    data = verify_discord(public, headers, raw, now)
    _require(
        data["application_id"] == app
        and data["type"] == 2
        and "guild_id" not in data
        and data["channel"]["type"] == 1
        and data.get("channel_id", data["channel"]["id"]) == data["channel"]["id"]
        and not data["user"].get("bot")
        and data["data"]["name"] == "kaos"
    )
    (option,) = data["data"]["options"]
    _require(option["type"] == 3 and option["name"] == "command")
    return [
        Incoming(
            _id(data["user"]["id"]),
            _id(data["channel"]["id"]),
            _id(data["id"]),
            _time(headers["x-signature-timestamp"]),
            option["value"],
        )
    ]


@dataclass(frozen=True)
class Provider:
    name: str
    decode: Callable

    def verify(self, app, credential, headers, raw, *, now=None):
        now = int(time.time()) if now is None else now
        try:
            _id(app)
            _require(
                isinstance(credential, bytes)
                and len(credential) >= 16
                and isinstance(raw, bytes)
                and 0 < len(raw) <= 65536
            )
            lowered = _unique([(k.lower(), v) for k, v in headers.items()])
            events = self.decode(app, credential, lowered, raw, now)
            _require(len(events) <= 32)
            for event in events:
                _require(
                    -30 <= now - event.created <= 300
                    and isinstance(event.text, str)
                    and 0 < len(event.text.encode()) <= 4000
                    and "\x00" not in event.text
                )
                event.command()
            return events
        except (
            PermissionError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            OverflowError,
            AttributeError,
            RecursionError,
            InvalidSignature,
        ):
            raise PermissionError("Unverified or unsupported private message.") from None


PROVIDERS = {
    p.name: p
    for p in (
        Provider("slack", _slack),
        Provider("telegram", _telegram),
        Provider("whatsapp", _whatsapp),
        Provider("discord", _discord),
    )
}


def direct_provider(name):
    """For a dedicated authenticated bot connection only. Never install on HTTP routes."""
    if name not in ("slack", "telegram"):
        raise ValueError("Use a signed webhook for this provider.")

    def decode(app, credential, headers, raw, now):
        _require(not headers)
        data = json.loads(raw, object_pairs_hook=_unique)
        return _slack_event(app, data) if name == "slack" else _telegram_event(data)

    return Provider(name, decode)
