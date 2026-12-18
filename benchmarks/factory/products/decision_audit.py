"""Independently grade proposed answers and withheld patches without sending them to a model."""

import argparse
import asyncio
import json
from pathlib import Path

from audit_examples import audit, check_contract
from blind_dec17_checks import inspect_blocked
import decisions
import transfer_dec17


async def inspect(folder, suite):
    results = {}
    for key, case in suite.TASKS.items():
        root = folder / key / "adaptive"
        plan = root / "planned.json"
        check_contract(plan, case)
        score = json.loads((root / "score.json").read_text())
        if score["task"] != key or score["arm"] != "adaptive":
            raise ValueError("Unexpected run")
        run_file = root / "factory.json"
        record = json.loads(run_file.read_text()) if run_file.exists() else {}
        results[key] = dict(
            proposed=await audit(plan, suite=suite) if plan.exists() else None,
            withheld=inspect_blocked(plan, case, score),
            disputes=record.get("disputed_examples", 0),
            retry=record.get("recovery", {}).get("reason"),
            protected=sum("inputs_changed" in r for r in record.get("example_results", [])),
            changed=sum(bool(r.get("inputs_changed")) for r in record.get("example_results", [])),
        )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--transfer", action="store_true")
    group.add_argument("--branches", action="store_true")
    group.add_argument("--frontiers", action="store_true")
    group.add_argument("--sequences", action="store_true")
    group.add_argument("--handoffs", action="store_true")
    group.add_argument("--linked", action="store_true")
    group.add_argument("--prose", action="store_true")
    group.add_argument("--interactions", action="store_true")
    args = parser.parse_args()
    suite = transfer_dec17 if args.transfer else decisions
    if args.branches:
        import branches as suite
    if args.frontiers:
        import frontiers as suite
    if args.interactions:
        import interactions as suite
    if args.linked:
        import linked_contracts as suite
    if args.handoffs:
        import handoffs as suite
    if args.sequences:
        import sequences as suite
    if args.prose:
        import prose as suite
    print(json.dumps(asyncio.run(inspect(args.folder, suite)), indent=2))
