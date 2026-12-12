"""Replay recorded KAOS edits and probe learned checks. Does not use a model.

Run from the repo root with PYTHONPATH=. python benchmarks/regression_checks/replay.py
on a sandboxed machine with Node and Python available. Only replay reviewed files.
"""
import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from run import CASES

from kaos import Kaos
from kaos.harness import checks, regression
from kaos.harness.session import Permissions, Session
from kaos.harness.workspace import Workspace


class Playback:
    name = "playback"

    def __init__(self, files):
        self.files = files

    async def start(self, session):
        self.session = session

    async def prompt(self, _):
        assert self.files, "unexpected additional prompt"
        for path, text in self.files.items():
            self.session.workspace.write_text(path, text)
        self.files = None
        return "end_turn"

    def resume_token(self):
        return None

    async def close(self):
        pass


async def trial(row):
    case = row["case"]
    task, command, name, files, before, bad, control = CASES[case]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        root = folder / "repo"
        root.mkdir()
        os.environ["KAOS_HOME"] = str(folder / "home")
        db = Kaos(str(folder / "state.db"))
        try:
            with Workspace(root, strict=True, network=False) as ws:
                for path, data in {**files, name: before}.items():
                    ws.write_text(path, data)
                async with Session(db, ws, Playback(row["files"]), permissions=Permissions("auto"),
                                   config={"harness": {"verify": command}}) as session:
                    await session.prompt(task)
                    assertions = [rule.title for rule, _ in checks.entries(session.bank, session.scope)]
                    result = dict(case=case, learned=assertions)
                    for key, source in (("bad", bad), ("control", control)):
                        ws.write_text(name, source)
                        report = checks.scan(session, [name])
                        await regression.replay(session, [name], report)
                        result[key] = dict(hits=len(report["hits"]), problems=report["problems"])
                    return result
        finally:
            db.close()


async def main():
    rows = json.loads(Path(__file__).with_name("results.json").read_text())
    print(json.dumps([await trial(r) for r in rows if r["arm"] == "kaos"], indent=2))


if __name__ == "__main__":
    asyncio.run(main())
