"""Run Desk against one newly created fixture with explicitly selected providers."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess

from fixture import CASES, fixture, score


async def run(case: str, folder: Path, models: list[str]):
    folder.mkdir(parents=True, exist_ok=False)
    os.environ["KAOS_HOME"] = str(folder)
    from kaos import Kaos
    from kaos.ui.desk import Desk

    cwd = folder / case
    prompt = fixture(case, cwd)
    db = Kaos(str(folder / "desk.db"))
    desk = Desk(db, {"harness": {"verify": "node --test", "auto": {"credit_per_day": 0}}})
    try:
        desk.save_prefs({"onboarded": True, "agent": "native", "model": models[0],
                         "mode": "auto", "learning": "off", "simple": True})
        names = ["native:" + name for name in models]
        conv = await desk.open(str(cwd), names[0])
        conv.verify_cmd = "node --test"
        desk.prompt(conv, f"/swarm 3 {','.join(names)} {prompt}")
        try:
            await asyncio.wait_for(conv.task, 300)
        except asyncio.TimeoutError:
            print("Time limit reached")
        timeline = []
        start = next(e["at"] for e in conv.events if e["type"] == "user")
        for event in conv.events:
            if event["type"] not in ("agent_status", "idle"):
                continue
            row = {k: v for k, v in event["data"].items()
                   if k in ("phase", "agent", "slot", "model", "files", "run")}
            row.update(time=round(event["at"] - start, 3), type=event["type"])
            timeline.append(row)
        (folder / "timeline.json").write_text(json.dumps(timeline, indent=2))
        print("Elapsed seconds", timeline[-1]["time"])
    finally:
        await desk.shutdown()
        db.close()
    subprocess.run(["node", "--test"], cwd=cwd, timeout=30, check=False)
    score(case, cwd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("folder", type=Path, help="A new output directory")
    parser.add_argument("models", nargs=3, help="KAOS model IDs, first model also plans")
    args = parser.parse_args()
    asyncio.run(run(args.case, args.folder.resolve(), args.models))
