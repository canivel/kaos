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
        rows = db.execute(
            """
            SELECT provider,count(DISTINCT l.handle),count(i.identifier),
                   min(l.expires),min(i.deadline)
              FROM message_views v JOIN links l ON v.handle=l.handle
              LEFT JOIN inbox i ON l.handle=i.handle AND i.deadline>? AND i.state='pending'
             WHERE v.folder=? AND l.created<=? AND l.expires>?
             GROUP BY provider ORDER BY provider
        """,
            (now, _key(folder), now, now),
        ).fetchall()
    finally:
        db.close()
    return [
        dict(provider=provider, links=links, waiting=waiting, expires=expires, earliest=deadline)
        for provider, links, waiting, expires, deadline in rows
    ]
