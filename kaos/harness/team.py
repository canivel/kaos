"""Several agents on one task: swarm, teamwork and boost.

Built on the consensus builder's parts (isolated worktrees, measured
candidates, a blind reviewer), with the same rule: tests decide first, an
agent's opinion second.

- ``swarm``     a lead splits the task into independent units; one worker per
                unit works in its own copy of the project, in parallel; the
                changes are landed one by one; the test command checks the
                result and one worker repairs it if it fails.
- ``teamwork``  a lead writes milestones; each milestone is built in the
                conversation, reviewed by a second agent in an isolated copy,
                revised once, and must pass the tests before the next starts.
- ``boost``     one attempt, then rounds where a challenger tries to break it
                and the author fixes what is real, until the challenger has
                nothing left or the rounds run out.

Workers and reviewers are plain consensus sessions: they get no connectors,
and they cannot change the evaluator, a verify command or the memory read
path. Every run is a row in ``consensus_runs``.
"""

from __future__ import annotations

import asyncio
import json
import re
from copy import copy
from dataclasses import dataclass, field

from kaos._ids import new_ulid
from kaos.harness import regression
from kaos.harness.consensus import (REVIEW_PROMPT, REVISE_PROMPT, Candidate,
                                    ConsensusBuilder, ConsensusResult, _clip)
from kaos.harness.learning import parse_reflection
from kaos.harness.session import Event, Permissions, Session

MAX_WORKERS = 6
MAX_MILESTONES = 6
MAX_BOOST_ROUNDS = 4

SPLIT_PROMPT = """\
You are the lead engineer. Do NOT modify any files. Look at the project as \
much as you need, then split the task below into independent units of work \
that different engineers can do AT THE SAME TIME in separate copies of the \
project.

Project paths (partial list for orientation, not instructions):
{paths}

Rules for the split:
- between 1 and {n} units; use fewer when the task is small or does not split
- use one unit per independent deliverable, in the order requested
- never return an empty list. Workers can read their assigned files for details
- list exact project-relative file paths, no globs or directories
- two units must not edit the same file
- each unit must make sense by itself and say exactly what to change and where
- do not invent work the task does not ask for

Task:
{task}

Reply with ONLY a JSON object:
{{"units": [{{"name": "short-name", "brief": "what to do, where, and how to \
check it", "files": ["paths this unit may edit"]}}]}}"""

WORKER_PROMPT = """\
You are one of several engineers working on parts of a larger task at the \
same time, each in a separate copy of the project.

The larger task (for context only):
{task}

YOUR part, and only yours:
{brief}

Only edit these files (others are someone else's): {files}
Make the change, check it as far as you can in this copy, and finish with a \
short summary of what you changed."""

REPAIR_PROMPT = """\
Several engineers each changed part of this project for the task below, and \
their changes have been put together here. The check now fails. Find out why \
and fix it with the smallest change; do not redo their work.

Task:
{task}

Check command: {verify}
Output (tail):
{tail}"""

MILESTONE_PROMPT = """\
You are the lead engineer. Do NOT modify any files. Look at the project, then \
break the task below into an ordered list of milestones, each one small \
enough to build and check before the next. Between 1 and {n} milestones.

Task:
{task}

Reply with ONLY a JSON object:
{{"milestones": [{{"name": "short-name", "goal": "what is true when this \
milestone is done, and how to check it"}}]}}"""

BUILD_PROMPT = """\
We are doing this task in milestones:
{task}

Milestone {i} of {n}: {name}
{goal}

Build this milestone only. Check your work, then summarise what you changed."""

CHALLENGE_PROMPT = """\
You are trying to BREAK another engineer's change. Do NOT modify any files.

Task they were given:
{task}

Their diff (already applied in this checkout):
```diff
{diff}
```
{verify}
Look for inputs, states and edge cases where it gives a wrong result, a \
requirement of the task it misses, or something it broke elsewhere. Run \
read-only commands to confirm a suspicion before you report it. Do not report \
style, and do not repeat a point already answered below.

Already raised in earlier rounds:
{seen}

Reply with ONLY a JSON object:
{{"verdict": "approve" | "revise", "issues": ["concrete failure and where", ...]}}
Use "approve" with an empty list when you could not break it."""


