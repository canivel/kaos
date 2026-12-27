"""A local delivery simulator for authenticated private-channel requests.

The gateway and the host have the per-link key. The mailbox stores identifier
digests and encrypted tasks. No forwarding service or public route is started.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from kaos.harness.message_gateway import Provider, Incoming


def _data(fields):
    return json.dumps(fields, separators=(",", ":"), sort_keys=True).encode()


def _digest(parts):
    return hashlib.sha256(_data(parts)).hexdigest()


@dataclass(frozen=True)
class Link:
    handle: str
    binding: str
    scope: str
    key: bytes = field(repr=False)


@dataclass(frozen=True)
class Delivery:
    identifier: str
    action: str
    text: str = field(repr=False)
    deadline: int


class Inbox:
    def __init__(self, path, clock=time.time, *, per_minute=30, pending_limit=20):
        if any(type(n) is not int or n < 1 for n in (per_minute, pending_limit)):
            raise ValueError("Set positive whole numbers for message limits.")
        self.per_minute = per_minute
        self.pending_limit = pending_limit
        self.path = Path(path)
        self.clock = clock
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS links(
                handle TEXT PRIMARY KEY, binding TEXT UNIQUE NOT NULL, scope TEXT NOT NULL,
                verifier TEXT NOT NULL, created INTEGER, expires INTEGER, high_water INTEGER)""")
            db.execute("""CREATE TABLE IF NOT EXISTS message_views(
                handle TEXT PRIMARY KEY, folder TEXT NOT NULL, provider TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS inbox(
                identifier TEXT PRIMARY KEY, handle TEXT NOT NULL, deadline INTEGER,
                state TEXT NOT NULL, body BLOB)""")

            db.execute("""CREATE TABLE IF NOT EXISTS traffic(
                handle TEXT NOT NULL, direction TEXT NOT NULL, at INTEGER NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS traffic_link ON traffic(handle, direction, at)")
            db.execute("""CREATE TABLE IF NOT EXISTS outbox(
                identifier TEXT PRIMARY KEY, handle TEXT NOT NULL, deadline INTEGER NOT NULL,
                ready INTEGER, attempts INTEGER, attempted INTEGER, state TEXT NOT NULL, body BLOB)""")

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def _now(self):
        return int(self.clock())

    def prune(self):
        with self._db() as db:
            now = self._now()
            db.execute("DELETE FROM links WHERE expires<=?", (now,))
            db.execute("DELETE FROM message_views WHERE handle NOT IN (SELECT handle FROM links)")
            db.execute(
                """DELETE FROM traffic WHERE (direction='in' AND at<=?)
                   OR at<=? OR handle NOT IN (SELECT handle FROM links)""",
                (now - 60, now - 300),
            )
            db.execute(
                "UPDATE inbox SET body=NULL,state='expired' WHERE state IN ('pending','review') AND (deadline<=? OR handle NOT IN (SELECT handle FROM links))",
                (now,),
            )
            db.execute("DELETE FROM inbox WHERE deadline<?", (now - 600,))
            db.execute(
                "DELETE FROM outbox WHERE deadline<=? OR handle NOT IN (SELECT handle FROM links)",
                (now,),
            )

    def pair(
        self,
        provider: Provider,
        app,
        sender,
        conversation,
        *,
        org,
        project,
        host,
        approved,
        lifetime=3600,
        display_folder=None,
    ):
        """Host-only pairing following a verified conversation and local confirmation."""
        if approved is not True or type(lifetime) is not int or not 1 <= lifetime <= 86400:
            raise PermissionError("Confirm a temporary link locally.")
        if not all(
            type(x) is str and 1 <= len(x) <= 240
            for x in (provider.name, app, sender, conversation, org, project, host)
        ):
            raise ValueError("Specify an exact private conversation and project.")
        binding = _digest([provider.name, app, sender, conversation])
        scope = _digest([org, project, host])
        link = Link(secrets.token_hex(24), binding, scope, AESGCM.generate_key(bit_length=256))
        self.prune()
        now = self._now()
        with self._db() as db:
            db.execute(
                "INSERT INTO links VALUES(?,?,?,?,?,?,?)",
                (
                    link.handle,
                    binding,
                    scope,
                    hashlib.sha256(link.key).hexdigest(),
                    now,
                    now + lifetime,
                    now,
                ),
            )
            if display_folder is not None:
                from kaos.harness.message_gateway import PROVIDERS
                from kaos.harness.runner_report import _key

                label = provider.name if PROVIDERS.get(provider.name) is provider else "custom"
                db.execute(
                    "INSERT INTO message_views VALUES(?,?,?)",
                    (link.handle, _key(display_folder), label),
                )
        return link

    @staticmethod
    def _check(db, link, now):
        row = db.execute(
            """SELECT expires,high_water FROM links WHERE
            handle=? AND binding=? AND scope=? AND verifier=? AND created<=? AND expires>?""",
            (link.handle, link.binding, link.scope, hashlib.sha256(link.key).hexdigest(), now, now),
        ).fetchone()
        if not row:
            raise PermissionError("Pair this private conversation again.")
        return row

    def unlink(self, link):
        with self._db() as db:
            self._check(db, link, self._now())
            db.execute("DELETE FROM links WHERE handle=?", (link.handle,))
            db.execute("DELETE FROM message_views WHERE handle=?", (link.handle,))
            db.execute("DELETE FROM outbox WHERE handle=?", (link.handle,))
            db.execute("DELETE FROM traffic WHERE handle=?", (link.handle,))
            db.execute(
                "UPDATE inbox SET body=NULL,state='revoked' WHERE handle=? AND state IN ('pending','review')",
                (link.handle,),
            )

    def ingest(
        self, link, provider, app, credential, headers, raw, *, ttl=120, allowed=None, validate=None
    ):
        if type(ttl) is not int or not 1 <= ttl <= 300:
            raise ValueError("Choose a short delivery deadline.")
        self.prune()
        messages = list(provider.verify(app, credential, headers, raw, now=self._now()))
        if allowed is not None and any(m.command()[0] not in allowed for m in messages):
            raise PermissionError("Command disabled for this link.")
        replies = []
        with self._db() as db:
            # Verification or the wait for SQLite may consume the entire lifetime.
            now = self._now()
            expires, latest = self._check(db, link, now)
            for m in messages:
                if link.binding != _digest([provider.name, app, m.sender, m.conversation]):
                    raise PermissionError("The conversation is not linked.")
                identifier = _digest([link.binding, m.event])
                deadline = min(expires, m.created + ttl)
                row = db.execute(
                    "SELECT state, handle FROM inbox WHERE identifier=?",
                    (identifier,),
                ).fetchone()
                if row:
                    if row[1] != link.handle:
                        raise PermissionError("Event belongs to an earlier link.")
                    replies.append(dict(id=identifier, state=row[0], duplicate=True))
                    continue
                if deadline <= now or m.created <= latest:
                    raise ValueError("Expired or out-of-order request. Send a new message.")
                if validate:
                    validate(m)
                count = db.execute(
                    "SELECT count(*) FROM inbox WHERE handle=? AND deadline>? AND state='pending'",
                    (link.handle, now),
                ).fetchone()[0]
                if count >= self.pending_limit:
                    raise ValueError("Wait for the host to reconnect.")
                received = db.execute(
                    "SELECT count(*) FROM traffic WHERE handle=? AND direction='in' AND at>?",
                    (link.handle, now - 60),
                ).fetchone()[0]
                if received >= self.per_minute:
                    raise ValueError("Too many new messages in one minute. Try again later.")
                db.execute("INSERT INTO traffic VALUES(?,'in',?)", (link.handle, now))
                authenticated = _data([link.handle, link.binding, link.scope, identifier, deadline])
                nonce = secrets.token_bytes(12)
                body = nonce + AESGCM(link.key).encrypt(nonce, m.text.encode(), authenticated)
                db.execute(
                    "INSERT INTO inbox VALUES(?,?,?,?,?)",
                    (identifier, link.handle, deadline, "pending", body),
                )
                db.execute("UPDATE links SET high_water=? WHERE handle=?", (m.created, link.handle))
                latest = m.created
                replies.append(
                    dict(id=identifier, state="pending", deadline=deadline, duplicate=False)
                )
        return replies

    def review(self, link, delivery, *, begin=False):
        """Track only an outstanding decision. Never retain the request body."""
        with self._db() as db:
            now = self._now()
            self._check(db, link, now)
            result = db.execute(
                """UPDATE inbox SET state='review' WHERE identifier=?
                AND handle=? AND state='delivered' AND deadline>?"""
                if begin
                else """SELECT 1 FROM inbox WHERE identifier=?
                AND handle=? AND state='review' AND deadline>?""",
                (delivery.identifier, link.handle, now),
            )
            valid = result.rowcount == 1 if begin else result.fetchone() is not None
            if not valid:
                raise PermissionError("This request is no longer available for review.")

    def confirm(self, link, delivery, *, approved):
        """Called from the trusted host after showing the exact request."""
        if type(approved) is not bool:
            raise ValueError("Confirm this request on the host.")
        with self._db() as db:
            now = self._now()
            self._check(db, link, now)
            result = db.execute(
                """UPDATE inbox SET state=? WHERE identifier=?
                AND handle=? AND state='review' AND deadline>?""",
                ("confirmed" if approved else "denied", delivery.identifier, link.handle, now),
            )
            if result.rowcount != 1:
                raise PermissionError("The local confirmation expired or was already used.")

    def take(self, link, *, org, project, host):
        """The local host consumes one request. Never dispatch again after a crash."""
        if link.scope != _digest([org, project, host]):
            raise PermissionError("Wrong project or host.")
        self.prune()
        with self._db() as db:
            now = self._now()
            self._check(db, link, now)
            row = db.execute(
                """SELECT identifier,deadline,body FROM inbox
                WHERE handle=? AND deadline>? AND state='pending' ORDER BY rowid LIMIT 1""",
                (link.handle, now),
            ).fetchone()
            if not row:
                return None
            identifier, deadline, body = row
            authenticated = _data([link.handle, link.binding, link.scope, identifier, deadline])
            text = AESGCM(link.key).decrypt(body[:12], body[12:], authenticated).decode()
            action, content = Incoming("", "", "", 0, text).command()
            db.execute(
                "UPDATE inbox SET state='delivered',body=NULL WHERE identifier=?", (identifier,)
            )
            return Delivery(identifier, action, content, deadline)


def summary(run):
    """Only host-selected states and counts may leave the authenticated desktop."""
    state = run.get("state")
    if run.get("chat") is True:
        allowed = (
            "ready",
            "working",
            "permission",
            "starting",
            "stopped",
            "failed",
            "review",
            "completed",
        )
        return {"chat": True, "state": state if state in allowed else "unavailable"}
    if state not in {
        "preparing",
        "building",
        "verifying",
        "review",
        "applied",
        "failed",
        "paused",
        "stopped",
        "interrupted",
    }:
        state = "unavailable"
    workers = run.get("workers") or []
    gates = run.get("gates") or []
    return dict(
        state=state,
        finished=sum(w.get("state") == "finished" for w in workers),
        assignments=len(workers),
        passed=sum(g.get("passed") is True for g in gates),
        checks=len(gates),
    )
