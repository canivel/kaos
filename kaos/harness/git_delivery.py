"""Host-owned Git delivery. Local only unless a trusted host binds a private publisher.

A trusted desktop host supplies an explicit snapshot, permitted source paths,
a builder and browser probes. Neither the model nor the repository supplies
commands, credentials, branch names, hooks, deploy targets or a working tree.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import subprocess
import threading


def digest(body):
    return hashlib.sha256(body).hexdigest()


class GitRehearsal:
    """One reviewed change, one private repository and one immutable artifact."""

    stages = ("dev", "staging", "prod")

    def __init__(self, folder, repo, snapshot, allowed, build, probe, *, revision):
        self.folder = Path(folder).resolve()
        self.repo = Path(repo).resolve()
        if (
            self.repo.is_relative_to(self.folder)
            or not allowed
            or not revision
            or not set(allowed) < set(snapshot)
            or len(snapshot) > 256
            or any(
                not re.fullmatch(r"[\w-][\w.-]*(?:/[\w-][\w.-]*)*", key)
                or not isinstance(body, bytes)
                for key, body in snapshot.items()
            )
        ):
            raise ValueError("Choose a private snapshot with separate owner checks.")
        self.repo.mkdir(mode=0o700)
        self.allowed = frozenset(allowed)
        self.snapshot = dict(snapshot)
        self.build = build
        self.probe = probe
        self.revision = revision
        self.lock = threading.RLock()
        self.publisher = None
        self.run_id = None
        self.phase = "waiting"
        self.history = []
        self.payloads = {}
        self._git("init", "--bare", "--template=", "--initial-branch=prod", ".")
        self._git("read-tree", "--empty")
        for name, body in self.snapshot.items():
            blob = self._git("hash-object", "-w", "--stdin", data=body)
            self._git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")
        tree = self._git("write-tree")
        self.base = self._git("commit-tree", tree, "-m", "Original project")
        for stage in self.stages:
            self._git("update-ref", "refs/heads/" + stage, self.base, "")
        self.candidate = None
        self._record("ready", "Original release", self.base)

    def _git(self, *args, data=b"", binary=False):
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
            GIT_ALLOW_PROTOCOL="",
            GIT_AUTHOR_NAME="Kaos",
            GIT_COMMITTER_NAME="Kaos",
            GIT_AUTHOR_EMAIL="kaos@localhost",
            GIT_COMMITTER_EMAIL="kaos@localhost",
        )
        result = subprocess.run(
            ["git", "-c", "core.hooksPath=" + os.devnull, *args],
            cwd=self.repo,
            env=env,
            input=data,
            capture_output=True,
            check=True,
            timeout=10,
        )
        return result.stdout if binary else result.stdout.decode().strip()

    def _record(self, phase, label, commit=None):
        with self.lock:
            self.phase = phase
            self.history.append(dict(phase=phase, label=label, commit=commit))

    def _ref(self, stage):
        if stage not in self.stages:
            raise ValueError("Unknown environment")
        return self._git("rev-parse", "--verify", "refs/heads/" + stage)

    def status(self, rid):
        with self.lock:
            if rid != self.run_id or not rid:
                return None
            return dict(
                actions=self.publisher.status() if self.publisher else None,
                phase=self.phase,
                base=self.base,
                candidate=self.candidate,
                artifact=self.payloads.get(self.candidate, ("",))[0],
                refs={k: self._ref(k) for k in self.stages},
                history=list(self.history),
            )

    def seed(self, body):
        if type(body) is not bytes or self.payloads or self.run_id:
            raise ValueError("Invalid original release.")
        self.payloads[self.base] = (digest(body), body)

    def serve(self, stage):
        with self.lock:
            head = self._ref(stage)
            key, body = self.payloads[head]
            if digest(body) != key:
                raise ValueError("Artifact changed.")
            return key, body

    def _claim(self, run):
        if (
            Path(run["cwd"]).resolve() != self.folder
            or self.run_id
            or not run["id"]
            or not self.payloads
        ):
            return False
        self.run_id = run["id"]
        return True

    def _review(self, run):
        impact = run.get("impact") or {}
        opinion = impact.get("assessment") or {}
        if (
            run.get("state") != "review"
            or run.get("exit") != 0
            or run.get("write_attempted")
            or not run.get("patch")
            or len(run["patch"]) > 100000
            or not run.get("files")
            or not set(run["files"]) <= self.allowed
            or run.get("issue")
            or run.get("error")
            or run.get("mode") == "off"
            or run.get("disputed_examples")
            or run.get("pending_inputs")
            or run.get("result", {}).get("skipped")
            or run.get("report", {}).get("problems", True)
            or any(e.get("status") != "passed" for e in run.get("example_results", []))
            or not run.get("acceptance")
            or run["acceptance"] == run.get("verify")
            or not any(
                g["worker"] == 0
                and g["passed"] is True
                and g["exit"] == 0
                and not re.search(r"\b[1-9]\d* skipped\b", g.get("output", ""), re.I)
                for g in run.get("gates", [])
            )
            or opinion.get("correct") != "yes"
        ):
            raise ValueError("Review or verification incomplete.")
        # A model opinion cannot authorize publication or project writes.
        self._record("review", "Tests passed · business review recorded", self.base)

    def _commit(self, run):
        self._git("read-tree", self.base)
        self._git("apply", "--cached", "--whitespace=nowarn", "-", data=run["patch"].encode())
        tree = self._git("write-tree")
        names = self._git(
            "diff-tree", "--no-commit-id", "--no-renames", "-r", "--name-only", self.base, tree
        ).splitlines()
        if sorted(names) != sorted(run["files"]):
            raise ValueError("Unexpected change.")
        entries = self._git("ls-tree", "-r", tree).splitlines()
        if len(entries) != len(self.snapshot) or any(
            not r.startswith("100644 blob ") for r in entries
        ):
            raise ValueError("Only ordinary file edits are allowed.")
        head = self._git("commit-tree", tree, "-p", self.base, "-m", "Verified Factory change")
        self._git("update-ref", "refs/heads/kaos/candidate", head, "")
        return head

    def _move(self, index):
        stage = self.stages[index]
        # Verify every branch in the same ref transaction. No force pushes.
        with self.lock:
            ops = [f"verify refs/heads/kaos/candidate {self.candidate}"]
            for pos, key in enumerate(self.stages):
                if pos == index:
                    ops.append(f"update refs/heads/{key} {self.candidate} {self.base}")
                else:
                    ops.append(
                        f"verify refs/heads/{key} {self.candidate if pos < index else self.base}"
                    )
            self._git("update-ref", "--stdin", data=("\n".join(ops) + "\n").encode())
            self._record(stage, f"Checking {stage} in the browser", self.candidate)

    def deliver(self, run, permitted):
        with self.lock:
            if not self._claim(run):
                return
        try:
            self._review(run)
            if not permitted():
                raise ValueError("Project settings changed.")
            self.candidate = self._commit(run)
            self._record("ci", "Running independent checks", self.candidate)
            files = {
                k: self._git("show", self.candidate + ":" + k, binary=True) for k in self.snapshot
            }
            body, proof = self.build(files, run)
            if type(body) is not bytes or not body or not proof:
                raise ValueError("Missing artifact or CI evidence.")
            key = digest(body)
            self.payloads[self.candidate] = (key, body)
            self._record("passed", proof, self.candidate)
            if self.publisher:
                opinion = run["impact"]["assessment"]
                if opinion.get("risk") != "low" or opinion.get("effect") != "none":
                    raise ValueError("Business approval required.")
                self.publisher.start(body, run, permitted)
            for index, stage in enumerate(self.stages):
                if self.publisher:
                    self.publisher.wait(stage, permitted)
                if not permitted() or digest(self.payloads[self.candidate][1]) != key:
                    raise ValueError("Release changed.")
                self._move(index)
                try:
                    if (
                        self.probe(stage, key) is not True
                        or self.serve(stage)[0] != key
                        or self._ref(stage) != self.candidate
                        or not permitted()
                    ):
                        raise ValueError("Browser verification failed.")
                    if self.publisher:
                        self.publisher.promote(stage, permitted)
                except Exception:
                    self._git("update-ref", "refs/heads/" + stage, self.base, self.candidate)
                    self._record("rollback", f"Restored {stage}", self.base)
                    raise
                self._record("checked", f"{stage} passed", self.candidate)
            self._record("complete", "All environments verified", self.candidate)
        except Exception:
            message = "Stopped · inspect the last check"
            if self.publisher and self.publisher.pending:
                self._record("reverting", "Checking GitHub branches", self.candidate)
                safe = self.publisher.rollback()
                for stage in reversed(self.stages):
                    if self._ref(stage) == self.candidate:
                        self._git("update-ref", "refs/heads/" + stage, self.base, self.candidate)
                if not safe:
                    message = "Check GitHub. Could not confirm rollback of " + ", ".join(
                        self.publisher.conflicts
                    )
                elif self.publisher.restored:
                    message = "Stopped. Restored the previous release on " + ", ".join(
                        self.publisher.restored
                    )
                else:
                    message = "Stopped. No environment changed."
            self._record("blocked", message, self.candidate)
