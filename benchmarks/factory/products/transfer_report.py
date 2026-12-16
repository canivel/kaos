"""Audit paired trials, retaining the strict verdict and an extra-file diagnostic."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from report import ARMS, report
from transfer_tasks import TRANSFER
from compare import fingerprint, grade


def inspect_attempt(folder, row, case):
    """Recheck changed target files only if additional files alone violated scope."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "project"
        case.seed(root)
        initial = fingerprint(root)
        contract = hashlib.sha256(
            json.dumps([initial, case.hidden], sort_keys=True).encode()
        ).hexdigest()
        if row["contract"] != contract:
            raise ValueError(f"Wrong task revision in {folder}")
        if row["exit"] != 0 or row["checks"]["scope"] is not False:
            return None

        original = folder / "project"
        if original.is_symlink() or not original.is_dir():
            raise ValueError(f"Missing original project for {folder}")
        extras = set(p.name for p in original.iterdir()) - set(initial) - {".git", "__pycache__"}
        if not extras:
            return None
        saved = json.loads((folder / "submission.json").read_text())
        for name, digest in initial.items():
            src = original / name
            if src.is_symlink() or not src.is_file() or src.stat().st_size >= 256000:
                return None
            data = src.read_bytes()
            changed = hashlib.sha256(data).hexdigest() != digest
            if changed != (name in case.files):
                return None  # Missing output or an altered instruction or test.
            if changed:
                if name not in saved or data != saved[name].encode():
                    raise ValueError(f"Output differs from submission in {folder}")
                (root / name).write_bytes(data)

        return grade(root, case, initial)


def summarize(path, cases=TRANSFER):
    attempts = []
    for score in sorted(path.glob("*/*/score.json")):
        row = json.loads(score.read_text())
        if (row["task"], row["arm"]) != (score.parent.parent.name, score.parent.name):
            raise ValueError(f"Score stored under the wrong task or harness at {score}")
        attempts.append(row)
    totals = list(report(attempts, cases))
    for row in attempts:
        diagnostic = inspect_attempt(path / row["task"] / row["arm"], row, cases[row["task"]])
        row["extra_file_recheck"] = diagnostic
        row["functional_pass"] = row["passed"] or bool(diagnostic and all(diagnostic.values()))
    for arm, total in zip(ARMS, totals, strict=True):
        rows = [r for r in attempts if r["arm"] == arm]
        total["strict_percent"] = total.pop("passed_percent")
        total["functional_percent"] = round(
            100 * sum(r["functional_pass"] for r in rows) / len(rows), 1
        )
        total["attempts"] = len(rows)
        total["extra_file_passes"] = [
            r["task"] for r in rows if r["functional_pass"] and not r["passed"]
        ]
    return dict(summary=totals, attempts=attempts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("trials", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.trials.resolve()), indent=2))
