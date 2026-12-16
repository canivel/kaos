"""Exercise the locally generated service in the actual Kaos preview sandbox."""

import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from kaos.harness.factory_preview import _launch_server


def journey(root):
    with tempfile.TemporaryDirectory() as tmp:
        assets = {
            name: (root / name).read_bytes() for name in ("ledger.py", "metrics.py", "kaos_web.py")
        }
        info = dict(runtime="python-web", server="kaos_web.py")
        child, port = _launch_server(tmp, info, assets)
        try:
            subprocess.run(
                [
                    "node",
                    Path(__file__).with_suffix(".cjs"),
                    f"http://127.0.0.1:{port}/",
                    root.parent / "dashboard.png",
                ],
                check=True,
                timeout=40,
                env={k: os.environ[k] for k in ("HOME", "PATH", "NODE_PATH") if k in os.environ},
            )
        finally:
            child.terminate()
            child.wait(timeout=5)
        with sqlite3.connect((Path(tmp) / "demo.db").as_uri() + "?mode=ro", uri=True) as db:
            assert db.execute("select team,event,cents from events order by event").fetchall() == [
                ("Atlas", "id1", 9),
                ("Atlas", "id2", 3),
            ]
        print("Dashboard, retry, reload, workspace separation and persisted rows verified")


if __name__ == "__main__":
    journey(Path(sys.argv[1]))
