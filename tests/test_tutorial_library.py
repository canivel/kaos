"""Keep the tutorial index aligned with the commands in this checkout."""

import json
import subprocess
import sys
from pathlib import Path

from kaos.cli.main import cli

ROOT = Path(__file__).resolve().parents[1]


def test_tutorial_coverage():
    lessons = json.loads((ROOT / "docs/tutorials/library.json").read_text(encoding="utf-8"))
    assert {command for lesson in lessons for command in lesson["commands"]} == set(cli.commands)
    for lesson in lessons:
        assert (ROOT / "docs" / lesson["ref"]).is_file()
        for ext in ("mp4", "webp", "vtt"):
            base = "media/tutorials" if ext == "mp4" else "website/assets/tutorials"
            assert (ROOT / base / f"{lesson['id']}.{ext}").is_file()


def test_tutorial_pages_are_current():
    subprocess.run([sys.executable, "scripts/build_tutorials.py", "--check"], cwd=ROOT, check=True)
