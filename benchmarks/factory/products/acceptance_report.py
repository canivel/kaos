"""Replay the default local filter on the exact proposals evaluated by the optional reviewer."""

import argparse
import asyncio
import json
from pathlib import Path

from acceptance_holdout import CASES
from acceptance_transfer import TRANSFER
from audit_examples import MUTATIONS, audit
from acceptance_holdout import REFERENCES as EXTRA
from acceptance_transfer import REFERENCES as NEW
from paired_modules import REFERENCES
from outcome_controls import OUTCOMES, score
from paired_modules import TASKS
from kaos.harness import example_review, factory_inputs
from kaos.harness.team import Unit


async def local(path, product):
    proposals = json.loads(path.read_text())["assignments"]
    units = [Unit("work", "work", examples=w.get("examples", [])) for w in proposals]
    request = (path.parent / "project" / "README.md").read_text()
    visible = [c for c in factory_inputs._calls("acceptance.py", product.acceptance) if c][:2]
    await example_review.screen(units, request, visible, None, None, "local")
    target = path.with_name("local.json")
    target.write_text(json.dumps(dict(assignments=[dict(examples=u.examples) for u in units])))
    return await audit(target)


async def compare(directory, cases):
    trials = json.loads((directory / "scores.json").read_text())
    reference = json.loads((directory / "reference.json").read_text())
    nearby = json.loads((directory / "nearby.json").read_text())
    assert set(trials) == set(cases)
    OUTCOMES.update(cases)
    rows = {}
    for name, product in cases.items():
        trial = trials[name]
        row = rows[name] = dict(
            tokens=trial["usage"]["tokens"],
            calls=trial["usage"]["calls"],
            review_tokens=trial.get("review_tokens", 0),
        )
        sources = (REFERENCES | NEW | EXTRA)[name]
        broken = [s.replace(*MUTATIONS[name]) for s in sources]
        checks = score(name, dict(zip(product.files, broken, strict=True)))
        assert checks["scope"] and checks["smoke"] and not checks["hidden"]
        row["caught_by_owner"] = not checks["owner"]
        if trial.get("no_plan"):
            row["no_plan"] = True
            continue
        proposed = directory / name / "adaptive" / "proposed.json"
        row.update(
            raw=trial["raw"],
            local=await local(proposed, product),
            reviewed=trial["final"],
            reference=reference[name],
            nearby=nearby[name],
        )
        for key in ("raw", "local", "reviewed", "reference", "nearby"):
            row[key].pop("task")
    return rows


async def main():
    parser = argparse.ArgumentParser()
    for key in ("modules", "transfer", "holdout"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    results = {}
    for label, cases in [("modules", TASKS), ("transfer", TRANSFER), ("holdout", CASES)]:
        results[label] = await compare(getattr(args, label), cases)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