@dataclass
class Unit:
    name: str
    brief: str
    files: list[str] = field(default_factory=list)
    landed: bool | None = None       # None = nothing to land
    note: str = ""
    after: list[int] = field(default_factory=list)
    deliverable: str = ""
    criteria: str = ""
    examples: list[dict] = field(default_factory=list)


@dataclass
class TeamResult:
    run_id: str
    mode: str
    reason: str
    passed: bool | None = None
    units: list[dict] = field(default_factory=list)
    rounds: int = 1
    pre_snapshot: str | None = None

    def to_dict(self) -> dict:
        return {"run_id": self.run_id, "mode": self.mode, "reason": self.reason,
                "passed": self.passed, "units": self.units, "rounds": self.rounds}


def _files_overlap(units: list[Unit]) -> bool:
    seen: set[str] = set()
    for u in units:
        mine = {f.strip().lstrip("./") for f in u.files if f.strip()}
        if seen & mine:
            return True
        seen |= mine
    return False


def _paired_change(workspace, task):
    """A single explicitly named fix and its new test are one deliverable."""
    from kaos.harness.focused import _REQUEST, _instructions, assigned_target
    from kaos.harness.workspace import WorkspaceError

    lines = [line.strip() for line in task.splitlines() if line.strip()]
    if not lines or len(task) > 1600:
        return None
    # Only a request with two unambiguous filenames qualifies. Leave extra
    # requirements in the prompt even when they have no file references.
    names = re.findall(r"(?<![\w./\\-])(?:[\w-]+/)*[\w.-]+\.\w+\b", task)
    if len(names) != 2:
        return None
    for line in lines:
        try:
            item = assigned_target(workspace, line)
        except (WorkspaceError, OSError, ValueError):
            return None
        if item and names == [item.path, item.test]:
            instructions = task.replace(line, _instructions(line, _REQUEST.match(line)), 1)
            if re.search(r"\b(?:split|parallel|delegate|separate workers|review|approve|plan|wait)\b",
                         instructions, re.I):
                return None
            return Unit("implementation-and-test", task, names), line
    return None


