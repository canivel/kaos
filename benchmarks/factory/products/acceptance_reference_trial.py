"""Refactor-only control. Replay planner inputs on an approved working revision before a change."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import tempfile

from acceptance_holdout import CASES, REFERENCES as OTHER
from acceptance_transfer import TRANSFER, REFERENCES as FIRST
from audit_examples import audit, check_contract, I_TASKS, I_REF, E_TASKS, E_REF, U_TASKS, U_REF
from paired_modules import TASKS, REFERENCES
from kaos import Kaos
from kaos.harness import example_review
from kaos.harness.factory import Factory


async def replay(source, nearby=False, *, unseen=False, suite=None):
    name = source.parent.parent.name
    products = U_TASKS if unseen else TASKS | TRANSFER | CASES | I_TASKS | E_TASKS
    references = U_REF if unseen else REFERENCES | FIRST | OTHER | I_REF | E_REF
    product = (suite.TASKS if suite else products)[name]
    check_contract(source, product)
    implementations = (tuple(suite.CONTROLS[name][0][f] for f in product.files)
                       if suite else references[name])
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
            data = json.loads(source.read_text())
            if source.name == "planned.json":
                groups = data.get("reference_calls", [])
            else:
                groups = []
                for unit in data["assignments"]:
                    calls = unit.get("examples", [])
                    for call in calls:
                        example_review._shape(call, request)
                        del call["expect"]
                    groups.append(calls)
            for calls in groups:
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
        return dict(await audit(target, unseen=unseen, suite=suite), unavailable=unavailable)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--nearby", action="store_true")
    parser.add_argument("--planned", action="store_true", help="Use saved call inputs from Factory plans.")
    parser.add_argument("--unseen", action="store_true", help="Use the final four-project controls.")
    args = parser.parse_args()
    filename = "planned.json" if args.planned else "proposed.json"
    for directory in args.folders:
        scores = {}
        for path in sorted(directory.glob("*/adaptive/" + filename)):
            result = await replay(path, args.nearby, unseen=args.unseen)
            scores[result["task"]] = result
            print(json.dumps(result), flush=True)
        (directory / ("nearby.json" if args.nearby else "reference.json")).write_text(
            json.dumps(scores, indent=2) + "\n"
        )


if __name__ == "__main__":
    asyncio.run(main())
