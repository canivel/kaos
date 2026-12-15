"""Local staged delivery for browser-verified static assets."""

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from kaos.harness import browser, hostos
from kaos.harness.workspace import Workspace, _kaos_home

MIME = {
    "html": "text/html",
    "css": "text/css",
    "js": "text/javascript",
    "mjs": "text/javascript",
    "svg": "image/svg+xml",
}


def _hash(data):
    return hashlib.sha256(data.encode()).hexdigest()


class Delivery:
    def __init__(self, service):
        self.service = service
        db = str(Path(service.afs.db_path).resolve())
        self.path = _kaos_home() / ("delivery-" + _hash(db)[:24] + ".sqlite")

    def connect(self):
        if self.path.is_symlink():
            raise ValueError("Choose a local data directory.")
        db = sqlite3.connect(self.path)
        if os.name != "nt":
            self.path.chmod(0o600)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS bundles(id TEXT PRIMARY KEY,scope TEXT,run TEXT,body TEXT);
        CREATE TABLE IF NOT EXISTS targets(scope TEXT PRIMARY KEY,revision INTEGER,stable TEXT,canary TEXT,percent INTEGER,previous TEXT);
        CREATE TABLE IF NOT EXISTS history(scope TEXT,revision INTEGER,action TEXT,target TEXT,percent INTEGER,at REAL);
        """)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _current(db, scope):
        row = db.execute("SELECT * FROM targets WHERE scope=?", (scope,)).fetchone()
        return (
            dict(row)
            if row
            else dict(scope=scope, revision=0, stable=None, canary=None, percent=0, previous=None)
        )

    def status(self, scope):
        with self.connect() as db:
            return self._current(db, scope)

    def inspect(self, rid):
        run = self.service.get(rid)
        with self.connect() as db:
            db.execute("BEGIN")
            row = db.execute(
                "SELECT id FROM bundles WHERE scope=? AND run=? ORDER BY rowid DESC LIMIT 1",
                (run["scope"], rid),
            ).fetchone()
            result = dict(target=self._current(db, run["scope"]), id=None, run=rid, files=[])
            if row:
                item = self.bundle(db, run["scope"], row[0])
                if item["tree"] != run["tree"] or item["run"] != rid:
                    raise ValueError("Staged build does not match the applied version.")
                result.update(id=row[0], files=sorted(item["files"]))
            return result

    def stage(self, rid):
        run = self.service.get(rid)
        specs = self.service._scenarios(run)
        if (
            run["state"] != "applied"
            or run.get("error")
            or run.get("exit") != 0
            or not specs
            or not run.get("browser")
            or not all(i["after"]["passed"] for i in run["browser"])
        ):
            raise ValueError("Apply a verified browser build first.")
        with Workspace(run["cwd"], strict=not hostos.is_windows(), network=False) as ws:
            self.service._validate_root(ws)
            snap = ws.snapshot("stage browser build")
            if (
                ws.scope != run["scope"]
                or ws._shadow("rev-parse", snap + "^{tree}").stdout.strip() != run["tree"]
            ):
                raise ValueError("Project changed. Build and verify it again.")
            for spec in specs:
                if not browser.run(ws, snap, spec)["passed"]:
                    raise ValueError("A browser check failed during staging.")
            files = browser._assets(ws, snap, specs[0])
        body = json.dumps(
            dict(run=rid, scope=ws.scope, tree=run["tree"], page=specs[0]["page"], files=files),
            sort_keys=True,
        )
        token = _hash(body)
        with self.connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO bundles VALUES (?,?,?,?)", (token, ws.scope, rid, body)
            )
            return dict(id=token, run=rid, files=sorted(files), target=self._current(db, ws.scope))

    @staticmethod
    def bundle(db, scope, token):
        row = db.execute(
            "SELECT body FROM bundles WHERE scope=? AND id=?", (scope, token)
        ).fetchone()
        if not row or _hash(row[0]) != token:
            raise ValueError("Unknown or modified bundle.")
        return json.loads(row[0])

    def change(self, scope, revision, action, token, percent=0):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            state = self._current(db, scope)
            if type(revision) is not int or revision != state["revision"]:
                raise ValueError("Delivery changed. Review the current version first.")
            if action == "rollback":
                if state["canary"] == token and token:
                    state.update(canary=None, percent=0)
                elif not state["canary"] and state["stable"] == token and state["previous"]:
                    self.bundle(db, scope, state["previous"])
                    state.update(stable=state["previous"], previous=None)
                else:
                    raise ValueError(
                        "Select the active canary or a release with a previous version."
                    )
            elif action == "canary":
                if (
                    not state["stable"]
                    or state["canary"]
                    or state["stable"] == token
                    or type(percent) is not int
                    or not 1 <= percent <= 25
                ):
                    raise ValueError("Choose a new bundle, a stable baseline and 1 to 25 percent.")
                self.bundle(db, scope, token)
                state.update(canary=token, percent=percent)
            elif action == "promote":
                if state["stable"] and state["canary"] != token:
                    raise ValueError("Start a canary for that bundle first.")
                self.bundle(db, scope, token)
                state.update(previous=state["stable"], stable=token, canary=None, percent=0)
            else:
                raise ValueError("Unknown delivery action.")
            state["revision"] += 1
            db.execute(
                "INSERT OR REPLACE INTO targets VALUES (:scope,:revision,:stable,:canary,:percent,:previous)",
                state,
            )
            db.execute(
                "INSERT INTO history VALUES (?,?,?,?,?,?)",
                (scope, state["revision"], action, token, state["percent"], time.time()),
            )
            return state

    def app(self, scope):
        from starlette.applications import Starlette
        from starlette.responses import Response
        from starlette.routing import Route
        import secrets

        def asset(request):
            visitor = request.cookies.get("kaos_preview") or secrets.token_hex(16)
            try:
                with self.connect() as db:
                    db.execute("BEGIN")
                    target = self._current(db, scope)
                    chosen = (
                        target["canary"]
                        if int(_hash(visitor), 16) % 100 < target["percent"]
                        else target["stable"]
                    )
                    bundle = self.bundle(db, scope, chosen)
            except (ValueError, sqlite3.Error):
                return Response(status_code=503)
            path = request.path_params["path"] or bundle["page"]
            if path not in bundle["files"]:
                return Response(status_code=404)
            response = Response(
                bundle["files"][path],
                media_type=MIME[Path(path).suffix[1:].lower()],
                headers={
                    "Content-Security-Policy": "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                    "X-Kaos-Bundle": chosen,
                },
            )
            if not request.cookies.get("kaos_preview"):
                response.set_cookie("kaos_preview", visitor, httponly=True, samesite="strict")
            return response

        return Starlette(routes=[Route("/{path:path}", asset)])
