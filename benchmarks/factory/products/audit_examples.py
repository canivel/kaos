"""Replay saved planner proposals against independent implementations without a model."""
import argparse
import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace

from kaos.harness import acceptance_examples, factory_inputs
from kaos.harness.workspace import Workspace
from acceptance_holdout import CASES as EXTRA, REFERENCES as EXTRA_REFERENCES, FAULTS as EXTRA_FAULTS
from acceptance_transfer import TRANSFER, FAULTS as NEW_FAULTS, REFERENCES as NEW_REFERENCE
from outcome_controls import OUTCOMES, REFERENCE
from paired_modules import FAULTS, REFERENCES, TASKS
from extended_products import FAULTS as E_FAULTS, REFERENCES as E_REF, TASKS as E_TASKS
from independent_products import FAULTS as I_FAULTS, REFERENCES as I_REF, TASKS as I_TASKS
from unseen_products import TASKS as U_TASKS, CONTROLS

U_REF = {name: tuple(good.values()) for name, (good, _) in CONTROLS.items()}


# Each mutation changes one stated requirement. A planner could miss this
# behavior even if every expected answer is correct.
MUTATIONS = {
    **FAULTS,
    **I_FAULTS,
    **E_FAULTS,
    **NEW_FAULTS,
    **EXTRA_FAULTS,
    "credits": ("type(d) is int", "isinstance(d,int)"),
    "respawn": ("t>=m.get", "t>m.get"),
    "lags": ("a<=at", "a<at"),
    "undo": ("r.length=0;", ""),
    "outage": ("max(cursor,a)", "max(start,a)"),
    "inbox": ("[0]<=n", "[0]<n"),
}


async def allow(*args, **kwargs):
    return True


def invalid_minutes(example):
    """Post-run diagnostic only. Do not credit a value outside the stated domain."""
    if example["call"] == "inside":
        minutes = example["args"]
    elif example["call"] == "wait":
        now, periods = example["args"]
        minutes = [now, *(v for row in periods for v in row)]
    else:
        return False
    return any(type(v) is not int or not 0 <= v <= 1439 for v in minutes)


def valid_coordinate(example):
    if example["call"] not in {"moves", "exits"}:
        return True
    try:
        grid, row, column = example["args"][:3]
        return (type(row) is type(column) is int and 0 <= row < len(grid)
                and 0 <= column < len(grid[row])
                and (example["call"] != "exits" or grid[row][column] != "#"))
    except (TypeError, IndexError, ValueError):
        return False


def check_contract(path, product):
    """Reject a mismatched benchmark set even if it shares a task name."""
    from module_report import signature

    score = path.with_name("score.json")
    if score.is_file() and json.loads(score.read_text())["contract"] != signature(product):
        raise ValueError("Different contract. Check the benchmark set and --unseen option.")


async def audit(path, *, unseen=False, suite=None):
    name = path.parent.parent.name
    planned = json.loads(path.read_text())["assignments"]
    workers = [dict(number=i, examples=w.get("examples", [])) for i, w in enumerate(planned, 1)]
    invalid = 0
    if name == "tiles":
        for worker in workers:
            cases = worker["examples"]
            worker["examples"] = [c for c in cases if valid_coordinate(c)]
            invalid += len(cases) - len(worker["examples"])
    if name == "frame":
        for worker in workers:
            cases = worker["examples"]
            worker["examples"] = [
                c for c in cases if c["call"] != "advance"
                or (len(c["args"]) == 3 and all(type(n) is int for n in c["args"])
                    and 0 <= c["args"][0] < c["args"][2])
            ]
            invalid += len(cases) - len(worker["examples"])
    if name == "quiet":
        for worker in workers:
            cases = worker["examples"]
            worker["examples"] = [c for c in cases if not invalid_minutes(c)]
            invalid += len(cases) - len(worker["examples"])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "project"
        cases = U_TASKS if unseen else TASKS | OUTCOMES | TRANSFER | EXTRA | I_TASKS | E_TASKS
        case = (suite.TASKS if suite else cases)[name]
        check_contract(path, case)
        case.seed(root)
        with Workspace(root, strict=True, network=False) as ws:
            session = SimpleNamespace(workspace=ws, hooks=None, _decide=allow)
            if suite or unseen:
                original, fault = (suite.CONTROLS if suite else CONTROLS)[name]
                good = tuple(original[f] for f in case.files)
                changed = tuple(fault[f] for f in case.files)
            else:
                old, new = MUTATIONS[name]
                good = (REFERENCES | REFERENCE | NEW_REFERENCE | EXTRA_REFERENCES | I_REF | E_REF)[name]
                changed = tuple(text.replace(old, new) for text in good)
            if changed == good:
                raise ValueError("No mutation")
            counts = []
            for variant in (good, changed):
                for filename, text in zip(case.files, variant, strict=True):
                    ws.write_text(filename, text)
                report = await acceptance_examples.evaluate(
                    session, ws.snapshot("reference"), workers, lambda: None)
                counts.append([item["status"] for item in report])
            visible = [pair for pair in factory_inputs._calls("acceptance.py", case.acceptance) if pair]
            repeats = sum(
                any(acceptance_examples.equal([c["call"], c["args"], c["expect"]], pair)
                    for pair in visible)
                for worker in workers for c in worker["examples"]
            )
            return dict(
                task=name, examples=len(counts[0]) + invalid, invalid=invalid, unresolved=counts[0].count("unverified"),
                correct=counts[0].count("passed"), repeated_owner=repeats,
                distinguishes_fault=any(a == "passed" and b == "failed"
                                        for a, b in zip(*counts, strict=True)),
            )


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("trials", nargs="+", type=Path)
    parser.add_argument("--unseen", action="store_true", help="Use the final four-project controls.")
    args = parser.parse_args()
    for folder in args.trials:
        for path in sorted(folder.glob("*/adaptive/planned.json")):
            print(json.dumps(await audit(path, unseen=args.unseen)))


if __name__ == "__main__":
    asyncio.run(main())
