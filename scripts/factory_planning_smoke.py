"""Exercise model-directed assignments and edits in a disposable local desktop."""

import os
import subprocess
import tempfile
from pathlib import Path

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.ui.desk import Desk


def main():
    import json

    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    choices = [
        [("Refund totals", "Correct the refund rounding in the existing calculation.", "totals.py", [])],
        [
            ("Import", "Parse and validate an offline survey.", "import.py", []),
            ("Map", "Draw the observation pins.", "map.py", []),
            ("Sync", "Connect the importer to the map.", "sync.py", [1, 2]),
        ],
        [(f"Format {i}", f"Export format {i}.", f"fmt{i}.py", []) for i in range(6)],
    ]
    router = ScriptedRouter([
        reply(json.dumps({"units": [
            dict(name=name, brief=task, files=[path], after=after,
                 examples=[dict(file=path, call="total", args=[[1.005, 1.005]], expect=2.02)]
                 if path == "totals.py" else [])
            for name, task, path, after in team
        ]})) for team in choices
    ])
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        root = base / "Atlas"
        root.mkdir()
        code = "def total(values): return sum(values)\n"
        (root / "totals.py").write_text(code)
        os.environ.update(KAOS_HOME=str(base / "home"), OPENAI_API_KEY="local")
        db = Kaos(str(base / "qa.db"))
        config = dict(
            models={
                "Scripted planner": dict(
                    provider="openai", model_id="local", endpoint="http://127.0.0.1:1/v1"
                )
            },
            router=dict(fallback_model="Scripted planner"),
        )
        desk = Desk(db, config)
        desk.factory.backend = lambda _: NativeBackend(router, model="local")
        desk.save_prefs(
            dict(
                onboarded=True,
                auto_update=False,
                agent="native",
                mode="ask",
                learning="auto",
                model="Scripted planner",
            )
        )
        desk._remember_folder(str(root))
        server, thread, url = start_server(desk)
        try:
            subprocess.run(
                ["node", Path(__file__).with_suffix(".cjs"), url + "#tab=factory"],
                check=True,
                timeout=120,
            )
            assert not router.replies
            assert list(root.iterdir()) == [root / "totals.py"] and not desk.factory.history()
            assert (root / "totals.py").read_text() == code
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
