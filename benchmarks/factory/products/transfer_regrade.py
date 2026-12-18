"""Grade saved working directories with a uniform empty-directory exception. No inference."""

import argparse
import json
from pathlib import Path
import tempfile

from compare import fingerprint, grade
from module_report import signature
from outcome_controls import OUTCOMES, score
from transfer_dec17 import TASKS


def regrade(folder, case):
    """Keep all file, symlink and scope constraints. Never touch an original run."""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d).resolve() / "project"
        case.seed(root)
        initial = fingerprint(root)
        project = folder / "project"
        ignored = []
        for path in project.iterdir():
            if path.is_symlink():
                return False, []
            if path.name in (".git", "__pycache__"):
                continue
            if path.is_dir():
                if any(item.is_symlink() or not item.is_dir() for item in path.rglob("*")):
                    return False, []
                ignored.append(path.name)
                continue
            if path.name not in initial or not path.is_file() or path.stat().st_size > 256000:
                return False, []
            (root / path.name).write_bytes(path.read_bytes())
        if any(not (project / name).is_file() for name in initial):
            return False, []
        return all(grade(root, case, initial).values()), sorted(ignored)


def task_set(name):
    if name == "decisions":
        from decisions import TASKS as tasks

        return tasks
    if name == "transfer":
        return TASKS
    raise ValueError("Unknown suite")


def collect(root, tasks=TASKS):
    OUTCOMES.update(tasks)
    rows = []
    for key, case in tasks.items():
        for arm in ["adaptive", "opencode", "openhands", "claude-opus55"]:
            native = arm == "claude-opus55"
            folder = root / arm / key if native else root / "matched" / key / arm
            raw = json.loads((folder / "score.json").read_text())
            if raw["task"] != key or raw["contract"] != signature(case):
                raise ValueError("Unexpected contract")
            submitted = json.loads((folder / "submission.json").read_text())
            clean = all(score(key, submitted).values())
            valid, ignored = regrade(folder, case)
            if valid and not clean:
                raise ValueError("Unstable source replay")
            if not ignored and valid != all(raw["checks"].values()):
                raise ValueError(f"Unexplained difference on {arm} {key}")
            if native and not any(m.startswith("claude-opus-5-5") for m in raw["models"]):
                raise ValueError("Unconfirmed Claude model")
            success = raw["exit"] == 0 and (not native or raw["status"] == "success")
            disputes = 0
            if arm == "adaptive" and (folder / "factory.json").exists():
                disputes = json.loads((folder / "factory.json").read_text()).get(
                    "disputed_examples", 0
                )
            rows.append(
                dict(
                    task=key,
                    arm=arm,
                    raw=raw["passed"],
                    ignored=ignored,
                    completed=success and valid,
                    no_dispute=success and valid and not disputes,
                    clean=clean,
                    seconds=raw["seconds"],
                    turns=raw.get("turns"),
                    calls=raw.get("calls"),
                    disputed=disputes,
                )
            )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--suite", choices=["transfer", "decisions"], default="transfer")
    args = parser.parse_args()
    records = collect(args.run, task_set(args.suite))
    print(json.dumps(records, indent=2))
