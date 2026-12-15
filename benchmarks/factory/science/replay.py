"""Replay verified worker patches against the installed Factory without model calls.

Use only locally generated benchmark records. Reconstruct owner commands, file
names, inputs and dependency edges from the fixtures, never from saved runs.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import cases
from run import VERIFY, fixture, variant

from kaos import Kaos
from kaos.harness.factory import Factory
from kaos.harness.session import Backend


class Replay(Backend):
    def __init__(self, patch):
        self.patch = patch

    async def start(self, session):
        self.workspace = session.workspace

    async def prompt(self, text):
        if self.patch:
            self.workspace.apply_patch(self.patch)
            self.patch = None
        return "end_turn"


async def replay(folder, trial):
    name, seed, arm = trial["family"], trial["seed"], trial["arm"]
    if seed == 131:
        from fresh import fresh

        case = next(c for c in fresh() if c.name == name)
    else:
        case = variant(next(c for c in cases(seed) if c.name == name), seed)
    if arm not in ("general", "science/0", "science/1", "science/2"):
        raise ValueError("Unknown benchmark arm")
    path = folder / f"{name}-{seed}-{arm.replace('/', '')}" / "result.json"
    original = json.loads(path.read_text())
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        os.environ["KAOS_HOME"] = str(base / "home")
        root = base / "project"
        check = fixture(root, case)
        jobs = []
        for i, part in enumerate(case.parts):
            job = dict(
                model=str(i), task=f"Edit only {part.path}. {part.spec}", after=[i] if i else []
            )
            if arm != "general":
                job.update(role=part.role, procedure=arm, outputs=[part.path])
            jobs.append(job)
        db = Kaos(str(base / "db"))
        try:
            service = Factory(
                db, lambda model: Replay(original["workers"][int(model)]["checkpoint"])
            )
            run = service.start(
                str(root), "Replay the accepted components.", jobs, VERIFY, "off", acceptance=check
            )
            await service.wait(run["id"])
            if (
                run["state"] != "review"
                or run["patch"] != original["patch"]
                or not run["gates"]
                or not all(g["passed"] for g in run["gates"])
            ):
                raise ValueError(f"Replay failed for {path.parent.name} {run['error']}")
            if arm != "general" and not all(w["artifacts"]["digest"] for w in run["workers"]):
                raise ValueError("Missing handoff evidence")
            print(path.parent.name, "verified", flush=True)
        finally:
            db.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    opts = parser.parse_args()
    for row in (opts.folder / "rows.jsonl").read_text().splitlines():
        trial = json.loads(row)
        if trial["passed"]:
            await replay(opts.folder, trial)


if __name__ == "__main__":
    asyncio.run(main())
