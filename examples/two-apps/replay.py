"""Replay the recorded edits through KAOS in a temporary project. No model or browser."""

import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from kaos import Kaos
from kaos.harness import checks, projects
from kaos.harness.session import Session
from kaos.harness.workspace import Workspace


HERE = Path(__file__).resolve().parent


class RecordedEdits:
    """Only the model is replaced. KAOS decides when a second edit is needed."""

    name = "recorded"

    def __init__(self, *versions):
        self.versions = iter(versions)
        self.prompts = []

    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        self.prompts.append(text)
        source = (HERE / next(self.versions)).read_text(encoding="utf-8")
        self.session.workspace.write_text("index.html", source)
        return "end_turn"

    def resume_token(self):
        return None

    async def close(self):
        pass


async def replay(root):
    library, invoices, control = [root / folder for folder in ("Library", "Invoices", "Unrelated")]
    for folder in (library, invoices, control):
        folder.mkdir()
    project, _ = projects.ensure(library)
    projects.rename(project["id"], "Studio")
    projects.add_folder(project["id"], invoices)
    projects.ensure(control)
    create, correct, build = json.loads((HERE / "prompts.json").read_text(encoding="utf-8"))
    config = {"harness": {"learning": "auto"}}
    db = Kaos(str(root / "sessions.db"))

    def run(folder, edits, events):
        return Session(db, Workspace(folder), edits, config=config, on_event=events.append)

    try:
        async with run(library, RecordedEdits("library-before.html"), []) as first:
            await first.prompt(create)
        async with run(library, RecordedEdits("library-after.html"), []) as second:
            await second.prompt(correct)
            rules = [rule for rule, _ in checks.entries(second.bank, second.scope)]
            assert {r.target for r in rules} == {"fonts.googleapis.com", "fonts.gstatic.com"}
            for rule in rules:
                print("Library  saved", rule.title)
        for folder in (control, invoices):
            events = []
            edits = RecordedEdits("invoices-before.html", "invoices-after.html")
            async with run(folder, edits, events) as session:
                await session.prompt(build)
                assert all(r.target not in edits.prompts[0] for r in rules)
                reports = [e.data for e in events if e.type == "project_check"]
                if folder == control:
                    assert not reports and len(edits.prompts) == 1
                    print("Unrelated project  no shared rules, original draft unchanged")
                    continue
                assert len(edits.prompts) == 2
                assert [bool(r["hits"]) for r in reports] == [True, False]
                assert reports[1]["checked"] == 2 and not reports[1]["problems"]
                for problem in reports[0]["problems"]:
                    assert problem in edits.prompts[1]
                    print("Invoices  failed", problem)
                print("Invoices  one repair requested, both checks passed")
    finally:
        db.close()


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        os.environ["KAOS_HOME"] = str(Path(temp) / "home")
        asyncio.run(replay(Path(temp)))
