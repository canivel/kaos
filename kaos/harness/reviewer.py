"""Turn-local observations. No model-written facts and no changes to authorization."""

from collections import OrderedDict
from hashlib import sha256
import asyncio
import subprocess
import json
from kaos.harness.workspace import WorkspaceError
import re

from kaos.harness.permissions import is_readonly_command
from kaos.harness.review_context import PATH

CORE = frozenset(("read_file", "glob", "grep", "git_status", "git_diff", "bash"))
OPTIONAL = frozenset(("diagnostics", "bash_output"))
PROMPT = (
    "Recent inspections repeated previous evidence. Report findings if ready, "
    "or inspect the missing evidence."
)


def menu(tools, requested):
    """Intersect existing definitions only. The dispatcher still applies plan permissions."""
    names = CORE | {n for n in OPTIONAL if re.search(r"\b" + n + r"\b", requested)}
    return [t for t in tools if t["function"]["name"] in names]


def digest(text):
    return sha256(text.encode(errors="surrogatepass")).hexdigest()


def numbered(text):
    for line in text.split("\n"):
        match = re.fullmatch(r" *(\d{1,12})\t(.*)", line)
        if match:
            yield int(match[1]), match[2]


class ReadProgress:
    """Track returned evidence, separately for each reviewer and each file revision."""

    def __init__(self):
        self.seen = OrderedDict()
        self.repeat = 0
        self.novel = False
        self.count = 0

    def remember(self, key, value):
        fingerprint = digest(value)
        self.novel |= self.seen.pop(key, None) != fingerprint
        self.seen[key] = fingerprint
        if len(self.seen) > 4096:
            self.seen.popitem(last=False)

    def add(self, ws, tc, ok, body):
        self.count += 1
        args = tc.input
        name = tc.name
        if not ok or not isinstance(args, dict) or name not in CORE or not body:
            self.novel = True
            return
        if name == "read_file":
            try:
                path = args["path"]
                st = ws.resolve(path).stat()
                revision = (
                    digest(path),
                    st.st_dev,
                    st.st_ino,
                    st.st_size,
                    st.st_mtime_ns,
                    st.st_ctime_ns,
                )
            except (WorkspaceError, KeyError, TypeError, OSError, ValueError, RuntimeError):
                self.novel = True
                return
            count = 0
            for number, line in numbered(body):
                self.remember((revision, number), line)
                count += 1
            if count:
                return
        if name == "bash":
            command = args.get("command")
            if (
                not isinstance(command, str)
                or not is_readonly_command(command)
                or args.get("background")
                or re.search(
                    r"\[(?:exit code -?\d+|command timed out|interrupted|.*chars elided.*)\]", body
                )
            ):
                self.novel = True
                return
        self.remember((name, digest(json.dumps(args, sort_keys=True))), body)

    def finish(self, size):
        # Count decisions, never individual calls in one parallel batch.
        self.repeat = 0 if self.novel or self.count != size or not size else self.repeat + 1
        self.count = 0
        self.novel = False
        return self.repeat == 2


class Ledger:
    """Opaque host check references, plus indexes of observed paths. No shell text."""

    def __init__(self):
        self._lock = asyncio.Lock()
        self.checks = OrderedDict()
        self.paths = OrderedDict()
        self.current = None
        self.changed = set()

    def revision(self, ws, initial, current):
        if current == self.current:
            return
        self.current = current
        self.changed.clear()
        if initial and initial[0] != current[0]:
            try:
                diff = ws._shadow(
                    "diff",
                    "--no-ext-diff",
                    "--no-renames",
                    "--name-only",
                    "-z",
                    initial[0],
                    current[0],
                )
            except (WorkspaceError, OSError, ValueError, subprocess.SubprocessError):
                return
            if not diff.returncode:
                self.changed = set(diff.stdout.split("\0")) & self.paths.keys()

    def record(self, tc, body):
        if tc.name not in {"read_file", "write_file", "edit_file"} or not isinstance(
            tc.input, dict
        ):
            return
        path = tc.input.get("path")
        if not isinstance(path, str) or len(path) > 120 or not PATH.fullmatch(path):
            return
        lines = [n for n, _ in numbered(body)] if tc.name == "read_file" else []
        self.paths.pop(path, None)
        self.paths[path] = (self.current, f"{lines[0]}-{lines[-1]}" if lines else "")
        if len(self.paths) > 32:
            self.paths.popitem(last=False)

    def check(self, command, expected, stamp, code, issue):
        key = digest(json.dumps([command, expected]))
        if code is None:
            status = "incomplete"
        elif issue:
            status = "unresolved"
        elif expected:
            status = "reproduced"
        else:
            status = "passed"
        old = self.checks.get(key)
        if old and old[2] == "unresolved" and code is None:
            return
        self.checks.pop(key, None)
        self.checks[key] = (stamp, code, status)
        if len(self.checks) > 16:
            victim = next(
                (k for k, v in self.checks.items() if v[2] != "unresolved"), next(iter(self.checks))
            )
            del self.checks[victim]

    async def handoff(self, child):
        from kaos.harness.incremental import stamp

        if not self.checks or not self.current:
            return ""
        try:
            async with self._lock:
                current = await asyncio.to_thread(stamp, child.workspace)
        except (WorkspaceError, OSError, ValueError, subprocess.SubprocessError):
            return ""
        return self.render(current, handoff=True)

    def render(self, current, *, handoff=False):
        if not current or current != self.current:
            return ""
        facts = []
        ordered = sorted(reversed(self.checks.items()), key=lambda row: row[1][2] != "unresolved")
        for key, (stamp, code, status) in ordered:
            if stamp != current and status != "unresolved":
                continue
            label = "prior" if stamp != current else "here"
            facts.append(f"{key[:12]} {label} {status} exit={code}")
        if not handoff:
            for path, (stamp, lines) in reversed(self.paths.items()):
                tags = []
                if path in self.changed:
                    tags.append("changed")
                if lines and stamp == current:
                    tags.append("read " + lines)
                if tags:
                    facts.append(path + " " + " ".join(tags))
        if not facts:
            return ""
        return "\nHost observations for this checkout only. No approval implied. " + json.dumps(
            facts[:6]
        )
