"""Local, per-turn observations. No tool execution, model memory or inferred approvals."""

from __future__ import annotations

import asyncio
from collections import deque
import hashlib
import json
import posixpath
import re
import subprocess

from kaos.harness.workspace import WorkspaceError

from kaos.harness.loop_guard import comparison_output


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]


def lookup(call):
    """Identify a read conservatively. Never interpret or run a shell expression."""
    if not isinstance(call.input, dict):
        return None
    if call.name in {"read_file", "read_files", "glob", "grep"}:
        return (call.name, call.input)
    if call.name != "bash" or call.input.get("background"):
        return None
    command = call.input.get("command")
    if not isinstance(command, str):
        return None
    m = re.fullmatch(
        r"[ \t]*(?:cd[ \t]+([./\w-]+)[ \t]*&&[ \t]*)?(cat|head|tail|wc|rg|grep|ls)[ \t]+([./\w -]+)",
        command,
    )
    if not m:
        return None
    cwd, name, args = m.groups()
    # Do not collapse .. through symlinks or resolve new paths without approval.
    if cwd and (".." in cwd.split("/") or cwd.startswith("-")):
        return None
    return ("shell", posixpath.normpath(cwd or "."), name, tuple(args.split()))


def signature(text):
    """Exclude volatile runtimes. Keep test identities, arguments and outcomes distinct."""
    return digest(
        re.sub(
            r"(?m)^(Ran \d+ tests? in )\d+(?:\.\d+)?s$", r"\g<1><elapsed>", comparison_output(text)
        )
    )


class History:
    def __init__(self, mode, journal):
        self.mode = mode
        self.journal = journal
        self.predicates = ()
        self.commands = {}
        self.sequences = {}
        self.last = {}
        self.passed = {}
        self.warning = ""
        self.stop = False
        self.cycle = None
        self.pending_gate = None

    def reset_gate(self, gate):
        self.last.pop(gate, None)
        self.sequences.pop(gate, None)
        self.passed.pop(gate, None)
        if self.pending_gate == gate or (self.cycle and self.cycle[0] == gate):
            self.clear()

    async def observe(self, ws, gate, tree, snapshot, failure, command):
        """A changed test or explicitly invoked script starts a new comparison."""
        previous = self.last.get(gate)
        changed = self.commands.get(gate) != command
        if previous and failure and not changed and previous[0] != tree:
            from kaos.harness.evolution_cases import test_path
            from kaos.harness.factory import TEST

            try:
                diff = await asyncio.to_thread(
                    ws._shadow, "diff", "--no-renames", "--name-only", "-z", previous[0], tree, "--"
                )
                script = test_path(command)
                changed = any(
                    TEST.search(path) or path == script for path in diff.stdout.split("\0") if path
                )
            except (OSError, UnicodeError, WorkspaceError, subprocess.SubprocessError):
                # Lack of evidence is never grounds to interrupt a turn.
                changed = True
        if changed:
            self.reset_gate(gate)
        self.commands[gate] = command
        self.record(gate, tree, snapshot, failure)

    def record(self, gate, tree, snapshot, failure):
        """A repeated observation at the same revision does not count as a repair."""
        result = signature(failure) if failure else None
        if self.stop and gate == self.pending_gate and self.last.get(gate) != (tree, result):
            self.clear()
        if self.last.get(gate) == (tree, result):
            return
        if gate in self.last and self.last[gate][0] == tree:
            # Different outcomes on an unchanged revision are not multiple repairs.
            self.reset_gate(gate)
        self.last[gate] = (tree, result)
        seq = self.sequences.setdefault(gate, deque(maxlen=6))
        if not result:
            self.passed[gate] = snapshot
            seq.clear()
            if self.cycle and self.cycle[0] == gate:
                self.clear()
            self.journal("repair_checkpoint", dict(gate=gate, snapshot=snapshot, tree=tree))
            return
        seq.append(result)
        if self.cycle and self.cycle[0] == gate:
            _, expected = self.cycle
            if result != expected[0]:
                self.clear()
            else:
                if self.warning and self.pending_gate == gate:
                    # A batch can contain multiple edits. Deliver the hint before escalating.
                    return
                self.cycle = (gate, expected[1:])
                if len(expected) == 1:
                    self.clear()
                    self.signal("stop", gate, tree, snapshot, result)
                return
        history = list(seq)
        for size, repeats in ((1, 3), (2, 2)):
            pattern = history[-size:]
            if len(set(pattern)) == size and history[-size * repeats :] == pattern * repeats:
                self.cycle = (gate, pattern)
                self.signal("warn", gate, tree, snapshot, result)
                break

    def clear(self):
        self.pending_gate = None
        self.warning = ""
        self.stop = False
        self.cycle = None

    def signal(self, action, gate, tree, snapshot, result):
        previous = self.passed.get(gate)
        self.journal(
            "repair_cycle",
            dict(
                action=action,
                mode=self.mode,
                gate=gate,
                tree=tree,
                snapshot=snapshot,
                previous=previous,
                diagnostic=result,
            ),
        )
        if self.mode != "guard":
            return
        self.pending_gate = gate
        self.stop = action == "stop"
        self.warning = (
            f"The {gate} check is repeating across edits. "
            + (
                "It passed on an earlier revision. Compare the changed behavior. "
                if previous
                else ""
            )
            + (
                "Stopped with changes unverified. Review the conflicting evidence."
                if self.stop
                else "Run one diagnostic that distinguishes the causes. Preserve existing tests. Explain the blocker if unresolved."
            )
        )
