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
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from kaos.harness.bank import UNSCORED_SOURCES, MemoryBank

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from kaos.harness.session import Session
    from kaos.harness.workspace import Workspace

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
    level = LEVELS[load_budget(config)["depth"]]
    try:
        # an explicit number in kaos.yaml wins over what the depth level implies
        credit = max(0, int(auto.get("credit_per_day", level["replays_per_day"])))
    except (TypeError, ValueError):
        credit = level["replays_per_day"]
    return {"mode": mode if mode in MODES else "auto", "credit_per_day": credit,
            "verify": h.get("verify") or None}


# ── verification that needs nobody ──────────────────────────────────


def detect_verify(root: str | Path, committed: bool = False) -> str | None:
    """How this project runs its tests, from its own files. These are files an
    agent can edit, so with ``committed=True`` (what ``settle_verify`` uses)
    only the last commit is read: what was there before this conversation
    touched anything. Outside a git repository the folder itself is read."""
    root = Path(root)
    import subprocess

    def git(*args: str) -> tuple[int, str]:
        try:
            r = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                               text=True, timeout=10, stdin=subprocess.DEVNULL)
            return r.returncode, r.stdout
        except (OSError, subprocess.SubprocessError):
            return 1, ""

    committed = committed and git("rev-parse", "--verify", "-q", "HEAD")[0] == 0

    def text(name: str) -> str:
        if committed:
            rc, out = git("show", f"HEAD:./{name}")
            return out if rc == 0 and len(out) < 1_000_000 else ""
        try:
            p = root / name
            return p.read_text(errors="replace") if p.stat().st_size < 1_000_000 else ""
        except OSError:
            return ""

    def has(*names: str) -> bool:
        if committed:
            return any(git("cat-file", "-e", f"HEAD:./{n}")[0] == 0 for n in names)
        return any((root / n).exists() for n in names)

    import re
    if re.search(r"^test\s*:", text("Makefile"), flags=re.M):
        return "make test"
    try:
        script = (json.loads(text("package.json") or "{}").get("scripts") or {}).get("test")
    except (json.JSONDecodeError, AttributeError):
        script = None
    if isinstance(script, str) and script.strip() and "no test specified" not in script:
        return ("pnpm test" if has("pnpm-lock.yaml") else "yarn test" if has("yarn.lock")
                else "bun run test" if has("bun.lockb", "bun.lock") else "npm test")
    pyproject = text("pyproject.toml")
    if has("pytest.ini", "tox.ini", "conftest.py") or "pytest" in pyproject \
            or (has("pyproject.toml", "setup.py", "setup.cfg") and has("tests", "test")):
        return ("uv run python -m pytest -q" if has("uv.lock")
                else "poetry run pytest -q" if has("poetry.lock") else "python -m pytest -q")
    if has("Cargo.toml"):
        return "cargo test"
    if has("go.mod"):
        return "go test ./..."
    return None


def _projects_path() -> Path:
    return _home() / "projects.json"


def project_verify(scope: str) -> dict:
    """What a person decided about scoring this project:
    ``{"command": str|None, "declined": bool}`` (both empty when never asked)."""
    try:
        data = json.loads(_projects_path().read_text())
        entry = data.get(scope) if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        entry = None
    entry = entry if isinstance(entry, dict) else {}
    return {"command": entry.get("verify") or None, "declined": bool(entry.get("declined"))}


def _project_entry(scope: str) -> dict:
    try:
        data = json.loads(_projects_path().read_text())
        entry = data.get(scope) if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        entry = None
    return entry if isinstance(entry, dict) else {}


def settle_verify(afs, scope: str, root: str | Path, config: dict | None = None) -> dict | None:
    """Decide how this project's work is checked, without asking anyone
    (user decision 2026-12-09: a person starting out does not know what to
    answer). Called when a conversation starts, before the agent has changed
    anything.

    If a command is already known, or a person said not to score, nothing
    happens (returns None). Otherwise the project's committed files are read
    once and what they say is kept from then on, so later edits to those
    files by an agent do not change the check. Returns ``{"command": ...}``
    the first time it settles (None inside when no test setup was found: that
    is looked for again next conversation, and reported once)."""
    if known_verify(afs, scope, config) or project_verify(scope)["declined"]:
        return None
    cmd = _team_verify(root) or detect_verify(root, committed=True)
    if cmd:
        set_project_verify(scope, cmd, source="detected")
        return {"command": cmd}
    if _project_entry(scope).get("none_found"):
        return None
    set_project_verify(scope, None, source="none_found")
    return {"command": None}


