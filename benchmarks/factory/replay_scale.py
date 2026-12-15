"""Time actual TypeScript check replay. Run from the repository with python -m benchmarks.factory.replay_scale."""

import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter
from types import SimpleNamespace
import tracemalloc

from kaos import Kaos
from kaos.harness import checks
from kaos.harness.bank import MemoryBank
from kaos.harness.workspace import Workspace


def measure(n):
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        os.environ["KAOS_HOME"] = str(tmp / "home")
        root = tmp / "repo"
        (root / "api").mkdir(parents=True)
        db = Kaos(str(tmp / "rules.db"))
        try:
            with Workspace(root) as ws:
                bank = MemoryBank(db._get_conn)
                obj = SimpleNamespace(scope=ws.scope, workspace=ws, bank=bank)
                expected = set()
                paths = []
                for i in range(n):
                    rule = checks.Literal(
                        "qualified", "api", ".ts", f"client.old{i}(", f"client.new{i}("
                    )
                    entry = bank.add(
                        ws.scope, "record", checks.canonical(rule), kind="check", subject="api"
                    )
                    assert entry.accepted
                    path = f"api/batch{i // 16}.ts"
                    if path not in paths:
                        paths.append(path)
                    with (root / path).open("a", encoding="utf-8") as f:
                        f.write(f"// client.old{i}(payload)\n")
                        if i % 2 == 0:
                            f.write(f"client.old{i} (payload)\n")
                            expected.add((entry.entry_id, path, 2 * (i % 16 + 1)))
                        else:
                            f.write(f"client.new{i}(payload)\n")

                def scan():
                    t = perf_counter()
                    result = checks.scan(obj, paths)
                    elapsed = round((perf_counter() - t) * 1000, 3)
                    assert result["checked"] == n * len(paths)
                    hits = result["hits"]
                    assert len(hits) == len(expected) == len(result["problems"])
                    assert {(h["entry_id"], h["path"], h["line"]) for h in hits} == expected
                    return elapsed

                cold = scan()
                warm = [scan() for _ in range(7)]
                tracemalloc.start()
                try:
                    scan()
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                return dict(
                    rules=n,
                    files=len(paths),
                    expected_hits=len(expected),
                    first_ms=cold,
                    warm_ms=warm,
                    median_warm_ms=statistics.median(warm),
                    warm_peak_python_bytes=peak,
                )
        finally:
            db.close()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(measure(int(sys.argv[1]))))
    else:
        print(
            json.dumps(
                [
                    json.loads(
                        subprocess.check_output(
                            [sys.executable, "-m", "benchmarks.factory.replay_scale", str(n)]
                        )
                    )
                    for n in (32, 128, 256)
                ],
                indent=2,
            )
        )
