"""Optional local delivery of bounded Factory status receipts to a paired conversation.

A trusted host supplies its own private transport. Nothing here opens a socket.
After an uncertain result the recipient can ask for a new status. We do not
send the same receipt again unless the transport explicitly refused delivery.
"""

from dataclasses import dataclass
import json
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kaos.harness.message_inbox import _data, _digest, summary


@dataclass(frozen=True)
class Refused:
    """The provider definitively rejected the attempt. A delay permits a retry."""

    delay: int | None = None


def _aad(link, identifier, deadline):
    return _data(["status-v1", link.handle, link.binding, link.scope, identifier, deadline])


def enqueue(inbox, link, request, run):
    """Commit a single snapshot per consumed status or result request."""
    if request.action not in ("status", "result"):
        raise ValueError("Only a status or result can have a reply.")
    with inbox._db() as db:
        now = inbox._now()
        inbox._check(db, link, now)
        row = db.execute(
            """SELECT deadline FROM inbox WHERE identifier=? AND handle=?
               AND state='delivered' AND deadline>?""",
            (request.identifier, link.handle, now),
        ).fetchone()
        if not row:
            raise PermissionError("The request is no longer available.")
        deadline = row[0]
        receipt = summary(run or {})
        nonce = secrets.token_bytes(12)
        body = nonce + AESGCM(link.key).encrypt(
            nonce, _data(receipt), _aad(link, request.identifier, deadline)
        )
        result = db.execute(
            """INSERT OR IGNORE INTO outbox
               (identifier,handle,deadline,ready,attempts,state,body)
               VALUES(?,?,?,?,0,'waiting',?)""",
            (request.identifier, link.handle, deadline, now, body),
        )
        if not result.rowcount:
            raise PermissionError("A reply was already prepared.")
        return receipt


def deliver(inbox, link, provider, app, sender, conversation, send, *, interval=1, attempts=3):
    """Claim one reply. The callback returns True, Refused or an uncertain result."""
    if link.binding != _digest([provider.name, app, sender, conversation]):
        raise PermissionError("Choose the paired private conversation.")
    if not callable(send) or type(interval) is not int or not 1 <= interval <= 300:
        raise ValueError("Choose a transport and a minimum delay of 1 to 300 seconds.")
    if type(attempts) is not int or not 1 <= attempts <= 5:
        raise ValueError("Choose one to five attempts.")
    inbox.prune()
    with inbox._db() as db:
        now = inbox._now()
        inbox._check(db, link, now)
        # An expired receipt must not reset the paired conversation's send interval.
        if db.execute(
            "SELECT 1 FROM traffic WHERE handle=? AND direction='out' AND at>? LIMIT 1",
            (link.handle, now - interval),
        ).fetchone():
            return None
        # A slow or interrupted transport must never cause a second send.
        if db.execute(
            """SELECT 1 FROM outbox WHERE handle=? AND
               (attempted>? OR (state='sending' AND deadline>?))""",
            (link.handle, now - interval, now),
        ).fetchone():
            return None
        row = db.execute(
            """SELECT identifier,deadline,attempts,body,ready FROM outbox
               WHERE handle=? AND state='waiting' AND deadline>? ORDER BY rowid LIMIT 1""",
            (link.handle, now),
        ).fetchone()
        if not row:
            return None
        identifier, deadline, count, body, ready = row
        if count >= attempts:
            db.execute(
                "UPDATE outbox SET state='refused',body=NULL WHERE identifier=?", (identifier,)
            )
            return "refused"
        if ready > now:
            return None
        receipt = json.loads(
            AESGCM(link.key).decrypt(body[:12], body[12:], _aad(link, identifier, deadline))
        )
        db.execute("INSERT INTO traffic VALUES(?,'out',?)", (link.handle, now))
        db.execute(
            """UPDATE outbox SET state='sending',attempted=?,attempts=attempts+1,body=NULL
               WHERE identifier=?""",
            (now, identifier),
        )
    # Don't hold the database lock while waiting for the transport. An unlink can
    # discard later receipts, but cannot recall one already handed to the sender.
    try:
        result = send(app, sender, conversation, receipt)
    except Exception:
        result = None
    state, retry = ("accepted" if result is True else "uncertain"), None
    with inbox._db() as db:
        now = inbox._now()
        if isinstance(result, Refused):
            state = "refused"
            delay = result.delay
            if type(delay) is int and 1 <= delay <= 300 and count + 1 < attempts:
                if now + delay < deadline:
                    state, retry = "waiting", now + delay
        changed = db.execute(
            """UPDATE outbox SET state=?,ready=?,body=?
               WHERE identifier=? AND handle=? AND state='sending' AND deadline>?""",
            (state, retry, body if retry else None, identifier, link.handle, now),
        )
        return state if changed.rowcount else "expired"
