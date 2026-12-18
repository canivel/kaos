"""Measure deterministic checks, replay stored plans or run separate confirmations."""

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


async def replay(folder, key, case, suite=interactions):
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
        grade = await audit(copy_path, suite=suite)
        sources = json.loads((base / "submission.json").read_text())
        replayed = await observe(case, sources, groups)
        return dict(
            proposed=grade,
            original=[u.examples for u in original],
            revised=[u.examples for u in units],
            outcomes=[r["status"] for r in replayed],
        )


async def measure(name, case, suite=interactions):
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
        result = await audit(plan, suite=suite)
        return {**result, "checks": [c for a in assignments for c in a.examples]}


def rerun(suite, extra):
    run = Path(os.environ["RUN"])
    folder = run / "confirmation"
    if folder.exists():
        raise FileExistsError(folder)
    changed = json.loads((run / "replay.json").read_text())
    tasks = {name: suite.TASKS[name] for name in [*changed, *extra]}
    if not tasks:
        raise ValueError("No changed plans to confirm")
    compare.CASES.update(tasks)
    compare.LIMIT, compare.SECONDS, compare.RECOVERY = 24, 180, True
    sys.argv = [sys.argv[0], str(folder), *tasks, "--arms", "adaptive"]
    compare.main()
    rows = read(folder, tasks, replay=True, limit=24)

    class Subset:
        TASKS = tasks
        CONTROLS = suite.CONTROLS

    audit = asyncio.run(decision_audit.inspect(folder, Subset))
    summary = {"scores": rows, "audit": audit}
    (run / "confirmation.json").write_text(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("isolate", "replay", "rerun"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--prose", action="store_true")
    group.add_argument("--sequences", action="store_true")
    group.add_argument("--handoffs", action="store_true")
    group.add_argument("--linked", action="store_true")
    group.add_argument("--frontiers", action="store_true")
    parser.add_argument(
        "--also", action="append", default=[], help="Confirm a separate repair change as well."
    )
    args = parser.parse_args()
    suite = interactions
    if args.frontiers:
        if args.action != "isolate":
            parser.error("--frontiers supports only the isolated control replay.")
        import frontiers as suite
    if args.linked:
        import linked_contracts as suite
    if args.handoffs:
        import handoffs as suite
    if args.sequences:
        import sequences as suite
    if args.prose:
        import prose as suite
    if args.also and (args.action != "rerun" or not set(args.also) <= set(suite.TASKS)):
        parser.error("Additional projects must be known rerun tasks.")
    if args.action == "rerun":
        return rerun(suite, args.also)
    asyncio.run(evaluate(args.action, suite))


async def evaluate(action, suite):
    results = {}
    for key, case in suite.TASKS.items():
        if action == "isolate":
            results[key] = await measure(key, case, suite)
        else:
            result = await replay(Path(os.environ["RUN"]) / "matched", key, case, suite)
            if result:
                results[key] = result
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
