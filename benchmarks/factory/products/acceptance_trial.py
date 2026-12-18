"""Compare the same planner calls before and after screening, with hidden references kept outside Factory."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch

import compare
from acceptance_transfer import TRANSFER
from acceptance_holdout import CASES
from audit_examples import audit
from paired_modules import TASKS

from kaos import Kaos
from kaos.cli.harness import get_router
from kaos.harness import example_review
from kaos.harness.factory import Factory
from kaos.harness.session import make_backend


async def trial(case, folder):
    folder.mkdir(parents=True)
    os.environ["KAOS_HOME"] = str(folder / "home")
    root, _, _ = compare.prepare(case, folder, "adaptive")
    compare.matched.server("slots/0?action=erase", b"")
    config = dict(
        models=dict(
            local=dict(
                provider="openai",
                endpoint="http://127.0.0.1:19518/v1",
                model_id="qwen3-coder",
                timeout=90,
                max_context=32768,
            )
        ),
        router=dict(fallback_model="local", max_retries=0),
        _path=str(folder / "config.yaml"),
    )
    Path(config["_path"]).write_text(json.dumps(config))
    db = Kaos(str(folder / "db"))
    router = get_router(config, "native:local")
    router.order = ["local"]
    factory = Factory(db, lambda _: make_backend("native:local", router=router), config)
    goal = json.loads((folder / "plan.json").read_text())["goal"]
    screen = example_review.screen
    raw = folder / "proposed.json"
    final = folder / "planned.json"
    review_tokens = 0

    async def record(units, request, visible, agent, ledger, rid, **kw):
        nonlocal review_tokens
        raw.write_text(json.dumps(dict(assignments=[dict(examples=u.examples) for u in units])))
        before = ledger.spent["tokens"]
        stats = await screen(units, request, visible, agent, ledger, rid, **kw)
        review_tokens = ledger.spent["tokens"] - before
        return stats

    try:
        with patch.object(example_review, "screen", record):
            result = await factory.plan(
                str(root),
                goal,
                "local",
                "auto",
                ceiling="16 calls",
                review_examples=True,
                acceptance="python3 -B acceptance.py",
            )
    except ValueError as exc:
        if not str(exc).startswith("The planner could not separate the work"):
            raise
        return dict(no_plan=True, usage=getattr(exc, "planning_usage", {}))
    finally:
        db.close()
    final.write_text(json.dumps(result))
    if not raw.exists():
        raw.write_text(final.read_text())
    return dict(
        usage=result["usage"],
        review_tokens=review_tokens,
        screening=result.get("example_audit"),
        raw=await audit(raw),
        final=await audit(final),
    )


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--suite", choices=("modules", "transfer", "holdout"), required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True)
    results = {}
    for name, case in {"modules": TASKS, "transfer": TRANSFER, "holdout": CASES}[
        args.suite
    ].items():
        row = await trial(case, root / name / "adaptive")
        results[name] = row
        (root / "scores.json").write_text(json.dumps(results, indent=2) + "\n")
        print(name, json.dumps(row), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
