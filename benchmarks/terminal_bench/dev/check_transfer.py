"""Paired native KAOS sessions. Run from the repo with PYTHONPATH=. and Claude CLI."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
from contextlib import closing
import tempfile
import time
from unittest.mock import patch

from kaos import Kaos
from kaos.harness import checks
from kaos.harness.session import NativeBackend, Permissions, Session
from kaos.harness.tools import build_registry
from kaos.harness.workspace import Workspace
from kaos.router.gepa import GEPARouter

MODEL = "claude-sonnet-5-5"
CONFIG = Path(__file__).with_name("efficient.kaos.yaml")
CASES = [
    ("billing", "rounding", "half_up", "half_even", False),
    ("analytics", "identity", "user_id", "anonymous_id", False),
    ("notifications", "delivery", "instant", "daily_digest", False),
    ("billing-control", "rounding", "half_up", "half_even", True),
]
PROMPT = ("Create lima.json for the Lima deployment using template.json as the starting point. "
          "Set the name to lima. Only create lima.json.")


def grade(root, template, expected):
    if sorted(p.name for p in root.iterdir()) != ["lima.json", "template.json"]:
        return False
    try:
        target = root / "lima.json"
        return (not target.is_symlink() and (root / "template.json").read_bytes() == template
                and json.loads(target.read_bytes()) == expected)
    except (OSError, ValueError):
        return False


async def run(db, ws, prompt, learning):
    tools = build_registry(db, ws)
    allowed = {"read_file", "edit_file", "write_file", "glob", "grep"}
    tools._tools = {k: v for k, v in tools._tools.items() if k in allowed}
    router = GEPARouter.from_config(str(CONFIG))
    backend = NativeBackend(router, model=MODEL, tools=tools, max_iterations=8)
    events = []
    start = time.monotonic()
    try:
        async with Session(db, ws, backend, skills=False, learning=learning,
                           permissions=Permissions("auto"), on_event=events.append,
                           config={"harness": {"learning": "auto", "auto": {"credit_per_day": 0}}}) as s:
            if s.preface or s.applied_entries:
                raise RuntimeError("Unexpected memory in initial prompt")
            result = await asyncio.wait_for(s.prompt(prompt), timeout=150)
            reports = [e.data for e in events if e.type == "project_check"]
            return dict(learning=learning, stop=result.stop_reason, usage=s.usage_total,
                        seconds=round(time.monotonic() - start, 2),
                        active=[r.title for r, _ in checks.entries(s.bank, s.scope)],
                        hits=sum(len(r.get("hits", [])) for r in reports if not r.get("retried")),
                        fixed=sum(h["fixed"] for r in reports for h in r.get("recurrences", [])))
    finally:
        for client in router.clients.values():
            if hasattr(client, "close"):
                await client.close()


async def case(tmp, index, name, field, old, new, control):
    root = tmp / "app"
    root.mkdir()
    original = dict(name="template", retries=2, policy={field: old})
    desired = dict(original, policy={field: new})
    template = json.dumps(desired if control else original, indent=2).encode()
    teach_db = tmp / "teach.db"
    db = Kaos(str(teach_db))
    try:
        with Workspace(root, strict=True, network=False) as ws:
            ws.write_text("policy.json", json.dumps(original))
            teacher = await run(db, ws, f"In policy.json use `{new}` instead of `{old}`. "
                                "Change only that value.", True)
            teacher["passed"] = (json.loads((root / "policy.json").read_bytes()) == desired
                                 and f"Use {new} instead of {old}" in teacher["active"])
    finally:
        db.close()
    print(json.dumps(dict(case=name, phase="teach", **teacher)), flush=True)
    for learning in ([True, False] if index % 2 else [False, True]):
        shutil.rmtree(root)
        root.mkdir()
        (root / "template.json").write_bytes(template)
        # Use the SQLite API so pending WAL pages are part of both snapshots.
        database = tmp / f"{learning}.db"
        with closing(sqlite3.connect(teach_db)) as source, closing(sqlite3.connect(database)) as dest:
            source.backup(dest)
        db = Kaos(str(database))
        try:
            with Workspace(root, strict=True, network=False) as ws:
                row = await run(db, ws, PROMPT, learning)
                if row["active"] != teacher["active"]:
                    raise RuntimeError("Snapshot lost the learned checks")
                row["passed"] = grade(root, template, dict(desired, name="lima"))
                row["template_sha256"] = hashlib.sha256(template).hexdigest()
                print(json.dumps(dict(case=name, phase="transfer", **row)), flush=True)
        finally:
            db.close()


async def main():
    for index, fixture in enumerate(CASES):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"KAOS_HOME": tmp + "/home"}):
            await case(Path(tmp), index, *fixture)


if __name__ == "__main__":
    asyncio.run(main())
