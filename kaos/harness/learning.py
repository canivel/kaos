"""The learning loop — lessons an agent proposes from its own traces.

After a session the agent that did the work is shown a diagnostic report of
its own run (tool errors, denied actions, the verification result) and asked
for at most three durable lessons, plus any repository facts worth keeping.
This follows MemRSI's finding that revisions proposed by the policy that
produced the failures fit better than revisions from a stronger outside model.

Three rules keep the loop honest:

1. **Nothing is learned silently.** Proposals enter the bank as ``pending``
   and only reach future sessions once accepted (or with ``auto_accept``).
2. **Every lesson can be measured.** ``measure_credit`` re-runs a task with
   and without one entry (leave-one-out, on isolated worktrees) and records
   the difference in the verification outcome.
3. **The loop cannot edit its evaluator.** Verification commands, the read
   path (``MemoryBank.render``) and credit bookkeeping live outside anything
   an agent's reflection can write.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Callable

from kaos.harness.bank import MAX_CONTEXT_CHARS, UNSCORED_SOURCES, MemoryBank

if TYPE_CHECKING:
    from kaos.harness.session import Session

MAX_LESSONS = 3
DEFAULT_BAR = "Keep a lesson for a mistake you actually made or nearly made here."

REFLECTION_PROMPT = """\
KAOS reflection step. The task part of this session is over. Do NOT use any \
tools and do NOT modify any files — answer from what you already know about \
this session.

Diagnostic report of your own run:
{report}

Decide what, if anything, is worth remembering for FUTURE sessions in this \
same repository. Be strict: most sessions teach nothing durable.

- "lessons": procedural rules for future sessions here. {bar} How many is \
your decision, and zero is a normal answer; never more than {max_lessons}. \
Each must be specific to this repository, actionable, and one sentence. No \
generic advice ("write tests", "read the code first").
- "state": facts about the repository that are true now and that a newcomer \
would have to rediscover (how to run tests, where something lives, a required \
tool version). Give each a short "subject".
- "history": at most one line describing what changed in the repository \
during this session, if anything changed.
{procedure_ask}
Reply with ONLY a JSON object, no prose and no code fence:
{{"lessons": [{{"text": "...", "evidence": "what happened in this session"}}],
  "state": [{{"subject": "...", "text": "..."}}],
  "history": [{{"text": "..."}}]{procedure_shape}}}