def _team_verify(root: str | Path) -> str | None:
    """The check a team file names, read from the last commit (reviewed by the
    team), not from the working tree."""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(root), "show", "HEAD:./.kaos/team/team.json"],
                           capture_output=True, text=True, timeout=10,
                           stdin=subprocess.DEVNULL)
        cmd = json.loads(r.stdout).get("verify") if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return None
    return cmd.strip() if isinstance(cmd, str) and 0 < len(cmd.strip()) <= 300 \
        and "\n" not in cmd.strip() else None


def verify_note(settled: dict | None) -> str:
    """The one line a client shows for what ``settle_verify`` decided."""
    if not settled:
        return ""
    if settled["command"]:
        return (f"KAOS will check its work here with `{settled['command']}` after a "
                f"conversation changes files. /verify <command> changes it.")
    return ("No tests found in this project, so KAOS will not score its work here. "
            "It still learns. /verify <command> sets a check when there is one.")


def set_project_verify(scope: str, command: str | None = None, *, declined: bool = False,
                       source: str = "person") -> dict:
    """The test command for a project: a person's choice, their choice not to
    score it, or what ``settle_verify`` read from the project's last commit."""
    command = (command or "").strip() or None
    if command and (len(command) > 300 or "\n" in command):
        raise ValueError("the test command must be one line of at most 300 characters")
    try:
        data = json.loads(_projects_path().read_text())
        data = data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        data = {}
    data[scope] = {"verify": command, "declined": bool(declined) and not command, "at": _now(),
                   "source": source, "none_found": source == "none_found"}
    path = _projects_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    return project_verify(scope)


def known_verify(afs, scope: str, config: dict | None = None) -> str | None:
    """The test command for this repository: ``harness.verify`` from config,
    else the one a person confirmed for the project, else the last one a
    person ran here. Never taken from agent output or from a guess."""
    cmd = settings(config)["verify"]
    if cmd:
        return str(cmd)
    chosen = project_verify(scope)
    if chosen["command"]:
        return chosen["command"]
    if chosen["declined"]:
        return None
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
    if getattr(session, "outcome_source", None) == "interrupted":
        return None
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
    if getattr(session, "outcome_source", None) in UNSCORED_SOURCES:
        session._wrapped_at = session.turns
        return out
    from kaos.harness.learning import reflect
    budget = load_budget(config)
    try:
        level = LEVELS[budget["depth"]]
        out["cards"] = await reflect(
            session, auto_accept=mode == "auto", max_lessons=budget["lessons_per_session"],
            bar=level["bar"],
            # a procedure is only worth keeping from work that was shown to hold up
            procedures=level["procedures"] if session.outcome == "pass" else 0)
    except Exception:  # noqa: BLE001
        out["cards"] = []
    session._wrapped_at = session.turns
    _share_with_team(session, mode)
    return out


