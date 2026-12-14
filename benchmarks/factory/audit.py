"""Rescore hidden examples against saved implementations without asking a model."""

import json
from pathlib import Path
import sys

from run import CASES
from kaos.harness.workspace import Workspace


def audit(directory, arm):
    for case, specs in CASES.items():
        base = directory / f"{arm}-{case}"
        row = json.loads(base.with_suffix(".json").read_text())
        actual = {}
        with Workspace(base / "repo", strict=True, network=False) as ws:
            for name, _, _, _, examples in specs:
                script = [f"from {name} import {name}"]
                script.extend(f"assert {name}(*{args!r}) == {out!r}" for *args, out in examples)
                result = ws.run_argv([sys.executable, "-B", "-c", "\n".join(script)])
                actual[name] = result.returncode == 0
        correct = all(actual.values())
        if row["oracle"] != correct:
            print("Updated hidden score", arm, case, row["oracle"], "->", correct)
        row.update(oracle=correct, functions=actual)
        base.with_suffix(".json").write_text(json.dumps(row) + "\n")


if __name__ == "__main__":
    audit(Path(sys.argv[1]), sys.argv[2])
