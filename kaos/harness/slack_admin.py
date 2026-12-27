"""Local administrator operations. No Slack command can invoke these functions."""

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import time


def audit(db, now, action, uid, job=None):
    db.execute("INSERT INTO audit(ts,action,uid,job) VALUES(?,?,?,?)", (now, action, uid, job))


def denied(db, uid):
    return db.execute("SELECT 1 FROM revoked WHERE uid=?", (uid,)).fetchone() is not None


def require(db, *users):
    if any(denied(db, user) for user in users):
        raise PermissionError("Member access revoked.")


def administer(home, *, revoke=None, clock=time.time):
    """Invalidate outstanding requests and access even when the socket is offline."""
    path = Path(home).resolve() / "inbox.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=4)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        if revoke:
            now = int(clock())
            if not db.execute("SELECT 1 FROM roster WHERE uid=?", (revoke,)).fetchone():
                raise ValueError("Unknown host member.")
            if db.execute("INSERT OR IGNORE INTO revoked VALUES(?,?)", (revoke, now)).rowcount:
                db.execute(
                    "UPDATE events SET state='revoked',body=NULL WHERE uid=? AND state='waiting'",
                    (revoke,),
                )
                db.execute(
                    "UPDATE jobs SET state='revoked',body=NULL WHERE uid=? AND state='pending'",
                    (revoke,),
                )
                for table in ("history", "reviews", "people"):
                    db.execute(f"DELETE FROM {table} WHERE uid=?", (revoke,))
                audit(db, now, "revoked", revoke)
        return {
            "revoked": [r[0] for r in db.execute("SELECT uid FROM revoked ORDER BY uid")],
            "events": [
                dict(r)
                for r in db.execute(
                    "SELECT ts,action,uid,job FROM audit ORDER BY seq DESC LIMIT 50"
                )
            ],
        }


async def guarded(hub, users, operation, *args):
    """Cancel ongoing work when the host revokes a requester or approver."""
    with hub.db() as db:
        require(db, *users)
    task = asyncio.create_task(operation(*args))
    try:
        while not task.done():
            await asyncio.wait([task], timeout=0.5)
            with hub.db() as db:
                require(db, *users)
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
