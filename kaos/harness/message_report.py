"""Read explicitly exposed link counters from the local provider pilot."""

from pathlib import Path
import sqlite3
import time

from kaos.harness.runner_report import _key
from kaos.harness.workspace import _kaos_home


def mailbox():
    return _kaos_home() / "message-pilot.db"


def report(folder, *, now=None):
    """Reading a status never approves, receives, prunes or renews a message."""
    path = mailbox()
    if not folder or not path.is_file() or not Path(folder).is_dir():
        return []
    now = int(time.time() if now is None else now)
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        db.execute("BEGIN")
        replies = {}
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='outbox'"
        ).fetchone():
            for provider, state, count in db.execute(
                """
                SELECT v.provider, o.state, count(*)
                  FROM message_views v JOIN links l ON v.handle=l.handle
                  JOIN outbox o ON o.handle=l.handle
                 WHERE v.folder=? AND l.created<=? AND l.expires>? AND o.deadline>?
                 GROUP BY v.provider, o.state
                """,
                (_key(folder), now, now, now),
            ):
                if state in {"waiting", "sending", "uncertain", "accepted", "refused"}:
                    replies.setdefault(provider, {})[state] = count
        rows = db.execute(
            """
            SELECT provider,count(DISTINCT l.handle),count(CASE WHEN i.state='pending' THEN 1 END),
                   min(l.expires),min(CASE WHEN i.state='pending' THEN i.deadline END),
                   count(CASE WHEN i.state='review' THEN 1 END),
                   min(CASE WHEN i.state='review' THEN min(i.deadline,l.expires) END)
              FROM message_views v JOIN links l ON v.handle=l.handle
              LEFT JOIN inbox i ON l.handle=i.handle AND i.deadline>? AND i.state IN ('pending','review')
             WHERE v.folder=? AND l.created<=? AND l.expires>?
             GROUP BY provider ORDER BY provider
        """,
            (now, _key(folder), now, now),
        ).fetchall()
    finally:
        db.close()
    return [
        dict(
            provider=provider,
            links=links,
            waiting=waiting,
            expires=expires,
            earliest=deadline,
            **({"review": {"count": reviews, "earliest": first}} if reviews else {}),
            **({"replies": replies[provider]} if provider in replies else {}),
        )
        for provider, links, waiting, expires, deadline, reviews, first in rows
    ]
