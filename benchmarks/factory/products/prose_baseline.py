"""Full earlier Kaos attempts on the frozen prose suite, using an archived package."""

import argparse
import json
from pathlib import Path
import sys
from unittest.mock import patch

import compare
import prose
from independent_report import read, compare as report


def run(folder, source):
    if not (source / "kaos/harness/factory.py").is_file():
        raise ValueError("Missing baseline package")
    prepare = compare.prepare

    def archived(case, target, arm):
        assert arm == "adaptive"
        root, cmd, env = prepare(case, target, arm)
        env["PYTHONPATH"] = str(source)
        return root, cmd, env

    compare.CASES.update(prose.TASKS)
    compare.LIMIT, compare.SECONDS, compare.RECOVERY = 24, 180, True
    args = [sys.argv[0], str(folder), *prose.TASKS, "--arms", "adaptive"]
    with patch.object(compare, "prepare", archived), patch.object(sys, "argv", args):
        compare.main()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.source:
        run(folder, args.source.resolve())
    else:
        rows = read(folder, prose.TASKS, replay=True, limit=24)
        result = report(rows, prose.TASKS, replay=True, limit=24)
        print(json.dumps({"results": result, "scores": rows}, indent=2))


if __name__ == "__main__":
    main()
