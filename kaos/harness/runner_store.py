"""Local coordination for a trusted Kaos host.

Only the host opens this database. No request may choose its own authenticated
identity. This module has no remote transport and stores no commands or source.
A runner needs an explicit, current lease and an atomic start before execution.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time
from uuid import uuid4


ROLES = frozenset({"admin", "submit", "review", "observe", "run"})
ACTIVE = {"queued", "approved", "leased", "running"}
IDENTIFIER = re.compile(r"[A-Za-z0-9][-A-Za-z0-9_.]{0,95}")
DIGEST = re.compile(r"[a-f0-9]{64}")


def _name(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Use a short identifier.")
    return value


def _digest(value):
    if not isinstance(value, str) or not DIGEST.fullmatch(value):
        raise ValueError("A SHA-256 digest is required.")
    return value


def _calls(value, minimum=1):
    if type(value) is not int or not minimum <= value <= 1_000_000:
        raise ValueError("Invalid model call limit.")
    return value


def _hash(content):
    return hashlib.sha256(content).hexdigest()


def _scope_hash(org, project):
    return _hash(json.dumps([_name(org), _name(project)]).encode())


def _archive(scope, p):
    return json.dumps(
        dict(
            schema=1,
            scope=scope,
            project={
                **p,
                "jobs": {
                    key: {k: v for k, v in j.items() if k != "lease"}
                    for key, j in p["jobs"].items()
                },
            },
        ),
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


def _secret(token):
    if not isinstance(token, str) or len(token) > 128:
        raise PermissionError("Invalid runner lease.")
    return hashlib.sha256(token.encode()).hexdigest()


def _audit(project, now, actor, action, job=None, **details):
    project["events"].append(
        dict(
            sequence=len(project["events"]) + 1,
            at=now,
            actor=actor,
            action=action,
            job=job["id"] if job else None,
            **details,
        )
    )


def _usage(project):
    jobs = project["jobs"].values()
    spent = sum(j.get("spent", 0) for j in jobs)
    reserved = sum(j["limit"] for j in jobs if j["state"] in ACTIVE)
    return dict(
        budget=project["budget"],
        spent=spent,
        reserved=reserved,
        available=project["budget"] - spent - reserved,
    )


def _stop(project, job, now, actor, reason):
    # A disconnected worker may still be running. Never reissue it or
    # assume unused calls are available until the actual result is reconciled.
    if job["state"] == "running":
        job.update(state="uncertain", spent=job["limit"])
    else:
        job.update(state="cancelled")
    job.pop("lease", None)
    _audit(project, now, actor, reason, job, state=job["state"])


def _sweep(project, now):
    for j in project["jobs"].values():
        if j["state"] not in ACTIVE:
            continue
        if j["deadline"] <= now:
            _stop(project, j, now, None, "expired")
        elif j["state"] in {"running", "leased"} and j["until"] <= now:
            if j["state"] == "running":
                _stop(project, j, now, None, "runner_lost")
            else:
                # A lease that was never started has no authority to execute.
                j.update(state="approved")
                for field in ("lease", "runner", "until"):
                    j.pop(field)
                _audit(project, now, None, "lease_expired", j)


def _lookup(project, key):
    job = project["jobs"].get(_name(key))
    if not job:
        raise ValueError("Unknown team job.")
    return job


def _public(job):
    return {k: v for k, v in job.items() if k not in {"lease", "request"}}


class Coordinator:
    """Single-host, isolated metadata and budget transaction per project."""

    def __init__(self, path, *, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS runner_projects(
                org TEXT NOT NULL, project TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(org, project))""")
            db.execute("""CREATE TABLE IF NOT EXISTS runner_views (
                folder TEXT PRIMARY KEY,org TEXT NOT NULL,project TEXT NOT NULL)""")
            db.execute("CREATE TABLE IF NOT EXISTS retired_projects (scope TEXT PRIMARY KEY)")

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=8)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def provision(self, org, project, owner, budget, checks):
        """Host-only creation. Never overwrite a previous project."""
        data = dict(
            members={_name(owner): ["admin"]},
            budget=_calls(budget),
            checks=_digest(checks),
            revision=1,
            proposals={},
            versions=[checks],
            jobs={},
            events=[],
        )
        _audit(data, self.clock(), owner, "created", checks=checks, budget=budget)
        with self._db() as db:
            self._available(db, org, project)
            db.execute(
                "INSERT INTO runner_projects VALUES(?,?,?)",
                (_name(org), _name(project), json.dumps(data)),
            )

    @staticmethod
    def _available(db, org, project):
        if db.execute(
            "SELECT 1 FROM retired_projects WHERE scope=?", (_scope_hash(org, project),)
        ).fetchone():
            raise ValueError("This project was retired.")

    def recover(self, org, project, owner, archive, *, expected):
        """Disaster recovery on an empty host with a separately pinned archive hash.
        This is a host operation. Never accept the expected digest from the archive.
        All old credentials and open approvals become invalid.
        """
        _name(owner)
        if not isinstance(archive, bytes) or not hmac.compare_digest(
            _hash(archive), _digest(expected)
        ):
            raise ValueError("Archive does not match the host checkpoint.")
        document = json.loads(archive)
        if document.get("schema") != 1 or document.get("scope") != [_name(org), _name(project)]:
            raise ValueError("Archive does not belong to this project.")
        data = document["project"]
        now = self.clock()
        for job in data["jobs"].values():
            if job["state"] in ACTIVE:
                _stop(data, job, now, owner, "recovery")
        for draft in data["proposals"].values():
            if draft["state"] == "pending":
                draft["state"] = "withdrawn"
        data["members"] = {owner: ["admin"]}
        _audit(data, now, owner, "restored", checkpoint=expected)
        with self._db() as db:
            self._available(db, org, project)
            db.execute(
                "INSERT INTO runner_projects VALUES(?,?,?)", (org, project, json.dumps(data))
            )

    def bind(self, org, project, principal):
        """For the trusted host to bind AFTER identity verification."""
        return Project(self, (_name(org), _name(project)), _name(principal))


