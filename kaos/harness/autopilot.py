"""The learning loop, running by itself.

MemRSI's cycle is: act → diagnose → propose a memory revision → evaluate it
on a fixed check → keep it or revert it. Here that cycle runs without anyone
triggering a step:

    session ends
      ├─ wrap_up()   verify with the repository's known test command if the
      │              session changed files and has no outcome yet, then ask
      │              the agent what it learned. Proposals become active at once.
      └─ cycle()     mirror lessons into the skill library, run the dream
                     cycle, adopt what it found (recurring failures), and
                     RETIRE lessons the evidence argues against.
    in the background
      └─ credit_job()  replay one unmeasured lesson's own task with and
                       without it (leave-one-out) and record the difference.
                       A lesson measured to hurt is retired by the next cycle.

Nothing is hidden: every step is a logged bank operation with a reason, shown
in the activity feed (``activity``), and any of it can be undone by hand.

``harness.learning`` in kaos.yaml selects the mode:

- ``auto``   (default) the loop above
- ``review`` proposals wait as pending and nothing is retired for you
- ``off``    no learning

The loop still cannot edit its evaluator: the verify command comes from
config or from what a person ran, never from a reflection; the read path
(``MemoryBank.render``) is untouched.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from kaos.harness.bank import MemoryBank

if TYPE_CHECKING:
    from kaos.harness.session import Session

MODES = ("auto", "review", "off")
DEFAULT_CREDIT_PER_DAY = 1
AUTOPILOT = "autopilot"          # the session_id recorded on automatic bank ops


def settings(config: dict | None) -> dict:
    h = (config or {}).get("harness") or {}
    mode = str(h.get("learning", "auto")).lower()
    if mode in ("true", "on", "yes"):
        mode = "auto"
    if mode in ("false", "no"):
        mode = "off"
    auto = h.get("auto") or {}
    try:
        credit = max(0, int(auto.get("credit_per_day", DEFAULT_CREDIT_PER_DAY)))
    except (TypeError, ValueError):
        credit = DEFAULT_CREDIT_PER_DAY
    return {"mode": mode if mode in MODES else "auto", "credit_per_day": credit,
            "verify": h.get("verify") or None}


# ── verification that needs nobody ──────────────────────────────────


def known_verify(afs, scope: str, config: dict | None = None) -> str | None:
    """The test command for this repository: ``harness.verify`` from config,
    else the last one a person ran here. Never taken from agent output."""
    cmd = settings(config)["verify"]
    if cmd:
        return str(cmd)
    row = afs.conn.execute(
        "SELECT e.payload FROM events e JOIN harness_sessions h ON h.session_id = e.agent_id "
        "WHERE h.scope = ? AND e.event_type = 'verify' ORDER BY e.event_id DESC LIMIT 1",
        (scope,)).fetchone()
    if row:
        try:
            return json.loads(row[0] or "{}").get("command") or None
        except json.JSONDecodeError:
            return None
    return None


def auto_verify(session: "Session", config: dict | None = None) -> bool | None:
    """Score a session nobody scored: if it changed files and the repository
    has a known test command, run it. Returns the result, or None if skipped."""
    if session.outcome or not session.turns or not session.start_snapshot:
        return None
    try:
        if not session.workspace.changed_files(session.start_snapshot):
            return None
        cmd = known_verify(session.afs, session.scope, config)
        return session.verify(cmd) if cmd else None
    except Exception:  # noqa: BLE001 — scoring is an extra, never a blocker
        return None


# ── the cycle ───────────────────────────────────────────────────────


async def wrap_up(session: "Session", config: dict | None = None,
                  mode: str | None = None) -> dict:
    """Run at the end of a session, before ``session.close()``.
    Returns ``{"mode", "verified", "cards"}``. Never raises."""
    mode = mode or settings(config)["mode"]
    out: dict = {"mode": mode, "verified": None, "cards": []}
    if mode == "off" or not session.learning or not session.turns:
        return out
    if getattr(session, "_wrapped_at", None) == session.turns:
        return out                     # nothing new since the last wrap-up
    out["verified"] = auto_verify(session, config)
    from kaos.harness.learning import reflect
    try:
        out["cards"] = await reflect(session, auto_accept=mode == "auto")
    except Exception:  # noqa: BLE001
        out["cards"] = []
    session._wrapped_at = session.turns
    return out


def cycle(afs, scope: str, mode: str = "auto") -> dict:
    """Keep-or-revert. Free (no model calls); run after ``session.close()``.

    Returns ``{"learned": [...], "retired": [...], "proposed": [...],
    "review": [...]}``. In ``review`` mode nothing is adopted or retired.
    """
    out: dict = {"learned": [], "retired": [], "proposed": [], "review": []}
    if mode == "off":
        return out
    from kaos.harness.plasticity import dream_proposals, sync_lessons
    try:
        found = dream_proposals(afs, scope, apply=mode == "auto")
    except Exception:  # noqa: BLE001
        return out
    out["proposed"], out["review"] = found["proposed"], found["review"]
    if mode != "auto":
        return out
    bank = MemoryBank(afs._get_conn)
    for card in found["proposed"]:
        res = bank.apply(scope, {"operation": "STATUS", "target": card["entry_id"],
                                 "status": "active",
                                 "reason": f"seen in {card['sessions']} sessions"}, AUTOPILOT)
        if res.accepted:
            out["learned"].append(card)
    for card in found["review"]:
        res = bank.apply(scope, {"operation": "STATUS", "target": card["entry_id"],
                                 "status": "rejected", "reason": card["reason"]}, AUTOPILOT)
        if res.accepted:
            out["retired"].append(card)
    if out["retired"]:
        sync_lessons(afs.conn, scope)
    return out


def activity(afs, scope: str, limit: int = 40) -> list[dict]:
    """What the loop did, newest first — the feed the UI shows."""
    rows = afs.conn.execute(
        "SELECT o.op_id, o.operation, o.session_id, o.target_entry, o.payload, o.accepted, "
        "o.created_at, b.text, b.kind, b.layer, b.status, b.uses, b.wins, b.credit, b.credit_n "
        "FROM memory_bank_ops o LEFT JOIN memory_bank b ON b.entry_id = "
        "COALESCE(o.target_entry, json_extract(o.payload, '$.entry_id')) "
        "WHERE o.scope = ? AND o.accepted = 1 AND o.operation IN ('ADD','STATUS','UPDATE') "
        "ORDER BY o.created_at DESC, o.op_id DESC LIMIT ?", (scope, limit)).fetchall()
    out = []
    for r in rows:
        try:
            p = json.loads(r[4] or "{}")
        except json.JSONDecodeError:
            p = {}
        if r[1] == "ADD":
            what = "noted" if r[9] == "history" else (
                "proposed" if p.get("status") == "pending" else "learned")
        elif r[1] == "UPDATE":
            what = "updated"
        else:
            what = {"active": "accepted", "rejected": "retired"}.get(p.get("status"),
                                                                     p.get("status") or "changed")
        out.append({
            "op_id": r[0], "what": what, "automatic": r[2] == AUTOPILOT,
            "by": "kaos" if r[2] == AUTOPILOT else ("agent" if r[2] else "you"),
            "entry_id": r[3] or p.get("entry_id"), "reason": p.get("reason") or "",
            "at": r[6], "text": r[7] or p.get("text") or "", "kind": r[8], "layer": r[9],
            "status": r[10], "uses": r[11] or 0, "wins": r[12] or 0,
            "credit": r[13], "credit_n": r[14] or 0})
    return out


# ── background credit ───────────────────────────────────────────────


def _credit_runs_today(afs) -> int:
    row = afs.conn.execute(
        "SELECT COUNT(*) FROM harness_sessions "
        "WHERE json_extract(metadata, '$.credit_for') IS NOT NULL "
        "AND json_extract(metadata, '$.arm') = 'with' "
        "AND started_at >= strftime('%Y-%m-%dT%H:%M:%f','now','-1 day')").fetchone()
    return int(row[0] or 0)


def credit_candidate(afs, scope: str) -> dict | None:
    """The newest active lesson never measured whose source session has both
    a task (its first prompt) and a verify command to replay."""
    bank = MemoryBank(afs._get_conn)
    for e in bank.lessons(scope):
        src = e["source_session"]
        if e["credit_n"] or not src or src == AUTOPILOT:
            continue
        task = verify = None
        for etype, payload in afs.conn.execute(
                "SELECT event_type, payload FROM events WHERE agent_id = ? AND event_type IN "
                "('user_prompt','verify') ORDER BY event_id", (src,)).fetchall():
            try:
                p = json.loads(payload or "{}")
            except json.JSONDecodeError:
                continue
            if etype == "user_prompt" and task is None and not p.get("internal"):
                task = p.get("text")
            elif etype == "verify":
                verify = p.get("command")
        if task and verify:
            return {"entry_id": e["entry_id"], "text": e["text"], "task": task,
                    "verify": verify, "source_session": src}
    return None


async def credit_job(afs, workspace, agent: str, config: dict | None = None,
                     router=None) -> dict:
    """Measure one lesson, unattended. Refuses to run without a real sandbox:
    a background agent with every permission must be confined to its worktree.
    Returns ``{"ran": bool, "why"|"result": ...}``."""
    cfg = settings(config)
    if cfg["mode"] != "auto":
        return {"ran": False, "why": f"learning mode is {cfg['mode']}"}
    if cfg["credit_per_day"] <= 0:
        return {"ran": False, "why": "credit measurement is switched off"}
    if workspace.sandbox == "none":
        return {"ran": False, "why": "no sandbox on this machine; background replays "
                                     "are not run unconfined"}
    if _credit_runs_today(afs) >= cfg["credit_per_day"]:
        return {"ran": False, "why": "today's measurement budget is used"}
    cand = credit_candidate(afs, workspace.scope)
    if cand is None:
        return {"ran": False, "why": "no lesson is waiting to be measured"}
    from kaos.harness.learning import measure_credit
    from kaos.harness.session import make_backend

    def factory():
        return make_backend(agent, config=config, router=router, sandbox_agent=True)
    result = await measure_credit(afs, workspace, cand["entry_id"], cand["task"],
                                  cand["verify"], factory, trials=1)
    return {"ran": True, "result": result, "cycle": cycle(afs, workspace.scope, "auto")}


# ── detached runner (for the command line, which exits) ─────────────


def _home() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos")


def spawn_background(cwd: str, agent: str, db: str, config_file: str | None = None) -> bool:
    """Start ``kaos lessons autopilot`` detached so the loop continues after
    the command that started it exits. One per repository at a time."""
    if os.environ.get("KAOS_NO_BACKGROUND") or "PYTEST_CURRENT_TEST" in os.environ:
        return False
    home = _home()
    try:
        home.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-m", "kaos.cli.main", "lessons", "--db", db, "--cwd", cwd,
               "autopilot", "-a", agent]
        if config_file:
            cmd += ["--config-file", config_file]
        log = open(home / "autopilot.log", "ab")  # noqa: SIM115 — handed to the child
        kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": log, "stderr": log,
                        "cwd": cwd, "env": {**os.environ, "KAOS_NO_BACKGROUND": "1"}}
        if os.name == "nt":
            kwargs["creationflags"] = 0x00000008 | 0x00000200   # DETACHED | NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen(cmd, **kwargs)  # noqa: S603
        log.close()
        return True
    except Exception:  # noqa: BLE001
        return False


class RepoLock:
    """One background run per repository. Stale after an hour."""

    def __init__(self, scope: str):
        import hashlib
        self.path = _home() / f"autopilot-{hashlib.sha256(scope.encode()).hexdigest()[:12]}.lock"

    def __enter__(self) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and time.time() - self.path.stat().st_mtime > 3600:
                self.path.unlink(missing_ok=True)
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            self.held = True
        except OSError:
            self.held = False
        return self.held

    def __exit__(self, *exc) -> None:
        if getattr(self, "held", False):
            self.path.unlink(missing_ok=True)
