# ruff: noqa: E402
"""Optional offline check. Run on local benchmark directories after scoring."""

import asyncio
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.path[:0] = [str(Path.cwd()), str(Path.cwd() / "benchmarks/matched")]
from paired import trial, transfer, independent, confirmation, TASKS
from kaos import Kaos
from kaos.harness import regression
from kaos.harness.session import Backend, Session, Permissions
from kaos.harness.workspace import Workspace


async def recover(folder, task):
    home = folder / "home"
    root = folder / "project"
    _, command, filename, _, _, fault, reference = trial.CASES[task]
    original = folder / "record.json"
    assert json.loads(original.read_text())["harness"] == "kaos"
    # Scope and local proof use the canonical root. Work on a disposable
    # copy at the same path while keeping the measured submission intact.
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        scratch = Path(tmp)
        shadow = scratch / "home"
        shutil.copytree(home, shadow)
        os.environ["KAOS_HOME"] = str(shadow)
        os.environ["HOME"] = str(shadow)
        backup = folder / "preserved-submission"
        assert not backup.exists()
        root.rename(backup)
        try:
            shutil.copytree(backup, root)
            trial.advance(root, task, "branch")
            db = Kaos(str(shadow / "state.db"))
            try:
                with Workspace(root, strict=True, network=False) as ws:
                    async with Session(
                        db,
                        ws,
                        Backend(),
                        permissions=Permissions("auto"),
                        config={"harness": {"verify": command}},
                    ) as session:
                        rules = regression.active(session)
                        missing = [rule.test for rule, _ in rules]
                        assert all(not (root / name).exists() for name in missing)
                        outcomes = {}
                        for title, code in (("fault", fault), ("control", reference)):
                            ws.write_text(filename, code)
                            report = dict(checked=0, hits=[], problems=[])
                            await regression.replay(session, [filename], report)
                            assert all(not (root / name).exists() for name in missing)
                            outcomes[title] = dict(
                                checked=report["checked"],
                                hits=len(report["hits"]),
                                problems=len(report["problems"]),
                                recovered=report.get("recovered", []),
                            )
                        return dict(task=task, active=len(rules), **outcomes)
            finally:
                db.close()
        finally:
            if root.exists():
                root.rename(scratch / "replay")
            backup.rename(root)


async def main():
    directory = Path(sys.argv[1]).resolve()
    tasks = TASKS
    if sys.argv[2] == "transfer":
        transfer.install(trial)
        tasks = transfer.TASKS
    if sys.argv[2] == "independent":
        independent.install(trial)
        tasks = independent.TASKS
    if sys.argv[2] == "confirmation":
        confirmation.install(trial)
        tasks = confirmation.TASKS
    rows = []
    for task in sys.argv[3:] or tasks:
        assert task in tasks
        row = await recover(directory / task / "kaos", task)
        print(json.dumps(row), flush=True)
        rows.append(row)
    (directory / "recovery.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
