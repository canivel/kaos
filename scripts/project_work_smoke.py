"""Exercise parallel requests, linked work and a reload in a disposable desktop."""

from pathlib import Path
import json
import os
import subprocess
import tempfile
import asyncio
from unittest.mock import patch
from kaos.harness.factory import Factory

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
                mode="ask",
                learning="review",
                model="m",
            )
        )
        desk._remember_folder(str(root))
        (root / "title.py").write_text("def title(text): return text\n")

        async def plan(self, cwd, goal, *args, **kwargs):
            if goal.startswith("Trim extra"):
                return dict(
                    assignments=[dict(task=goal)],
                    planning_target="label.py",
                    input_plan=[dict(file="label.py", call="label", args=[" Gold  "])],
                )
            return dict(assignments=[dict(task=goal)])

        answer = dict(
            correct="yes",
            risk="low",
            effect="none",
            goal="Improve readability",
            kpi="Labels with extra spaces (%)",
            reason="This change only removes outer spaces from a preview label.",
            check="Verify a preview with an indented label.",
        )

        class LocalEditor(Editor):
            def __init__(self):
                super().__init__()
                self.router = ScriptedRouter([reply(json.dumps(answer))])
                self.router.models = {"m": object()}

            cancelled = False

            async def cancel(self):
                self.cancelled = True

            async def prompt(self, text):
                while not (base / "release").exists():
                    if self.cancelled:
                        return "cancelled"
                    await asyncio.sleep(0.04)
                name = "title" if "title" in text.splitlines()[0] else "label"
                self.session.workspace.write_text(
                    name + ".py", f"def {name}(text): return text.strip()\n"
                )
                return "end_turn"

        desk.factory.backend = lambda _: LocalEditor()
        with patch.object(Factory, "plan", plan):
            server, thread, url = start_server(desk)
            try:
                subprocess.run(
                    [
                        "node",
                        Path(__file__).with_suffix(".cjs"),
                        url + "#tab=factory",
                        str(base / "release"),
                    ],
                    check=True,
                    timeout=90,
                )
                assert "strip" in (root / "label.py").read_text()
                assert "strip" not in (root / "title.py").read_text()
            finally:
                if stop(desk, server, thread):
                    db.close()


if __name__ == "__main__":
    main()
