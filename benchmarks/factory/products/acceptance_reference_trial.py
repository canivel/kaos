"""Refactor-only control. Replay planner inputs on an approved working revision before a change."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import tempfile

from acceptance_holdout import CASES, REFERENCES as OTHER
from acceptance_transfer import TRANSFER, REFERENCES as FIRST
from audit_examples import audit
from paired_modules import TASKS, REFERENCES
from kaos import Kaos
from kaos.harness import example_review
from kaos.harness.factory import Factory


async def replay(source, nearby=False):
    name = source.parent.parent.name
    product = (TASKS | TRANSFER | CASES)[name]
    implementations = (REFERENCES | FIRST | OTHER)[name]
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        os.environ["KAOS_HOME"] = str(base / "home")
        root = base / "project"
        product.seed(root)
        for filename, implementation in zip(product.files, implementations, strict=True):
            (root / filename).write_text(implementation)
        request = (root / "README.md").read_text()
        db = Kaos(str(base / "db"))
        factory = Factory(db, None, {})
        saved = []
        unavailable = 0
        try:
            for unit in json.loads(source.read_text())["assignments"]:
                calls = unit.get("examples", [])
                for call in calls:
                    example_review._shape(call, request)
                    del call["expect"]
                if nearby:
                    calls = example_review.boundaries(calls)
                if not calls:
                    continue
                try:
                    group = await factory.capture_examples(str(root), calls, approved=True)
                except ValueError as exc:
                    if not str(exc).startswith("Could not run all reference calls"):
                        raise
                    unavailable += len(calls)
                else:
                    assert group["status"] == "pending"
                    saved.append(dict(examples=group["examples"]))
        finally:
            db.close()
        target = base / name / "reference" / "recorded.json"
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps(dict(assignments=saved)))
        return dict(await audit(target), unavailable=unavailable)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--nearby", action="store_true")
    args = parser.parse_args()
    for directory in args.folders:
        scores = {}
        for path in sorted(directory.glob("*/adaptive/proposed.json")):
            result = await replay(path, args.nearby)
            scores[result["task"]] = result
            print(json.dumps(result), flush=True)
        (directory / ("nearby.json" if args.nearby else "reference.json")).write_text(
            json.dumps(scores, indent=2) + "\n"
        )


if __name__ == "__main__":
    asyncio.run(main())
