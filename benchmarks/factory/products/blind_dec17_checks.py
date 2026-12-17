"""Score Kaos's own examples independently of whether its submitted code passed."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from acceptance_reference_trial import replay
from audit_examples import audit, check_contract
import blind_dec17 as suite
from compare import fingerprint, grade
from kaos.harness.workspace import Workspace


def inspect_blocked(path, case, score):
    """Examine a withheld patch without changing any submitted files or scores."""
    result = path.with_name("factory.json")
    if score["exit"] == 0 or not result.is_file():
        return None
    run = json.loads(result.read_text())
    if not run.get("patch") or not run.get("example_review"):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "project"
        case.seed(root)
        initial = fingerprint(root)
        with Workspace(root, strict=True, network=False) as ws:
            ws.apply_patch(run["patch"])
        return grade(root, case, initial)


async def inspect(folder):
    results = {}
    for name, case in suite.TASKS.items():
        path = folder / name / "adaptive" / "planned.json"
        score = json.loads(path.with_name("score.json").read_text())
        if (score["task"], score["arm"]) != (name, "adaptive"):
            raise ValueError("Unexpected trial identity")
        check_contract(path, case)
        if not path.exists():
            results[name] = {"no_plan": True}
            continue
        results[name] = {
            "blocked_patch": inspect_blocked(path, case, score),
            "proposed": await audit(path, suite=suite),
            "reference": await replay(path, suite=suite),
            "nearby": await replay(path, nearby=True, suite=suite),
        }
    return results


if __name__ == "__main__":
    print(json.dumps(asyncio.run(inspect(Path(sys.argv[1]))), indent=2))
