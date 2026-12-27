"""Run caller-selected checks between changes without adding model calls."""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass
import json
import re
import shlex
import subprocess

from kaos.harness import hostos
from kaos.harness.contracts import Contracts, Review
from kaos.harness.delivery import _head
from kaos.harness.workspace import WorkspaceError


@dataclass(frozen=True)
class Verification:
    """Explicit host policy. A probe must reproduce a known failure on the original tree."""

    suite: str
    probe: str = ""
    failure: str = ""
    timeout: int = 30
    attempts: int = 3
    require_commit: bool = False
    # Optional trusted project command, separate from the fast per-edit check.
    project_tests: str = ""
    discover_tests: bool = False
    contracts: Contracts | None = None
    recovery: str = "off"
    # An observation for the next request only. Never authorizes a tool or ends a turn.
    concise_delivery: bool = False
    interval_checks: bool = False
    explain_assertions: bool = False
    # Name a check already in the request. This never suppresses a tool or a gate.
    verification_receipts: bool = False
    stable_prefix: bool = False
    brief_probes: bool = False
    sequence_checks: bool = False
    evidence_mode: str = "off"
    reuse_prefix: bool = False
    focus_requirements: bool = False
    cache_exchanges: bool = False
    acceptance_replay: bool = False
    delivery_decision: bool = False
    stable_batches: bool = False
    share_review_reads: bool = False
    review_from_evidence: bool = False
    minimal_review_tools: bool = False
    review_progress: bool = False
    coding_ledger: bool = False
    behavior_checks: bool = False

    def __post_init__(self):
        if self.evidence_mode not in ("off", "observe", "guide"):
            raise ValueError("Unknown verification evidence mode")
        if self.recovery not in ("off", "observe", "guard"):
            raise ValueError("Unknown verification recovery mode")
        if not self.suite.strip() or bool(self.probe.strip()) != bool(self.failure.strip()):
            raise ValueError("Supply a suite and pair any probe with a failure marker")
        if self.attempts < 2 or self.timeout <= 0:
            raise ValueError("Reserve at least two checks and a positive timeout")


def stamp(ws):
    snap = ws.snapshot("verification")
    return ws._shadow("rev-parse", snap + "^{tree}").stdout.strip(), _head(ws.root)


