"""Replay the recorded edits through two real KAOS sessions and a local Git remote."""
import asyncio
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from kaos import Kaos
from kaos.harness import autopilot, checks, shared
from kaos.harness.session import Permissions, Session
from kaos.harness.workspace import Workspace

HERE = Path(__file__).resolve().parent
CONFIG = {"harness": {"verify": "node --test", "learning": "auto"}}


class RecordedEdits:
    name = "recorded"

    def __init__(self, *edits):
        self.edits = iter(edits)
        self.prompts = []

    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        self.prompts.append(text)
        for target, recording in next(self.edits).items():
            self.session.workspace.write_text(target, (HERE / recording).read_text(encoding="utf-8"))
        return "end_turn"

    def resume_token(self):
        return None

    async def close(self):
        pass


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "commit.gpgsign=false", *args], check=True)


@contextmanager
def teammate(root, name, *edits):
    with patch.dict(os.environ, KAOS_HOME=str(root / (name + "-home")),
                    GIT_AUTHOR_NAME=name, GIT_COMMITTER_NAME=name,
                    GIT_AUTHOR_EMAIL="demo@example.invalid", GIT_COMMITTER_EMAIL="demo@example.invalid"):
        git(root / name, "config", "user.name", name)
        git(root / name, "config", "user.email", name + "@example.invalid")
        db = Kaos(str(root / (name + ".db")))
        try:
            with Workspace(root / name) as ws:
                if ws.check_sandbox == "none":
                    raise RuntimeError("This replay needs a supported regression sandbox.")
                yield Session(db, ws, RecordedEdits(*edits), remote=True,
                              permissions=Permissions("auto"), config=CONFIG)
        finally:
            db.close()


async def replay(root):
    mia, leo, origin = root / "Mia", root / "Leo", root / "board.git"
    git(root, "init", "-q", "--bare", "-b", "main", str(origin))
    git(root, "init", "-q", "-b", "main", str(mia))
    (mia / "board.js").write_bytes((HERE / "original.js").read_bytes())
    (mia / "package.json").write_bytes((HERE / "package.json").read_bytes())
    shared.init(mia)
    git(mia, "add", "-A")
    git(mia, "-c", "user.name=Mia", "-c", "user.email=mia@example.invalid",
        "commit", "-qm", "Initial board")
    git(mia, "remote", "add", "origin", str(origin))
    git(mia, "push", "-qu", "origin", "main")
    git(root, "clone", "-q", str(origin), str(leo))
    with teammate(root, "Mia", {"board.js": "mia.js", "board.test.js": "board.test.js"}) as first:
        async with first:
            await first.prompt("Fix Undo. It should remove my latest card and keep Leo's cards.")
            rule, entry = next(checks.entries(first.bank, first.scope))
            proof = first.bank.trace(entry["entry_id"])["events"][0]["payload"]
            assert proof["before_failures"] == proof["after_passes"] == 2
            print("Mia learned:", rule.title, "· failed twice before and passed twice after")
            await autopilot.wrap_up(first, CONFIG)
            assert shared.summary(mia)["checks"] == 1
        git(mia, "add", "board.js", "board.test.js", ".kaos/team")
        git(mia, "commit", "-qm", "Fix Undo and share the learned check")
        git(mia, "push", "-q", "origin", "HEAD:main")
    git(leo, "pull", "-q", "--ff-only")
    with teammate(root, "Leo", {"board.js": "history.js"}, {"board.js": "board.js"}) as second:
        async with second:
            imported = checks.timeline(second.afs, second.scope)[0]
            assert imported["entry_id"] == entry["entry_id"] and imported["author"] == "Mia"
            print("Leo imported:", imported["title"], "· shared by", imported["author"])
            result = await second.prompt("Use the history adapter to store board changes.")
            original, repair = second.backend.prompts
            assert rule.title not in original and rule.title in repair
            assert result.stop_reason == "end_turn"
            assert checks.timeline(second.afs, second.scope)[0]["recent"][0]["fixed"]
            assert (leo / "board.test.js").read_bytes() == (mia / "board.test.js").read_bytes()
            print("KAOS caught the wrong deletion, requested one repair and verified it.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="kaos-team-") as folder:
        asyncio.run(replay(Path(folder).resolve()))
