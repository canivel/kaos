"""Controlled instructions, not a measure of free-form plan understanding."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from kaos.harness.factory import preflight


def evaluate():
    edits = [
        "Edit {p}.",
        "Please update the file `{p}`.",
        "Change ./{p}!",
        'Modify "{p}"',
        "Append to {p}",
        "Add a regression test in {p}.",
        "Add coverage to '{p}'.",
        "Add unit tests to {p}.",
    ]
    controls = [
        "Read {p}.",
        "Run tests using {p}",
        "Do not change {p}.",
        "Don’t edit {p}.",
        "Keep {p} and modify app/main.js.",
        "Never update the file `{p}`.",
        "Add tests in tests/new_suite.py.",
        "Read {p} to learn the API. Edit src/core.py.",
    ]
    totals = {"blocked": 0, "allowed": 0}
    with TemporaryDirectory() as directory:
        root = Path(directory)
        for name in (
            "tests/test_chat_recap.py",
            "ui/menu.spec.ts",
            "spec/a.rb",
            "app/__tests__/game.js",
            "mobile/sync_test.dart",
            "test/Upload.swift",
        ):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("fixture")
            for path in (name, name.replace("/", "\\")):
                for expected, prompts in [(False, edits), (True, controls)]:
                    for prompt in prompts:
                        task = prompt.format(p=path)
                        report = preflight(root, [{"task": task}])
                        if report["clear"] != expected:
                            raise AssertionError((task, report))
                        totals["allowed" if expected else "blocked"] += 1
    return totals


if __name__ == "__main__":
    print(json.dumps(evaluate()))
