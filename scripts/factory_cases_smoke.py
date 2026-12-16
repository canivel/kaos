"""Exercise preflight case suggestions and a real boundary test in a disposable local desktop."""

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
        root = base / "Parcel pricing"
        root.mkdir()
        from tests.test_factory import Editor

        (root / "pricing.py").write_text("def total(n): return n * 3\n")
        (root / "smoke.py").write_text("import pricing\nassert pricing.total(12) == 36\n")
        (root / "acceptance.py").write_text(
            "from pricing import total\n"
            "assert total(0) == total(1) == total(3) == 9\n"
            "assert total(4) == 12\n"
            "print('Checked 0, 1, 3 and 4 parcels')\n"
        )
        editor = Editor({"pricing.py": "def total(n): return max(9, n * 3)\n"})
        os.environ.update(KAOS_HOME=str(base / "home"), OPENAI_API_KEY="local")
        db = Kaos(str(base / "qa.db"))
        config = dict(
            models={
                "Scripted worker": dict(
                    provider="openai", model_id="local", endpoint="http://127.0.0.1:1/v1"
                )
            },
            router=dict(fallback_model="Scripted worker"),
        )
        desk = Desk(db, config)
        desk.factory.backend = lambda _: editor
        desk.save_prefs(
            dict(
                onboarded=True,
                auto_update=False,
                agent="native",
                mode="ask",
                learning="off",
                model="Scripted worker",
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
            run = desk.factory.current
            assert run["state"] == "review", run["error"]
            assert len(editor.prompts) == 1 and "Check 0, 1, 3 and 4 parcels." in editor.prompts[0]
            assert "acceptance.py" not in editor.prompts[0]
            assert all(g["passed"] for g in run["gates"])
            assert "max" not in (root / "pricing.py").read_text()
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
