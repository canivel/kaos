"""Aggregate local host view. Never accept a role, database or team from a client."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3

from kaos.harness.runner_store import _audit, _sweep, _usage
from kaos.harness.workspace import _kaos_home


def host_path():
    return _kaos_home() / "runner-host.db"


def _key(folder):
    root = Path(folder).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a project folder.")
    return hashlib.sha256(str(root).encode()).hexdigest()


def expose(project, folder, *, enabled):
    """The local host administrator may show aggregate counts for one folder."""
    if type(enabled) is not bool:
        raise ValueError("Choose whether to display this project.")
    key = _key(folder)
    with project.host._db() as db:
        row = db.execute(
            "SELECT payload FROM runner_projects WHERE org=? AND project=?", project.scope
        ).fetchone()
        data = json.loads(row[0]) if row else {}
        if "admin" not in data.get("members", {}).get(project.actor, []):
            raise PermissionError("Only a project administrator may link a folder.")
        if enabled:
            db.execute("INSERT INTO runner_views VALUES (?,?,?)", (key, *project.scope))
        else:
            db.execute(
                "DELETE FROM runner_views WHERE folder=? AND org=? AND project=?",
                (key, *project.scope),
            )
        _audit(
            data, project.host.clock(), project.actor, "display" if enabled else "hide", folder=key
        )
        db.execute(
            "UPDATE runner_projects SET payload=? WHERE org=? AND project=?",
            (json.dumps(data), *project.scope),
        )


def report(folder, *, now=None):
    import time

    path = host_path()
    if not folder or not path.is_file() or not Path(folder).is_dir():
        return None
    # Read a single consistent snapshot. Reporting can't renew, dispatch or expire work.
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        row = db.execute(
            """SELECT payload FROM runner_views JOIN runner_projects USING(org,project)
                          WHERE folder=?""",
            (_key(folder),),
        ).fetchone()
    finally:
        db.close()
    if not row:
        return None
    p = json.loads(row[0])
    _sweep(p, time.time() if now is None else now)
    counts = Counter(job["state"] for job in p["jobs"].values())
    # The scheduler conservatively charges interrupted leases against capacity.
    # Show the outstanding allowance separately from confirmed consumption.
    totals = _usage(p)
    totals["held"] = sum(j["spent"] for j in p["jobs"].values() if j["state"] == "uncertain")
    totals["spent"] -= totals["held"]
    return dict(
        **totals,
        revision=p["revision"],
        pending=sum(draft["state"] == "pending" for draft in p["proposals"].values()),
        jobs=dict(counts),
        passed=sum(
            job.get("passed") is True for job in p["jobs"].values() if job["state"] == "finished"
        ),
    )
