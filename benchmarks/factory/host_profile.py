"""Time process launch, the first journal write, memory retrieval and Git work.

Pass --files 100000 explicitly for a large disposable workspace.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from benchmarks.factory.scan_profile import measure, summary
from kaos import Kaos
from kaos.harness.bank import MemoryBank
from kaos.harness.workspace import Workspace


def emit(name, samples):
    print(json.dumps(dict(operation=name, **summary(samples))), flush=True)


def run(base, size, repeats):
    os.environ["KAOS_HOME"] = str(base / "home")
    for name, code in [
        ("cli_help", "from kaos.cli.main import main;main()"),
        (
            "first_event",
            "from kaos import Kaos;import sys\nwith Kaos(sys.argv[1]) as db: assert db.events.log(db.spawn('trial'),'ready',{})>0",
        ),
    ]:
        samples = []
        for i in range(repeats):
            arg = "--help" if name == "cli_help" else str(base / f"start{i}.db")

            def process():
                subprocess.run(
                    [sys.executable, "-c", code, arg],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    timeout=40,
                )

            samples.append(measure(process)[1])
        emit(name, samples)
    with Kaos(str(base / "profile.db")) as db:
        bank = MemoryBank(db._get_conn)
        for i in range(2000):
            result = bank.add(
                "project", "history", f"Project {i} release notes item {i}", subject=f"package{i}"
            )
            assert result.accepted

        def search():
            hits = bank.search("project", "release notes package428")
            assert hits[0]["subject"] == "package428"

        emit("retrieve_2000", [measure(search)[1] for _ in range(repeats)])
    root = base / "repo"
    root.mkdir()
    with Workspace(root) as space:
        before = space.snapshot("empty")
        for i in range(size):
            folder = root / str(i // 1000)
            if i % 1000 == 0:
                folder.mkdir()
            (folder / f"item{i}.py").write_text("enabled=True\n")
        after, sample = measure(lambda: space.snapshot("added files"))
        emit(f"initial_snapshot_{size}", [sample])
        emit(
            f"unchanged_snapshot_{size}",
            [measure(lambda: space.snapshot("unchanged"))[1] for _ in range(repeats)],
        )

        def diff():
            result = space.diff(before, after)
            assert result.count("diff --git ") == result.count("+enabled=True") == size

        emit(f"diff_{size}", [measure(diff)[1] for _ in range(repeats)])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--files", type=int, choices=(100, 1000, 100000), default=1000)
    p.add_argument("--repeats", type=int, choices=range(1, 51), default=21)
    args = p.parse_args()
    with TemporaryDirectory() as temp:
        run(Path(temp), args.files, args.repeats)