def _share_with_team(session: "Session", mode: str) -> None:
    """In a team project, pass on what THIS conversation learned. What other
    conversations learned earlier is not swept along: a person shares that
    when they choose (`/share everything`, the app's Team panel). The files travel with the next commit and
    reach the others through the pull request. ``ask`` only says how many."""
    team = getattr(session, "team", None)
    if not team or mode != "auto" or team["memory"]["share"] == "off":
        return
    try:
        from kaos.harness import shared
        root = shared.home(session.workspace.root)
        if team["memory"]["share"] == "ask":
            n = len(shared.shareable(session.bank, session.scope, root, session.agent_id))
            text = f"{n} learned here can be shared with the team: `kaos team share`" if n else ""
        else:
            res = shared.share(session.bank, session.scope, root, session_id=session.agent_id)
            shared.record_evidence(session.bank, session.scope, root)
            text = ""
            if res["shared"]:
                delivery = ("Syncing to the team space." if shared.in_space(root) else
                            "Commit the files in .kaos/team/memory with your changes.")
                text = f"Shared {len(res['shared'])} learned here with the team. {delivery}"
            if res["refused"]:
                text += (" " if text else "") + (
                    f"{len(res['refused'])} kept private: "
                    f"{res['refused'][0][1]}.")
        if text:
            from kaos.harness.session import Event
            session._emit(Event("team", {"text": text}))
    except Exception:  # noqa: BLE001 — sharing is an extra, never a blocker
        pass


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
                                 "status": "rejected", "reason": card["reason"],
                                 "automatic_check": card.get("kind") == "check"}, AUTOPILOT)
        if res.accepted:
            out["retired"].append(card)
    sync_lessons(afs.conn, scope)          # new procedures become skills; retired ones stop
    try:
        out["budget_proposal"] = tune(afs)
    except Exception:  # noqa: BLE001
        pass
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
        by = "kaos" if r[2] == AUTOPILOT else ("agent" if r[2] else "you")
        if r[1] == "ADD" and r[8] == "check" and p.get("team"):
            what, by = "imported", "kaos"
        out.append({
            "op_id": r[0], "what": what, "automatic": r[2] == AUTOPILOT,
            "by": by,
            "entry_id": r[3] or p.get("entry_id"), "reason": p.get("reason") or "",
            "at": r[6], "text": r[7] or p.get("text") or "", "kind": r[8], "layer": r[9],
            "status": r[10], "uses": r[11] or 0, "wins": r[12] or 0,
            "credit": r[13], "credit_n": r[14] or 0})
    return out


# ── how much to learn, and who decides ──────────────────────────────
#
# Depth is how hard KAOS works at learning. The agent decides how many lessons
# a conversation is worth (often none); the level sets how strict it is asked
# to be, a ceiling it cannot pass, and how many past tasks a day are replayed
# in the background to measure a lesson. Deeper costs more of the person's
# subscription, so a person sets it. The loop may only *propose* a change,
# with the numbers behind it; it takes effect when a person approves. The rule
# is fixed here, in code the loop cannot write to.

LEVELS: dict[str, dict] = {
    "conservative": {
        "label": "Conservative", "cost": 1, "ceiling": 2, "replays_per_day": 0, "procedures": 0,
        "summary": "Only mistakes that cost real time. No background replays.",
        "bar": "Keep a lesson only for a mistake that actually cost time in this session "
               "and would certainly happen again. When in doubt, keep nothing."},
    "medium": {
        "label": "Medium", "cost": 2, "ceiling": 3, "replays_per_day": 1, "procedures": 1,
        "summary": "Mistakes and near-misses. One task a day replayed to test a lesson.",
        "bar": "Keep a lesson for a mistake you actually made or nearly made here."},
    "high": {
        "label": "High", "cost": 3, "ceiling": 5, "replays_per_day": 2, "procedures": 1,
        "summary": "Also conventions the agent had to discover. Two replays a day.",
        "bar": "Keep a lesson for a mistake you made or nearly made here, and for any "
               "non-obvious convention of this repository you had to discover the hard way."},
    "ultra": {
        "label": "Ultra", "cost": 4, "ceiling": 8, "replays_per_day": 4, "procedures": 1,
        "summary": "Also shortcuts that would have made the work faster. Four replays a day.",
        "bar": "Keep a lesson for every mistake, near-miss, non-obvious convention and "
               "shortcut that would have made this session faster or safer."},
    "genius": {
        "label": "Genius", "cost": 5, "ceiling": 12, "replays_per_day": 8, "procedures": 1,
        "summary": "Everything a newcomer to the project would want. Eight replays a day.",
        "bar": "Keep everything about this repository that a capable newcomer would want to "
               "be told before starting: mistakes, near-misses, conventions, shortcuts and "
               "traps. Still one specific sentence each; still nothing generic."},
}
LEVEL_ORDER = list(LEVELS)
DEFAULT_DEPTH = "medium"       # a starting point, not a measured optimum
TUNE_MIN_JUDGED = 5            # lessons with a verdict before any proposal
TUNE_RAISE_USEFUL, TUNE_RAISE_CAP_HIT, TUNE_LOWER_USEFUL = 0.70, 0.50, 0.40
JUDGED_MIN_USES = 3


def _now() -> str:
    """UTC, same shape as SQLite's strftime('%Y-%m-%dT%H:%M:%f') so the two compare."""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]


def _budget_path() -> Path:
    return _home() / "learning.json"


