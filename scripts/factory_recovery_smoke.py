"""Exercise targeted recovery and final acceptance in a disposable local desktop."""

import os
import subprocess
import tempfile
from pathlib import Path

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.ui.desk import Desk


def main():
    missing_export = os.environ.get("KAOS_SMOKE_MISSING_EXPORT") == "1"
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        root = base / "Field notes"
        root.mkdir()
        from tests.test_factory import Editor

        (root / "smoke.py").write_text("import journal, species\n")
        (root / "acceptance.py").write_text(
            "from journal import record\n"
            "first = record([], 'tern')\n"
            "second = record(first, ' Tern ')\n"
            "assert second == ['tern']\n"
            "assert record(second, 'Heron') == ['tern', 'heron']\n"
        )
        (root / "species.py").write_text("def clean(name): return name\n")
        (root / "journal.py").write_text("def record(seen, name): return seen + [name]\n")
        check = Editor({"species.py": "def clean(name): return name.strip().lower()\n"})
        entry = (
            "def record(seen, name):\n    value = clean(name)\n"
            "    return seen if value in seen else [*seen, value]\n"
        )
        first = entry
        if missing_export:
            first = "from species import clean\n" + entry.replace("def record(", "def append_item(")
        store = Editor({"journal.py": first}, {"journal.py": "from species import clean\n" + entry})
        agents = iter([check, store, store])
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
        desk.factory.backend = lambda _: next(agents)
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
            assert run["state"] == "review" and run["recovery"]["rerun"] == [2]
            assert len(check.prompts) == 1 and len(store.prompts) == 2
            assert all("acceptance.py" not in p for p in check.prompts + store.prompts)
            assert "from species" not in (root / "journal.py").read_text()
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
