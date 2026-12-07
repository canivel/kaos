"""RSI Studio API — what the harness learned, and whether it helped.

Read endpoints open the database read-only like the rest of the UI. The one
write endpoint (accept / reject a memory-bank entry) goes through the same
validated executor as every other bank change and only accepts same-machine
requests.
"""
from __future__ import annotations

import json
import sqlite3
from urllib.parse import urlparse

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from kaos.harness.bank import MemoryBank
from kaos.harness.consensus import win_rates
from kaos.harness.learning import improvement_curve


class _DB:
    """The slice of ``Kaos`` the harness readers need, over one connection."""

    def __init__(self, path: str, readonly: bool = True):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.execute("PRAGMA busy_timeout=5000")
        if readonly:
            self.conn.execute("PRAGMA query_only=ON")

    def _get_conn(self) -> sqlite3.Connection:
        return self.conn

    def close(self) -> None:
        self.conn.close()


def _has_harness(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN "
        "('harness_sessions','memory_bank','consensus_runs')").fetchone()[0] == 3


def _db_path(request: Request) -> str:
    from kaos.ui.server import _resolve_db
    return _resolve_db(request.query_params.get("db", "./kaos.db"))


def _local_only(request: Request) -> bool:
    """Refuse cross-site writes: a web page on another origin must not be able
    to approve what an agent proposed."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    host = urlparse(origin).hostname or ""
    return host in ("127.0.0.1", "localhost", "::1")


async def api_overview(request: Request) -> JSONResponse:
    try:
        db = _DB(_db_path(request))
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)}, status_code=400)
    try:
        if not _has_harness(db.conn):
            return JSONResponse({"available": False, "reason":
                                 "This database predates the harness (schema < 10). "
                                 "Run a `kaos chat` session against it to upgrade."})
        scopes = [r[0] for r in db.conn.execute(
            "SELECT scope FROM (SELECT scope, MAX(started_at) AS t FROM harness_sessions "
            "GROUP BY scope UNION SELECT scope, MAX(created_at) FROM memory_bank "
            "GROUP BY scope) GROUP BY scope ORDER BY MAX(t) DESC").fetchall()]
        scope = request.query_params.get("scope") or (scopes[0] if scopes else None)
        bank = MemoryBank(db.conn)
        entries = bank.entries(scope, status=("active", "pending"), limit=1000) if scope else []
        runs = []
        if scope:
            for r in db.conn.execute(
                    "SELECT run_id, mode, task, verify_cmd, candidates, winner, reason, rounds, "
                    "started_at, finished_at, metadata FROM consensus_runs WHERE scope = ? "
                    "ORDER BY started_at DESC LIMIT 50", (scope,)).fetchall():
                runs.append({"run_id": r[0], "mode": r[1], "task": r[2], "verify_cmd": r[3],
                             "candidates": json.loads(r[4] or "[]"), "winner": r[5],
                             "reason": r[6], "rounds": r[7], "started_at": r[8],
                             "finished_at": r[9], "metadata": json.loads(r[10] or "{}")})
        probes = []
        try:
            for r in db.conn.execute(
                    "SELECT exp_id, name, family, verdict, started_at, git_sha, lock_sha256 "
                    "FROM experiments ORDER BY started_at DESC, exp_id DESC LIMIT 50").fetchall():
                probes.append({"exp_id": r[0], "name": r[1], "family": r[2], "verdict": r[3],
                               "started_at": r[4], "git_sha": r[5], "lock_sha256": r[6]})
        except sqlite3.OperationalError:
            pass
        return JSONResponse({
            "available": True, "scope": scope, "scopes": scopes,
            "curve": improvement_curve(db, scope) if scope else
            {"sessions": [], "lessons": [], "summary": {}},
            "entries": entries, "consensus": runs,
            "win_rates": win_rates(db, scope) if scope else [], "probes": probes})
    finally:
        db.close()


async def api_entry(request: Request) -> JSONResponse:
    db = _DB(_db_path(request))
    try:
        trace = MemoryBank(db.conn).trace(request.path_params["id"])
        if not trace:
            return JSONResponse({"error": "no such entry"}, status_code=404)
        return JSONResponse(trace)
    finally:
        db.close()


async def api_entry_status(request: Request) -> JSONResponse:
    if not _local_only(request):
        return JSONResponse({"error": "cross-origin writes are refused"}, status_code=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "expected a JSON body"}, status_code=400)
    status = body.get("status")
    if status not in ("active", "rejected"):
        return JSONResponse({"error": "status must be 'active' or 'rejected'"}, status_code=400)
    db = _DB(_db_path(request), readonly=False)
    try:
        bank = MemoryBank(db.conn)
        entry = bank.get(request.path_params["id"])
        if entry is None:
            return JSONResponse({"error": "no such entry"}, status_code=404)
        res = bank.set_status(entry["scope"], entry["entry_id"], status)
        if not res.accepted:
            return JSONResponse({"error": res.reason}, status_code=409)
        return JSONResponse({"entry_id": entry["entry_id"], "status": status})
    finally:
        db.close()


async def api_session(request: Request) -> JSONResponse:
    """Everything needed to replay one session step by step."""
    db = _DB(_db_path(request))
    sid = request.path_params["id"]
    try:
        row = db.conn.execute(
            "SELECT session_id, scope, backend, started_at, ended_at, turns, tool_calls, "
            "tool_errors, duration_ms, outcome, outcome_source, learning, applied_entries, "
            "consensus_run_id FROM harness_sessions WHERE session_id = ?", (sid,)).fetchone()
        if row is None:
            return JSONResponse({"error": "no such session"}, status_code=404)
        cols = ["session_id", "scope", "backend", "started_at", "ended_at", "turns",
                "tool_calls", "tool_errors", "duration_ms", "outcome", "outcome_source",
                "learning", "applied_entries", "consensus_run_id"]
        session = dict(zip(cols, row))
        session["applied_entries"] = json.loads(session["applied_entries"] or "[]")
        steps = []
        for eid, etype, payload, ts in db.conn.execute(
                "SELECT event_id, event_type, payload, timestamp FROM events WHERE agent_id = ? "
                "AND event_type IN ('user_prompt','assistant_message','permission','verify',"
                "'undo','command','reflection','error','snapshot_restore','patch_applied',"
                "'skills_applied') "
                "ORDER BY event_id LIMIT 2000", (sid,)).fetchall():
            steps.append({"event_id": eid, "type": etype, "at": ts,
                          "data": json.loads(payload or "{}")})
        for name, inp, out, status, started, err in db.conn.execute(
                "SELECT tool_name, input, output, status, started_at, error_message "
                "FROM tool_calls WHERE agent_id = ? ORDER BY rowid LIMIT 2000",
                (sid,)).fetchall():
            try:
                title = json.loads(inp or "{}").get("title", "")
            except json.JSONDecodeError:
                title = ""
            steps.append({"event_id": None, "type": "tool", "at": started or "",
                          "data": {"kind": name, "title": title, "status": status,
                                   "error": err, "output": (out or "")[:1500]}})
        steps.sort(key=lambda s: (s["at"] or "", s["event_id"] or 0))
        applied = []
        if session["applied_entries"]:
            bank = MemoryBank(db.conn)
            applied = [e for e in (bank.get(i) for i in session["applied_entries"]) if e]
        return JSONResponse({"session": session, "steps": steps, "applied": applied})
    finally:
        db.close()


routes = [
    Route("/api/rsi/overview", api_overview),
    Route("/api/rsi/entry/{id}", api_entry),
    Route("/api/rsi/entry/{id}/status", api_entry_status, methods=["POST"]),
    Route("/api/rsi/session/{id}", api_session),
]
