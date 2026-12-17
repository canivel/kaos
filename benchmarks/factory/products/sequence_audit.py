"""Recheck unchanged withheld patches in isolated copies, without inference or rescoring."""

import argparse
import asyncio
import json
import tempfile
from pathlib import Path

from audit_examples import check_contract
from kaos.harness.workspace import Workspace
from review_assertions import observe
from sequences import TASKS


async def evaluate(run):
    analysis = json.loads((run / "analysis.json").read_text())
    replay = json.loads((run / "replay.json").read_text())
    report = {}
    if set(analysis) != set(TASKS):
        raise ValueError("Expected the entire project set")
    for key, case in TASKS.items():
        if not analysis[key].get("withheld"):
            continue
        folder = run / "matched" / key / "adaptive"
        check_contract(folder / "score.json", case)
        record = json.loads((folder / "factory.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "project"
            case.seed(root)
            with Workspace(root, strict=True, network=False) as ws:
                ws.apply_patch(record["patch"])
                files = {name: ws.read_text(name) for name in case.files}
        original = [w.get("examples", []) for w in record["workers"]]
        changed = replay.get(key)
        if changed and changed["original"] != original:
            raise ValueError(f"Wrong saved proposal for {key}")
        revised = changed["revised"] if changed else original
        row = {"project_tests": analysis[key]["withheld"], "replanned": bool(changed)}
        for phase, examples in [("original", original), ("revised", revised)]:
            groups = [dict(number=i, examples=group) for i, group in enumerate(examples, 1)]
            observed = await observe(case, files, groups)
            if not observed or len(observed) != sum(map(len, examples)):
                raise ValueError(f"Missing results for {key}")
            row[phase] = [r["status"] for r in observed]
        report[key] = row
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(asyncio.run(evaluate(parser.parse_args().folder)), indent=2))