class Project:
    def __init__(self, coordinator, scope, actor):
        self.host, self.scope, self.actor = coordinator, scope, actor

    @contextmanager
    def _transaction(self, *roles):
        with self.host._db() as db:
            row = db.execute(
                "SELECT payload FROM runner_projects WHERE org=? AND project=?", self.scope
            ).fetchone()
            data = json.loads(row[0]) if row else None
            if data is None or not set(roles).intersection(data["members"].get(self.actor, [])):
                raise PermissionError("This project action is unavailable.")
            now = self.host.clock()
            _sweep(data, now)
            yield data, now
            if _usage(data)["available"] < 0:
                raise ValueError("Insufficient project budget.")
            db.execute(
                "UPDATE runner_projects SET payload=? WHERE org=? AND project=?",
                (json.dumps(data), *self.scope),
            )

    def status(self):
        with self._transaction("observe", "admin") as (p, _):
            return dict(
                **_usage(p),
                revision=p["revision"],
                checks=p["checks"],
                jobs=[_public(job) for job in p["jobs"].values()],
            )

    def audit(self, after=0):
        with self._transaction("observe", "admin") as (p, _):
            if type(after) is not int or after < 0:
                raise ValueError("Invalid audit offset.")
            return p["events"][after:]

    def grant(self, subject, roles):
        _name(subject)
        if not isinstance(roles, (set, tuple, list)) or not set(roles) <= ROLES:
            raise ValueError("Unknown project role.")
        with self._transaction("admin") as (p, now):
            old = set(p["members"].get(subject, []))
            roles = set(roles)
            if old == roles:
                return
            if roles:
                p["members"][subject] = sorted(roles)
            else:
                p["members"].pop(subject, None)
            if not any("admin" in r for r in p["members"].values()):
                raise ValueError("Keep at least one administrator.")
            for j in p["jobs"].values():
                if j["state"] in ACTIVE and any(
                    j.get(field) == subject and role in old - roles
                    for field, role in (
                        ("author", "submit"),
                        ("reviewer", "review"),
                        ("runner", "run"),
                    )
                ):
                    _stop(p, j, now, self.actor, "role_removed")
            if "submit" in old - roles:
                for draft in p["proposals"].values():
                    if draft["state"] == "pending" and draft["author"] == subject:
                        draft["state"] = "withdrawn"
                        _audit(p, now, self.actor, "withdrawn", proposal=draft["id"])
            _audit(p, now, self.actor, "roles", subject=subject, roles=sorted(roles))

    def set_budget(self, calls):
        with self._transaction("admin") as (p, now):
            p["budget"] = _calls(calls)
            _audit(p, now, self.actor, "budget", budget=calls)

    def submit(self, request, *, plan, base, checks, limit, lifetime=3600):
        """Reserve calls once and bind a request ID to one exact input."""
        if type(lifetime) is not int or not 1 <= lifetime <= 86400:
            raise ValueError("Invalid lifetime.")
        spec = dict(
            author=self.actor,
            request=_name(request),
            plan=_digest(plan),
            base=_digest(base),
            checks=_digest(checks),
            limit=_calls(limit),
            lifetime=lifetime,
        )
        with self._transaction("submit") as (p, now):
            for j in p["jobs"].values():
                if j["author"] == self.actor and j["request"] == request:
                    if not all(j[k] == v for k, v in spec.items()):
                        raise ValueError("Request already used with different inputs.")
                    return _public(j)
            if p["checks"] != checks:
                raise ValueError("Refresh the project checks.")
            job = dict(
                **spec,
                id=uuid4().hex,
                revision=p["revision"],
                state="queued",
                deadline=now + lifetime,
            )
            p["jobs"][job["id"]] = job
            _audit(
                p,
                now,
                self.actor,
                "submitted",
                job,
                plan=plan,
                base=base,
                checks=checks,
                limit=limit,
            )
            return _public(job)

    def approve(self, key, *, plan, base, checks):
        with self._transaction("review") as (p, now):
            j = _lookup(p, key)
            if self.actor == j["author"]:
                raise PermissionError("A different reviewer must approve.")
            if (j["plan"], j["base"], j["checks"]) != (plan, base, checks) or p["checks"] != checks:
                raise ValueError("Recheck the exact plan, project and checks.")
            if j["state"] == "approved" and j["reviewer"] == self.actor:
                return _public(j)
            if j["state"] != "queued":
                raise ValueError("Job cannot be approved.")
            j.update(state="approved", reviewer=self.actor)
            _audit(p, now, self.actor, "approved", j)
            return _public(j)

    def cancel(self, key):
        with self._transaction("admin", "submit") as (p, now):
            j = _lookup(p, key)
            if self.actor != j["author"] and "admin" not in p["members"][self.actor]:
                raise PermissionError("Only the submitter or administrator may cancel.")
            if j["state"] in ACTIVE:
                _stop(p, j, now, self.actor, "cancelled")

    def claim(self, *, base, checks, lease_seconds=60, plan=None):
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 300:
            raise ValueError("Choose a short lease.")
        with self._transaction("run") as (p, now):
            if _digest(checks) != p["checks"]:
                raise ValueError("Runner checks are stale.")
            _digest(base)
            for j in p["jobs"].values():
                if plan is not None and j["plan"] != _digest(plan):
                    continue
                if j["state"] != "approved" or j["base"] != base or j["checks"] != checks:
                    continue
                if self.actor in (j["reviewer"], j["author"]):
                    continue
                token = secrets.token_urlsafe(32)
                j.update(
                    state="leased",
                    runner=self.actor,
                    until=min(now + lease_seconds, j["deadline"]),
                    lease=_secret(token),
                    lease_seconds=lease_seconds,
                )
                _audit(p, now, self.actor, "claimed", j)
                return dict(**_public(j), token=token)
            return None

    def _holder(self, p, key, token):
        j = _lookup(p, key)
        if (
            j.get("runner") != self.actor
            or not hmac.compare_digest(j.get("lease", ""), _secret(token))
            or j["checks"] != p["checks"]
            or j["revision"] != p["revision"]
        ):
            raise PermissionError("The lease is no longer valid.")
        return j

    def start(self, key, token, *, plan, base, checks):
        """Exactly one successful transition may start a worker."""
        with self._transaction("run") as (p, now):
            j = self._holder(p, key, token)
            if (plan, base, checks) != (j["plan"], j["base"], j["checks"]):
                raise ValueError("Inputs changed after approval.")
            if j["state"] != "leased":
                raise ValueError("Start already consumed.")
            j.update(state="running")
            _audit(p, now, self.actor, "started", j)
            return _public(j)

    def heartbeat(self, key, token):
        with self._transaction("run") as (p, now):
            j = self._holder(p, key, token)
            if j["state"] != "running":
                raise ValueError("No active worker.")
            j["until"] = min(now + j["lease_seconds"], j["deadline"])
            return j["until"]

    def authorize_call(self, key, token):
        """Claim one inference slot before dispatch, even across concurrent workers."""
        with self._transaction("run") as (p, now):
            j = self._holder(p, key, token)
            n = j.get("attempted", 0) + 1
            if j["state"] != "running" or n > j["limit"]:
                raise ValueError("No remaining approved calls.")
            j["attempted"] = n
            return n

    def interrupt(self, key, token):
        with self._transaction("run") as (p, now):
            j = self._holder(p, key, token)
            if j["state"] != "running":
                raise ValueError("No active worker.")
            _stop(p, j, now, self.actor, "interrupted")

    def finish(self, key, token, *, evidence, calls, passed):
        if type(passed) is not bool:
            raise ValueError("Invalid outcome.")
        receipt = dict(evidence=_digest(evidence), spent=_calls(calls, 0), passed=passed)
        with self._transaction("run") as (p, now):
            j = self._holder(p, key, token)
            if j["state"] == "finished" and all(j[k] == v for k, v in receipt.items()):
                return _public(j)
            if j["state"] != "running" or not j.get("attempted", 0) <= calls <= j["limit"]:
                raise ValueError("Invalid or conflicting result.")
            j.update(state="finished", **receipt)
            _audit(p, now, self.actor, "finished", j, **receipt)
            return _public(j)

    def policy(self):
        """Read version pins. The reviewed contents stay in the project."""
        with self._transaction(*ROLES) as (p, _):
            return dict(
                revision=p["revision"],
                checks=p["checks"],
                versions=p["versions"],
                proposals=list(p["proposals"].values()),
            )

    def propose(self, *, revision, checks, evidence, rollback=None):
        """Bind a reviewed manifest to its exact parent, including after a rollback."""
        with self._transaction("submit") as (p, now):
            if type(revision) is not int or revision != p["revision"]:
                raise ValueError("Refresh the project checks before proposing.")
            if _digest(checks) == p["checks"]:
                raise ValueError("The project already uses this version.")
            if rollback is not None and (
                type(rollback) is not int
                or not 1 <= rollback < revision
                or checks != p["versions"][rollback - 1]
            ):
                raise ValueError("Select the exact previous version.")
            spec = dict(
                author=self.actor,
                parent=revision,
                checks=checks,
                evidence=_digest(evidence),
                rollback=rollback,
            )
            for draft in p["proposals"].values():
                if draft["state"] == "pending" and all(draft[k] == v for k, v in spec.items()):
                    return draft
            draft = dict(id=uuid4().hex, state="pending", **spec)
            p["proposals"][draft["id"]] = draft
            _audit(p, now, self.actor, "proposed", proposal=draft["id"], **spec)
            return draft

    def decide(self, key, *, revision, checks, evidence, accept):
        with self._transaction("review") as (p, now):
            draft = p["proposals"].get(_name(key))
            if not draft or draft["state"] != "pending":
                raise ValueError("No open proposal.")
            if draft["author"] == self.actor:
                raise PermissionError("A different reviewer must decide.")
            if (
                type(accept) is not bool
                or type(revision) is not int
                or revision != p["revision"]
                or revision != draft["parent"]
                or checks != draft["checks"]
                or evidence != draft["evidence"]
            ):
                raise ValueError("Refresh the proposal and check its evidence.")
            draft.update(state="accepted" if accept else "declined", reviewer=self.actor)
            _audit(
                p,
                now,
                self.actor,
                draft["state"],
                proposal=key,
                parent=revision,
                checks=checks,
                evidence=evidence,
            )
            if accept:
                p["versions"].append(checks)
                p.update(checks=checks, revision=revision + 1)
                for other in p["proposals"].values():
                    if other["state"] == "pending":
                        other["state"] = "stale"
                        _audit(p, now, self.actor, "stale", proposal=other["id"])
                for job in p["jobs"].values():
                    if job["state"] in ACTIVE:
                        _stop(p, job, now, self.actor, "checks_changed")
            return draft

    def reconcile(self, key, *, evidence, calls):
        """A host admin can recover capacity after independently verifying usage.
        An interrupted job can never be turned into a success or restarted here.
        """
        receipt = dict(evidence=_digest(evidence), spent=_calls(calls, 0))
        with self._transaction("admin") as (p, now):
            job = _lookup(p, key)
            if self.actor in (job.get("runner"), job["author"]):
                raise PermissionError("Require an independent usage review.")
            if job["state"] == "reconciled" and all(job[k] == v for k, v in receipt.items()):
                return _public(job)
            if job["state"] != "uncertain" or not job.get("attempted", 0) <= calls <= job["limit"]:
                raise ValueError("Cannot reconcile this receipt.")
            job.update(state="reconciled", **receipt)
            _audit(p, now, self.actor, "reconciled", job, **receipt)
            return _public(job)

    def backup(self):
        with self._transaction("admin") as (p, _):
            data = _archive(self.scope, p)
            return data, _hash(data)

    def retire(self, expected):
        """Erase host metadata for this project only. Do not revive stale backups."""
        with self.host._db() as db:
            self._retire(db, expected)

    def _admin_snapshot(self, db, expected, *, attached):
        schema = "live" if attached else "main"
        row = db.execute(
            f"SELECT payload FROM {schema}.runner_projects WHERE org=? AND project=?", self.scope
        ).fetchone()
        p = json.loads(row[0]) if row else None
        if not p or "admin" not in p["members"].get(self.actor, []):
            raise PermissionError("This project action is unavailable.")
        if not hmac.compare_digest(_hash(_archive(self.scope, p)), _digest(expected)):
            raise ValueError("The checkpoint changed. Review the current state first.")
        return p

    def _rotate_checkpoint(self, db, expected):
        """Append the receipt inside the checkpoint database's attached transaction."""
        p = self._admin_snapshot(db, expected, attached=True)
        _audit(p, self.host.clock(), self.actor, "checkpoint_rotated", previous=expected)
        changed = db.execute(
            "UPDATE live.runner_projects SET payload=? WHERE org=? AND project=?",
            (json.dumps(p), *self.scope),
        )
        if changed.rowcount != 1:
            raise ValueError("Checkpoint event could not be recorded.")
        raw = _archive(self.scope, p)
        return raw, _hash(raw)

    def _retire(self, db, expected, *, attached=False):
        schema = "live" if attached else "main"
        p = self._admin_snapshot(db, expected, attached=attached)
        if any(j["state"] in ACTIVE | {"uncertain"} for j in p["jobs"].values()):
            raise ValueError("Resolve all outstanding jobs before deletion.")
        db.execute(f"INSERT INTO {schema}.retired_projects VALUES (?)", (_scope_hash(*self.scope),))
        db.execute(f"DELETE FROM {schema}.runner_views WHERE org=? AND project=?", self.scope)
        db.execute(f"DELETE FROM {schema}.runner_projects WHERE org=? AND project=?", self.scope)
