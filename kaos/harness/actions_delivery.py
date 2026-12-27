"""Opt-in, private GitHub Actions delivery. A trusted host pins one repository,
workflow revision, previous release and artifact authorizer, outside project data.
Accept a verified site or an approved Git tree already on GitHub. No agent commands.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
import uuid
from pathlib import Path


class DeliveryError(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise DeliveryError(reason)


def github(endpoint, method="GET", data=None):
    # No project config, shell, arbitrary host, agent credentials or logged response bodies.
    env = {
        k: os.environ[k]
        for k in ("HOME", "PATH", "SYSTEMROOT", "APPDATA", "XDG_CONFIG_HOME")
        if k in os.environ
    }
    command = ["gh", "api", "--hostname", "github.com", "-X", method, endpoint]
    if data is not None:
        command += ["--input", "-"]
    result = subprocess.run(
        command,
        cwd=Path.home(),
        env=dict(env, GH_PROMPT_DISABLED="1"),
        input=json.dumps(data).encode() if data is not None else b"",
        timeout=20,
        capture_output=True,
    )
    require(result.returncode == 0, "GitHub request failed. Check the private run.")
    return json.loads(result.stdout) if result.stdout.strip() else {}


class PrivateActions:
    stages = ("dev", "staging", "prod")

    def __init__(
        self,
        repo,
        repo_id,
        main,
        base,
        authorize,
        *,
        api=github,
        workflow="kaos.yml",
        checkpoint=None,
        bases=None,
    ):
        require(
            re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*", repo)
            and type(repo_id) is int
            and all(re.fullmatch("[0-9a-f]{40}", x) for x in (main, base))
            and callable(authorize),
            "Invalid private target",
        )
        self.repo, self.repo_id, self.main, self.base = repo, repo_id, main, base
        require(
            re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*[.]ya?ml", workflow), "Invalid workflow name"
        )
        self.workflow = "actions/workflows/" + workflow
        self.path = ".github/workflows/" + workflow
        self.bases = bases if bases is not None else dict.fromkeys(self.stages, base)
        require(
            set(self.bases) == set(self.stages)
            and self.bases["prod"] == base
            and all(re.fullmatch("[0-9a-f]{40}", v) for v in self.bases.values()),
            "Invalid starting revisions",
        )
        self.checkpoint = checkpoint or (lambda _: None)
        self.pending = []
        self.restored = {}
        self.revert = None
        self.conflicts = []
        self.authorize, self.api = authorize, api
        self.ticket = uuid.uuid4().hex
        self.run_id = None
        self.commit = None
        self.confirmed = ()
        self.jobs = {}
        self.digest = None

    def call(self, path="", method="GET", data=None):
        return self.api(f"repos/{self.repo}" + ("/" + path if path else ""), method, data)

    def status(self):
        return dict(
            repo=self.repo,
            run=self.run_id,
            commit=self.commit,
            base=self.base,
            confirmed=list(self.confirmed),
            pending=list(self.pending),
            bases=self.bases.copy(),
            restored=self.restored.copy(),
            conflicts=list(self.conflicts),
            revert=self.revert,
            ticket=self.ticket,
            digest=self.digest,
            jobs=dict(self.jobs),
        )

    def identity(self):
        info = self.call()
        require(
            info["private"] is True
            and info["id"] == self.repo_id
            and info["full_name"] == self.repo
            and info["default_branch"] == "main"
            and not info["archived"],
            "Private target changed",
        )

    def guard(self):
        self.identity()
        refs = {b["name"]: b["commit"]["sha"] for b in self.call("branches?per_page=100")}
        # Long-lived repositories accumulate candidate refs. An environment
        # outside page one must still be checked by its exact branch name.
        for branch in ("main", *self.stages):
            if branch not in refs:
                refs[branch] = self.call("git/ref/heads/" + branch)["object"]["sha"]
        require(
            refs.get("main") == self.main
            and all(
                refs.get(s) == (self.commit if s in self.confirmed else self.bases[s])
                for s in self.stages
            ),
            "Workflow or deployment branches changed",
        )
        if self.commit:
            require(
                self.call("git/ref/heads/kaos/" + self.ticket)["object"]["sha"] == self.commit,
                "Candidate changed",
            )

    def start(self, body, run, permitted):
        require(
            self.commit is None
            and isinstance(body, bytes)
            and 0 < len(body) <= 512000
            and self.authorize(run, body) is True
            and permitted(),
            "Private delivery not authorized",
        )
        self.guard()
        self.digest = hashlib.sha256(body).hexdigest()
        tree = self.call("git/commits/" + self.base)["tree"]["sha"]
        new = self.call(
            "git/trees",
            "POST",
            dict(
                base_tree=tree,
                tree=[
                    dict(path="index.html", mode="100644", type="blob", content=body.decode("utf8"))
                ],
            ),
        )
        require(tree != new["sha"] and permitted(), "No authorized change")
        self.dispatch(new["sha"], permitted)

    def start_tree(self, tree, digest, permitted):
        """Reuse a GitHub tree already approved in the desktop review."""
        require(
            self.commit is None
            and re.fullmatch("[0-9a-f]{40}", tree)
            and re.fullmatch("[0-9a-f]{64}", digest)
            and self.authorize(tree, digest) is True
            and permitted(),
            "Release changed. Check the project again.",
        )
        self.guard()
        self.digest = digest
        self.dispatch(tree, permitted)

    def dispatch(self, tree, permitted):
        require(permitted(), "Permission changed")
        self.commit = self.call(
            "git/commits",
            "POST",
            dict(
                tree=tree,
                parents=list(dict.fromkeys([self.base, *self.bases.values()])),
                message="Kaos release " + self.digest[:12],
            ),
        )["sha"]
        self.call("git/refs", "POST", dict(ref="refs/heads/kaos/" + self.ticket, sha=self.commit))
        self.guard()
        require(permitted(), "Permission changed")
        self.call(
            self.workflow + "/dispatches",
            "POST",
            dict(
                ref="main",
                inputs=dict(
                    ticket=self.ticket, candidate=self.commit, base=self.base, digest=self.digest
                ),
            ),
        )
        self.wait("ci", permitted)

    def check_run(self, run):
        require(
            run["head_sha"] == self.main
            and run["head_branch"] == "main"
            and run["event"] == "workflow_dispatch"
            and run["run_attempt"] == 1
            and run["display_title"] == "Kaos delivery " + self.ticket
            and run["path"] == self.path
            and run["repository"]["id"] == self.repo_id,
            "Unexpected workflow identity",
        )
        require(
            run["conclusion"] in (None, "success"),
            "GitHub Actions stopped. Inspect the failed job.",
        )

    def wait(self, stage, permitted, *, done=False):
        deadline = time.monotonic() + 165
        while time.monotonic() < deadline:
            require(permitted(), "Release permission changed")
            if not self.run_id:
                items = self.call(self.workflow + "/runs?event=workflow_dispatch&per_page=20")[
                    "workflow_runs"
                ]
                matches = [r for r in items if r["display_title"] == "Kaos delivery " + self.ticket]
                if not matches:
                    time.sleep(3)
                    continue
                require(len(matches) == 1, "Ambiguous workflow")
                self.run_id = matches[0]["id"]
            route = f"actions/runs/{self.run_id}"
            run = self.call(route)
            self.check_run(run)
            jobs = self.call(route + "/jobs")["jobs"]
            by_name = {j["name"]: j for j in jobs}
            order = ("ci", *self.stages)
            require(
                len(jobs) == len(by_name) and set(by_name) <= set(order), "Unexpected GitHub job"
            )
            self.jobs = {j["name"]: j["conclusion"] or j["status"] for j in jobs}
            self.checkpoint(self.status())
            require(all(j["conclusion"] in (None, "success") for j in jobs), "GitHub job failed")
            job = by_name.get(stage)
            if job and all(self.jobs.get(k) == "success" for k in order[: order.index(stage)]):
                if done or stage == "ci":
                    if job["conclusion"] == "success" and (
                        stage != "prod" or run["conclusion"] == "success"
                    ):
                        return
                elif job["status"] == "in_progress" and any(
                    step["name"] == "Verify candidate" and step["conclusion"] == "success"
                    for step in job["steps"]
                ):
                    return
            require(run["status"] != "completed", "Workflow ended before promotion")
            time.sleep(3)
        raise DeliveryError("Timed out waiting for GitHub Actions")

    def promote(self, stage, permitted):
        require(
            self.commit and self.run_id and self.stages[len(self.confirmed) :][:1] == (stage,),
            "Out-of-order promotion",
        )
        self.wait(stage, permitted)
        # A runner can wait in the queue for minutes. Check the actual refs
        # after verification and immediately before recording write intent.
        self.guard()
        require(permitted(), "Release permission changed")
        ref = "heads/" + stage
        self.pending.append(stage)
        # Persist intent before a write whose response can be lost.
        self.checkpoint(self.status())
        updated = self.call("git/refs/" + ref, "PATCH", dict(sha=self.commit, force=False))
        require(updated["object"]["sha"] == self.commit, "Promotion failed")
        self.confirmed += (stage,)
        self.checkpoint(self.status())
        self.wait(stage, permitted, done=True)
        self.guard()

    def rollback(self):
        """Restore only stages written by this release, in reverse order.

        Append a commit with the original tree. Never reset a ref or write over
        an unrelated head. A lost response is reconciled by rereading GitHub.
        """
        self.conflicts = []
        for stage in reversed(self.pending):
            if stage in self.restored:
                continue
            try:
                self.identity()

                def read_head():
                    return self.call("git/ref/heads/" + stage)["object"]["sha"]

                current = read_head()
                if current == self.bases[stage]:
                    continue
                require(
                    self.commit and current in (self.commit, self.revert),
                    "Another release owns the branch",
                )
                previous = self.call("git/commits/" + self.bases[stage])["tree"]["sha"]
                if not self.revert:
                    self.revert = self.call(
                        "git/commits",
                        "POST",
                        dict(
                            tree=previous,
                            parents=[self.commit],
                            message="Kaos rollback " + self.ticket,
                        ),
                    )["sha"]
                    self.checkpoint(self.status())
                revert = self.call("git/commits/" + self.revert)
                require(
                    revert["tree"]["sha"] == previous
                    and [p["sha"] for p in revert["parents"]] == [self.commit],
                    "Rollback changed",
                )
                if current == self.commit:
                    require(read_head() == self.commit, "Branch changed")
                    try:
                        self.call(
                            "git/refs/heads/" + stage, "PATCH", dict(sha=self.revert, force=False)
                        )
                    except Exception:
                        # A timeout need not mean GitHub rejected the update.
                        if read_head() != self.revert:
                            raise
                require(read_head() == self.revert, "Rollback unconfirmed")
                self.restored[stage] = self.revert
            except Exception:
                self.conflicts.append(stage)
            self.checkpoint(self.status())
        return not self.conflicts
