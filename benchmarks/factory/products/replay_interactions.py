"""Replay the tie-pair change on saved plans without asking a model for new answers."""

import argparse
import asyncio
import copy
import json
import sys
import os
import compare
import decision_audit
from independent_report import read
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from audit_examples import audit, check_contract
import interactions
from kaos.harness import decision_cases, factory_inputs
from review_assertions import observe


async def replay(folder, key, case):
    base = folder / key / "adaptive"
    path = base / "planned.json"
    check_contract(path, case)
    if not path.exists():
        return None
    jobs = json.loads(path.read_text())["assignments"]
    workers = json.loads((base / "factory.json").read_text())["workers"]
    units = [
        SimpleNamespace(files=w["files"], examples=j.get("examples", []))
        for j, w in zip(jobs, workers, strict=True)
    ]
    original = copy.deepcopy(units)
    with TemporaryDirectory() as d:
        root = Path(d) / "project"
        case.seed(root)
        facts = [f for f in factory_inputs._calls("acceptance.py", case.acceptance) if f]
        imports = {
            n: factory_inputs._imports("acceptance.py", case.acceptance, n) for n, _, _ in facts
        }
        decision_cases.derived_examples((root / "README.md").read_text(), facts, units, [], imports)
        if units == original:
            return None
        groups = []
        for i, (unit, old) in enumerate(zip(units, original, strict=True), 1):
            assert {c["call"] for c in old.examples} <= {c["call"] for c in unit.examples}
            groups.append(dict(number=i, examples=unit.examples))
        copy_path = Path(d) / key / "adaptive" / "planned.json"
        copy_path.parent.mkdir(parents=True)
        copy_path.write_text(json.dumps(dict(assignments=groups)))
        grade = await audit(copy_path, suite=interactions)
        sources = json.loads((base / "submission.json").read_text())
        replayed = await observe(case, sources, groups)
        return dict(
            proposed=grade,
            original=[u.examples for u in original],
            revised=[u.examples for u in units],
            outcomes=[r["status"] for r in replayed],
        )


async def measure(name, case):
    with TemporaryDirectory() as d:
        path = Path(d) / name / "adaptive"
        project = path / "project"
        path.mkdir(parents=True)
        case.seed(project)
        source = (project / "acceptance.py").read_text()
        facts = [row for row in factory_inputs._calls("acceptance.py", source) if row]
        imports = {k: factory_inputs._imports("acceptance.py", source, k) for k, _, _ in facts}
        assignments = [SimpleNamespace(files=[file], examples=[]) for file in case.files]
        decision_cases.derived_examples(
            (project / "README.md").read_text(), facts, assignments, [], imports
        )
        plan = path / "planned.json"
        plan.write_text(json.dumps({"assignments": [vars(unit) for unit in assignments]}))
        result = await audit(plan, suite=interactions)
        return {**result, "checks": [c for a in assignments for c in a.examples]}


def rerun():
    run = Path(os.environ["RUN"])
    folder = run / "confirmation"
    if folder.exists():
        raise FileExistsError(folder)
    changed = json.loads((run / "replay.json").read_text())
    tasks = {name: interactions.TASKS[name] for name in changed}
    if not tasks:
        raise ValueError("No changed plans to confirm")
    compare.CASES.update(tasks)
    compare.LIMIT, compare.SECONDS, compare.RECOVERY = 24, 180, True
    sys.argv = [sys.argv[0], str(folder), *tasks, "--arms", "adaptive"]
    compare.main()
    rows = read(folder, tasks, replay=True, limit=24)

    class Subset:
        TASKS = tasks
        CONTROLS = interactions.CONTROLS

    audit = asyncio.run(decision_audit.inspect(folder, Subset))
    summary = {"scores": rows, "audit": audit}
    (run / "confirmation.json").write_text(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("isolate", "replay", "rerun"))
    args = parser.parse_args()
    if args.action == "rerun":
        return rerun()
    asyncio.run(evaluate(args.action))


async def evaluate(action):
    results = {}
    for key, case in interactions.TASKS.items():
        if action == "isolate":
            results[key] = await measure(key, case)
        else:
            result = await replay(Path(os.environ["RUN"]) / "matched", key, case)
            if result:
                results[key] = result
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
