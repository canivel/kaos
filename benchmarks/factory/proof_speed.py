"""Matched timing of the four isolated proof executions, without model latency."""

import argparse
import json
import os
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time

from features import PROJECTS
from kaos.harness import regression
from kaos.harness.factory import BuildCopy


def bench(name, params, examples):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve() / "project"
        root.mkdir()
        (root.parent / "tmp").mkdir()
        cmd = f'"{sys.executable}" -m unittest discover'
        args = tuple(examples[0][:-1])
        expect = examples[0][-1]
        test = "test_" + name + ".py"
        data = (
            f"from {name} import {name}\nimport unittest\nclass Check(unittest.TestCase):\n"
            f"    def test_case(self): self.assertEqual({name}(*{args!r}),{expect!r},'KAOS_EXPECT:initial')\n"
        ).encode()
        rule = regression.Regression(
            "regression",
            test,
            "initial",
            regression.digest(data),
            regression.digest(cmd.encode()),
            4,
        )
        with BuildCopy(root, strict=True, network=False) as ws:
            source = root / (name + ".py")
            source.write_text(f"def {name}({params}): return object()\n")
            before = ws.snapshot("before")
            source.write_text(f"def {name}({params}): return {expect!r}\n")
            (root / test).write_bytes(data)
            after = ws.snapshot("after")
            rows = {}
            for flag in random.Random(name).sample([False, True], 2):
                ws.parallel_proofs = flag
                start = time.perf_counter()
                observed = regression._validate(ws, before, after, cmd, rule, data)
                assert observed and observed.label == "initial"
                rows["parallel" if flag else "serial"] = round(time.perf_counter() - start, 4)
            return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    path = parser.parse_args().out
    assert os.environ.get("KAOS_HOME")
    with path.open("x") as file:
        rows = []
        for repo, requests in PROJECTS.items():
            for name, params, _, examples in requests:
                row = dict(repo=repo, task=name, **bench(name, params, examples))
                rows.append(row)
                print(json.dumps(row), file=file, flush=True)
    print({key: statistics.median(r[key] for r in rows) for key in ["serial", "parallel"]})
