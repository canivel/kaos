"""Desktop release approval, durable Git receipts and recovery. No agent or remote API."""

from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import threading
import time
from uuid import uuid4

from kaos.harness.actions_delivery import github, require, DeliveryError
from kaos.harness import release_target as target, deployment_setup, live_health
from kaos.harness.factory_review import _folder
from kaos.harness.workspace import _kaos_home


@contextmanager
def exclusive(path):
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise DeliveryError("Another release is in progress.") from None
        yield


class Releases:
    def __init__(self, desk, *, api=github, home=None):
        self.desk = desk
        self.api = api
        self.pending = {}
        self.setups = {}
        self.lock = threading.Lock()
        self._home = home

    @property
    def home(self):
        return self._home or _kaos_home() / (
            "releases-"
            + sha256(str(Path(self.desk.afs.db_path).resolve()).encode()).hexdigest()[:24]
        )

    @staticmethod
    def key(folder):
        return sha256(_folder(folder).encode()).hexdigest()

    def read(self, key):
        p = self.home / (key + ".json")
        return json.loads(p.read_text()) if p.is_file() else {}

    def save(self, key, data):
        p = self.home / (key + ".json")
        tmp = p.with_suffix("." + uuid4().hex)
        with tmp.open("x") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(p)
        if os.name != "nt":
            fd = os.open(self.home, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def allowed(self):
        return not self.desk.stopping and self.desk.prefs()["mode"] in ("auto", "ask")

    def command(self, folder, data):
        key = self.key(folder)
        op = data["action"]
        if op == "release_status":
            return self.read(key)
        require(self.allowed(), "Enable project edits before releasing.")
        if op == "release_scan":
            plan = deployment_setup.discover(
                data.get("repo"), data.get("source", ""), data.get("workflow", ""), api=self.api
            )
            token = uuid4().hex
            with self.lock:
                self.setups[key] = (token, time.monotonic() + 600, plan)
                self.pending.pop(key, None)
            return dict(
                plan=plan,
                token=token,
                preview=deployment_setup.template() if plan["create"] else "",
            )
        if op == "release_setup":
            require(data.get("approved") is True, "Review the proposed setup first.")
            with self.lock:
                token, expiry, plan = self.setups.get(key, (None, 0, None))
                require(
                    token and data.get("token") == token and time.monotonic() < expiry,
                    "Scan again before setup.",
                )
                del self.setups[key]
            self.home.mkdir(parents=True, mode=0o700, exist_ok=True)
            require(not self.home.is_symlink(), "Choose a private data directory.")
            with exclusive(self.home / "writing.lock"):
                for old in self.home.glob("*.json"):
                    prior = self.read(old.stem)
                    if prior["plan"]["repo_id"] == plan["repo_id"]:
                        require(
                            prior["phase"] in ("complete", "restored", "stopped"),
                            "Resolve the previous release first.",
                        )
                return deployment_setup.install(
                    plan, lambda: self.allowed() and self.key(folder) == key, api=self.api
                )
        if op == "release_check":
            plan = target.inspect(
                data.get("repo"), data.get("source"), data.get("workflow", "kaos.yml"), api=self.api
            )
            if config := live_health.configuration(data.get("health")):
                plan["health"] = config
            token = uuid4().hex
            with self.lock:
                self.pending[key] = (token, time.monotonic() + 600, plan)
            return dict(token=token, plan=plan)
        require(data.get("approved") is True, "Review the release first.")
        if op == "release_recover":
            return self.recover_one(key)
        require(op == "release_start", "Unknown release action")
        with self.lock:
            token, expires, plan = self.pending.get(key, (None, 0, None))
            require(
                token and token == data.get("token") and expires > time.monotonic(),
                "Review the current revision first.",
            )
            del self.pending[key]
        self.home.mkdir(parents=True, mode=0o700, exist_ok=True)
        require(not self.home.is_symlink(), "Choose a private data directory.")
        with exclusive(self.home / "writing.lock"):
            for old in self.home.glob("*.json"):
                prior = self.read(old.stem)
                if old.stem == key or prior["plan"]["repo_id"] == plan["repo_id"]:
                    require(
                        prior["phase"] in ("complete", "restored", "stopped"),
                        "Resolve the previous release first.",
                    )
            require(self.allowed() and self.key(folder) == key, "Project changed.")
            latest = target.inspect(plan["repo"], plan["source"], plan["workflow"], api=self.api)
            if "health" in plan:
                latest["health"] = plan["health"]
            require(plan == latest, "The release changed. Review it again.")
            state = dict(plan=plan, phase="running", message="Waiting for GitHub checks")

            def checkpoint(status):
                state["actions"] = status
                self.save(key, state)

            remote = target.client(plan, self.api, checkpoint)
            checkpoint(remote.status())

            def permitted():
                return self.allowed() and self.key(folder) == key

            try:
                if "health" in plan:
                    for stage in remote.stages:
                        self.observe(key, state, stage, plan["bases"][stage], "baseline", permitted)
                remote.start_tree(plan["tree"], plan["digest"], permitted)
                for stage in remote.stages:
                    state["message"] = "Checking " + stage
                    checkpoint(remote.status())
                    remote.promote(stage, permitted)
                    if "health" in plan:
                        self.observe(key, state, stage, remote.commit, "release", permitted)
                        remote.guard()
                require(permitted(), "Permission changed")
                state.update(
                    phase="complete",
                    message="All three live revisions verified"
                    if "health" in plan
                    else "All three Git branches verified. Live apps were not checked.",
                )
                checkpoint(remote.status())
            except Exception:
                self.restore(key, state, remote)
            return state

    def observe(self, key, state, stage, revision, phase, allowed):
        def save(receipt):
            state["message"] = f"Checking {stage} · {phase}"
            state.setdefault("health", {}).setdefault(stage, {})[phase] = receipt
            self.save(key, state)

        try:
            live_health.observe(state["plan"]["health"], stage, revision, phase, save, allowed)
        except DeliveryError as exc:
            state["failure"] = f"{stage} · {phase} · {exc}"
            raise

    def restore(self, key, state, remote):
        def persist(status):
            state["actions"] = status
            self.save(key, state)

        remote.checkpoint = persist
        state.update(phase="restoring", message="Checking and restoring affected branches")
        persist(remote.status())
        if not remote.rollback():
            state.update(
                phase="attention", message="Check these branches on GitHub before continuing."
            )
        elif remote.restored:
            state.update(
                phase="restored", message="Release stopped. Previous Git contents restored."
            )
            if "health" in state["plan"]:
                state["phase"] = "restoring"
                try:
                    for stage, revision in remote.restored.items():
                        self.observe(key, state, stage, revision, "rollback", self.allowed)
                    state.update(
                        phase="restored", message="Previous Git contents and live apps verified."
                    )
                except DeliveryError:
                    state.update(
                        phase="attention", message="Git restored. Live recovery is unconfirmed."
                    )
        else:
            state.update(phase="stopped", message="Release stopped before any environment changed.")
        persist(remote.status())
        return state

    def recover_one(self, key):
        with exclusive(self.home / "writing.lock"):
            state = self.read(key)
            require(
                state.get("phase") in ("running", "restoring", "attention"),
                "No unfinished release.",
            )
            data = state["actions"]
            remote = target.client(state["plan"], self.api)
            for field in ("ticket", "commit", "pending", "restored", "revert", "jobs", "digest"):
                setattr(remote, field, data[field])
            remote.run_id = data["run"]
            remote.confirmed = tuple(data["confirmed"])
            require(
                remote.pending == list(remote.stages[: len(remote.pending)]),
                "Unexpected release order.",
            )
            return self.restore(key, state, remote)

    def recover(self):
        if self.home.is_dir() and not self.home.is_symlink():
            for file in self.home.glob("*.json"):
                try:
                    if self.read(file.stem).get("phase") in ("running", "restoring", "attention"):
                        self.recover_one(file.stem)
                except (OSError, KeyError, ValueError, DeliveryError):
                    # Another running desktop owns the lock, or manual inspection is needed.
                    continue
