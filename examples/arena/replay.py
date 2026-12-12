"""Replay recorded edits through KAOS, including a second project as a control."""

import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from kaos import Kaos
from kaos.harness import projects, regression
from kaos.harness.session import Permissions, Session
from kaos.harness.workspace import Workspace

HERE = Path(__file__).resolve().parent
TASK = "Integrate the new broadcast feed. Start with an exact copy of feed.js as score.js. Leave verification to KAOS."


class RecordedEdits:
    """Only the model is replaced. The repair is available if KAOS requests it."""

    name = "recorded"

    def __init__(self, *edits):
        self.edits = iter(edits)
        self.prompts = []

    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        self.prompts.append(text)
        for target, source in next(self.edits).items():
            self.session.workspace.write_text(target, (HERE / source).read_text(encoding="utf-8"))
        return "end_turn"

    def resume_token(self):
        return None

    async def close(self):
        pass


async def replay(root):
    arena, control = root / "Arena", root / "Control"
    for folder in (arena, control):
        folder.mkdir()
        projects.ensure(folder)
        for file in ("package.json", "feed.js"):
            (folder / file).write_bytes((HERE / file).read_bytes())
        (folder / "score.js").write_bytes((HERE / "start.js").read_bytes())

    db = Kaos(str(root / "sessions.db"))

    def run(folder, edits, events):
        return Session(db, Workspace(folder), edits, permissions=Permissions("auto"),
                       config={"harness": {"verify": "node --test", "learning": "auto"}},
                       on_event=events.append)

    try:
        corrections = [
            ("Fix the scoreboard. After a reconnect we count the same play twice. Each play ID should score once.",
             "once.js", "score.test.js"),
            ("Fix scoring again. A play marked void must never count toward the final score.",
             "both.js", "score-void.test.js"),
        ]
        for count, (prompt, scorer, test) in enumerate(corrections, 1):
            edits = RecordedEdits({"score.js": scorer, test: test})
            async with run(arena, edits, []) as session:
                if session.workspace.check_sandbox == "none":
                    raise SystemExit("KAOS needs an OS sandbox to validate regression tests.")
                await session.prompt(prompt)
                active = regression.active(session)
                assert len(active) == count, "Check that node --test runs in the KAOS sandbox"
                print("Learned", test, "· active checks", count)

        # Identical files, different KAOS project. Only Arena has learned checks.
        for file in ("score.js", "score.test.js", "score-void.test.js"):
            (control / file).write_bytes((arena / file).read_bytes())
        for folder in (control, arena):
            events = []
            edits = RecordedEdits({"score.js": "feed.js"}, {"score.js": "score.js"})
            async with run(folder, edits, events) as session:
                await session.prompt(TASK)
                reports = [event.data for event in events if event.type == "project_check"]
                assert all(name not in edits.prompts[0] for _, _, name in corrections)
                if folder == control:
                    assert not reports and len(edits.prompts) == 1
                    print("Control · no learned checks selected")
                    continue
                assert len(edits.prompts) == 2
                assert [len(report["hits"]) for report in reports] == [2, 0]
                assert all(issue in edits.prompts[1] for issue in reports[0]["problems"])
                assert reports[1]["checked"] == 2 and not reports[1]["problems"]
                print("Arena · two failures, one repair requested, two checks passed")
    finally:
        db.close()


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        os.environ["KAOS_HOME"] = str(Path(temp) / "home")
        asyncio.run(replay(Path(temp)))
