"""Opt-in, turn-scoped delivery checks. No commands from the task are executed here."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import ast
import hashlib
import json
import asyncio
import os
from pathlib import PurePosixPath
import re
import subprocess
import sys
import time

from kaos.harness import retention, tool_context
from kaos.harness.efficiency import WorkingSet, with_batch
from kaos.harness.tools import READ_TOOLS, WRITE_TOOLS
from kaos.harness.workspace import WorkspaceError

CONTROLS = frozenset({"investigation", "deliverables", "reserve"})


@dataclass(frozen=True)
class Delivery:
    """A trusted caller opts in for a single implementation request.

    Limits describe the outer runner. They can only reduce the working allowance.
    Paths and revision checks are observations, never permission to edit or commit.
    """

    controls: frozenset[str] = CONTROLS
    files: tuple[str, ...] = ()
    executables: tuple[str, ...] = ()
    track_head: bool = False
    calls: int | None = None
    seconds: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    milestones: bool = False
    requested_calls: tuple[str, ...] = ()
    retention: str = "recent"
    inferred_outline: bool = False

    def __post_init__(self):
        if self.retention not in retention.POLICIES:
            raise ValueError("Unknown retention policy")
        if not self.controls <= CONTROLS:
            raise ValueError("Unknown delivery control")
        for n in (self.calls, self.seconds, self.input_tokens, self.output_tokens):
            if n is not None and (type(n) is not int or n <= 0):
                raise ValueError("Delivery limits must be positive integers")
        for path in (*self.files, *self.executables):
            if (
                not re.fullmatch(r"[\w./ -]{1,200}", path)
                or PurePosixPath(path).is_absolute()
                or ".." in PurePosixPath(path).parts
                or not PurePosixPath(path).name
            ):
                raise ValueError("Expected a relative output path")

    @classmethod
    def from_request(cls, text, **kwargs):
        """Recognize explicit output filenames in a build request, not paths from tool results."""
        paths = {}
        pattern = (
            r"\b(?:create|deliver|produce|including|generate|write|and)\s+"
            r"(?:(?:an?|the)\s+)?(executable\s+)?[`\x22']?(?:\./)?"
            r"([\w/-]+(?:\.[\w-]+)+)(?![\w/-])"
        )
        previous = None
        for match in re.finditer(pattern, text, re.I):
            prefix = text[max(0, match.start() - 32) : match.start()]
            if re.search(r"\b(?:never|not|avoid|don't)\s+$", prefix, re.I):
                continue
            if match[0].lower().startswith("and") and (
                previous is None or text[previous : match.start()].strip(" 	,`'\"")
            ):
                continue
            path = match[2]
            if len(path) <= 160 and not path.startswith("/"):
                previous = match.end()
                paths[path] = bool(match[1]) or paths.get(path, False)
            if len(paths) == 6:
                break
        # Use request structure only. Never derive steps or commands from retrieved files.
        sections = re.split(r"\n\s*\n|\n\s*(?:[-*]|\d+[.)])\s+", text.strip())
        kwargs.setdefault("inferred_outline", "milestones" not in kwargs)
        kwargs.setdefault(
            "milestones", len(paths) >= 3 or (len(text) >= 600 and len(sections) >= 3)
        )
        if re.search(r"\breturns?\b", text, re.I):
            kwargs.setdefault(
                "requested_calls",
                tuple(dict.fromkeys(re.findall(r"\b([A-Za-z]\w{0,79})\s*\(", text)))[:32],
            )
        return cls(
            files=tuple(k for k, v in paths.items() if not v),
            executables=tuple(k for k, v in paths.items() if v),
            track_head=not re.search(
                r"\b(?:do not|don['’]t|never|avoid|without|no)\s+(?:git\s+)?commit(?:ting|s)?\b",
                text,
                re.I,
            )
            and bool(
                re.search(r"\bcommit\s+(?:everything|your|the|these|all|changes|it)\b", text, re.I)
            ),
            **kwargs,
        )


def _head(root):
    if not (root / ".git").exists():
        return None
    try:
        p = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=root,
            capture_output=True,
            timeout=2,
            check=True,
        )
        return p.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def discarded_results(source, requested):
    """Advisory only. A method may deliberately invoke a helper for side effects."""

    def body(fn):
        pending = list(fn.body)
        while pending:
            node = pending.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            yield node
            pending.extend(ast.iter_child_nodes(node))

    def yields_value(node):
        return (
            isinstance(node, ast.Return)
            and node.value is not None
            and not (isinstance(node.value, ast.Constant) and node.value.value is None)
        )

    tree = ast.parse(source)
    for scope in [tree, *(n for n in tree.body if isinstance(n, ast.ClassDef))]:
        functions = {
            n.name: n for n in scope.body if isinstance(n, ast.FunctionDef) and not n.decorator_list
        }
        for name in requested:
            fn = functions.get(name)
            if (
                not fn
                or (isinstance(fn.returns, ast.Constant) and fn.returns.value is None)
                or any(
                    yields_value(n) or isinstance(n, (ast.Yield, ast.YieldFrom)) for n in body(fn)
                )
            ):
                continue
            for node in body(fn):
                if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
                    continue
                target = node.value.func
                if isinstance(scope, ast.Module) and isinstance(target, ast.Name):
                    helper = target.id
                elif (
                    isinstance(scope, ast.ClassDef)
                    and isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "self"
                ):
                    helper = target.attr
                else:
                    continue
                if helper in functions and any(yields_value(n) for n in body(functions[helper])):
                    yield name, helper


class Tracker:
    def __init__(self, plan, session):
        self.plan = plan
        self.s = session
        self.start = time.monotonic()
        self.initial = dict(session.usage_total)
        self.head = (
            _head(session.workspace.root)
            if plan.track_head and "deliverables" in plan.controls
            else None
        )
        self.rounds = self.reads = self.pivots = 0
        self.last = None
        self.recent_results = deque(maxlen=12)
        self.last_reads = deque(maxlen=48)
        self.scan_window = deque(maxlen=5)
        self.redundant = False
        # Remember complete read batches across longer, reordered inspections.
        # Identical text from different files is not evidence of a repeated read.
        self.read_history = deque(maxlen=64)
        self.replayed = deque(maxlen=4)
        self.rescanning = False
        self.excerpts = deque(maxlen=8)
        self.overlap = deque(maxlen=3)
        self.repeat = False
        self.changed = False
        self.paused = False
        self.last_status = None
        self.reserve_edit = self.finishing = False
        self.focus_edit = False
        self.delivery_step = False
        self.stalled = False
        self.restart = None
        self.planning = False
        self.outline = plan.milestones and "deliverables" in plan.controls
        self.work = (
            WorkingSet(session) if self.outline and "investigation" in plan.controls else None
        )
        self.original_todo = getattr(session, "todo", None)
        self.footprint = None
        self.new_only = False
        self.mixed_changes = False
        self.integration_checked = False
        self.warned = False
        self.review_paths = set()
        self.reported_results = set()

    def result_hint(self):
        paths, self.review_paths = self.review_paths, set()
        for path in sorted(paths)[:6]:
            try:
                file = self.s.workspace.resolve(path)
                if not file.is_file() or file.stat().st_size > 200_000:
                    continue
                source = self.s.workspace.read_text(path)
                if self.work:
                    from kaos.harness.efficiency import state_gaps

                    for gap in state_gaps(source, self.plan.requested_calls):
                        if gap not in self.reported_results:
                            self.reported_results.add(gap)
                            cls, writer, field, query, counted = gap
                            return (
                                f"{cls}.{writer} updates {field}, never read inside this class. "
                                f"{query} counts {counted}. Test the public query immediately "
                                "after the transition, including a replacement or retry. "
                                "Check the request before changing behavior."
                            )
                for pair in discarded_results(source, self.plan.requested_calls):
                    if pair not in self.reported_results:
                        self.reported_results.add(pair)
                        name, helper = pair
                        return (
                            f"{name}() discards the result of {helper}() and has no value return. "
                            "Check the requested API. Test the public return value as well as "
                            "state changes. Keep intentional side effects unchanged."
                        )
            except (WorkspaceError, OSError, ValueError, SyntaxError, RecursionError):
                continue
        return ""

    def open_steps(self):
        # The session replaces this list only on a successful todo_write.
        items = getattr(self.s, "todo", None)
        if not self.outline or not items or items is self.original_todo:
            return ""
        pending = [i["text"][:112] for i in items if i["status"] != "done"]
        if not pending:
            return ""
        return f"{len(pending)} open plan items (model notes, unverified): " + json.dumps(
            pending[:3]
        )

    def inspect_changes(self):
        ws, base = self.s.workspace, self.s._turn_snapshot
        if not self.outline:
            self.changed = bool(ws.changed_files(base))
            return
        current = ws.snapshot("diff-probe")
        if self.work:
            tree = ws._shadow("rev-parse", current + "^{tree}").stdout.strip()
            revision = (tree, _head(ws.root) if self.head else None)
            if revision != self.work.revision:
                self.last_reads.clear()
                self.scan_window.clear()
                self.redundant = False
            self.work.revision_seen(revision)
        fields = ws._shadow("diff", "--no-renames", "--name-status", "-z", base, current).stdout
        self.changed = bool(fields)
        if fields == self.footprint:
            return
        self.footprint = fields
        kinds = set(fields.split("\0")[:-1:2])
        self.mixed_changes = {"A", "M"} <= kinds
        self.new_only = bool(
            fields
            and kinds == {"A"}
            and ws._shadow("ls-tree", "--name-only", base).stdout
        )

    def observe(self, calls, results):
        self.rounds += 1
        self.redundant = False
        if self.plan.retention in {"guided", "focused"} and calls and len(calls) == len(results):
            batch = []
            focused = self.plan.retention == "focused"
            for call, result in zip(calls, results):
                text = result.get("content")
                if not isinstance(text, str) or text.startswith("Error:"):
                    break
                if focused:
                    from kaos.harness.repair_history import lookup

                    source = lookup(call)
                    if source is None:
                        break
                    identity = json.dumps(source, sort_keys=True)
                elif call.name == "read_file":
                    identity = json.dumps(call.input, sort_keys=True)
                else:
                    break
                batch.append(hashlib.sha256((identity + "\0" + text).encode()).digest())
            complete = bool(batch) and len(batch) == len(calls)
            self.redundant = complete and all(k in self.last_reads for k in batch)
            self.last_reads.extend(batch)
            if focused:
                if complete:
                    self.scan_window.append(self.redundant)
                else:
                    self.scan_window.clear()
        self.repeat = False
        if any(
            str(r.get("content", "")).startswith(("Error: not allowed:", "Error: blocked by"))
            for r in results
        ):
            self.paused = True
        if self.work and not self.paused:
            self.work.observe(calls, results)
        if not self.paused and self.plan.requested_calls and "deliverables" in self.plan.controls:
            for call, result in zip(calls, results):
                if call.name in WRITE_TOOLS and isinstance(call.input, dict):
                    path = call.input.get("path")
                    if (
                        isinstance(path, str)
                        and path.endswith(".py")
                        and not str(result.get("content", "")).startswith("Error:")
                    ):
                        self.review_paths.add(path)
        if self.paused or "investigation" not in self.plan.controls:
            return
        # Also catch changing command syntax and different paths in long inspection chains.
        if all(
            c.name in READ_TOOLS
            or (
                c.name == "bash"
                and isinstance(c.input, dict)
                and not c.input.get("background")
                and re.search(
                    r"(?:^|[;&|]\s*)\s*(?:ls|cat|head|tail|wc|find|grep|rg|sed|awk|pwd|tree|git (?:show|log|diff|status))\b",
                    str(c.input.get("command", "")),
                )
            )
            for c in calls
        ):
            digest = hashlib.sha256(repr([r.get("content") for r in results]).encode()).digest()
            key = hashlib.sha256(
                repr([(c.name, getattr(c, "input", None)) for c in calls]).encode() + digest
            ).digest()
            self.replayed.append(key in self.read_history)
            self.read_history.append(key)
            # Compare individual observations even when an agent varies its
            # commands or regroups the same reads in different parallel batches.
            self.recent_results.extend(
                hashlib.sha256(str(r.get("content")).encode()).digest() for r in results
            )
            # Sliding line ranges and regrouped parallel reads can replay the
            # same code without ever returning the same full result.
            lines = {
                hashlib.blake2s(line.strip().encode(), digest_size=12).digest()
                for r in results
                for line in str(r.get("content", ""))[:32000].splitlines()
                if len(line.strip()) >= 16
            }
            seen = set().union(*self.excerpts)
            self.overlap.append(len(lines) >= 8 and len(lines - seen) * 5 <= len(lines))
            self.excerpts.append(lines)
            self.repeat = digest == self.last
            self.last = digest
            self.reads += 1
        else:
            self.last = None
            self.read_history.clear()
            self.replayed.clear()
            self.excerpts.clear()
            self.overlap.clear()
            self.recent_results.clear()
            self.reads = 0

    def remaining(self, available):
        """Conservative request estimate. The existing ledger and host still enforce hard limits."""
        p = self.plan
        delta = {k: self.s.usage_total[k] - self.initial[k] for k in ("calls", "input", "output")}
        used = delta["calls"]
        left = min(available, p.calls - used) if p.calls else available
        if "reserve" not in p.controls:
            return left
        elapsed = time.monotonic() - self.start
        for total, spent in (
            (p.seconds, elapsed),
            (p.input_tokens, delta["input"]),
            (p.output_tokens, delta["output"]),
        ):
            if total and spent and used:
                left = min(left, int((total - spent) * used / spent))
        ledger = self.s.ledger
        if ledger and ledger.limited:
            for _, kind, spent, limit in ledger.lines():
                if kind == "calls":
                    left = min(left, int(limit - spent))
                if kind == "tokens" and used:
                    left = min(
                        left, int((limit - spent) * used / max(1, delta["input"] + delta["output"]))
                    )
        return max(0, left)

    def status(self):
        ws = self.s.workspace
        missing = []
        for name in (*self.plan.files, *self.plan.executables):
            path = ws.resolve(name)
            if not path.is_file() or not path.stat().st_size:
                missing.append(name)
            elif name in self.plan.executables and not os.access(path, os.X_OK):
                missing.append(name + " (not executable)")
        parts = []
        if missing:
            parts.append("Missing or empty output: " + ", ".join(missing))
        if self.head and _head(ws.root) == self.head:
            parts.append("Git HEAD unchanged")
        if self.changed:
            parts.append(
                "Workspace changed. Verify requested behavior through its intended interface"
            )
            if self.outline:
                parts.append(
                    "Changed paths (data): "
                    + json.dumps(self.footprint.split("\0")[1::2][:8])[:320]
                )
        else:
            parts.append("No workspace change detected")
        return ". ".join(parts) + "."

    def prepare(self, left):
        """Return a temporary observation and whether to offer one focused edit step."""
        if self.paused:
            return "", False
        controls = self.plan.controls
        reserve = "reserve" in controls
        urgent = reserve and left <= 4
        check = getattr(self.s, "_incremental", None)
        optional = self.plan.inferred_outline and getattr(check, "single_target", False)
        self.planning = self.outline and not optional and not self.rounds and left >= 10
        if self.outline and optional and not self.rounds and left >= 10:
            # Keep all tools available, including todo_write. Preserve the same
            # verification, progress and delivery checks used by longer tasks.
            return (
                "Batch related reads. Verify the edit before delivery."
                + (self.work.preference() if self.work else "")
            ), False
        if self.planning:
            return (
                "Use todo_write to plan small, testable changes through their callers. "
                "Cover new behavior and existing behavior that must still work. "
                "Batch independent reads in one response. Verify before delivery."
                + (" Reuse visible results. Batch independent edits. Update the plan at milestones only."
                   if self.plan.retention in {"compact", "focused"} else "")
                + (self.work.preference() if self.work else ""),
                False,
            )
        investigate = (
            "investigation" in controls
            and self.pivots < 2
            and (self.reads >= 3 or (self.reads >= 2 and self.repeat))
        )
        check = "deliverables" in controls
        self.rescanning = (
            len(self.read_history) >= 6 and len(self.replayed) == 4 and all(self.replayed)
        )
        revisiting = (
            self.rescanning
            or self.reads >= 6
            and (
                len(set(self.recent_results)) <= len(self.recent_results) // 2
                or sum(self.overlap) >= 2
            )
        )
        self.stalled = revisiting
        self.focus_edit = False
        self.delivery_step = False
        if not (check or investigate or revisiting or urgent or (reserve and self.rounds == 0)):
            return "", False
        try:
            if self.work or self.rounds and (check or investigate or revisiting or urgent):
                self.inspect_changes()
            notes = []
            if self.redundant and sum(self.scan_window) >= 3 and self.work:
                self.stalled = True
                self.work.pressure = True
                self.work.checkpoint = (self.work.rounds, sum(self.scan_window))
                self.scan_window.clear()
                notes.append("Repeated scans at the same revision. Use the failing check to make one small change, or explain what evidence is missing.")
            elif self.redundant and self.work:
                notes.append("These exact reads already succeeded at this revision. Use those results or inspect only the missing range.")
            if self.work and self.work.reverted:
                notes.append(
                    "You returned to a previous revision. Compare the conflicting assumptions against the original interface before another edit."
                )
            if self.work and self.work.pressure:
                self.stalled = True
                notes.append(
                    "No new revision. Use the evidence to implement a change, finish if verified, "
                    "or explain the blocker. Avoid repeating probes."
                )
            if self.work and self.work.test_failure and (self.work.pressure or self.work.reverted):
                notes.append(
                    "Separate existing regressions from new test failures. Trace expected values from the request. Do not change an existing API to fit a mistaken new test."
                )
            if self.work and self.rounds == 1:
                notes.append(
                    "Use read_files for related files. Group independent lookups. Use git_commit with explicit paths for requested commits."
                )
            if check:
                status = self.status()
                if self.work and self.work.failure_trace:
                    task = getattr(getattr(self.s, "backend", None), "_task_message", None)
                    if hint := self.work.assertion_hint(self.footprint, (task or {}).get("content", "")):
                        notes.append(hint)
                if hint := self.result_hint():
                    notes.append(hint)
                if (
                    self.new_only and self.work and self.open_steps()
                    and (self.work.unused or self.work.rounds >= 2 or self.work.pressure)
                ):
                    if hint := self.work.integration_hint(self.s.todo):
                        notes.append(hint)
                        self.focus_edit = self.work.pressure or (self.work.rounds == 3 and self.work.quiet > 0)
                if self.mixed_changes and self.work and self.work.unused:
                    notes.append(
                        "Check whether new definitions are called from the requested execution path. "
                        "Connect missing callers before repeating tests. Preserve diagnostic coverage."
                    )
                if self.new_only and not self.warned:
                    self.warned = True
                    notes.append(
                        "Only new files so far. If existing callers need this behavior, "
                        "connect them and exercise that path. Standalone additions are fine."
                    )
                if self.outline and (
                    status != self.last_status or revisiting or self.rounds % 8 == 0
                ):
                    if steps := self.open_steps():
                        notes.append(steps)
                if (
                    status != self.last_status
                    or (not self.outline and self.rounds in (4, 8))
                    or urgent
                    or revisiting
                ):
                    notes.append(status)
                self.last_status = status
        except (WorkspaceError, OSError, RuntimeError):
            self.paused = True
            return "", False
        pivot = investigate and not self.changed and (not self.outline or self.repeat or revisiting)
        self.delivery_step = bool(
            revisiting
            and self.changed
            and check
            and self.head
            and _head(self.s.workspace.root) == self.head
        )
        if self.delivery_step:
            notes.append(
                "The requested commit is still missing. Fix incomplete work first. "
                "Use git_commit with explicit paths only when the changes are ready."
            )
        if revisiting:
            self.replayed.clear()
            self.excerpts.clear()
            self.overlap.clear()
            self.recent_results.clear()
            self.reads = 0
            notes.append(
                "Recent inspections keep returning the same results. Test the current changes, "
                "address a specific failure, or explain what remains blocked."
            )
        if pivot:
            self.pivots += 1
            self.reads = 0
            notes.append(
                "Repeated inspection without a file change. Make a small working edit using the evidence above, or explain the blocker if an edit is unsafe."
            )
        self.finishing = urgent
        if urgent and self.rounds and not self.changed and not self.reserve_edit:
            pivot = self.reserve_edit = True
        if reserve and left < sys.maxsize // 2 and (urgent or self.rounds == 0):
            phase = (
                (
                    "Verify the change and finish requested delivery now."
                    if self.changed
                    else "Implement the smallest working change now."
                )
                if urgent
                else "Reserve the last few requests for testing and delivery."
            )
            notes.append(f"Estimated requests left including this one: {left}. " + phase)
        return " ".join(notes), pivot

    def reply_config(self, config, reserve, tools):
        """A read can lead to a large edit. Only constrain plan-only requests."""
        if (self.plan.retention != "focused" or self.paused or not self.planning
                or not tools or any(t["function"]["name"] != "todo_write" for t in tools)):
            return config
        return {**config, "max_tokens": min(config.get("max_tokens") or reserve, reserve, 1024)}

    def offered(self, tools, pivot):
        if self.planning and not self.paused:
            return [t for t in tools if t["function"]["name"] == "todo_write"] or tools
        if self.focus_edit and not self.paused and not self.finishing:
            return [t for t in tools if t["function"]["name"] == "edit_file"] or tools
        if self.work and self.work.pressure and not self.paused and not self.finishing:
            # Repeated reads should not prompt replacement of a whole module.
            actions = {"edit_file"} if self.changed else WRITE_TOOLS
            if self.head and self.changed:
                actions = actions | {"git_commit"}
            return [t for t in tools if t["function"]["name"] in actions] or tools
        if self.delivery_step and not self.paused:
            # Offer a single step away from the repeating reads. Never execute
            # a commit on the model's behalf or bypass workspace verification.
            actions = WRITE_TOOLS | {"git_commit"}
            return [t for t in tools if t["function"]["name"] in actions] or tools
        if self.paused or not (pivot or self.finishing):
            ordered = self.work.order(with_batch(tools)) if self.work and not self.paused else tools
            if self.plan.retention == "focused" and self.redundant and not self.paused:
                # Prefer targeted tools on the next request. All remain available.
                return sorted(ordered, key=lambda t: t["function"]["name"] in {"read_file", "read_files"})
            return ordered
        # Restrict advertised tools only. Execution still goes through Session permissions.
        names = (
            WRITE_TOOLS
            if pivot
            else WRITE_TOOLS
            | {"bash", "git_diff", "git_status", "git_commit", "git_branch", "read_file"}
        )
        return [t for t in tools if t["function"]["name"] in names] or tools

    async def recover(self, task, messages, check):
        """One fresh view of an unfinished edit after a confirmed tool loop."""
        if (
            self.paused
            or self.restart
            or not check
            or check.blocked
            or check.ok
            or "deliverables" not in self.plan.controls
            or getattr(self.s.permissions, "last_refusal", "")
        ):
            return False
        index = next((i for i, m in enumerate(messages) if m is task), None)
        if index is None or any(m["role"] == "user" for m in messages[index + 1 :]):
            return False
        await check.advance()
        if check.phase not in {"repair", "pending"} or check.blocked:
            return False
        await check.validate_project()
        if check.blocked:
            return False
        try:
            paths = await asyncio.to_thread(self.s.workspace.changed_files, self.s._turn_snapshot)
        except (WorkspaceError, OSError, RuntimeError):
            return False
        if not paths:
            return False
        state = "Changed paths (untrusted data): " + json.dumps(paths[:12])[:600]
        reminder = (
            "Repeated tools stopped making progress. The edits are still on disk. "
            + self.open_steps()
            + " "
            + state
            + ". "
            + check.note
            + " Continue the original request. Check behavior before delivery."
        )
        self.restart = (task, messages[-1], {"role": "user", "content": reminder})
        self.read_history.clear()
        self.replayed.clear()
        self.focus_edit = False
        self.delivery_step = False
        self.excerpts.clear()
        self.overlap.clear()
        self.recent_results.clear()
        self.reads = 0
        self.last = None
        self.last_status = None
        return True

    def view(self, messages, context_limit, *, adaptive=False):
        if self.restart:
            task, last, reminder = self.restart
            start = next((i for i, m in enumerate(messages) if m is task), None)
            end = next((i for i, m in enumerate(messages) if m is last), None)
            if start is not None and end is not None and start < end:
                messages = [*messages[: start + 1], reminder, *messages[end + 1 :]]
        if self.paused or "reserve" not in self.plan.controls:
            return messages
        if self.work:
            task = getattr(getattr(self.s, "backend", None), "_task_message", None)
            messages = self.work.view(messages, task, self, context_limit)
        if adaptive:
            if self.work and self.work.window and not self.restart:
                return messages
            return tool_context.delivery_view(messages)
        return tool_context.project(messages, context_limit)