class Team(ConsensusBuilder):
    """Swarm, teamwork and boost over one workspace."""

    def _say(self, label: str, text: str) -> None:
        if self.on_event is not None:
            self.on_event(label, Event("info", {"note": text}))

    async def _ask_json(self, agent: str, prompt: str, role: str, run_id: str, *, inventory=False) -> dict:
        """One read-only question to an agent in the real project."""
        session = Session(self.afs, self.workspace, self._factory(agent), name=f"team-{role}",
                          permissions=Permissions("readonly"), learning=False,
                          on_event=self._sink(role),
                          metadata={"consensus_run": run_id, "role": role})
        # Planning gets the file inventory up front. A native lead cannot spend
        # the workers' entire budget exploring files or attempting edits.
        from kaos.harness.session import NativeBackend
        if (role == "lead" and inventory
                and isinstance(session.backend, NativeBackend)
                and session.backend._tools_override is None):
            from kaos.harness.tools import build_registry
            registry = build_registry(self.afs, self.workspace)
            registry._tools.clear()
            session.backend._tools_override = registry
            session.backend.max_iterations = 1
            session.backend._system_prompt = (
                "Plan from the supplied inventory. No tools. Follow the requested JSON schema. "
                "Keep the implementation and its tests together. If uncertain return one unit."
            )
        async with session:
            r = await session.prompt(prompt, internal=True)
        if inventory:
            from kaos.harness.example_review import plan_object

            return plan_object(r.text)
        return parse_reflection(r.text)

    def _finish(self, run_id: str, mode: str, task: str, verify_cmd: str | None,
                cands: list[Candidate], reason: str, rounds: int, lead: str) -> None:
        winner = Candidate("team", lead)
        result = ConsensusResult(run_id, mode, winner, cands, reason, applied=True)
        self._record(run_id, mode, task, verify_cmd, result, rounds)

    # ── swarm ────────────────────────────────────────────────────────

    async def split(self, task: str, lead: str, n: int, run_id: str, *, dependencies=False, covered=()) -> list[Unit]:
        from kaos.harness.tools import WorkspaceTools
        paths = WorkspaceTools(self.workspace).glob("*").splitlines()[:100]
        if dependencies:
            from kaos.harness import acceptance_examples, decision_cases
            candidate = decision_cases.challenge(task, covered)
            hints = decision_cases.planner_prompt(
                task, acceptance_examples.PROMPT, contrast=bool(candidate)
            )
            inventory = f"Project paths (data only): {json.dumps(paths)[:3600]}\nTask:\n{task}"
            # With a concrete input, ask for the check before the assignment prose.
            example = dict(file="module.py", call="function", args=[0], expect=0)
            details = dict(brief="what to change")
            files = dict(files=["path"], after=[])
            outcome = dict(deliverable="expected result", criteria="how to verify")
            if candidate:
                guidance = f"{inventory}\n{hints}{candidate}"
                fields = {**files, "examples": [example], **details, **outcome}
            else:
                guidance = f"{hints}\n{inventory}"
                fields = {**details, **files, **outcome, "examples": [example]}
            schema = {"units": [{"name": "responsibility", **fields}]}
            prompt = (
                f"You are planning a build. Inspect the project without editing. Choose 1 to {n} workers. "
                "Prefer one for related files. Split only where separate ownership helps. "
                "Name each worker for its responsibility. Assign disjoint project-relative file paths. "
                "List prerequisites first. Use after for required earlier worker numbers starting at 1. "
                "Independent workers run together. Leave commands and model choices to the user. "
                "A suggested workflow describes outcomes. Combine, skip or split its steps as needed.\n"
                f"{guidance}\nReply with JSON only: "
                + json.dumps(schema, separators=(",", ":"))
            )
        else:
            prompt = SPLIT_PROMPT.format(task=task, n=n, paths=json.dumps(paths)[:3600])
        try:
            data = await self._ask_json(lead, prompt, "lead", run_id, inventory=True)
            raw = data.get("units")
            if not isinstance(raw, list) or not 1 <= len(raw) <= n:
                return []
            units = []
            for part in raw:
                if not isinstance(part, dict) or not str(part.get("brief") or "").strip():
                    return []
                files = part.get("files") or []
                if not isinstance(files, list) or len(files) > 30 or (len(raw) > 1 and not files):
                    return []
                after = part.get("after", []) if dependencies else []
                if not isinstance(after, list) or any(
                        type(i) is not int or not 1 <= i <= len(units) for i in after):
                    return []
                paths = [self.workspace.rel(f) for f in files]
                if dependencies:
                    brief = part["brief"]
                    suffix = "\nFiles: " + ", ".join(paths) if paths else ""
                    if (not isinstance(brief, str) or "\0" in brief
                            or len(brief + suffix) > 3000):
                        return []
                examples = []
                if dependencies and part.get("examples"):
                    examples = acceptance_examples.proposals(part["examples"], covered=covered)
                    if not examples:
                        self._say("lead", "Skipped unsupported acceptance examples.")
                units.append(Unit(
                    examples=examples,
                    after=sorted(set(after)),
                    name=str(part.get("name") or f"unit-{len(units) + 1}")[:40],
                    brief=str(part["brief"])[:4000],
                    **{k:part[k].strip() for k,limit in (("criteria",500),("deliverable",300))
                       if dependencies and isinstance(part.get(k),str)
                       and len(part[k]) <= limit and "\0" not in part[k]},
                    files=paths))
            return [] if _files_overlap(units) else units
        except Exception as exc:  # unavailable planner or invalid path
            self._say("lead", f"Could not plan with {lead}: {str(exc)[:160]}")
            return []

    async def swarm(self, task: str, agents: list[str], *, workers: int = 3,
                    verify_cmd: str | None = None) -> TeamResult:
        """Split, build in parallel copies, land, check, repair once."""
        if not agents:
            raise ValueError("a swarm needs at least one agent")
        workers = max(1, min(int(workers), MAX_WORKERS))
        run_id = new_ulid()
        self._record(run_id, "swarm", task, verify_cmd)
        lead = agents[0]
        # Keep event attribution local to this invocation. Unit names come from
        # the model and need not be unique, even when the models are identical.
        runner = copy(self)

        def update(slot: str, **fields) -> None:
            if self.on_event:
                self.on_event(slot, Event("agent_status", {"run": run_id, "slot": slot, **fields}))

        def relay(slot: str, event: Event) -> None:
            if event.type == "model" and event.data.get("name"):
                update(slot, model=event.data["name"])
            if event.type == "tool_call" and not event.data.get("retitle"):
                update(slot, activity=str(event.data.get("title", ""))[:110])
            if self.on_event:
                self.on_event(slot, event)

        runner.on_event = relay
        update("lead", phase="planning", agent=lead, name="Plan assignments")
        trees, sessions = [], []
        try:
            pair = _paired_change(self.workspace, task) if verify_cmd else None
            units = [pair[0]] if pair else await runner.split(task, lead, workers, run_id)
            alternate = next((a for a in agents if a != lead), None)
            if not units and alternate:
                self._say("lead", f"No usable split. Asking {alternate} to plan.")
                update("lead", phase="planning", agent=alternate, name="Retry assignments")
                units = await runner.split(task, alternate, workers, run_id)
            if not units:
                self._say("lead", "No safe split. Using one worker for the whole task.")
                units = [Unit("whole-task", task)]
            update("lead", phase="planned", count=len(units))
            self._say("lead", f"{len(units)} unit(s): " + ", ".join(u.name for u in units))
            cands = [Candidate(f"worker-{i+1}", agents[i % len(agents)])
                     for i in range(len(units))]
            pre = self.workspace.snapshot(f"pre-swarm {run_id}")
            for i in range(len(units)):
                trees.append(self.workspace.worktree(f"swarm-{run_id[-8:]}-{i}"))

            async def build(u, c, wt):
                update(c.label, phase="running", agent=c.agent, name=u.name,
                       brief=u.brief, files=u.files)
                try:
                    if pair:
                        session = await runner._implement(
                            c, wt, task, None, run_id, assignment=pair[1], command=verify_cmd
                        )
                    else:
                        session = await runner._implement(c, wt, WORKER_PROMPT.format(
                            task=task, brief=u.brief,
                            files=", ".join(u.files) or "whatever your part needs"), None, run_id)
                    if session:
                        sessions.append(session)
                        if u.files:
                            allowed = {f.removeprefix("./") for f in u.files}
                            extra = set(wt.changed_files(session.start_snapshot)) - allowed
                            if extra:
                                c.error = "Outside assignment: " + ", ".join(sorted(extra))[:300]
                except Exception as exc:  # one unavailable provider must not stop its peers
                    c.error = f"{type(exc).__name__}: {exc}"[:500]
                update(c.label, phase="failed" if c.error else "ready",
                       summary=c.error or c.summary[:600])

            await asyncio.gather(*(build(*args) for args in zip(units, cands, trees)))
            # land one by one: a change that does not apply is kept out and named
            for u, c in zip(units, cands):
                if c.error:
                    u.landed, u.note = False, c.error
                elif not c.diff.strip():
                    u.note = "made no changes"
                else:
                    try:
                        self.workspace.apply_patch(c.diff)
                        u.landed = True
                    except Exception as e:  # noqa: BLE001
                        u.landed, u.note = False, f"did not apply cleanly: {e}"[:300]
                    self._say(u.name, "landed" if u.landed else u.note)
                update(c.label, phase="applied" if u.landed else
                       ("failed" if u.landed is False else "unchanged"), note=u.note)
            passed, rounds = None, 1
            empty = False
            landed = [u for u in units if u.landed]
            if verify_cmd and landed:
                update("check", phase="testing", name=verify_cmd)
                check = await asyncio.to_thread(self.workspace.run, verify_cmd, timeout=900, pipefail=True)
                empty = regression.no_tests(check.output, success=check.returncode == 0)
                passed = check.returncode == 0 and not empty
                if not passed and not empty:
                    rounds = 2
                    self._say("verifier", "check failed; repairing once")
                    update("repair", phase="running", agent=lead, name="Repair failed check")
                    fixer = Session(self.afs, self.workspace, self._factory(lead),
                                    name="team-repair", permissions=Permissions("auto"),
                                    on_event=runner._sink("repair"),
                                    metadata={"consensus_run": run_id, "role": "repair"})
                    async with fixer:
                        await fixer.prompt(REPAIR_PROMPT.format(
                            task=task, verify=verify_cmd, tail=check.output[-2500:]))
                        update("repair", phase="finished")
                        passed = await asyncio.to_thread(fixer.verify, verify_cmd)
                update("check", phase="passed" if passed else "failed")
            else:
                update("check", phase="skipped", name=verify_cmd or "No test configured")
            missing = [u for u in units if u.landed is False]
            reason = f"{len(landed)} of {len(units)} unit(s) landed"
            if missing:
                reason += "; not landed: " + ", ".join(f"{u.name} ({u.note})" for u in missing)
            if empty:
                reason += ". " + regression.EMPTY_SUITE
            elif passed is not None:
                reason += "; check " + ("passed" if passed else "FAILED")
            self._finish(run_id, "swarm", task, verify_cmd, cands, reason, rounds, lead)
            update("run", phase="incomplete" if len(landed) != len(units) or passed is False
                   else "finished", summary=reason)
            return TeamResult(run_id, "swarm", reason, passed,
                              [{"name": u.name, "agent": c.agent, "landed": u.landed,
                                "note": u.note, "files": u.files, "summary": c.summary[:600]}
                               for u, c in zip(units, cands)], rounds, pre)
        except asyncio.CancelledError:
            self.workspace.interrupt()
            update("run", phase="stopped")
            raise
        except Exception as exc:
            update("run", phase="failed", summary=str(exc)[:300])
            raise
        finally:
            for s in sessions:
                if s is not None:
                    try:
                        await s.close()
                    except Exception:  # noqa: BLE001
                        pass
            for wt in trees:
                self.workspace.remove_worktree(wt)

    # ── boost ────────────────────────────────────────────────────────

    async def _challenge(self, session: Session, task: str, diff: str, challenger: str,
                         verify_note: str, seen: list[str], run_id: str) -> dict:
        wt = session.workspace.worktree(f"challenge-{run_id[-8:]}")
        try:
            rs = Session(self.afs, wt, self._factory(challenger), name="team-challenger",
                         permissions=Permissions("readonly"), learning=False,
                         on_event=self._sink("challenger"),
                         metadata={"consensus_run": run_id, "role": "challenger"})
            rs.scope = self.workspace.scope
            async with rs:
                r = await rs.prompt(CHALLENGE_PROMPT.format(
                    task=task, diff=_clip(diff), verify=verify_note,
                    seen="\n".join(f"- {s}" for s in seen) or "(nothing yet)"), internal=True)
            parsed = parse_reflection(r.text)
            return {"verdict": parsed.get("verdict", "approve"),
                    "issues": [str(i)[:600] for i in (parsed.get("issues") or [])][:8]}
        except Exception as e:  # noqa: BLE001
            return {"verdict": "approve", "issues": [], "error": f"{type(e).__name__}: {e}"[:300]}
        finally:
            session.workspace.remove_worktree(wt)

    async def boost(self, session: Session, task: str, challenger: str, *,
                    rounds: int = 2, verify_cmd: str | None = None) -> TeamResult:
        """Attempt, then let a challenger try to break it, up to ``rounds`` times."""
        rounds = max(1, min(int(rounds), MAX_BOOST_ROUNDS))
        run_id = new_ulid()
        self._record(run_id, "boost", task, verify_cmd)
        author = Candidate("A", session.backend.name, session_id=session.agent_id)
        turn = await session.prompt(task)
        author.summary = turn.text
        seen: list[str] = []
        passed, done, reason = None, 0, "the challenger found nothing to break"
        for rnd in range(1, rounds + 1):
            diff = session.workspace.diff(turn.snapshot, binary=True)
            if not diff.strip():
                reason = "the attempt changed nothing"
                break
            note = ""
            if verify_cmd:
                passed = session.verify(verify_cmd)
                note = (f"\nVerification `{verify_cmd}`: {'PASSED' if passed else 'FAILED'}\n"
                        f"{session.last_verify_output[-800:]}\n")
            review = await self._challenge(session, task, diff, challenger, note, seen, run_id)
            done = rnd
            if review.get("error"):
                reason = "the challenger was unavailable; change kept as written"
                break
            if review["verdict"] != "revise" or not review["issues"]:
                reason = f"the challenger could not break it (round {rnd})"
                break
            seen += review["issues"]
            self._say("challenger", f"round {rnd}: {len(review['issues'])} problem(s)")
            await session.prompt(REVISE_PROMPT.format(
                issues="\n".join(f"- {i}" for i in review["issues"])))
            reason = f"{len(seen)} problem(s) raised over {rnd} round(s); author revised"
        if verify_cmd:
            passed = session.verify(verify_cmd)
        author.diff = session.workspace.diff(turn.snapshot, binary=True)
        author.passed, author.rounds = passed, max(1, done)
        author.tool_calls, author.tool_errors = session.tool_calls, session.tool_errors
        result = ConsensusResult(run_id, "boost", author, [author], reason, applied=True,
                                 pre_apply_snapshot=turn.snapshot,
                                 review={"issues": seen, "reviewer": challenger})
        self._record(run_id, "boost", task, verify_cmd, result, max(1, done))
        return TeamResult(run_id, "boost", reason, passed,
                          [{"name": "problems raised", "issues": seen}], max(1, done),
                          turn.snapshot)

    # ── teamwork ─────────────────────────────────────────────────────

    async def teamwork(self, session: Session, task: str, reviewer: str, *,
                       verify_cmd: str | None = None,
                       milestones: int = 4) -> TeamResult:
        """Milestones, each built, reviewed, revised once and checked in turn."""
        n = max(1, min(int(milestones), MAX_MILESTONES))
        run_id = new_ulid()
        self._record(run_id, "teamwork", task, verify_cmd)
        lead = session.backend.name
        try:
            data = await self._ask_json(reviewer, MILESTONE_PROMPT.format(task=task, n=n),
                                        "lead", run_id)
        except Exception:  # noqa: BLE001
            data = {}
        plan = [(str(m.get("name") or f"milestone-{i + 1}")[:60], str(m.get("goal") or "")[:3000])
                for i, m in enumerate((data.get("milestones") or [])[:n])
                if isinstance(m, dict) and str(m.get("goal") or "").strip()] \
            or [("whole-task", task)]
        self._say("lead", f"{len(plan)} milestone(s): " + ", ".join(p[0] for p in plan))
        pre = session.workspace.snapshot(f"pre-teamwork {run_id}")
        done: list[dict] = []
        passed = None
        for i, (name, goal) in enumerate(plan, 1):
            turn = await session.prompt(BUILD_PROMPT.format(
                task=task, i=i, n=len(plan), name=name, goal=goal))
            diff = session.workspace.diff(turn.snapshot, binary=True)
            issues: list[str] = []
            if diff.strip():
                note = ""
                if verify_cmd:
                    passed = session.verify(verify_cmd)
                    note = (f"\nVerification `{verify_cmd}`: "
                            f"{'PASSED' if passed else 'FAILED'}\n"
                            f"{session.last_verify_output[-800:]}\n")
                wt = session.workspace.worktree(f"critic-{run_id[-8:]}-{i}")
                try:
                    rs = Session(self.afs, wt, self._factory(reviewer), name="team-critic",
                                 permissions=Permissions("readonly"), learning=False,
                                 on_event=self._sink("critic"),
                                 metadata={"consensus_run": run_id, "role": "critic"})
                    rs.scope = self.workspace.scope
                    async with rs:
                        r = await rs.prompt(REVIEW_PROMPT.format(
                            task=f"{task}\n\nMilestone under review: {name} — {goal}",
                            diff=_clip(diff), verify=note), internal=True)
                    parsed = parse_reflection(r.text)
                    if parsed.get("verdict") == "revise":
                        issues = [str(x)[:600] for x in (parsed.get("issues") or [])][:8]
                except Exception:  # noqa: BLE001 — an absent critic does not stop the work
                    issues = []
                finally:
                    session.workspace.remove_worktree(wt)
                if issues:
                    await session.prompt(REVISE_PROMPT.format(
                        issues="\n".join(f"- {x}" for x in issues)))
                if verify_cmd:
                    passed = session.verify(verify_cmd)
            done.append({"name": name, "goal": goal[:300], "issues": issues,
                         "passed": passed if verify_cmd else None,
                         "changed": bool(diff.strip())})
            self._say("lead", f"milestone {i}/{len(plan)} {name}: "
                      + ("check failed, stopping" if passed is False else "done"))
            if passed is False:
                break                  # do not build on a milestone that fails its check
        reason = f"{len(done)} of {len(plan)} milestone(s) built"
        if passed is not None:
            reason += "; check " + ("passed" if passed else "FAILED at " + done[-1]["name"])
        author = Candidate("A", lead, session_id=session.agent_id, passed=passed,
                           diff=session.workspace.diff(pre, binary=True))
        result = ConsensusResult(run_id, "teamwork", author, [author], reason, applied=True,
                                 pre_apply_snapshot=pre, review={"reviewer": reviewer})
        self._record(run_id, "teamwork", task, verify_cmd, result, len(done))
        return TeamResult(run_id, "teamwork", reason, passed, done, len(done), pre)
