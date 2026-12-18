"""Audit counterexamples after inference. Never merge these results into the frozen grade."""

import argparse
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile

from audit_examples import allow, check_contract
import branches
from kaos.harness import acceptance_examples
from kaos.harness.workspace import Workspace


async def observe(case, sources, assertions):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "project"
        case.seed(root)
        for name in case.files:
            if name in sources:
                (root / name).write_text(sources[name])
        with Workspace(root, strict=True, network=False) as ws:
            session = SimpleNamespace(workspace=ws, hooks=None, _decide=allow)
            return await acceptance_examples.evaluate(
                session,
                ws.snapshot("audit"),
                assertions,
                lambda: None,
                protect=True,
            )


async def inspect(folder, key, case, suite=branches):
    base = folder / key
    path = base / "adaptive" / "planned.json"
    check_contract(path, case)
    if not path.exists():
        return {}
    original = json.loads(path.read_text())["assignments"]
    groups = [
        dict(number=i, examples=task.get("examples", [])) for i, task in enumerate(original, 1)
    ]
    ref = await observe(case, suite.CONTROLS[key][0], groups)
    confirmed = [
        dict(number=i, examples=[groups[r["worker"] - 1]["examples"][r["example"] - 1]])
        for i, r in enumerate(ref, 1)
        if r["status"] == "passed"
    ]
    result = {"proposals": len(ref), "confirmed": len(confirmed)}
    for arm in ("adaptive", "opencode", "openhands"):
        score = base / arm / "score.json"
        check_contract(score, case)
        sources = json.loads(score.with_name("submission.json").read_text())
        rows = await observe(case, sources, confirmed)
        result[arm] = [
            dict(index=r["worker"], status=r["status"], call=r["call"])
            for r in rows
            if r["status"] != "passed"
        ]
    return result


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--sequences", action="store_true")
    group.add_argument("--prose", action="store_true")
    group.add_argument("--interactions", action="store_true")
    group.add_argument("--frontiers", action="store_true")
    args = p.parse_args()
    suite = branches
    if args.frontiers:
        import frontiers as suite
    if args.interactions:
        import interactions as suite
    if args.sequences:
        import sequences as suite
    if args.prose:
        import prose as suite
    report = {
        key: await inspect(args.folder, key, case, suite) for key, case in suite.TASKS.items()
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
