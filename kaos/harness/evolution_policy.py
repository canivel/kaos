"""Owner settings and evidence for local, reversible specialist revisions.

No commands, model names or source text are stored here. A revision can only
enable a specific, already active deterministic check during a reviewed draft.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import time

from kaos.harness import specialists
from kaos.harness.workspace import scope_key

MODES = ("off", "evaluate", "review", "auto")
ACTIONS = ("freeze", "unfreeze", "retire", "restore", "promote", "accept", "reject", "withdraw")
TABLE = "factory_evolution_v1"
THRESHOLDS = ((0, 0), (5, 65), (12, 75), (25, 85), (40, 92), (50, 96))
MAX_AGE = 90 * 86400


def project(cwd, scope=None):
    if not cwd or not Path(cwd).is_dir():
        raise ValueError("Choose an existing project folder.")
    root = str(Path(cwd).resolve())
    return hashlib.sha256(json.dumps([root, scope or scope_key(root)]).encode()).hexdigest()


def _read(db, folder):
    row = None
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        row = db.execute(f"SELECT profile FROM {TABLE} WHERE folder=?", (folder,)).fetchone()
    state = (
        json.loads(row[0])
        if row
        else dict(
            revision=0,
            configured=False,
            mode="off",
            limit=8,
            used=0,
            history=[],
            roles={},
            votes={},
        )
    )
    day = int(time.time() // 86400)
    if state.get("day") != day:
        state.update(day=day, used=0)
    return state


def read(service, cwd, scope=None):
    return _read(service.afs.conn, project(cwd, scope))


@contextmanager
def change(service, cwd):
    folder = project(cwd)
    db = service.afs.conn
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            f"CREATE TABLE IF NOT EXISTS {TABLE} (folder TEXT PRIMARY KEY, profile TEXT NOT NULL)"
        )
        state = _read(db, folder)
        yield state
        db.execute(f"INSERT OR REPLACE INTO {TABLE} VALUES (?,?)", (folder, json.dumps(state)))


def log(state, action, key=None, version=None):
    state["revision"] += 1
    state["history"] = [
        dict(action=action, key=key, version=version, at=time.time()),
        *state["history"][:99],
    ]


def public(state):
    return {k: state[k] for k in ("mode", "configured", "limit", "used", "revision")}


def allowed(state, mode):
    if state["configured"] and MODES.index(mode) > MODES.index(state["mode"]):
        raise ValueError("This project limits specialist evolution. Review the project setting.")


def reserve(service, cwd, jobs, revision):
    """Reserve all worker contributions together. Retries cannot reclaim a spent slot."""
    with change(service, cwd) as state:
        if state["revision"] != revision:
            raise ValueError("Evolution settings changed. Review the plan again.")
        if state["configured"]:
            for w in jobs:
                allowed(state, w["evolution"])
            if state["used"] + len(jobs) > state["limit"]:
                raise ValueError(
                    "Daily evaluation limit reached. Choose a standard draft or retry tomorrow."
                )
            state["used"] += len(jobs)
    return revision


def guard(service, run):
    if "evolution_revision" in run:
        current = read(service, run["cwd"], run["scope"])
        if run["evolution_revision"] != current["revision"]:
            raise ValueError("Specialist settings changed. Review a new plan.")


def _score(samples):
    n = len(samples)
    completion = sum(r["verdict"] == "verified" for r in samples) / n
    stable = sum(r["repeat"] for r in samples) / n
    controls = sum(r["control"] for r in samples) / n
    efficient = sum(r["efficient"] for r in samples) / n
    votes = [r["feedback"] for r in samples if r["feedback"]]
    preference = (votes.count("accept") + 2) / (len(votes) + 4)
    return round(
        40 * completion + 20 * stable + 20 * controls + 10 * efficient + 10 * preference, 2
    )


def progress(evidence):
    """Two consecutive windows, advanced by a new distinct delivery each time."""
    level = 0
    score = None
    previous = None
    changes = []
    fresh = [r for r in reversed(evidence) if r["at"] >= time.time() - MAX_AGE]
    for n, row in enumerate(fresh, 1):
        window = fresh[max(0, n - 50) : n]
        score = _score(window)
        verified = sum(r["verdict"] == "verified" for r in window)
        qualifying = max(
            i
            for i, (count, threshold) in enumerate(THRESHOLDS)
            if verified >= count and score >= threshold
        )
        old = level
        if previous:
            if min(previous[0], qualifying) > level:
                level = min(previous[0], qualifying)
            elif level and max(previous[1], score) < THRESHOLDS[level][1] - 3:
                level -= 1
        if old != level:
            changes.append(dict(at=row["at"], level=level, score=score))
        previous = qualifying, score
    return dict(level=level, score=score, levels=changes[-10:], stale=not fresh)


def control(state, key):
    return state["roles"].get(key, {})


def version(digest):
    return "repair/" + digest[:12] if digest else specialists.EVOLVED


def status(item):
    for flag in ("retired", "frozen", "rollback"):
        if item[flag]:
            return flag
    if item["active"]:
        return "active"
    if item["candidate"]:
        return "review"
    return "evaluating"


def sample(w, passed, run, state):
    ev = w["evaluation"]
    attempts = w.get("attempts", [])
    usage = attempts[0].get("usage", {}) if attempts else {}
    calls = usage.get("calls", 0)
    elapsed = attempts[0].get("finished", 0) - attempts[0].get("started", 0) if attempts else 0
    return dict(
        run=run,
        at=ev.get("at", 0),
        version=version(w.get("repair")),
        verdict=ev["verdict"],
        feedback=state["votes"].get(ev["key"], {}).get(run),
        repeat=passed and ev.get("with_output") == [0, 0],
        control=passed and ev.get("without") == [1, 1],
        efficient=passed and 0 < calls <= 2 and 0 < elapsed <= 60,
    )


def window_summary(evidence, level):
    """Sensitivity to one changed result in the same recent window used for scoring."""
    cutoff = time.time() - MAX_AGE
    rows = [r for r in evidence if r["at"] >= cutoff][:50]
    n = len(rows)
    hits = sum(r["verdict"] == "verified" for r in rows)
    next_level = level + 1
    target = None
    if next_level < len(THRESHOLDS):
        count, threshold = THRESHOLDS[next_level]
        target = dict(level=next_level, verified=count, score=threshold)
    return dict(
        deliveries=n,
        verified=hits,
        pass_percent=round(100 * hits / n, 1) if n else None,
        one_result_points=round(100 / n, 1) if n else None,
        next_level=target,
    )
