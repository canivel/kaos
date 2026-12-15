"""Run real permission decisions in Chrome against a temporary Desk and a test agent."""

import asyncio
import os
from pathlib import Path
import subprocess
import tempfile

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.harness.session import Backend
from kaos.ui.desk import Desk


class RequestPair(Backend):
    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        answers = await asyncio.gather(
            self.session.permissions.ask(
                dict(
                    kind="execute",
                    title="python -m pytest tests/forecast",
                    remember="bash:python -m pytest *",
                )
            ),
            self.session.permissions.ask(
                dict(
                    kind="edit",
                    title='edit_file {"path":"model.py"}',
                    preview="-offset = 24\n+offset = 168",
                )
            ),
        )
        self.session.workspace.write_text("answers.txt", repr(answers))
        return "end_turn"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "Project"
        root.mkdir()
        os.environ["KAOS_HOME"] = str(Path(tmp) / "home")
        db = Kaos(str(Path(tmp) / "session.db"))
        desk = Desk(db, {})
        desk.backend_factory = lambda _: RequestPair()
        desk.save_prefs(
            dict(
                onboarded=True,
                auto_update=False,
                agent="native",
                mode="ask",
                learning="off",
                simple=False,
            )
        )
        desk._remember_folder(str(root))
        server, thread, url = start_server(desk)
        try:
            subprocess.run(
                ["node", str(Path(__file__).with_suffix(".cjs")), url], check=True, timeout=75
            )
            assert (root / "answers.txt").read_text() == "[False, True]"
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
