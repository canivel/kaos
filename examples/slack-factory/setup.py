"""Prepare two isolated whiteboard examples without touching any existing files."""

import argparse
import json
from pathlib import Path
import shutil

here = Path(__file__).resolve().parent
board = here.parent / "team-board"
parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path)
args = parser.parse_args()
home = args.folder.expanduser().resolve()
home.mkdir(mode=0o700, exist_ok=False)
policy = json.loads((here / "policy.json").read_text())
for name, spec in (("mia", policy["personal"]["UMIA"]), ("board", policy["projects"]["board"])):
    root = home / name
    root.mkdir(mode=0o700)
    for file in ("package.json", "board.test.js"):
        shutil.copyfile(board / file, root / file)
    shutil.copyfile(board / "original.js", root / "board.js")
    shutil.copyfile(here / "size.js", root / "size.js")
    spec["root"] = str(root)
(home / "policy.json").write_text(json.dumps(policy, indent=2) + "\n")
shutil.copyfile(here / "host.yaml", home / "host.yaml")
print(f"Edit the sample Slack IDs in {home / 'policy.json'} and local endpoint in host.yaml.")