def _read_budget() -> dict:
    try:
        data = json.loads(_budget_path().read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_budget(data: dict) -> None:
    path = _budget_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def _level(value) -> str:
    """A level name from a name, or from the lesson count older versions stored."""
    if isinstance(value, str) and value.strip().lower() in LEVELS:
        return value.strip().lower()
    if isinstance(value, bool):
        raise ValueError(f"not a learning depth: {value!r}")
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"not a learning depth: {value!r} "
                         f"(choose one of {', '.join(LEVEL_ORDER)})") from None
    return "conservative" if n <= 2 else "medium" if n <= 4 else "high"


def load_budget(config: dict | None = None) -> dict:
    """The learning depth and any change waiting for approval. A level a
    person chose or approved wins over kaos.yaml, which wins over the default."""
    data = _read_budget()
    auto = ((config or {}).get("harness") or {}).get("auto") or {}
    depth, source = DEFAULT_DEPTH, "default"
    for holder, who in ((data, "you"), (auto, "kaos.yaml")):
        raw = holder.get("depth", holder.get("lessons_per_session"))
        if raw is None:
            continue
        try:
            depth, source = _level(raw), who
            break
        except ValueError:
            continue
    return {"depth": depth, "source": source, "recommended": DEFAULT_DEPTH,
            "lessons_per_session": LEVELS[depth]["ceiling"],
            "levels": [{"name": k, **{f: v[f] for f in
                        ("label", "cost", "ceiling", "replays_per_day", "summary")}}
                       for k, v in LEVELS.items()],
            "tuning": bool(data.get("tuning", True)), "proposal": data.get("proposal"),
            "history": data.get("history") or []}


def set_budget(depth: str | None = None, *, tuning: bool | None = None, by: str = "you",
               reason: str = "") -> dict:
    """A person sets the learning depth and/or switches suggestions on or off."""
    data = _read_budget()
    if depth is not None:
        depth = _level(depth)
        before = load_budget()["depth"] if ("depth" in data or "lessons_per_session" in data) \
            else None
        if before != depth:
            data.setdefault("history", []).append({
                "at": _now(), "from": before, "to": depth, "by": by, "reason": reason})
            data["history"] = data["history"][-30:]
        data["depth"] = depth
        data.pop("lessons_per_session", None)
        data.pop("proposal", None)
    if tuning is not None:
        data["tuning"] = bool(tuning)
        if not tuning:
            data.pop("proposal", None)
    _write_budget(data)
    return load_budget()


def budget_evidence(afs, since: str | None = None) -> dict:
    """The numbers a budget proposal rests on, from this database.

    A lesson is *judged* once it has been retired, used in three scored
    sessions, or measured by replay. A judged lesson is *useful* if it is
    still in use and its evidence is not against it (measured credit above
    zero, or — unmeasured — it passed at least half the sessions it was in).
    """
    q = ("SELECT status, uses, wins, credit, credit_n FROM memory_bank WHERE kind = 'lesson' "
         "AND source_session IS NOT NULL AND source_session != ? AND status != 'pending'")
    params: list = [AUTOPILOT]
    if since:
        q += " AND created_at > ?"
        params.append(since)
    learned = judged = useful = measured = 0
    credit_sum = 0.0
    for status, uses, wins, credit, credit_n in afs.conn.execute(q, params).fetchall():
        learned += 1
        if credit_n:
            measured += 1
            credit_sum += credit or 0.0
        if not (status == "rejected" or (uses or 0) >= JUDGED_MIN_USES or credit_n):
            continue
        judged += 1
        if status == "active" and ((credit or 0) > 0 if credit_n
                                   else (wins or 0) * 2 >= (uses or 0)):
            useful += 1
    q = "SELECT payload FROM events WHERE event_type = 'reflection'"
    params = []
    if since:
        q += " AND timestamp > ?"
        params.append(since)
    reflections = at_cap = 0
    for (payload,) in afs.conn.execute(q, params).fetchall():
        try:
            p = json.loads(payload or "{}")
        except json.JSONDecodeError:
            continue
        if "budget" not in p:
            continue
        reflections += 1
        at_cap += 1 if p.get("lessons_offered", 0) >= p["budget"] else 0
    from kaos.harness.learning import improvement_curve
    summary = improvement_curve(afs)["summary"]
    return {"learned": learned, "judged": judged, "useful": useful,
            "useful_rate": round(useful / judged, 3) if judged else None,
            "reflections": reflections, "at_cap": at_cap,
            "cap_hit_rate": round(at_cap / reflections, 3) if reflections else None,
            "measured": measured,
            "mean_credit": round(credit_sum / measured, 3) if measured else None,
            "pass_rate_with_memory": summary["with_memory"]["pass_rate"],
            "pass_rate_without_memory": summary["without_memory"]["pass_rate"],
            "scored_with_memory": summary["with_memory"]["n"],
            "scored_without_memory": summary["without_memory"]["n"], "since": since}


