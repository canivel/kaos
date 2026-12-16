"""Exercise the two Desk layouts with disposable data and a scripted model."""

import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.harness.session import NativeBackend
from kaos.ui.desk import Desk
from tests.test_harness_session import ScriptedRouter, reply


def exercise(tmp, simple):
    with patch.dict(os.environ, HOME=str(tmp), USERPROFILE=str(tmp), KAOS_HOME=str(tmp/"home")):
        root = tmp / "Project"
        root.mkdir()
        db = Kaos(str(tmp / "session.db"))
        desk = Desk(db, {})
        router = ScriptedRouter([
            reply("Open the chart.\n\n```python\nchart.show()\n```"),
            reply("New chart."), reply("Chart details."),
        ])
        desk.backend_factory = lambda agent: NativeBackend(router)
        desk.save_prefs(dict(onboarded=True, auto_update=False, agent="native",
                             mode="readonly", learning="off", simple=simple))
        desk._remember_folder(str(root))
        server, thread, url = start_server(desk)
        try:
            subprocess.run(
                ["node", str(Path(__file__).with_suffix(".cjs")), url, str(int(simple))],
                check=True, timeout=80,
            )
            assert len(router.seen) == 3
            blocks = router.seen[0][-1]["content"]
            assert "vault-illustration" in blocks[0]["text"]
            assert blocks[1]["image_url"]["url"].startswith("data:image/png;base64,")
            assert "vault-illustration" not in str(router.seen[1:])
            assert not (root / "chart.png").exists()
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    for simple in (True, False):
        with tempfile.TemporaryDirectory() as directory:
            exercise(Path(directory), simple)
