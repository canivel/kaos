"""Durable, bounded, local scheduling for approved plans. Never apply or publish."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from kaos.harness import browser, budget, checks, hostos, intake, specialists
from kaos.harness.factory import (
    LIVE,
    Factory,
    _command,
    _dependencies,
    _fingerprint,
    _policy,
    _valid_text,
    check_assignments,
)
from kaos.harness.workspace import Workspace, _kaos_home

ACTIVE = ("waiting", "running", "paused")
FIELDS = ("cwd", "goal", "assignments", "verify", "acceptance", "scenario", "issue")


def seal(service, ws, snapshot, mode, workers):
    rules = (
        []
        if mode == "off"
        else sorted(
            (i["entry_id"], i["text"], i["status"])
            for _, i in checks.entries(service.bank, ws.scope, None)
        )
    )
    return _fingerprint(
        [
            ws.scope,
            str(ws.root),
            ws._shadow("rev-parse", snapshot + "^{tree}").stdout.strip(),
            _policy(ws, service.config, workers),
            rules,
            browser.library(service.afs, ws.scope) if mode != "off" else [],
        ]
    )


class Queue:
    def __init__(self, service):
        self.service = service
        suffix = _fingerprint(str(Path(service.afs.db_path).resolve()))[:24]
        self.path = _kaos_home() / ("schedule-" + suffix + ".sqlite")

    @contextmanager
    def transaction(self):
        if self.path.is_symlink():
            raise ValueError("Choose a local Kaos data directory.")
        db = sqlite3.connect(self.path, timeout=5)
        try:
            if os.name != "nt":
                self.path.chmod(0o600)
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, record TEXT NOT NULL)"
            )
            rows = {k: json.loads(r) for k, r in db.execute("SELECT id,record FROM jobs")}
            before = {k: json.dumps(v) for k, v in rows.items()}
            for row in rows.values():
                if row["state"] == "running" and not hostos.pid_alive(row["pid"]):
                    row.update(
                        state="interrupted",
                        error="Runner exited. Review recent builds before rescheduling.",
                    )
            yield rows
            for key, value in rows.items():
                data = json.dumps(value)
                if data != before.get(key):
                    db.execute("INSERT OR REPLACE INTO jobs VALUES (?,?)", (key, data))
            db.commit()
        finally:
            db.close()

    def list(self, scope=None):
        if not self.path.exists():
            return []
        with self.transaction() as rows:
            return [
                self.summary(r)
                for r in sorted(rows.values(), key=lambda x: x["due"])
                if scope is None or scope == r["scope"]
            ]

    @staticmethod
    def summary(r):
        result = {
            key: r[key]
            for key in (
                "id",
                "state",
                "due",
                "interval",
                "remaining",
                "runs",
                "error",
                "goal",
                "cwd",
                "ceiling",
                "mode",
                "owner",
            )
        }
        issue = r["plan"].get("issue")
        result["tracker"] = issue.get("provider", "github") if issue else None
        if issue:
            result["issue_key"] = issue["number"]
        return result

    def add(
        self,
        data,
        mode,
        ceiling=None,
        *,
        delay=0,
        interval=0,
        count=1,
        owner="cli",
        approved=None,
        once_per_issue=False,
    ):
        if not isinstance(data, dict) or not data.get("cwd") or not Path(data["cwd"]).is_dir():
            raise ValueError("Choose an existing project folder.")
        if (
            any(type(x) is not int for x in (delay, interval, count))
            or not 0 <= delay <= 43200
            or not 1 <= count <= 30
            or not 0 <= interval <= 43200
            or (count > 1 and interval < 5)
        ):
            raise ValueError("Choose 1–30 runs, at least five minutes apart, up to 30 days ahead.")
        if mode not in ("off", "review", "auto") or owner not in ("cli", "desktop"):
            raise ValueError("Unknown scheduling policy.")
        plan = {k: data[k] for k in FIELDS if k in data}
        workers = plan.get("assignments")
        if not isinstance(workers, list) or not 1 <= len(workers) <= 4:
            raise ValueError("Choose one to four assignments.")
        for w in workers:
            if not isinstance(w, dict):
                raise ValueError("Invalid worker.")
            _valid_text(w.get("model"), "a model", 200)
            _valid_text(w.get("task"), "a task", 3000)
        _dependencies(workers)
        if specialists.contracts(workers):
            final = _command(plan.get("acceptance"))
            if not final or final == plan.get("verify"):
                raise ValueError("Specialists need an independent final acceptance command.")
        check_assignments(plan["cwd"], workers, plan.get("goal"))
        _valid_text(plan.get("verify"), "a test command", 300)
        _valid_text(plan.get("goal"), "a goal", 4000)
        if plan.get("issue") is not None:
            if count != 1 or not plan.get("acceptance"):
                raise ValueError("An issue needs one build and an independent acceptance test.")
            plan["issue"] = intake.verify(plan["cwd"], plan["issue"])
        if plan.get("scenario") is not None:
            plan["scenario"] = browser.validate(plan["scenario"])
        service = self.service
        limits = budget.from_config(service.config, ceiling or None)
        if count > 1 and not limits["conversation"]:
            raise ValueError("Set a per-build budget before scheduling repeats.")
        with Workspace(plan["cwd"], strict=not hostos.is_windows(), network=False) as ws:
            Factory._validate_root(ws)
            plan["cwd"] = str(ws.root)
            revision = seal(service, ws, ws.snapshot("approved schedule"), mode, workers)
            if approved is not None and revision != approved:
                raise ValueError("The approved watch changed. Review the plan again.")
            key = _fingerprint([plan, mode, revision])
            row = dict(
                id=uuid4().hex,
                plan=plan,
                goal=plan["goal"],
                cwd=plan["cwd"],
                key=key,
                owner=owner,
                revision=revision,
                scope=ws.scope,
                state="waiting",
                runs=[],
                due=int(time.time()) + 60 * delay,
                interval=interval,
                remaining=count,
                mode=mode,
                ceiling=ceiling,
                limits=limits,
                error="",
            )
        with self.transaction() as rows:
            if once_per_issue:
                issue = plan["issue"]
                if any(
                    r["scope"] == row["scope"]
                    and (r["plan"].get("issue") or {}).get("repo") == issue["repo"]
                    and (r["plan"].get("issue") or {}).get("number") == issue["number"]
                    and (r["plan"].get("issue") or {}).get("revision") == issue["revision"]
                    for r in rows.values()
                ):
                    return None
            if any(r["key"] == key and r["state"] in ACTIVE for r in rows.values()):
                raise ValueError("This plan is already scheduled.")
            rows[row["id"]] = row
        return self.summary(row)

    def change(self, key, action):
        with self.transaction() as rows:
            r = rows.get(key)
            if not r or r["state"] not in ("paused", "waiting"):
                raise ValueError(
                    "Only waiting or paused schedules can change. Stop an active build separately."
                )
            if action not in ("pause", "resume", "cancel"):
                raise ValueError("Unknown queue action.")
            r["state"] = {"pause": "paused", "resume": "waiting", "cancel": "cancelled"}[action]
            return self.summary(r)

    def claim(self, owner):
        if not self.path.exists():
            return None
        with self.transaction() as rows:
            if any(r["state"] == "running" for r in rows.values()):
                return None
            ready = [
                r
                for r in rows.values()
                if r["state"] == "waiting" and r["owner"] == owner and r["due"] <= time.time()
            ]
            if not ready:
                return None
            row = min(ready, key=lambda r: r["due"])
            row.update(state="running", pid=os.getpid(), attempt=uuid4().hex)
            return row

    async def tick(self, mode, owner="cli", allowed=None):
        service = self.service
        service._idle()
        job = self.claim(owner)
        if not job:
            return None
        state, error = "interrupted", "Runner stopped before completion."
        try:
            plan = job["plan"]
            if job["key"] != _fingerprint([plan, job["mode"], job["revision"]]):
                raise ValueError("The approved plan changed. Review the plan again.")
            if mode != job["mode"] or (allowed is not None and not allowed(job)):
                raise ValueError(
                    "Permissions, models or learning settings changed. Review the plan."
                )
            if budget.from_config(service.config, job["ceiling"] or None) != job["limits"]:
                raise ValueError("Spending limits changed. Review the plan.")
            run = service.start(
                **plan, mode=mode, ceiling=job["ceiling"], approved_tree=job["revision"]
            )
            try:
                with self.transaction() as rows:
                    rows[job["id"]]["runs"].append(run["id"])
                await service.wait(run["id"])
            except (Exception, asyncio.CancelledError):
                # Factory.wait shields the worker task. Keep the queue claimed until
                # the worker exits, including when the runner itself is cancelled.
                if run["state"] in LIVE - {"applying"} and not service.stopping:
                    await service.stop(run["id"])
                await service.wait(run["id"])
                raise
            state, error = run["state"], run.get("error", "")
            if state == "paused":
                state = "build-paused"
        except Exception as exc:
            state, error = "blocked", str(exc)[:300]
        finally:
            with self.transaction() as rows:
                current = rows[job["id"]]
                if current["attempt"] != job["attempt"]:
                    raise RuntimeError("Schedule ownership changed.")
                current.update(state=state, error=error)
                current["remaining"] -= 1
                if state == "review" and current["remaining"]:
                    current.update(state="waiting", due=int(time.time()) + job["interval"] * 60)
        return self.summary(current)


async def schedule(desk):
    queue = Queue(desk.factory)
    while not desk.stopping:
        await asyncio.sleep(5)
        if desk.stopping or not queue.path.exists():
            continue

        def allowed(job):
            prefs = desk.prefs()
            models = {m["name"] for m in desk.models()}
            return (
                prefs["mode"] in ("auto", "ask")
                and prefs["budget"] == job["ceiling"]
                and all(
                    w[k] in models
                    for w in job["plan"]["assignments"]
                    for k in ("model", "fallback")
                    if w.get(k)
                )
            )

        try:
            await queue.tick(desk.prefs()["learning"], "desktop", allowed)
        except (ValueError, sqlite3.Error, OSError):
            continue
