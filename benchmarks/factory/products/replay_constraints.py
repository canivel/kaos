"""Regrade stored Factory proposals after deterministic screening. No new inference."""

import argparse
import asyncio
import copy
import json
import os
from pathlib import Path
import tempfile

from audit_examples import audit, check_contract
import frontiers
from kaos import Kaos
from kaos.harness import acceptance_examples as checks, example_review, factory_inputs
from kaos.harness.factory import Factory
from kaos.harness.proposal_constraints import reconcile
from kaos.harness.workspace import Workspace
from tests.test_factory import Editor


def rescreen(jobs, request, facts):
    changes = []
    for job in jobs:
        kept = []
        ids = []
        for case in job.get("examples", []):
            predicted = checks.prediction_id(case) in job.get("prediction_ids", [])
            reason = None
            if predicted and factory_inputs.interface_name(request, case["file"]) == case["call"]:
                reason = reconcile(
                    case, request, example_review._signature(case["call"], request), facts
                )
            if reason:
                changes.append(reason)
            if reason in {"arity", "cardinality"}:
                continue
            kept.append(case)
            if predicted:
                ids.append(checks.prediction_id(case))
        if "examples" in job:
            job.update(examples=kept, prediction_ids=ids)
    return changes


async def inspect(folder, name, project, tmp):
    base = folder / name / "adaptive"
    plan = base / "planned.json"
    check_contract(plan, project)
    original = json.loads((base / "factory.json").read_text())
    root = tmp / "project"
    project.seed(root)
    jobs = json.loads(plan.read_text())["assignments"]
    prior = copy.deepcopy(jobs)
    request = original["goal"] + "\n" + (root / "README.md").read_text()
    facts = [x for x in factory_inputs._calls("acceptance.py", project.acceptance) if x]
    changes = rescreen(jobs, request, facts)
    revised = tmp / "recheck" / name / "adaptive" / "planned.json"
    revised.parent.mkdir(parents=True)
    revised.write_text(json.dumps(dict(assignments=jobs)))
    result = dict(
        changes=changes,
        proposed=await audit(revised, suite=frontiers),
        original=original["state"],
        disputed=original.get("disputed_examples", 0),
    )
    if jobs == prior:
        assert not changes
        return result
    with Workspace(root, strict=True, network=False) as ws:
        start = ws.snapshot("before")
        ws.apply_patch(original["patch"])
        edits = {f: (root / f).read_text() for f in project.files}
        ws.restore(start)
    db = Kaos(str(tmp / "review.db"))
    try:
        agents = iter(
            Editor({f: edits[f] for f in w["files"] if f in edits}) for w in original["workers"]
        )
        service = Factory(db, lambda _: next(agents))
        fresh = service.start(
            str(root),
            original["goal"],
            jobs,
            original["verify"],
            "auto",
            acceptance=original["acceptance"],
        )
        await service.wait(fresh["id"])
        assert fresh.get("example_results")
        if fresh["state"] == "review":
            with Workspace(root, strict=True, network=False) as ws:
                ws.apply_patch(fresh["patch"])
                assert edits == {f: (root / f).read_text() for f in project.files}
        result.update(
            replay=fresh["state"],
            disputed=fresh.get("disputed_examples", 0),
            cases=len(fresh["example_results"]),
        )
        return result
    finally:
        db.close()


async def main(folder):
    from unittest.mock import patch

    report = {}
    for name, project in frontiers.TASKS.items():
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, KAOS_HOME=str(Path(tmp) / "data")),
        ):
            report[name] = await inspect(folder, name, project, Path(tmp).resolve())
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    asyncio.run(main(parser.parse_args().folder))