def tune(afs) -> dict | None:
    """Propose one level deeper or shallower when the evidence supports it.
    Never applies it. Returns the pending proposal, if any.

    - useful rate ≥ 70% and the agent reached the level's ceiling in ≥ 50% of
      reflections → propose one level deeper
    - useful rate ≤ 40% → propose one level shallower
    - fewer than five judged lessons under the current level → no proposal
    """
    data = _read_budget()
    if not data.get("tuning", True):
        return None
    if data.get("proposal"):
        return data["proposal"]
    current = load_budget()["depth"]
    at = LEVEL_ORDER.index(current)
    history = data.get("history") or []
    since = history[-1]["at"] if history else None
    ev = budget_evidence(afs, since)
    if ev["judged"] < TUNE_MIN_JUDGED:
        return None
    declined = data.get("declined") or {}
    target = reason = None
    if ev["useful_rate"] >= TUNE_RAISE_USEFUL and (ev["cap_hit_rate"] or 0) >= TUNE_RAISE_CAP_HIT \
            and at < len(LEVEL_ORDER) - 1:
        target = LEVEL_ORDER[at + 1]
        reason = (f"{ev['useful']} of the {ev['judged']} lessons with a verdict earned their "
                  f"place, and the agent had more to keep than this level allows in "
                  f"{ev['at_cap']} of {ev['reflections']} conversations. Going deeper will "
                  f"use more of your subscription.")
    elif ev["useful_rate"] <= TUNE_LOWER_USEFUL and at > 0:
        target = LEVEL_ORDER[at - 1]
        reason = (f"Only {ev['useful']} of the {ev['judged']} lessons with a verdict earned "
                  f"their place. A stricter level keeps fewer, better lessons and uses less "
                  f"of your subscription.")
    if target is None:
        return None
    if declined.get("to") == target and ev["judged"] < declined.get("judged", 0) + TUNE_MIN_JUDGED:
        return None                       # asked and answered; wait for new evidence
    data["proposal"] = {"from": current, "to": target, "reason": reason, "evidence": ev,
                        "at": _now()}
    _write_budget(data)
    return data["proposal"]


def decide_proposal(approve: bool) -> dict:
    """A person answers the pending proposal."""
    data = _read_budget()
    prop = data.get("proposal")
    if not prop:
        return load_budget()
    if approve:
        return set_budget(prop["to"], by="kaos, approved by you", reason=prop["reason"])
    data["declined"] = {"to": prop["to"], "judged": prop["evidence"]["judged"]}
    data.pop("proposal", None)
    _write_budget(data)
    return load_budget()


# ── background credit ───────────────────────────────────────────────


def _credit_runs_today(afs) -> int:
    row = afs.conn.execute(
        "SELECT COUNT(*) FROM harness_sessions "
        "WHERE json_extract(metadata, '$.credit_for') IS NOT NULL "
        "AND json_extract(metadata, '$.arm') = 'with' "
        "AND started_at >= strftime('%Y-%m-%dT%H:%M:%f','now','-1 day')").fetchone()
    checks = afs.conn.execute(
        "SELECT COUNT(*) FROM events WHERE event_type='check_credit_start' "
        "AND timestamp >= strftime('%Y-%m-%dT%H:%M:%f','now','-1 day')").fetchone()
    return int(row[0] or 0) + int(checks[0] or 0)


