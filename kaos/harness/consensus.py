"""Consensus builder — several agents, one result, chosen by evidence.

Designed around *selection*, not blending. The published evidence (Self-MoA,
multi-agent-debate evaluations) is that mixing model outputs tends to lower
quality while selecting among diverse candidates can help — and coding has a
ground truth general tasks lack: tests. So:

1. **Tests decide first, a blind judge second, nothing is averaged.** The
   result is one candidate's diff, possibly revised after seeing a review.
2. **Every candidate is isolated** in its own worktree and its own journaled
   session. Losing candidates are discarded from disk and kept in the journal.
3. **The judge is blind.** It sees shuffled letters, diffs and test output —
   never model or agent names.
4. **One subscription still works.** Pass the same agent twice and the race
   runs two samples of it.

Modes:
- ``second_opinion``  A does the task in the real workspace, B reviews the
                      diff, A revises once if B found real problems.
- ``race``            every agent implements in its own worktree; tests run on
                      all; the best passing candidate is applied.
- ``converge``        a race, then candidates see each other's diff and test
                      result and revise, for up to ``rounds`` rounds.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
from dataclasses import dataclass, field
from typing import Callable

from kaos._ids import new_ulid
from kaos.harness.learning import parse_reflection
from kaos.harness.session import Event, Permissions, Session, make_backend
from kaos.harness.workspace import Workspace

MODES = ("second_opinion", "race", "converge")
MAX_DIFF_CHARS = 24_000

REVIEW_PROMPT = """\
You are reviewing another engineer's change. Do NOT modify any files.

Task they were given:
{task}

Their diff:
```diff
{diff}
```
{verify}
Review it for correctness against the task: bugs, missed requirements, broken \
edge cases, regressions. Ignore style. You may read files and run read-only \
commands in this checkout (the diff is already applied here) to check your \
concerns.

Reply with ONLY a JSON object:
{{"verdict": "approve" | "revise", "issues": ["concrete problem and where", ...]}}
Use "approve" with an empty list when there is nothing that must change."""

REVISE_PROMPT = """\
A reviewer examined your change and raised the points below. Address the ones \
that are real problems, explain briefly any you reject, and re-run the tests.

{issues}"""

JUDGE_PROMPT = """\
You are judging candidate solutions to the same task. Do NOT modify any files \
and do not use tools; decide from what is shown.

Task:
{task}

{candidates}

Rank the candidates from best to worst. Prefer: correct and complete over \
partial; passing verification over failing; minimal and focused over sprawling; \
no unrelated changes. Reply with ONLY a JSON object:
{{"ranking": ["<letter>", ...], "reason": "one or two sentences"}}"""

CROSS_PROMPT = """\
Your change did not settle the task yet. Below is your own verification \
result and another engineer's independent attempt at the same task, with its \
result. Take whatever is right in their approach, fix your own solution in \
this checkout, and re-run the tests.

Your verification result:
{own}

