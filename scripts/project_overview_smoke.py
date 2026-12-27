"""Exercise the real Factory, verifier and Desk in a temporary profile. No cloud access."""

import asyncio
import os
from pathlib import Path
import subprocess
import tempfile

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.ui.desk import Desk
from tests.test_factory import Editor


async def seed(desk, root):
    (root / "events.py").write_text("def readings(events): return sorted(events)\n")
    (root / "alerts.py").write_text("def longest(rows): return len(rows)\n")
    (root / "smoke.py").write_text("from events import readings\nassert readings([2,2])==[2]\n")
    (root / "acceptance.py").write_text(
        "from events import readings\nfrom alerts import longest\n"
        "assert longest(readings([2,2,4,5])) == 2\n"
    )
    fixes = {
        "events": {"events.py": "def readings(events): return sorted(set(events))\n"},
        "alerts": {
            "alerts.py": """def longest(rows):
    best = current = 0
    for i, hour in enumerate(rows):
        current = current + 1 if i and hour == rows[i-1]+1 else 1
        best = max(best, current)
    return best
"""
        },
    }
    desk.factory.backend = lambda name: Editor(fixes[name])
    run = desk.factory.start(
        str(root),
        "Fix false alerts when sensors retry or skip an hour",
        [dict(model=k, task=f"Update only {k}.py") for k in fixes],
        "python -B smoke.py",
        "review",
        acceptance="python -B acceptance.py",
    )
    await desk.factory.wait(run["id"])
    assert run["state"] == "review", run.get("error")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        os.environ["KAOS_HOME"] = str(folder / "home")
        project = folder / "Signal watch"
        project.mkdir()
        config = dict(
            models={
                k: dict(provider="openai", model_id=k, endpoint="http://127.0.0.1:1/v1")
                for k in ("events", "alerts")
            },
            router=dict(fallback_model="events"),
        )
        db = Kaos(str(folder / "review.db"))
        desk = Desk(db, config)
        desk.save_prefs(
            dict(
                onboarded=True,
                auto_update=False,
                agent="native",
                mode="ask",
                learning="auto",
                model="events",
            )
        )
        desk._remember_folder(str(project))
        asyncio.run(seed(desk, project))
        server, thread, url = start_server(desk)
        try:
            for script in ("project_overview_smoke", "project_overview_bench"):
                subprocess.run(
                    [
                        "node",
                        Path(__file__).with_name(script + ".cjs"),
                        url + "#tab=factory",
                        folder,
                    ],
                    check=True,
                    timeout=90,
                )
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
