"""Exercise module discovery and approval in a disposable local desktop."""

import os
import subprocess
import tempfile
from pathlib import Path

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.ui.desk import Desk


def main():
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        root = base / "Atlas"
        root.mkdir()
        os.environ.update(KAOS_HOME=str(base / "home"), OPENAI_API_KEY="local")
        db = Kaos(str(base / "qa.db"))
        config = dict(
            models={
                "Local Qwen": dict(
                    provider="openai", model_id="local", endpoint="http://127.0.0.1:1/v1"
                )
            },
            router=dict(fallback_model="Local Qwen"),
        )
        desk = Desk(db, config)
        desk.save_prefs(
            dict(
                onboarded=True,
                auto_update=False,
                agent="native",
                mode="ask",
                learning="auto",
                model="Local Qwen",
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
            assert not list(root.iterdir()) and not desk.factory.history()
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