Their diff:
```diff
{other_diff}
```
Their verification result:
{other}"""


@dataclass
class Candidate:
    label: str                      # shuffled letter shown to the judge
    agent: str
    session_id: str | None = None
    diff: str = ""
    passed: bool | None = None      # None = no verify command
    verify_tail: str = ""
    tool_calls: int = 0
    tool_errors: int = 0
    rank: int | None = None
    error: str | None = None
    rounds: int = 1
    summary: str = ""

    def public(self) -> dict:
        return {"label": self.label, "agent": self.agent, "session_id": self.session_id,
                "passed": self.passed, "rank": self.rank, "error": self.error,
                "tool_calls": self.tool_calls, "tool_errors": self.tool_errors,
                "rounds": self.rounds, "diff_chars": len(self.diff),
                "verify_tail": self.verify_tail[-600:], "summary": self.summary[:600]}


@dataclass
class ConsensusResult:
    run_id: str
    mode: str
    winner: Candidate | None
    candidates: list[Candidate]
    reason: str
    applied: bool = False
    pre_apply_snapshot: str | None = None
    review: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"run_id": self.run_id, "mode": self.mode,
                "winner": self.winner.public() if self.winner else None,
                "candidates": [c.public() for c in self.candidates],
                "reason": self.reason, "applied": self.applied, "review": self.review}


def _clip(diff: str) -> str:
    if len(diff) <= MAX_DIFF_CHARS:
        return diff
    return diff[:MAX_DIFF_CHARS] + f"\n… [{len(diff) - MAX_DIFF_CHARS} more chars of diff]"


def _labels(run_id: str, n: int) -> list[str]:
    """Letters in an order derived from the run id, so the judge cannot infer
    the agent from position and the mapping is reproducible for audit."""
    letters = [chr(ord("A") + i) for i in range(n)]
    random.Random(int(hashlib.sha256(run_id.encode()).hexdigest(), 16)).shuffle(letters)
    return letters


def select(candidates: list[Candidate], ranking: list[str] | None) -> tuple[Candidate | None, str]:
    """The selection rule, kept pure so it can be tested and audited:
    usable candidates only → passing beats failing → judge ranking → fewer
    tool errors → smaller diff."""
    usable = [c for c in candidates if not c.error and c.diff.strip()]
    if not usable:
        return None, "no candidate produced a change"
    passing = [c for c in usable if c.passed]
    pool = passing or usable
    order = {lab: i for i, lab in enumerate(ranking or [])}
    for c in pool:
        c.rank = order.get(c.label)
    pool.sort(key=lambda c: (c.rank if c.rank is not None else 10**6,
                             c.tool_errors, len(c.diff)))
    w = pool[0]
    if passing and len(passing) == 1:
        reason = f"candidate {w.label} was the only one to pass verification"
    elif passing:
        reason = (f"{len(passing)} candidates passed verification; "
                  + ("the blind judge ranked " if w.rank is not None
                     else "tie broken on fewest tool errors then smallest diff: ")
                  + f"{w.label} first")
    elif any(c.passed is False for c in usable):
        reason = (f"no candidate passed verification; {w.label} chosen "
                  + ("by the blind judge" if w.rank is not None else "as the smallest change"))
    else:
        reason = (f"no verification command; {w.label} chosen "
                  + ("by the blind judge" if w.rank is not None else "as the smallest change"))
    return w, reason


class ConsensusBuilder:
    def __init__(self, afs, workspace: Workspace, *, config: dict | None = None,
                 router=None, sandbox_agent: bool = False,
                 on_event: Callable[[str, Event], None] | None = None,
                 backend_factory: Callable[[str], object] | None = None):
        self.afs = afs
        self.workspace = workspace
        self.config = config
        self.router = router
        self.sandbox_agent = sandbox_agent
        self.on_event = on_event
        self._factory = backend_factory or (lambda agent: make_backend(
            agent, config=config, router=router, sandbox_agent=sandbox_agent))

    def _sink(self, label: str):
        if self.on_event is None:
            return None
        return lambda ev: self.on_event(label, ev)

    def _record(self, run_id: str, mode: str, task: str, verify_cmd: str | None,
                result: ConsensusResult | None = None, rounds: int = 1) -> None:
        c = self.afs.conn
        if result is None:
            c.execute("INSERT INTO consensus_runs (run_id, scope, mode, task, verify_cmd) "
                      "VALUES (?,?,?,?,?)",
                      (run_id, self.workspace.scope, mode, task, verify_cmd))
        else:
            c.execute(
                "UPDATE consensus_runs SET candidates = ?, winner = ?, reason = ?, rounds = ?, "
                "finished_at = strftime('%Y-%m-%dT%H:%M:%f','now'), metadata = ? "
                "WHERE run_id = ?",
                (json.dumps([x.public() for x in result.candidates]),
                 result.winner.agent if result.winner else None, result.reason, rounds,
                 json.dumps({"applied": result.applied, "review": result.review,
                             "winner_label": result.winner.label if result.winner else None}),
                 run_id))
            for cand in result.candidates:
                if cand.session_id:
                    c.execute("UPDATE harness_sessions SET consensus_run_id = ? "
                              "WHERE session_id = ?", (run_id, cand.session_id))
        c.commit()

    # ── one candidate ────────────────────────────────────────────────

    async def _implement(self, cand: Candidate, wt: Workspace, task: str,
                         verify_cmd: str | None, run_id: str, *, assignment=None, command=None) -> Session | None:
        session = Session(
            self.afs, wt, self._factory(cand.agent), name=f"consensus-{cand.label}",
            permissions=Permissions("auto"), on_event=self._sink(cand.label),
            unattended=True,              # a worker: may report what is wrong around it
            metadata={"consensus_run": run_id, "label": cand.label})
        if assignment:
            session.factory_assignment = assignment
            cfg = self.config or {}
            session.config = {**cfg, "harness": {**cfg.get("harness", {}), "verify": command}}
        session.scope = self.workspace.scope      # learn/record against the real repo
        try:
            await session.start()
            cand.session_id = session.agent_id
            r = await session.prompt(task)
            cand.summary = r.text
            self._measure(cand, session, wt, verify_cmd)
            return session
        except asyncio.CancelledError:
            wt.interrupt()
            try:
                await session.cancel()
            finally:
                await session.close()
            raise
        except Exception as e:  # noqa: BLE001 — one broken agent must not sink the run
            cand.error = f"{type(e).__name__}: {e}"[:500]
            cand.session_id = session.agent_id
            try:
                await session.close()
            except Exception:  # noqa: BLE001
                pass
            return None

    def _measure(self, cand: Candidate, session: Session, wt: Workspace,
                 verify_cmd: str | None) -> None:
        if verify_cmd:
            cand.passed = session.verify(verify_cmd)
            cand.verify_tail = session.last_verify_output[-2000:]
        cand.diff = wt.diff(session.start_snapshot, binary=True)
        cand.tool_calls, cand.tool_errors = session.tool_calls, session.tool_errors
        try:
            self.afs.write(session.agent_id, "/consensus/candidate.diff",
                           cand.diff.encode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            pass

    # ── judge ────────────────────────────────────────────────────────

    async def _judge(self, task: str, pool: list[Candidate], judge_agent: str,
                     run_id: str) -> tuple[list[str], str]:
        blocks = []
        for c in sorted(pool, key=lambda c: c.label):
            v = "not run" if c.passed is None else ("PASSED" if c.passed else "FAILED")
            blocks.append(f"=== Candidate {c.label} (verification: {v}) ===\n"
                          f"```diff\n{_clip(c.diff)}\n```"
                          + (f"\nVerification output (tail):\n{c.verify_tail[-800:]}"
                             if c.passed is False else ""))
        wt = self.workspace.worktree(f"judge-{run_id[-8:]}")
        try:
            session = Session(self.afs, wt, self._factory(judge_agent), name="consensus-judge",
                              permissions=Permissions("readonly"), learning=False,
                              on_event=self._sink("judge"),
                              metadata={"consensus_run": run_id, "role": "judge"})
            session.scope = self.workspace.scope
            async with session:
                r = await session.prompt(JUDGE_PROMPT.format(
                    task=task, candidates="\n\n".join(blocks)), internal=True)
            verdict = parse_reflection(r.text)
            valid = {c.label for c in pool}
            ranking = [lab for lab in (verdict.get("ranking") or []) if lab in valid]
            return ranking, str(verdict.get("reason") or "")[:500]
        except Exception as e:  # noqa: BLE001 — fall back to the deterministic tie-break
            return [], f"judge unavailable ({type(e).__name__})"
        finally:
            self.workspace.remove_worktree(wt)

    # ── modes ────────────────────────────────────────────────────────

    async def race(self, task: str, agents: list[str], *, verify_cmd: str | None = None,
                   judge_agent: str | None = None, apply: bool = True,
                   rounds: int = 1, mode: str = "race") -> ConsensusResult:
        if len(agents) < 2:
            raise ValueError("a race needs at least two agents (repeat one to sample it twice)")
        run_id = new_ulid()
        self._record(run_id, mode, task, verify_cmd)
        labels = _labels(run_id, len(agents))
        cands = [Candidate(lab, a) for lab, a in zip(labels, agents)]
        trees = [self.workspace.worktree(f"{mode}-{run_id[-8:]}-{c.label}") for c in cands]
        sessions: list[Session | None] = [None] * len(cands)
        done_rounds = 1
        try:
            sessions = list(await asyncio.gather(*[
                self._implement(c, wt, task, verify_cmd, run_id)
                for c, wt in zip(cands, trees)]))

            for rnd in range(2, rounds + 1):
                live = [(c, s, wt) for c, s, wt in zip(cands, sessions, trees)
                        if s is not None and c.diff.strip()]
                if len(live) < 2 or any(c.passed for c, _, _ in live):
                    break
                if verify_cmd is None and rnd > 2:
                    break
                done_rounds = rnd

                async def revise(c, s, wt, other):
                    try:
                        await s.prompt(CROSS_PROMPT.format(
                            own=c.verify_tail[-1200:] or "(no verification command)",
                            other_diff=_clip(other.diff),
                            other=other.verify_tail[-1200:] or "(no verification command)"))
                        c.rounds = rnd
                        self._measure(c, s, wt, verify_cmd)
                    except Exception as e:  # noqa: BLE001
                        c.error = f"{type(e).__name__}: {e}"[:500]

                snapshot = [(c, s, wt, live[(i + 1) % len(live)][0])
                            for i, (c, s, wt) in enumerate(live)]
                # freeze what each one is shown before anyone edits
                frozen = [(c, s, wt, Candidate(o.label, o.agent, diff=o.diff,
                                               verify_tail=o.verify_tail, passed=o.passed))
                          for c, s, wt, o in snapshot]
                await asyncio.gather(*[revise(*x) for x in frozen])

            usable = [c for c in cands if not c.error and c.diff.strip()]
            pool = [c for c in usable if c.passed] or usable
            ranking, judge_reason = [], ""
            if len(pool) > 1:
                ranking, judge_reason = await self._judge(
                    task, pool, judge_agent or agents[0], run_id)
            winner, reason = select(cands, ranking)
            if judge_reason and winner is not None and winner.rank is not None:
                reason += f" — judge: {judge_reason}"
            result = ConsensusResult(run_id, mode, winner, cands, reason)
            if winner is not None and apply:
                result.pre_apply_snapshot = self.workspace.snapshot(f"pre-consensus {run_id}")
                self.workspace.apply_patch(winner.diff)
                result.applied = True
            self._record(run_id, mode, task, verify_cmd, result, done_rounds)
            return result
        finally:
            for s in sessions:
                if s is not None:
                    try:
                        await s.close()
                    except Exception:  # noqa: BLE001
                        pass
            for wt in trees:
                self.workspace.remove_worktree(wt)

    async def converge(self, task: str, agents: list[str], *, verify_cmd: str | None = None,
                       judge_agent: str | None = None, apply: bool = True,
                       rounds: int = 3) -> ConsensusResult:
        return await self.race(task, agents, verify_cmd=verify_cmd, judge_agent=judge_agent,
                               apply=apply, rounds=max(2, rounds), mode="converge")

    async def second_opinion(self, session: Session, task: str, reviewer_agent: str, *,
                             verify_cmd: str | None = None) -> ConsensusResult:
        """Run ``task`` in an existing session, have another agent review the
        diff in an isolated copy, and let the author revise once."""
        run_id = new_ulid()
        self._record(run_id, "second_opinion", task, verify_cmd)
        author = Candidate("A", session.backend.name, session_id=session.agent_id)
        turn = await session.prompt(task)
        author.summary = turn.text
        diff = session.workspace.diff(turn.snapshot, binary=True)
        author.diff = diff
        if verify_cmd:
            author.passed = session.verify(verify_cmd)
            author.verify_tail = session.last_verify_output[-2000:]
        review: dict = {"verdict": "approve", "issues": [], "reviewer": reviewer_agent}
        if diff.strip():
            wt = session.workspace.worktree(f"review-{run_id[-8:]}")   # diff already applied
            try:
                rs = Session(self.afs, wt, self._factory(reviewer_agent),
                             name="consensus-reviewer", permissions=Permissions("readonly"),
                             learning=False, on_event=self._sink("reviewer"),
                             metadata={"consensus_run": run_id, "role": "reviewer"})
                rs.scope = self.workspace.scope
                async with rs:
                    vt = (f"\nVerification `{verify_cmd}`: "
                          f"{'PASSED' if author.passed else 'FAILED'}\n"
                          f"{author.verify_tail[-800:]}\n") if verify_cmd else ""
                    r = await rs.prompt(REVIEW_PROMPT.format(
                        task=task, diff=_clip(diff), verify=vt), internal=True)
                parsed = parse_reflection(r.text)
                if parsed:
                    review.update({"verdict": parsed.get("verdict", "approve"),
                                   "issues": [str(i)[:600] for i in
                                              (parsed.get("issues") or [])][:10]})
            except Exception as e:  # noqa: BLE001
                review["error"] = f"{type(e).__name__}: {e}"[:300]
            finally:
                session.workspace.remove_worktree(wt)
        if review["verdict"] == "revise" and review["issues"]:
            await session.prompt(REVISE_PROMPT.format(
                issues="\n".join(f"- {i}" for i in review["issues"])))
            author.rounds = 2
            author.diff = session.workspace.diff(turn.snapshot, binary=True)
            if verify_cmd:
                author.passed = session.verify(verify_cmd)
                author.verify_tail = session.last_verify_output[-2000:]
            reason = f"reviewer raised {len(review['issues'])} issue(s); author revised once"
        else:
            reason = "reviewer approved the change" if "error" not in review \
                else "review unavailable; change kept as written"
        author.tool_calls, author.tool_errors = session.tool_calls, session.tool_errors
        result = ConsensusResult(run_id, "second_opinion", author, [author], reason,
                                 applied=True, pre_apply_snapshot=turn.snapshot, review=review)
        self._record(run_id, "second_opinion", task, verify_cmd, result, author.rounds)
        return result


def win_rates(afs, scope: str | None = None) -> list[dict]:
    """Which agent wins consensus runs, per repository — what the router can
    use to send a task straight to the agent that tends to win it."""
    q = ("SELECT candidates, winner FROM consensus_runs "
         "WHERE finished_at IS NOT NULL AND mode != 'second_opinion'")
    params: tuple = ()
    if scope:
        q += " AND scope = ?"
        params = (scope,)
    stats: dict[str, dict] = {}
    for cands, winner in afs.conn.execute(q, params).fetchall():
        seen = set()
        for c in json.loads(cands or "[]"):
            a = c.get("agent")
            if not a:
                continue
            st = stats.setdefault(a, {"agent": a, "runs": 0, "wins": 0, "passed": 0})
            if a not in seen:
                st["runs"] += 1
                seen.add(a)
            if c.get("passed"):
                st["passed"] += 1
        if winner in stats:
            stats[winner]["wins"] += 1
    out = sorted(stats.values(), key=lambda s: (-s["wins"], -s["runs"]))
    for s in out:
        s["win_rate"] = s["wins"] / s["runs"] if s["runs"] else None
    return out
