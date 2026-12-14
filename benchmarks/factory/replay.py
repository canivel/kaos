"""Measure recurrence detection on branches with no generated tests."""

import asyncio
import json
import os
from pathlib import Path
import sys
import shutil

from kaos import Kaos
from kaos.harness import checks, regression
from kaos.harness.session import Backend, Permissions, Session
from kaos.harness.workspace import Workspace
from run import CASES, VERIFY


async def main(case):
    home = Path(os.environ["KAOS_HOME"])
    db = Kaos(str(home / "state.db"))
    root = home.parent / "repo"
    result = {}
    with Workspace(root, strict=True, network=False) as source:
        # Work in disposable snapshots. Use the exact project that owns the
        # proof so recovery reads the accepted snapshot, never the current test.
        original = source.snapshot("benchmark accepted")
        fields = CASES[case]
        for index in (None, 0, 1):
            name = fields[index][0] if index is not None else "clean"
            copy = source.worktree(f"replay-{name}", original)
            try:
                for test in copy.root.glob("test_*.py"):
                    if test.name != "test_smoke.py":
                        test.unlink()
                if index is not None:
                    fun, params, expr, *_ = fields[index]
                    copy.write_text(f"{fun}.py", f"def {fun}({params}):\n    return {expr}\n")
                session = Session(
                    db,
                    copy,
                    Backend(),
                    permissions=Permissions("auto"),
                    config={"harness": {"verify": VERIFY}},
                )
                shutil.copytree(source._shadow_dir, copy._shadow_dir, dirs_exist_ok=True)
                paths = [f"{f[0]}.py" for f in fields]
                report = checks.scan(session, paths)
                await regression.replay(session, paths, report)
                result[name] = dict(
                    checked=report["checked"],
                    hits=len(report["hits"]),
                    errors=report["problems"] if not report["hits"] else [],
                )
            finally:
                copy.close()
                source.remove_worktree(copy)
    db.close()
    print(json.dumps(result))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
