"""Self-hosted dispatch of preinstalled plans. Only hashes and outcomes leave runners."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
import re
import secrets
import sqlite3
import time
from uuid import uuid4

from kaos.harness.factory import Factory, _fingerprint
from kaos.harness.workspace import Workspace, _kaos_home
from kaos.harness import hostos

ROLES = {"submitter", "reviewer", "runner", "observer"}
LEASE = 90
FIELDS = ("goal", "assignments", "verify", "acceptance", "scenario")


def check_set(service, ws, mode, verify):
    """Portable identity. Exclude machine-specific IDs, scores and absolute paths."""
    from kaos.harness import browser, checks, regression

    rules, scenarios = [], []
    if mode != "off":
        active = checks.ConflictIndex(checks.entries(service.bank, ws.scope))
        for rule, entry in active.rows:
            if isinstance(rule, regression.Regression):
                contents = regression._read(ws.root, rule.test)
                if (
                    not contents
                    or regression.digest(contents) != rule.content_hash
                    or regression.digest(verify.encode()) != rule.command_hash
                ):
                    raise ValueError(
                        "A regression test or its verifier differs from the active check."
                    )
            if active.find(rule, entry["entry_id"]):
                raise ValueError("Resolve conflicting active checks before dispatch.")
            rules.append(checks.canonical(rule))
        scenarios = [_fingerprint(x["spec"]) for x in browser.library(service.afs, ws.scope)]
    return _fingerprint(["kaos-checks-v1", mode, sorted(rules), sorted(scenarios)])


def prepare(service, plan, mode, calls):
    from kaos.harness.factory_queue import seal

    if any(k not in FIELDS + ("cwd",) for k in plan) or not plan.get("acceptance"):
        raise ValueError("Choose an unlinked Factory plan with independent acceptance.")
    if type(calls) is not int or not 1 <= calls <= 120:
        raise ValueError("Choose one to 120 calls.")
    with Workspace(plan["cwd"], strict=not hostos.is_windows(), network=False) as ws:
        Factory._validate_root(ws)
        snapshot = ws.snapshot("team delivery manifest")
        tree = ws._shadow("rev-parse", snapshot + "^{tree}").stdout.strip()
        revision = seal(service, ws, snapshot, mode, plan["assignments"])
        policy = check_set(service, ws, mode, plan["verify"])
        if seal(service, ws, snapshot, mode, plan["assignments"]) != revision:
            raise ValueError("The review inputs changed while preparing this plan.")
    return (
        _fingerprint([tree, mode, calls, policy, {k: plan.get(k) for k in FIELDS}]),
        revision,
        policy,
    )


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}", value):
        raise ValueError("Use a short project or member ID.")
    return value


class Pool:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.path = _kaos_home() / "team-pool.sqlite"
        if self.path.is_symlink():
            raise ValueError("Choose a local Kaos directory.")
        with self.transaction() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,ceiling INTEGER,spent INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS members(project TEXT,name TEXT,role TEXT,key TEXT UNIQUE,PRIMARY KEY(project,name));
            CREATE TABLE IF NOT EXISTS work(id TEXT PRIMARY KEY,project TEXT,manifest TEXT,cap INTEGER,
              submitter TEXT,reviewer TEXT,runner TEXT,state TEXT,lease TEXT,expires REAL,created REAL,run TEXT);
            CREATE TABLE IF NOT EXISTS policies(project TEXT,version INTEGER,checks TEXT,reviewer TEXT,at REAL,
              PRIMARY KEY(project,version));
            CREATE TABLE IF NOT EXISTS audit(project TEXT,actor TEXT,job TEXT,action TEXT,at REAL);
            """)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            if os.name != "nt":
                self.path.chmod(0o600)
            db.row_factory = sqlite3.Row
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def _record(self, db, project, actor, action, job=None):
        db.execute(
            "INSERT INTO audit VALUES (?,?,?,?,?)", (project, actor, job, action, self.clock())
        )

    def create(self, project, ceiling):
        if type(ceiling) is not int or not 1 <= ceiling <= 100000:
            raise ValueError("Supply a total call budget between 1 and 100000.")
        with self.transaction() as db:
            if not db.execute(
                "INSERT OR IGNORE INTO projects(id,ceiling) VALUES (?,?)", (_name(project), ceiling)
            ).rowcount:
                raise ValueError("Project already exists.")
            self._record(db, project, "owner", "create")

    def register(self, project, name, role):
        if role not in ROLES or _name(name) == "owner":
            raise ValueError("Choose a member ID and one valid role.")
        token = secrets.token_urlsafe(32)
        with self.transaction() as db:
            if not db.execute("SELECT id FROM projects WHERE id=?", (_name(project),)).fetchone():
                raise ValueError("Unknown project.")
            if not db.execute(
                "INSERT OR IGNORE INTO members VALUES (?,?,?,?)",
                (project, name, role, _digest(token)),
            ).rowcount:
                raise ValueError("Member ID already used. Choose a new ID.")
            self._record(db, project, "owner", "register " + role + " " + name)
        return token

    def revoke(self, project, name):
        with self.transaction() as db:
            if not db.execute(
                "UPDATE members SET key=NULL WHERE project=? AND name=? AND key IS NOT NULL",
                (project, name),
            ).rowcount:
                raise ValueError("Unknown member.")
            for row in db.execute(
                "SELECT id FROM work WHERE project=? AND state IN ('pending','ready','running') AND ? IN (runner,submitter,reviewer)",
                (project, name),
            ).fetchall():
                self._stop(db, row["id"], "revoked")
            self._record(db, project, "owner", "revoke " + name)

    def _stop(self, db, job, state):
        db.execute("UPDATE work SET state=?,lease=NULL,expires=NULL WHERE id=?", (state, job))
        project = db.execute("SELECT project FROM work WHERE id=?", (job,)).fetchone()[0]
        self._record(db, project, "owner", state, job)

    def request(self, key, data):
        if not isinstance(data, dict) or not isinstance(key, str):
            raise ValueError("Invalid request.")
        with self.transaction() as db:
            member = db.execute(
                "SELECT project,name,role FROM members WHERE key=?", (_digest(key),)
            ).fetchone()
            if not member:
                raise ValueError("Unknown member.")
            project, name, role = member
            now = self.clock()
            for row in db.execute(
                "SELECT id FROM work WHERE project=? AND state='running' AND expires<=?",
                (project, now),
            ).fetchall():
                self._stop(db, row["id"], "interrupted")
            action = data.get("action")
            if action in ("policies", "pin", "submit", "approve", "claim"):
                versions = db.execute(
                    "SELECT version,checks,reviewer,at FROM policies WHERE project=? ORDER BY version DESC LIMIT 100",
                    (project,),
                ).fetchall()
                current = versions[0] if versions else None
                if action == "policies":
                    return [dict(row) for row in versions]
                if action == "pin":
                    version = data.get("version")
                    fingerprint = data.get("checks")
                    if (
                        role != "reviewer"
                        or type(version) is not int
                        or version != (current["version"] if current else 0)
                        or not isinstance(fingerprint, str)
                        or not re.fullmatch("[a-f0-9]{64}", fingerprint)
                        or (current and current["checks"] == fingerprint)
                    ):
                        raise ValueError("Review the current check set and version.")
                    db.execute(
                        "INSERT INTO policies VALUES(?,?,?,?,?)",
                        (project, version + 1, fingerprint, name, now),
                    )
                    self._record(db, project, name, "pin " + str(version + 1))
                    for row in db.execute(
                        "SELECT id FROM work WHERE project=? AND state IN ('pending','ready','running')",
                        (project,),
                    ).fetchall():
                        self._stop(db, row["id"], "checks_changed")
                    return dict(version=version + 1, checks=fingerprint)
                if current and (
                    data.get("checks") != current["checks"]
                    or type(data.get("version")) is not int
                    or data["version"] != current["version"]
                ):
                    raise ValueError("The reviewed checks changed. Reconcile the local project.")
            if action == "status":
                budget = dict(
                    db.execute(
                        "SELECT ceiling,spent FROM projects WHERE id=?", (project,)
                    ).fetchone()
                )
                jobs = db.execute(
                    "SELECT id,state,cap,manifest,submitter,reviewer,runner,run,expires FROM work WHERE project=? ORDER BY rowid DESC LIMIT 100",
                    (project,),
                )
                return dict(project=project, role=role, budget=budget, jobs=[dict(j) for j in jobs])
            if action == "audit":
                return [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM audit WHERE project=? ORDER BY rowid DESC LIMIT 200",
                        (project,),
                    )
                ]
            if role == "submitter" and action == "submit":
                manifest = data["manifest"]
                cap = data["calls"]
                if (
                    not isinstance(manifest, str)
                    or not re.fullmatch("[a-f0-9]{64}", manifest)
                    or type(cap) is not int
                    or not 1 <= cap <= 120
                ):
                    raise ValueError("Invalid plan.")
                if db.execute(
                    "SELECT 1 FROM work WHERE project=? AND manifest=? AND state IN ('pending','ready','running')",
                    (project, manifest),
                ).fetchone():
                    raise ValueError("Already submitted.")
                job = uuid4().hex
                db.execute(
                    "INSERT INTO work(id,project,manifest,cap,submitter,state,created) VALUES(?,?,?,?,?,'pending',?)",
                    (job, project, manifest, cap, name, now),
                )
                self._record(db, project, name, action, job)
                return dict(job=job)
            if role == "runner" and action == "claim":
                row = db.execute(
                    "SELECT * FROM work WHERE project=? AND manifest=? AND cap=? AND state='ready' ORDER BY rowid LIMIT 1",
                    (project, data["manifest"], data["calls"]),
                ).fetchone()
                if not row:
                    return None
                if not db.execute(
                    "UPDATE projects SET spent=spent+? WHERE id=? AND spent+?<=ceiling",
                    (row["cap"], project, row["cap"]),
                ).rowcount:
                    raise ValueError("Project call budget exhausted.")
                ticket = secrets.token_urlsafe(32)
                db.execute(
                    "UPDATE work SET state='running',runner=?,lease=?,expires=? WHERE id=?",
                    (name, _digest(ticket), now + LEASE, row["id"]),
                )
                self._record(db, project, name, action, row["id"])
                return dict(job=row["id"], ticket=ticket)
            job = data["job"]
            row = db.execute(
                "SELECT * FROM work WHERE id=? AND project=?", (job, project)
            ).fetchone()
            if row and role == "reviewer" and action == "approve" and row["state"] == "pending":
                if data["manifest"] != row["manifest"] or data["calls"] != row["cap"]:
                    raise ValueError("The local plan differs from the submitted plan.")
                db.execute("UPDATE work SET state='ready',reviewer=? WHERE id=?", (name, job))
            elif (
                row
                and role == "reviewer"
                and action == "stop"
                and row["state"] in ("pending", "ready", "running")
            ):
                self._stop(db, job, "stopped")
            elif (
                row
                and role == "runner"
                and row["runner"] == name
                and row["state"] == "running"
                and secrets.compare_digest(row["lease"], _digest(data["ticket"]))
            ):
                if action == "renew":
                    db.execute("UPDATE work SET expires=? WHERE id=?", (now + LEASE, job))
                elif action == "finish" and data.get("state") in ("review", "failed", "stopped"):
                    db.execute(
                        "UPDATE work SET state=?,run=?,lease=NULL,expires=NULL WHERE id=?",
                        (data["state"], _name(data["run"]), job),
                    )
                else:
                    raise ValueError("Invalid job result.")
            else:
                raise ValueError("Permission denied, lease expired or job changed.")
            if action != "renew":
                self._record(db, project, name, action, job)
            return dict(job=job, action=action)

    def app(self):
        from starlette.applications import Starlette
        from starlette.responses import JSONResponse
        from starlette.routing import Route

        async def post(request):
            try:
                headers = request.headers
                if (
                    headers.get("origin")
                    or headers.get("content-type") != "application/json"
                    or not 0 < int(headers.get("content-length", "0")) <= 4096
                    or headers.get("transfer-encoding")
                ):
                    raise ValueError()
                authorization = headers.get("authorization", "")
                if not re.fullmatch(r"Bearer [a-zA-Z0-9_-]{43}", authorization):
                    raise ValueError()
                return JSONResponse(
                    self.request(authorization[7:], await request.json()),
                    headers={"Cache-Control": "no-store"},
                )
            except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, OverflowError):
                return JSONResponse(
                    {"error": "Review your membership, plan, budget and lease."}, status_code=403
                )

        return Starlette(routes=[Route("/v1/pool", post, methods=["POST"])])


async def dispatch(service, request, plan, mode, calls, *, approved=None, version=0):
    """Claim one exact local plan. The coordinator never supplies commands or prompts."""
    import asyncio

    service._idle()
    manifest, seal, policy = prepare(service, plan, mode, calls)
    if approved is not None and approved != (manifest, seal, policy):
        raise ValueError("The approved plan changed.")
    lease = await request(
        action="claim", manifest=manifest, calls=calls, checks=policy, version=version
    )
    if not lease:
        return None
    run = service.start(**plan, mode=mode, ceiling=f"{calls} calls", approved_tree=seal)
    try:
        while not service.task.done():
            done, _ = await asyncio.wait([service.task], timeout=15)
            if not done:
                await request(action="renew", **lease)
        result = await service.wait(run["id"])
    except BaseException:
        if not service.task.done():
            await service.stop(run["id"])
            await service.wait(run["id"])
        raise
    state = result["state"] if result["state"] in ("review", "stopped") else "failed"
    await request(action="finish", **lease, state=state, run=run["id"])
    return dict(job=lease["job"], run=run["id"], state=state)
