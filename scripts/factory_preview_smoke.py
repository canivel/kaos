"""Run the preview smoke test with a temporary Desk and the bundled cart fixture."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.ui.desk import Desk


def main():
    base = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["KAOS_HOME"] = str(Path(tmp) / "data")
        project = Path(tmp) / "Cart"
        shutil.copytree(base / "examples/cart-checks", project)
        afs = Kaos(str(Path(tmp) / "test.db"))
        desk = Desk(afs, {})
        desk.save_prefs(dict(onboarded=True, auto_update=False))
        desk._remember_folder(str(project))
        server, thread, url = start_server(desk)
        try:
            subprocess.run(
                ["node", str(base / "scripts/factory_preview_smoke.cjs"), url],
                check=True,
                timeout=90,
            )
        finally:
            if stop(desk, server, thread):
                afs.close()


if __name__ == "__main__":
    main()