def credit_candidate(afs, scope: str, workspace: "Workspace | None" = None) -> dict | None:
    """The newest active lesson never measured whose source session has both
    a task (its first prompt) and a verify command to replay.

    ``snapshot`` is the tree as it was before that first prompt — where a
    replay has to start. With ``workspace``, a lesson whose starting point
    that workspace no longer holds is passed over: replaying it on today's
    tree, which already contains the fix, would measure nothing."""
    from kaos.harness.plasticity import MIN_CREDIT_RUNS
    bank = MemoryBank(afs._get_conn)
    # never measured first (newest first), then the ones still short of the
    # number of runs a verdict needs
    waiting = sorted(bank.lessons(scope), key=lambda e: 1 if e["credit_n"] else 0)
    # Leave inconclusive trials out of credit counts. Also avoid spending the
    # remaining daily allowance on the same unavailable test suite.
    deferred = {row[0] for row in afs.conn.execute(
        "SELECT json_extract(e.payload, '$.entry_id') FROM events e "
        "JOIN harness_sessions s ON e.agent_id=s.session_id "
        "WHERE s.scope=? AND e.event_type='lesson_credit_skipped' "
        "AND e.timestamp >= strftime('%Y-%m-%dT%H:%M:%f','now','-1 day')", (scope,))}

    for e in waiting:
        src = e["source_session"]
        if e["entry_id"] in deferred or (e["credit_n"] or 0) >= MIN_CREDIT_RUNS or not src or src == AUTOPILOT:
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
        if not (task and verify):
            continue
        turns = afs.get_state_or(src, "turn_snapshots", []) or []
        snapshot = turns[0] if turns else afs.get_state_or(src, "start_snapshot")
        if workspace is not None and not workspace.has_snapshot(snapshot):
            continue
        return {"entry_id": e["entry_id"], "text": e["text"], "task": task,
                "verify": verify, "source_session": src, "snapshot": snapshot}
    return None


def unconfined_reason(agent: str, workspace: "Workspace", config: dict | None = None) -> str | None:
    """Why an unattended run of ``agent`` would not be confined on this
    machine, or None when it would be.

    The KAOS agent acts only through the workspace tools, so a working
    workspace sandbox confines it. A vendor agent is its own program with its
    own tools: it is confined only when its whole process starts inside the
    sandbox, which is asked of the ACP client itself so this cannot drift
    from what really happens at launch."""
    if workspace.sandbox == "none":
        from kaos.harness import hostos
        if hostos.is_windows():
            return ("there is no sandbox on Windows; background replays are not run "
                    "unconfined. Measure a lesson yourself with `kaos lessons credit`.")
        return "no sandbox on this machine; background replays are not run unconfined"
    if agent == "native" or agent.startswith("native:"):
        return None
    from kaos.harness.acp import ACPClient, load_agents
    spec = load_agents(config).get(agent)
    if spec is None:
        return None                       # unknown name: make_backend says so
    argv = ACPClient(spec, str(workspace.root), workspace=workspace,
                     sandbox_agent=True)._argv()
    if argv == list(spec.command):
        return (f"KAOS cannot confine the {agent} agent with the {workspace.sandbox} "
                f"sandbox on this system, so its background replays are skipped. "
                f"Measure a lesson yourself with `kaos lessons credit`, or use the "
                f"KAOS agent (native).")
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
    why = unconfined_reason(agent, workspace, config)
    if why:
        log.warning("background replay skipped: %s", why)
        return {"ran": False, "why": why}
    if _credit_runs_today(afs) >= cfg["credit_per_day"]:
        return {"ran": False, "why": "today's measurement budget is used"}
    from kaos.harness import budget as _budget
    used_up = _budget.day_reached(afs, config)    # harness.budget.day, set by a person
    if used_up:
        return {"ran": False, "why": used_up}
    cand = credit_candidate(afs, workspace.scope, workspace)
    if cand is None:
        return {"ran": False, "why": "no lesson is waiting to be measured"}
    from kaos.harness.learning import measure_credit
    from kaos.harness.session import make_backend

    def factory():
        return make_backend(agent, config=config, router=router, sandbox_agent=True)
    result = await measure_credit(afs, workspace, cand["entry_id"], cand["task"],
                                  cand["verify"], factory, trials=1,
                                  snapshot=cand["snapshot"],
                                  source_session=cand["source_session"])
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
        from kaos.harness import hostos
        subprocess.Popen(cmd, **kwargs, **hostos.spawn_kwargs(detached=True))  # noqa: S603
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
