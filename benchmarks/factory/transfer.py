"""Test learned checks in fresh clones with and without team import.

Use after matrix.py. The original runs are read-only. Neither arm receives
the original database. Both have the same code and tests in the checkout.
"""

import asyncio
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

from kaos import Kaos
from kaos.harness import checks, regression, shared
from kaos.harness.bank import MemoryBank
from kaos.harness.session import Backend, Session, Permissions
from kaos.harness.workspace import Workspace
from matrix import VERIFY, PROJECTS


def git(root, *args):
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Bench",
            "-c",
            "user.email=bench@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )


async def trial(file):
    row = json.loads(file.read_text())
    result = {k: row[k] for k in ("task", "project", "seed")}
    if not all(row.get(k) for k in ("verified", "oracle", "scoped", "checks")):
        return dict(result, eligible=False)
    base = file.with_suffix("")
    name = row["task"]
    original = base / row["project"]
    params = next(f[1] for f in PROJECTS[row["project"]] if f[0] == name)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        os.environ["KAOS_HOME"] = str(folder / "home")
        first, second = folder / "first", folder / "second"
        first.mkdir()
        for path in original.glob("*.py"):
            assert path.is_file() and not path.is_symlink()
            shutil.copyfile(path, first / path.name)
        git(first, "init", "-q", "-b", "main")
        shared.init(first)
        with sqlite3.connect((base / "home/state.db").as_uri() + "?mode=ro", uri=True) as source:
            author = Kaos(str(folder / "sender.db"))
            bank = MemoryBank(author._get_conn)
            for text, subject in source.execute(
                "SELECT text,subject FROM memory_bank WHERE scope=? AND kind='check' AND status='active'",
                (str(original),),
            ):
                assert bank.add(str(first), "record", text, kind="check", subject=subject).accepted
            sent = shared.share(bank, str(first), first)
            assert sent["shared"] and not sent["refused"]
            author.close()
        git(first, "add", "-f", ".kaos/team")
        git(first, "add", "*.py")
        git(first, "commit", "-qm", "exercise team transfer")
        git(folder, "clone", "-q", str(first), str(second))
        source_file = second / (name + ".py")
        good = source_file.read_bytes()
        initial = ["None", "0", "[]"][row["seed"]]
        for arm in ["personal", "team"]:
            db = Kaos(str(folder / (arm + ".db")))
            with Workspace(second, strict=True, network=False) as ws:
                if arm == "team":
                    sync = shared.sync(MemoryBank(db._get_conn), ws.scope, second)
                    assert sync["imported"] == len(sent["shared"]), sync
                for state, code in [
                    ("clean", good),
                    ("returning", f"def {name}({params}):\n    return {initial}\n".encode()),
                ]:
                    source_file.write_bytes(code)
                    s = Session(
                        db,
                        ws,
                        Backend(),
                        permissions=Permissions("auto"),
                        config={"harness": {"verify": VERIFY}},
                    )
                    report = checks.scan(s, [source_file.name])
                    await regression.replay(s, [source_file.name], report)
                    result[arm + "_" + state] = dict(
                        checked=report["checked"],
                        hits=len(report["hits"]),
                        errors=len(report["problems"]) if not report["hits"] else 0,
                    )
            source_file.write_bytes(good)
            db.close()
        return dict(result, eligible=True)


if __name__ == "__main__":
    for f in sorted(Path(sys.argv[1]).resolve().glob("*-factory.json")):
        print(json.dumps(asyncio.run(trial(f))), flush=True)