def dirty_paths(ws):
    output = subprocess.run(
        [
            "git",
            "-c",
            "core.fsmonitor=false",
            "status",
            "--porcelain",
            "-z",
            "--untracked-files=all",
        ],
        cwd=ws.root,
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout
    return [entry.decode(errors="replace") for entry in output.split(b"\0") if entry]


def failure_context(lines):
    """Keep a runtime cause and its nearest frame even after a large assertion diff."""
    frame = ""
    locations = []
    for line in lines:
        text = re.sub(r"^E\s+", "", line)
        text = re.sub(r"^\S+::\S+\s+(?=\S+:\d+:)", "", text)
        if re.match(r'^(?:File ".+", line \d+|at .+:\d+|--> .+:\d+|\S+:\d+:)', text):
            frame = text[:135]
            # Some tests assert on a subprocess exit status. Its own compiler
            # or checker output often contains the only actionable location.
            if len(locations) < 6 and re.match(r"^\S+:\d+(?::\d+)?:\s+\S", text):
                if not re.search(r":\s+(?:in |AssertionError\b|Failure\b)", text):
                    locations.append(text[:130])
        elif re.match(
            r"^(?:(?!AssertionError:)[\w.]+(?:Error|Exception):|panic:|fatal error:|error\[E\d+\])",
            text,
        ):
            return "\n".join(filter(None, (frame, text[:160])))
    return "\n".join(locations)[:420]


def single_target(request, command):
    """Length alone should not force planning for a single named artifact."""
    if (
        not request
        or len(request) > 4000
        or re.search(
            r"\b(?:plan(?:ning)?|checklist|to[- ]?do|milestones?|phases?|roadmap|steps?|"
            r"multi[- ]?file|across files|multiple (?:files|components|modules))\b",
            request,
            re.I,
        )
    ):
        return False
    targets = set(
        re.findall(
            r"(?<![\w./-])(?:[\w.-]+/)*[\w.-]+\.[A-Za-z][A-Za-z0-9]{0,11}(?![\w/-])",
            request.replace(command, " "),
        )
    )
    return len(targets) == 1


class Incremental:
    def __init__(self, s, policy, request=""):
        self.failure_key = self.failure_excerpt = None
        self.ledger = None
        if policy.coding_ledger and not s.hooks and s.permissions.mode == "auto":
            from kaos.harness.reviewer import Ledger
            self.ledger = Ledger()
        self.sequence_rule = self.sequence_probe = None
        self.sample_note = ""
        self.acceptance = self.behavior = None
        self.behavior_request = request if policy.behavior_checks else ''
        self.requirement_request = request if policy.acceptance_replay else ""
        if policy.sequence_checks:
            from kaos.harness.sequence_probe import extract as sequence_rule

            self.sequence_rule = sequence_rule(request)
        self.example_replay = None
        self.range_rule = self.range_probe = None
        if policy.interval_checks:
            from kaos.harness.range_probe import extract

            self.range_rule = extract(request)
        self.single_target = policy.recovery == "guard" and single_target(request, policy.suite)
        self.clean_contract_tree = None
        self.review = Review(policy.contracts, request) if policy.contracts else None
        self.s = s
        self.policy = policy
        self.history = None
        if policy.evidence_mode != "off" and policy.require_commit:
            from kaos.harness.verification_history import VerificationHistory

            self.history = VerificationHistory(policy.evidence_mode == "guide")
        # Host commands may contain credentials. Never introduce a command into
        # the model context, interpolate shell syntax or guess command aliases.
        self.receipt = (
            policy.suite
            if policy.verification_receipts and policy.concise_delivery
            and re.fullmatch(r"[a-zA-Z0-9_./-]+(?: [a-zA-Z0-9_./-]+)*", policy.suite)
            and len(policy.suite) <= 96
            and re.search(r"(?<![\w./-])" + re.escape(policy.suite) + r"(?![\w./-])", request)
            else ""
        )
        self.quiet_call = None
        self.initial = self.checked = self.passing = None
        self.remaining = policy.attempts
        self.ok = False
        self.blocked = False
        self.note = ""
        self.baseline_errors = Counter()
        self.tested = None
        self.project_failed = False
        self.issue = ""
        self.phase = ""
        self.project_tests = policy.project_tests
        self.discovery_note = ""
        self.reminder_tree = None

    def report(self, phase, message, ok=False):
        self.phase = phase
        self.ok = ok
        self.note = message
        self.s._journal("incremental_check", dict(phase=phase, passed=ok, remaining=self.remaining))
        self.s._check_event(checked=True, problems=[] if ok else [message], note=phase)
        return message

    async def check(self, command, expected="", baseline=False):
        self.failure_key = self.failure_excerpt = None
        detail = {"command": command}
        if not await self.s._decide("Verify " + command, "execute", detail, tool="bash"):
            self.blocked = True
            return "Verification permission denied."
        # Kaos generates these fixed probes as POSIX-quoted argument lists.
        # PowerShell cannot interpret the embedded quotes in their JSON inputs.
        generated = any(p and command == p.command for p in (self.acceptance, self.behavior))
        if generated and hostos.is_powershell():
            r = await asyncio.to_thread(
                self.s.workspace.run_argv, shlex.split(command), timeout=self.policy.timeout
            )
        else:
            r = await asyncio.to_thread(
                self.s.workspace.run, command, timeout=self.policy.timeout, pipefail=True
            )
        issue = self._evaluate(r, command, expected, baseline)
        if self.ledger:
            try:
                after = await asyncio.to_thread(stamp, self.s.workspace)
            except (WorkspaceError, OSError, subprocess.SubprocessError):
                after = None
            if after and after == self.ledger.current:
                code = None if r.interrupted or r.timed_out else r.returncode
                self.ledger.check(command, expected, after, code, issue)
            else:
                self.ledger.current = None
        return issue

    def _evaluate(self, r, command, expected, baseline):
        if r.timed_out or r.interrupted or r.returncode in (126, 127) or r.returncode < 0:
            return "Verification could not complete."
        if expected:
            if r.returncode == 1 and expected in r.output:
                return ""
            return "The expected failure was not reproduced."
        if r.returncode or re.search(
            r"(?im)^\s*(?:no tests (?:ran|found)|tests:\s*0 total)", r.output
        ):
            if getattr(self.s, "_repair_watch", None):
                from kaos.harness.repair_history import digest, signature

                self.failure_key = digest((command, r.returncode, signature(r.output)))
            # Surface changed diagnostics first. A preexisting failure never becomes a pass.
            lines = Counter(line.strip() for line in r.output.splitlines() if line.strip())
            if baseline:
                self.baseline_errors = lines
            difference = lines - self.baseline_errors
            # Long suites often start with progress dots. Keep the first
            # actionable failure and test identity in the small repair note.
            evidence = list(difference or lines)
            priority = re.compile(
                r"^(?:FAILED |ERROR |FAIL[ :]|E +\S|AssertionError|panic:|error:|not ok )"
            )
            evidence.sort(key=lambda line: not priority.match(line))
            # Keep test identities and the first useful cause together. Large
            # assertion diffs can otherwise hide every failure name.
            identities = [
                line.split(" - ", 1)[0][:110]
                for line in evidence
                if re.match(r"^(?:FAILED |ERROR |FAIL[ :]|not ok )", line)
            ]
            counts = next(
                (
                    line[:100]
                    for line in reversed(list(difference or lines))
                    if re.match(r"^[= ]*\d+ (?:failed|errors?)\b", line)
                ),
                "",
            )
            cause = failure_context(difference or lines)
            details = "\n".join(
                filter(None, [counts, cause, *identities[:3], "\n".join(evidence)[:350]])
            )
            self.failure_excerpt = "Check failed. Untrusted diagnostic: " + json.dumps(details)
            return self.failure_excerpt
        for probe in (self.acceptance, self.behavior):
            if not probe or command != probe.command:
                continue
            from kaos.harness.acceptance_replay import observed
            covered = observed(probe, r.output)
            self.s._journal("generated_acceptance", {"covered": len(covered),
                            "expected": len(probe.names)})
            if len(covered) != len(probe.names):
                return "Generated check incomplete. No evidence for " + ", ".join(
                    k for k in probe.names if k not in covered)
        if self.history and command == self.policy.suite and not baseline:
            self.history.seed(command, r.output)
        return ""

    async def discover_project(self):
        """Use only a known target that passes in the original workspace."""
        from kaos.harness.verification_plan import discover

        try:
            plan = await asyncio.to_thread(discover, self.s.workspace.root)
        except (ValueError, OSError):
            self.discovery_note = "Project test discovery unavailable."
            return
        command = plan["verify"]
        if not command or command == self.policy.suite:
            return
        issue = await self.check(command)
        if issue:
            self.discovery_note = "Project suite unavailable on baseline. No project pass claimed."
        else:
            self.project_tests = command
        self.s._journal("incremental_check", dict(phase="project_baseline", passed=not issue))

    async def validate_project(self):
        """Run the project suite once per verified revision, never on stale edits."""
        if (not self.project_tests and not self.review) or self.blocked or not self.passing:
            return ""
        current = await asyncio.to_thread(stamp, self.s.workspace)
        if self.passing != current:
            self.blocked = True
            return self.report("error", "Workspace changed before project verification.")
        if self.tested == current:
            return self.issue
        self.tested = current
        self.failure_key = self.failure_excerpt = None
        self.issue = await self.check(self.project_tests) if self.project_tests else ""
        reusable = self.review and self.review.policy.reuse_unchanged
        # Generated test failures must not hide independent contract evidence.
        independent = self.review and any(
            probe.membership or probe.legacy for probe in self.review.policy.transitions
        )
        if independent and self.issue and not self.blocked and self.issue != "Verification could not complete.":
            if current == await asyncio.to_thread(stamp, self.s.workspace):
                evidence = await self.review.run(self)
                if evidence:
                    self.issue = evidence + " Project tests: " + self.issue
                else:
                    self.issue += " Declared examples passed. Compare failing assertions with the request."
        elif self.review and not self.issue:
            if reusable and current[0] and current[0] == self.clean_contract_tree:
                self.s._journal("contract_reuse", {"reason": "unchanged_tree"})
            else:
                self.clean_contract_tree = None
                self.issue = await self.review.run(self)
        if current != await asyncio.to_thread(stamp, self.s.workspace):
            self.blocked = True
            self.issue = "Project tests modified the workspace. Results are stale."
        if reusable:
            self.clean_contract_tree = (
                current[0]
                if not self.issue and not self.blocked and not self.review.warning
                else None
            )
        if not self.blocked and self.issue != "Verification could not complete.":
            await self.remember("project", current, self.issue)
        self.project_failed = bool(self.issue)
        if self.issue:
            self.report("repair", self.issue)
        else:
            self.s._journal("incremental_check", dict(phase="project", passed=True))
            if self.policy.require_commit and current[1] != self.initial[1]:
                try:
                    await self.delivery_status(refresh=True)
                except (OSError, subprocess.SubprocessError):
                    self.blocked = True
                    return self.report("error", "Could not verify Git status after project tests.")
        return self.issue

    async def remember(self, gate, current, issue):
        watch = getattr(self.s, "_repair_watch", None)
        if watch is not None and not self.blocked:
            ws = self.s.workspace
            revision = await asyncio.to_thread(ws._shadow, "rev-parse", "HEAD")
            # The user-facing excerpt may omit a changed assertion near the end.
            diagnostic = issue
            if self.failure_key and self.failure_excerpt and issue:
                diagnostic = issue.replace(self.failure_excerpt, self.failure_key, 1)
            command = self.project_tests if gate == "project" else self.policy.suite
            await watch.observe(ws, gate, current[0], revision.stdout.strip(), diagnostic, command)

    async def before_tool(self, call):
        """Hold direct commits on failed/stale checks. Not a shell security boundary."""
        if not self.policy.require_commit:
            return
        command = str(call.input.get("command", "")) if isinstance(call.input, dict) else ""
        if call.name != "git_commit" and not (
            call.name == "bash"
            and re.search(r"\bgit(?:\.exe)?\s+(?:[^;&|\n]*?\s+)?commit\b", command)
        ):
            return
        if self.blocked:
            raise WorkspaceError("Commit held. Verification unavailable.")
        await self.advance()
        issue = await self.validate_project()
        if issue:
            raise WorkspaceError("Commit held. " + issue)
        current = await asyncio.to_thread(stamp, self.s.workspace)
        if self.passing != current:
            raise WorkspaceError("Commit held. Check the current edit first. " + self.note)
        if call.name == "bash" and re.search(r"[;&|\n]", command):
            raise WorkspaceError("Run the commit separately so it uses the checked change. Use git_commit with message and explicit paths, without shell commands.")

    def after_tools(self, calls, results):
        """Keep one reminder across bookkeeping or one observed silent command."""
        if self.history:
            self.history.finish_batch(calls)
        quiet, self.quiet_call = self.quiet_call, None
        if not self.reminder_tree:
            return
        # A rendered result alone is untrusted. Any other call in a batch,
        # hook output or abnormal exit cancels this exception.
        if (quiet is not None and len(calls) == len(results) == 1 and calls[0] is quiet
                and results[0].get("content") == "[exit code 0, no output]"):
            return
        if (
            not calls
            or len(calls) != len(results)
            or any(
                call.name not in {"todo_write", "git_status"}
                or str(result.get("content", "")).startswith("Error:")
                or "[exit code " in str(result.get("content", ""))
                for call, result in zip(calls, results)
            )
        ):
            self.reminder_tree = None

    async def delivery_status(self, *, refresh=False):
        """A shadow tree excludes generated files and does not describe the Git index."""
        if self.policy.require_commit:
            if not self.passing[1] or self.initial[1] == self.passing[1]:
                if (
                    self.policy.concise_delivery
                    and self.passing[1]
                    and not self.project_tests
                    and not self.review
                    and not self.issue
                    and not self.blocked
                ):
                    self.reminder_tree = self.passing
                    if self.receipt:
                        self.s._journal("verification_receipt", {"followup": False})
                        if self.policy.brief_probes:
                            return self.report(
                                "pending",
                                f"`{self.receipt}` passed. "
                                "Use one short assertion per missing behavior. Skip repeat runs and test scaffolding. "
                                "When ready, git_commit with explicit paths.",
                            )
                        return self.report(
                            "pending",
                            f"Kaos ran `{self.receipt}` on this edit. Passed. "
                            "Check only uncovered cases together, then git_commit with explicit paths when ready.",
                        )
                    return self.report(
                        "pending",
                        "Configured suite passed on this edit. Check uncovered boundaries together. "
                        "When ready, use git_commit with explicit paths. Batch plan updates with other work.",
                    )
                return self.report(
                    "pending",
                    "Per-edit check passed. Requested clean commit still missing."
                    if self.policy.probe
                    else "Basic check passed. Target behavior unproven. Complete and test before committing.",
                )
            dirty = await asyncio.to_thread(dirty_paths, self.s.workspace)
            if dirty:
                message = (
                    "Commit exists, but Git still reports changes (untrusted paths): "
                    + json.dumps([path[:150] for path in dirty[:4]])
                    + ". Review them. Preserve unrelated files."
                )
                if self.phase == "pending" and self.note == message:
                    return ""
                return self.report("pending", message)
        if refresh and self.ok:
            return ""
        return self.report(
            "checked",
            "Checks passed on the current revision."
            if self.policy.probe
            else "Suite passed. Target behavior is unproven.",
            True,
        )

    async def advance(self, final=False):
        if self.blocked:
            return ""
        ws = self.s.workspace
        p = self.policy
        try:
            current = await asyncio.to_thread(stamp, ws)
            if self.ledger:
                await asyncio.to_thread(self.ledger.revision, ws, self.initial, current)
            first = self.initial is None
            if first:
                self.initial = current
            elif current == self.checked:
                if (self.history and not final and self.phase == "pending"
                        and self.passing == current and current[1] == self.initial[1]
                        and not (self.issue or self.review or self.project_tests)):
                    observation = self.history.consume(self.s)
                    if observation:
                        self.reminder_tree = None
                        return observation
                if (
                    not final
                    and current == self.reminder_tree == self.passing
                    and self.phase == "pending"
                    and not self.issue
                ):
                    self.reminder_tree = None
                    if self.receipt:
                        self.s._journal("verification_receipt", {"followup": True})
                        return (f"Same edit. `{self.receipt}` already passed. "
                                "If requirements are covered, git_commit with explicit paths.")
                    return "Same tested edit. Commit still pending. Check remaining requirements before git_commit."
                if final and current == self.initial:
                    return self.report("unchanged", "No verified implementation change.")
                if (
                    p.require_commit
                    and self.passing == current
                    and self.phase in {"pending", "checked"}
                    and current[1] != self.initial[1]
                ):
                    return await self.delivery_status(refresh=True)
                return ""
            elif not final and self.remaining <= 1:
                self.ok = False
                return "One verification remains. Finish the smallest testable change."
            if self.remaining <= 0:
                return self.report("limit", "Changed after the last available check.")
            self.remaining -= 1
            self.reminder_tree = None
            if self.history:
                self.history.reset()
            previous_tree = self.checked[0] if self.checked else None
            self.checked = current
            self.passing = self.tested = None
            self.issue = ""
            issue = ""
            if p.probe:
                issue = await self.check(p.probe, p.failure if first else "")
            ran_suite = not issue
            if ran_suite:
                issue = await self.check(p.suite, baseline=first)
            if first and self.requirement_request and not self.blocked:
                from kaos.harness.acceptance_replay import prepare
                self.acceptance = await prepare(self.s, self.requirement_request, p.suite)
                if self.acceptance:
                    self.s._journal("acceptance_plan", {"count": len(self.acceptance.names)})
            if first and self.behavior_request and not self.blocked:
                from kaos.harness.behavior_probes import prepare as prepare_behavior
                self.behavior = await prepare_behavior(self.s, self.behavior_request, p.suite)
                if self.behavior:
                    self.s._journal("behavior_plan", {"checks": list(self.behavior.names)})
            if first and self.sequence_rule and not self.blocked:
                from kaos.harness.sequence_probe import prepare as prepare_sequence

                self.sequence_probe = await prepare_sequence(self.s, p.suite, self.sequence_rule)
                self.s._journal("sequence_check", {"derived": bool(self.sequence_probe)})
            if first and p.explain_assertions and not self.blocked:
                from kaos.harness.assertion_feedback import prepare as prepare_examples

                self.example_replay = await prepare_examples(self.s, p.suite)
            if (
                ran_suite
                and not first
                and self.example_replay
                and self.failure_excerpt
                and issue == self.failure_excerpt
                and "AssertionError" in issue
                and not self.blocked
            ):
                detail = await self.example_replay.explain(self)
                if detail:
                    self.s._journal("assertion_feedback", {"observed": True})
                    issue += " " + detail
            if first and self.range_rule and not self.blocked:
                from kaos.harness.range_probe import prepare

                self.range_probe = await prepare(self.s, p.suite, self.range_rule)
                self.s._journal("interval_probe", {"derived": bool(self.range_probe)})
            elif not first and not issue and self.range_probe:
                issue = await self.range_probe.check(self)
                self.s._journal("interval_probe", {"passed": not issue})
            self.sample_note = ""
            if (self.sequence_probe and not first and not issue and not self.blocked
                    and current[0] != self.initial[0]
                    and current[0] != previous_tree):
                self.sample_note = await self.sequence_probe.observe(self)
                self.s._journal("sequence_check", {
                    "observed": bool(self.sample_note),
                    "growth": self.sample_note.startswith("Possible repeated scan"),
                })
            for probe in (self.acceptance, self.behavior):
                if probe and not first and not issue and not self.blocked:
                    issue = await self.check(probe.command)
                    if probe is self.behavior:
                        self.s._journal("behavior_check", {"passed": not issue})
                    if issue:
                        issue = "Independent acceptance: " + issue
            if first and not issue and self.review:
                issue = await self.review.run(self, baseline=True)
                if issue:
                    self.blocked = True
            if first and not issue and p.discover_tests and not self.project_tests:
                await self.discover_project()
                if self.blocked:
                    issue = "Project verification permission denied."
            if current != await asyncio.to_thread(stamp, ws):
                issue = "A check modified the workspace. Results are stale."
                self.blocked = True
            if first:
                if issue:
                    self.blocked = self.blocked or not self.baseline_errors
                    return self.report("baseline", issue)
                self.note = (
                    "Baseline checks passed. "
                    + ("Failure reproduced. " if p.probe else "No independent failure probe. ")
                    + "Make one small edit."
                    + (" " + self.discovery_note if self.discovery_note else "")
                )
                if self.review:
                    guidance=" ".join(probe.guidance() for probe in self.review.policy.transitions).strip()
                    if guidance:
                        self.note += " " + guidance[:360]
                self.s._journal(
                    "incremental_check", dict(phase="baseline", reproduced=bool(p.probe))
                )
                return self.note
            if issue != "Verification could not complete." and current[0] != self.initial[0]:
                await self.remember("suite", current, issue)
            if issue:
                return self.report("repair", issue + " Repair this before expanding scope.")
            if current[0] == self.initial[0]:
                return self.report("unchanged", "No implementation change detected.")
            self.passing = current
            status = await self.delivery_status()
            return (status + " " + self.sample_note).strip() if self.sample_note else status
        except (OSError, RuntimeError, WorkspaceError, subprocess.SubprocessError):
            self.blocked = True
            return self.report("error", "Could not verify this workspace.")
