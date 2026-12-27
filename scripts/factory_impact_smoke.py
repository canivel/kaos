"""Exercise a complete Simple build and business review in a disposable desktop."""

from pathlib import Path
import json
import os
import subprocess
import tempfile
from unittest.mock import AsyncMock

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.ui.desk import Desk
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply


def main():
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        os.environ["KAOS_HOME"] = str(base / "home")
        root = base / "Palette studio"
        root.mkdir()
        (root / "label.py").write_text("def label(text): return text\n")
        (root / "smoke.py").write_text('from label import label\nassert label("Sky")=="Sky"\n')
        (root / "acceptance.py").write_text(
            'from label import label\nassert label(" Sky ")=="Sky"\n'
        )
        cfg = dict(
            models={"m": dict(provider="openai", model_id="m", endpoint="http://127.0.0.1:1/v1")},
            router=dict(fallback_model="m"),
        )
        db = Kaos(str(base / "db"))
        desk = Desk(db, cfg)
        desk.save_prefs(
            dict(
                onboarded=True,
                auto_update=False,
                agent="native",
                mode="auto",
                learning="review",
                model="m",
            )
        )
        desk._remember_folder(str(root))
        desk.factory.plan = AsyncMock(
            return_value=dict(assignments=[dict(task="Trim display labels in label.py")])
        )
        answer = dict(
            correct="yes",
            risk="low",
            effect="none",
            goal="Improve readability",
            kpi="Labels with extra spaces (%)",
            reason="This change only removes outer spaces from a preview label.",
            check="Verify a preview with an indented label.",
        )
        router = ScriptedRouter([reply(json.dumps(answer))])
        router.models = {"m": object()}
        worker = Editor({"label.py": "def label(text): return text.strip()\n"})
        worker.router = router
        desk.factory.backend = lambda _: worker
        server, thread, url = start_server(desk)
        try:
            subprocess.run(
                ["node", Path(__file__).with_suffix(".cjs"), url + "#tab=factory"],
                check=True,
                timeout=75,
            )
            assert desk.factory.current["state"] == "applied"
            assert "strip" in (root / "label.py").read_text()
            assert len(router.seen) == 1
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