Use empty lists when there is nothing worth keeping."""

PROCEDURE_ASK = """\
- "procedure": at most one reusable procedure, and ONLY if this session \
finished a multi-step job that will plausibly be asked for again in this \
repository (cutting a release, adding a migration, adding an endpoint the way \
this codebase does it). Give "name" (three to six words), "when" (one \
sentence saying when to use it) and "steps" (the steps that worked, as a short \
numbered list under 500 characters, commands exact). Most sessions have none.
"""
PROCEDURE_SHAPE = ',\n  "procedure": [{"name": "...", "when": "...", "steps": "1. ..."}]'
MAX_PROCEDURE_CHARS = 700


# How much memory one conversation is handed. Fixed here, outside anything the
# learning loop can write. Judgement calls, not measured optima.
MAX_CONTEXT_LESSONS = 6        # lessons per conversation
TRIAL_SLOTS = 2                # of those, kept for new lessons that need a verdict
MAX_CONTEXT_FACTS = 12
MAX_CONTEXT_RELATED = 4
TRIAL_USES = 3                 # a lesson is "new" until it was in this many scored sessions


def select_memory(bank: MemoryBank, scope: str, query: str = "", *,
                  force: tuple[str, ...] = (), exclude: frozenset = frozenset()) -> dict:
    """Select active prose for one task. Executable checks run separately.

    Session-derived context requires a matching term. Project-wide entries
    saved without a source session retain their existing ranking. Credit
    replay may force the target, but never restore an excluded record.
    """
    from kaos.harness.plasticity import MIN_CREDIT_RUNS, task_terms
    from kaos.recall import tokens

    terms = task_terms(query)

    def eligible(entry):
        if entry["entry_id"] in force:
            return True
        if entry["credit_n"] >= MIN_CREDIT_RUNS and (entry["credit"] or 0) < 0:
            return False
        if not entry["source_session"] and (entry["kind"] == "lesson" or entry["layer"] == "state"):
            return True
        return bool(terms.intersection(tokens(entry["text"] + " " + entry["subject"])))

    # ``exclude``: entries left out before anything is chosen (a credit replay
    # drops what the replayed session itself taught: it would hand both arms
    # the answer).
    lessons = [e for e in bank.lessons(scope) if e["entry_id"] not in exclude]
    state = [e for e in bank.entries(scope, layer="state", kind="fact")
             if e["entry_id"] not in exclude]
    out = {"total_lessons": len(lessons), "total_facts": len(state), "ranked": False}
    lessons = [e for e in lessons if eligible(e)]
    state = [e for e in state if eligible(e)]
    out["ranked"] = len(lessons) < out["total_lessons"] or len(state) < out["total_facts"]
    matches = [e for e in (bank.search(scope, query, limit=60) if query else [])
               if e["entry_id"] not in exclude and eligible(e)]
    out["related"] = [e for e in matches if e["kind"] not in ("lesson", "procedure")
                      and e["layer"] != "state"][:MAX_CONTEXT_RELATED]

    if len(state) > MAX_CONTEXT_FACTS:
        hit = [e for e in matches if e["layer"] == "state" and e["kind"] == "fact"]
        seen = {e["entry_id"] for e in hit}
        state = (hit + [e for e in state if e["entry_id"] not in seen])[:MAX_CONTEXT_FACTS]
        out["ranked"] = True
    out["state"] = state

    if len(lessons) <= MAX_CONTEXT_LESSONS:
        out["lessons"] = sorted(lessons, key=lambda e: e["entry_id"] not in force)
        return out
    out["ranked"] = True
    by_id = {e["entry_id"]: e for e in lessons}
    order: list[str] = []
    if query:
        try:
            from kaos.harness.plasticity import rank_lessons
            order = rank_lessons(bank.conn, scope, query)
        except Exception:  # noqa: BLE001 — fall back to term overlap
            order = []
        order += [e["entry_id"] for e in matches if e["kind"] == "lesson"]
    picked: list[str] = []

    def take(ids, room: int) -> None:
        for i in ids:
            if len(picked) >= room:
                return
            if i in by_id and i not in picked:
                picked.append(i)

    def evidence(e: dict) -> tuple:
        measured = e["credit_n"] or 0
        uses = e["uses"] or 0
        return (1 if measured and (e["credit"] or 0) > 0 else 0,
                (e["credit"] or 0) if measured else 0,
                (e["wins"] or 0) / uses if uses else 0.5, e["created_at"])

    take(force, MAX_CONTEXT_LESSONS)
    proven = MAX_CONTEXT_LESSONS - TRIAL_SLOTS
    take(order, proven)
    take([e["entry_id"] for e in sorted(lessons, key=evidence, reverse=True)
          if (e["uses"] or 0) >= TRIAL_USES or e["credit_n"]], proven)
    take([e["entry_id"] for e in lessons                     # newest first
          if (e["uses"] or 0) < TRIAL_USES and not e["credit_n"]], MAX_CONTEXT_LESSONS)
    take(order, MAX_CONTEXT_LESSONS)
    take([e["entry_id"] for e in sorted(lessons, key=evidence, reverse=True)],
         MAX_CONTEXT_LESSONS)
    out["lessons"] = [by_id[i] for i in picked]
    return out


def build_preface(bank: MemoryBank, scope: str, query: str = "",
                  without_entry: str | None = None, *, select: bool = False,
                  force: tuple[str, ...] = (),
                  exclude: frozenset = frozenset()) -> tuple[str, list[str]]:
    """The memory block for a new session and the ids of the entries in it.

    ``select=True`` picks what fits the task (``select_memory``); without it
    the whole active bank is rendered, which is what benchmark arms are locked
    to. With ``without_entry`` the block is what it would have been had that
    entry never been learned."""
    if not select:
        if without_entry:
            entries = bank.replay(scope, without_entry=without_entry)
            text = bank.render(scope, query, entries=entries)
            ids = [e["entry_id"] for e in entries
                   if e["kind"] == "lesson" or e["layer"] == "state"]
            return text, ids
        text = bank.render(scope, query)
        ids = [e["entry_id"] for e in bank.lessons(scope)] + \
              [e["entry_id"] for e in bank.entries(scope, layer="state", kind="fact")]
        return text, ids
    chosen = select_memory(bank, scope, query, force=force, exclude=exclude)
    if without_entry:
        # Fix the control arm before removing the target. Never fill the
        # vacated space with a lesson absent from the treatment.
        render_selection(bank, scope, chosen)
        alive = {e["entry_id"] for e in bank.replay(scope, without_entry=without_entry)}
        for group in ("lessons", "state", "related"):
            chosen[group] = [e for e in chosen[group] if e["entry_id"] in alive]
    return render_selection(bank, scope, chosen)


def render_selection(bank: MemoryBank, scope: str, chosen: dict) -> tuple[str, list[str]]:
    """Fit complete entries, so a cut-off lesson cannot receive outcome credit."""
    while True:
        entries = chosen["lessons"] + chosen["state"]
        text = bank.render(scope, entries=entries, relevant=chosen["related"], max_chars=None)
        if len(text) <= MAX_CONTEXT_CHARS:
            return text, [e["entry_id"] for e in entries]
        (chosen["related"] or chosen["state"] or chosen["lessons"]).pop()
        chosen["ranked"] = True


def preview_memory(bank: MemoryBank, scope: str, task: str) -> dict:
    """Preview the same selection without recording a session or a use."""
    if not isinstance(task, str) or not task.strip():
        raise ValueError("A task is required.")
    chosen = select_memory(bank, scope, task)
    text, _ = render_selection(bank, scope, chosen)
    return {"chars": len(text), "total_lessons": chosen["total_lessons"],
            "total_facts": chosen["total_facts"],
            "entries": [{"id": e["entry_id"], "kind": e["kind"], "text": e["text"],
                         "subject": e["subject"]}
                        for group in ("lessons", "state", "related") for e in chosen[group]]}


def diagnostic_report(session: "Session") -> tuple[str, list[int]]:
    """A source-linked summary of what went wrong (and right) in a session.
    Returns the report text and the journal event ids it cites."""
    afs, aid = session.afs, session.agent_id
    rows = afs.conn.execute(
        "SELECT event_id, event_type, payload FROM events WHERE agent_id = ? "
        "AND event_type IN ('permission','verify','error','undo','command') "
        "ORDER BY event_id", (aid,)).fetchall()
    lines, cited = [], []
    lines.append(f"- turns: {session.turns}, tool calls: {session.tool_calls}, "
                 f"tool errors: {session.tool_errors}")
    errs = afs.conn.execute(
        "SELECT tool_name, input, error_message FROM tool_calls WHERE agent_id = ? "
        "AND status = 'error' ORDER BY rowid DESC LIMIT 6", (aid,)).fetchall()
    for name, inp, err in reversed(errs):
        title = ""
        try:
            title = json.loads(inp or "{}").get("title", "")
        except json.JSONDecodeError:
            pass
        lines.append(f"- failed {name}: {title[:120]} -> {(err or '')[:200]}")
    for eid, etype, payload in rows:
        try:
            p = json.loads(payload or "{}")
        except json.JSONDecodeError:
            p = {}
        if etype == "permission" and not p.get("allowed"):
            lines.append(f"- [event {eid}] the user DENIED: {p.get('title', '')[:160]}")
            cited.append(eid)
        elif etype == "verify":
            lines.append(f"- [event {eid}] verification `{p.get('command', '')[:120]}` "
                         f"{'PASSED' if p.get('passed') else 'FAILED'}"
                         + ("" if p.get("passed") else f": …{p.get('tail', '')[-400:]}"))
            cited.append(eid)
        elif etype == "undo":
            lines.append(f"- [event {eid}] the user UNDID a turn")
            cited.append(eid)
        elif etype == "error":
            lines.append(f"- [event {eid}] error: {p.get('error', '')[:200]}")
            cited.append(eid)
        elif etype == "command" and p.get("returncode") not in (0, None):
            lines.append(f"- [event {eid}] command exited {p.get('returncode')}: "
                         f"{p.get('command', '')[:160]}")
            cited.append(eid)
    if session.outcome:
        lines.append(f"- final outcome: {session.outcome}")
    return "\n".join(lines[:40]), cited[-20:]


def parse_reflection(text: str) -> dict:
    """Pull the JSON object out of a reflection reply (tolerates a fence or
    stray prose around it). Returns {} when there is none."""
    candidates = re.findall(r"\{.*\}", text, flags=re.DOTALL)
    for cand in candidates:
        depth, start = 0, None
        for i, ch in enumerate(cand):
            if ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0 and start is not None:
                    try:
                        obj = json.loads(cand[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except json.JSONDecodeError:
                        start = None
    return {}


def store_reflection(bank: MemoryBank, scope: str, session_id: str, reflection: dict,
                     cited: list[int], auto_accept: bool = False,
                     max_lessons: int = MAX_LESSONS, procedures: int = 0) -> list[dict]:
    """Turn a parsed reflection into validated bank operations.
    Returns one card per proposal: {entry_id, layer, kind, text, accepted, reason}."""
    status = "active" if auto_accept else "pending"
    cards: list[dict] = []

    def card(res, layer, kind, text, subject=""):
        cards.append({"entry_id": res.entry_id, "layer": layer, "kind": kind,
                      "subject": subject, "text": text, "accepted": res.accepted,
                      "reason": res.reason, "status": status if res.accepted else "rejected"})

    for item in (reflection.get("lessons") or [])[:max(0, max_lessons)]:
        text = (item.get("text") if isinstance(item, dict) else str(item)) or ""
        text = text.strip()
        if not text:
            continue
        res = bank.apply(scope, {
            "operation": "ADD", "layer": "record", "kind": "lesson", "text": text,
            "subject": (item.get("evidence") or "")[:300] if isinstance(item, dict) else "",
            "status": status, "source_events": cited}, session_id)
        card(res, "record", "lesson", text)

    raw = reflection.get("procedure") or []
    for item in (raw if isinstance(raw, list) else [raw])[:max(0, procedures)]:
        if not isinstance(item, dict):
            continue
        name = " ".join(str(item.get("name") or "").split())[:80]
        when = " ".join(str(item.get("when") or "").split())[:300]
        steps = str(item.get("steps") or "").strip()[:MAX_PROCEDURE_CHARS]
        if not (name and when and steps):
            continue
        if any(e["subject"].lower() == name.lower()
               for e in bank.entries(scope, kind="procedure", status=("active", "pending"))):
            continue                     # already known by that name
        res = bank.apply(scope, {
            "operation": "ADD", "layer": "record", "kind": "procedure", "subject": name,
            "text": f"{when}\n{steps}", "status": status, "source_events": cited}, session_id)
        card(res, "record", "procedure", when, name)

    for item in (reflection.get("state") or [])[:6]:
        if not isinstance(item, dict) or not (item.get("text") or "").strip():
            continue
        subject, text = (item.get("subject") or "").strip(), item["text"].strip()
        current = next((e for e in bank.entries(scope, layer="state", status="active")
                        if subject and e["subject"].lower() == subject.lower()), None)
        if current and current["text"].strip().lower() == text.lower():
            continue
        if current and auto_accept:
            op = {"operation": "UPDATE", "target": current["entry_id"], "text": text,
                  "subject": subject, "source_events": cited}
        else:
            # a proposed replacement waits as pending beside the current
            # value; accepting it supersedes the old one (see MemoryBank)
            op = {"operation": "ADD", "layer": "state", "kind": "fact", "subject": subject,
                  "text": text, "status": status, "source_events": cited}
        card(bank.apply(scope, op, session_id), "state", "fact", text, subject)

    for item in (reflection.get("history") or [])[:1]:
        text = (item.get("text") if isinstance(item, dict) else str(item)) or ""
        if text.strip():
            res = bank.apply(scope, {
                "operation": "ADD", "layer": "history", "kind": "event",
                "text": text.strip(), "status": "active", "source_events": cited},
                session_id)
            card(res, "history", "event", text.strip())
            if res.accepted:
                cards[-1]["status"] = "active"   # history is a log, not a proposal
    return cards


_READ_KINDS = ("read", "search", "think", "fetch")
_PATH_KEYS = ("path", "file_path", "filePath", "abs_path", "notebook_path")


def _tool_mark(session: "Session") -> int:
    row = session.afs.conn.execute(
        "SELECT COALESCE(MAX(rowid), 0) FROM tool_calls WHERE agent_id = ?",
        (session.agent_id,)).fetchone()
    return int(row[0] or 0)


def _written_since(session: "Session", mark: int) -> list[str]:
    """Workspace paths the session's own tool calls named for a write since
    ``mark`` — the only changes that can be attributed to the agent."""
    out: list[str] = []
    for kind, raw in session.afs.conn.execute(
            "SELECT tool_name, input FROM tool_calls WHERE agent_id = ? AND rowid > ?",
            (session.agent_id, mark)).fetchall():
        if kind in _READ_KINDS:
            continue
        try:
            data = json.loads(raw or "{}")
        except json.JSONDecodeError:
            continue
        for key in _PATH_KEYS:
            value = data.get(key) if isinstance(data, dict) else None
            if isinstance(value, str) and value:
                try:
                    out.append(session.workspace.rel(value))
                except Exception:  # noqa: BLE001 — outside the workspace: not ours to restore
                    pass
    return out


async def reflect(session: "Session", auto_accept: bool = False,
                  max_lessons: int = MAX_LESSONS, bar: str = DEFAULT_BAR,
                  procedures: int = 0) -> list[dict]:
    """Ask the session's own agent what it learned; store the proposals.
    Returns the proposal cards (empty when learning is off or nothing was
    proposed). Never raises — a failed reflection must not fail the session."""
    if not session.learning or session.turns == 0 or getattr(session, "outcome_source", None) == "interrupted":
        return []
    # The correction already has executable evidence. Don't ask for another
    # version of it as instructions, facts or an automatically suggested skill.
    if getattr(session, "checked_correction", False):
        return []
    from kaos.harness.session import Permissions
    report, cited = diagnostic_report(session)
    saved = session.permissions
    session.permissions = Permissions("readonly")
    mark = _tool_mark(session)
    try:
        result = await session.prompt(
            REFLECTION_PROMPT.format(
                report=report, max_lessons=max_lessons, bar=bar,
                procedure_ask=PROCEDURE_ASK if procedures else "",
                procedure_shape=PROCEDURE_SHAPE if procedures else ""),
            internal=True)
    except Exception:  # noqa: BLE001
        return []
    finally:
        session.permissions = saved
    # Files changed during a step that must not change any. Who changed them
    # cannot be told from the tree: the person may have kept working. So the
    # reflection is refused (nothing is learned from it), only the files this
    # session's own tool calls wrote are put back, and the rest is left
    # exactly as it is and journaled. The whole tree is never rolled back
    # here: that would also undo the person's edits.
    if result.changed_files:
        restored: list[str] = []
        try:
            mine = sorted(set(_written_since(session, mark)) & set(result.changed_files))
            restored = session.workspace.restore_paths(result.snapshot, mine)
        except Exception:  # noqa: BLE001
            pass
        session._journal("reflection_discarded", {
            "snapshot": result.snapshot, "restored": restored,
            "left": [f for f in result.changed_files if f not in restored][:50]})
        return []
    reflection = parse_reflection(result.text)
    if not reflection:
        return []
    cards = store_reflection(session.bank, session.scope, session.agent_id,
                             reflection, cited, auto_accept, max_lessons, procedures)
    offered = [x for x in (reflection.get("lessons") or [])
               if (x.get("text") if isinstance(x, dict) else x)]
    session._journal("reflection", {"proposals": len(cards), "budget": max_lessons,
                                    "lessons_offered": len(offered),
                                    "entries": [c["entry_id"] for c in cards if c["entry_id"]]})
    return cards


# ── leave-one-out credit ────────────────────────────────────────────


async def measure_credit(
    afs,
    workspace,
    entry_id: str,
    task: str,
    verify_cmd: str,
    backend_factory: Callable[[], object],
    *,
    trials: int = 1,
    on_progress: Callable[[str], None] | None = None,
    snapshot: str | None = None,
    source_session: str | None = None,
) -> dict:
    """Leave-one-out credit for one bank entry.

    Runs ``task`` on fresh worktrees ``trials`` times with the full memory
    preface and ``trials`` times with the bank replayed *without* the entry,
    scores each by ``verify_cmd``, and records (with − without) as credit.
    A positive number means the entry helped on this task.

    ``snapshot`` is the workspace snapshot the replays start from. A replay
    of a task that was already done here must pass the snapshot taken before
    that turn: the current tree already holds the answer, so both arms would
    pass and the measurement would say nothing. Without it the replays start
    from the current tree (right for a task that has not been done yet).
    Either way each arm works in its own worktree; the real tree is not touched.

    ``source_session`` is the conversation ``task`` is replayed from. Everything
    else that conversation taught (its other lessons, its facts, the history
    line describing what it changed) is left out of BOTH arms: handing them the
    account of the fix would make both pass and the measurement say nothing.

    Each arm's cost (tool calls, tokens) and model are returned and journaled
    with the outcome (``credit_measurement``): a lesson can pay for itself in
    effort without changing pass or fail. Nothing acts on the cost yet.
    """
    from kaos.harness.session import Permissions, Session
    if trials < 1:
        raise ValueError("At least one comparison is required.")
    bank = MemoryBank(afs._get_conn)
    scope = workspace.scope
    entry = bank.get(entry_id)
    if entry is None or entry["scope"] != scope:
        raise ValueError(f"no such entry: {entry_id}")
    if entry["kind"] == "check":
        raise ValueError("Checks are measured on actual repairs. Use kaos lessons show to see the pairs.")
    taught_there = frozenset(
        e["entry_id"] for e in bank.entries(scope, status=None, limit=5000)
        if e["source_session"] == source_session and e["entry_id"] != entry_id
    ) if source_session else frozenset()

    async def arm(label: str, without: str | None, i: int) -> dict:
        wt = workspace.worktree(f"credit-{label}-{i}-{entry_id[-6:]}", snapshot=snapshot)
        try:
            session = Session(afs, wt, backend_factory(), name=f"credit-{label}",
                              permissions=Permissions("auto"), learning=False,
                              unattended=True,      # may report a broken environment
                              metadata={"credit_for": entry_id, "arm": label})
            session.scope = scope
            await session.start()
            # both arms get the memory this task would really be handed, with
            # the entry under test always among it; "without" then drops it
            preface, _ = build_preface(bank, scope, task, without_entry=without,
                                       select=True, force=(entry_id,),
                                       exclude=taught_there)
            session.preface = preface
            try:
                await session.prompt(task)
                passed = session.verify(verify_cmd)
                if session.outcome_source in UNSCORED_SOURCES:
                    passed = None
            finally:
                await session.close()
            used = session.usage_total
            return {"arm": label, "passed": passed, "session_id": session.agent_id,
                    "turn_tools": session.tool_calls,
                    "tokens": (used.get("input") or 0) + (used.get("output") or 0),
                    "model": used.get("model") or ""}
        finally:
            workspace.remove_worktree(wt)

    runs = []
    for i in range(trials):
        for label, without in (("with", None), ("without", entry_id)):
            if on_progress:
                on_progress(f"trial {i + 1}/{trials}: {label}")
            runs.append(await arm(label, without, i))
    # Keep cost and provenance for both arms. A missing result voids its
    # whole pair, otherwise a skipped arm could reward or retire a lesson.
    pairs = [(a["passed"], b["passed"]) for a, b in zip(runs[::2], runs[1::2])
             if a["passed"] is not None and b["passed"] is not None]
    with_pass = sum(a for a, _ in pairs)
    without_pass = sum(b for _, b in pairs)
    delta = (with_pass - without_pass) / len(pairs) if pairs else None
    if delta is not None:
        bank.record_credit(entry_id, delta)

    def mean(arm: str, key: str) -> float:
        vals = [r[key] for r in runs if r["arm"] == arm]
        return round(sum(vals) / len(vals), 1) if vals else 0.0
    out = {"entry_id": entry_id, "delta": delta, "with_pass": with_pass,
           "without_pass": without_pass, "trials": len(pairs), "skipped": trials - len(pairs),
           "runs": runs,
           "snapshot": snapshot, "left_out": len(taught_there),
           "cost": {arm: {"tool_calls": mean(arm, "turn_tools"), "tokens": mean(arm, "tokens")}
                    for arm in ("with", "without")},
           "models": sorted({r["model"] for r in runs if r["model"]})}
    try:
        # every measurement by itself, not only the running mean kept on the entry
        event = "credit_measurement" if pairs else "lesson_credit_skipped"
        afs.events.log(runs[0]["session_id"], event, {
            k: out[k] for k in ("entry_id", "delta", "with_pass", "without_pass", "trials", "skipped",
                                "left_out", "cost", "models")})
        afs.conn.commit()
    except Exception:  # noqa: BLE001 — the record is an extra
        pass
    return out


# ── the improvement curve ───────────────────────────────────────────


def improvement_curve(afs, scope: str | None = None, window: int = 5) -> dict:
    """Per-session outcomes over time plus the moments lessons became active —
    the data behind the RSI Studio curve."""
    q = ("SELECT session_id, scope, backend, started_at, turns, tool_calls, tool_errors, "
         "duration_ms, outcome, outcome_source, learning, applied_entries, "
         "consensus_run_id, metadata FROM harness_sessions")
    params: tuple = ()
    if scope:
        q += " WHERE scope = ?"
        params = (scope,)
    q += " ORDER BY started_at"
    sessions = []
    recent: list[int] = []
    for r in afs.conn.execute(q, params).fetchall():
        try:
            meta = json.loads(r[13] or "{}")
        except json.JSONDecodeError:
            meta = {}
        # judges, reviewers and credit replays are instruments, not user work
        if meta.get("role") or meta.get("credit_for"):
            continue
        applied = json.loads(r[11] or "[]")
        row = {"session_id": r[0], "scope": r[1], "backend": r[2], "started_at": r[3],
               "turns": r[4], "tool_calls": r[5], "tool_errors": r[6],
               "duration_ms": r[7], "outcome": r[8], "outcome_source": r[9],
               "learning": bool(r[10]), "applied": len(applied),
               "consensus_run_id": r[12], "rolling_pass_rate": None}
        if r[9] in UNSCORED_SOURCES:
            row["outcome"] = None
        elif r[8] in ("pass", "fail"):
            recent.append(1 if r[8] == "pass" else 0)
            tail = recent[-window:]
            row["rolling_pass_rate"] = sum(tail) / len(tail)
        sessions.append(row)
    bank = MemoryBank(afs._get_conn)
    markers = [{"entry_id": e["entry_id"], "text": e["text"], "created_at": e["created_at"],
                "uses": e["uses"], "wins": e["wins"], "credit": e["credit"],
                "credit_n": e["credit_n"]}
               for e in reversed(bank.entries(scope, kind="lesson", status="active"))]

    def rate(rows):
        scored = [s for s in rows if s["outcome"] in ("pass", "fail")]
        return (sum(1 for s in scored if s["outcome"] == "pass") / len(scored)
                if scored else None, len(scored))

    on_rate, on_n = rate([s for s in sessions if s["learning"] and s["applied"]])
    off_rate, off_n = rate([s for s in sessions if not (s["learning"] and s["applied"])])
    return {"sessions": sessions, "lessons": markers,
            "summary": {"sessions": len(sessions),
                        "with_memory": {"pass_rate": on_rate, "n": on_n},
                        "without_memory": {"pass_rate": off_rate, "n": off_n}}}
