"""Replay saved planner proposals against independent implementations without a model."""
import argparse
import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace

from kaos.harness import acceptance_examples
from kaos.harness.workspace import Workspace
from outcome_controls import OUTCOMES, REFERENCE
from paired_modules import FAULTS, REFERENCES, TASKS


# Each mutation changes one stated requirement. A planner could miss this
# behavior even if every expected answer is correct.
MUTATIONS = {
    **FAULTS,
    "credits": ("type(d) is int", "isinstance(d,int)"),
    "respawn": ("t>=m.get", "t>m.get"),
    "lags": ("a<=at", "a<at"),
    "undo": ("r.length=0;", ""),
    "outage": ("max(cursor,a)", "max(start,a)"),
    "inbox": ("[0]<=n", "[0]<n"),
}


async def allow(*args, **kwargs):
    return True


async def audit(path):
    name = path.parent.parent.name
    planned = json.loads(path.read_text())["assignments"]
    workers = [dict(number=i, examples=w.get("examples", [])) for i, w in enumerate(planned, 1)]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "project"
        case = (TASKS | OUTCOMES)[name]
        case.seed(root)
        with Workspace(root, strict=True, network=False) as ws:
            session = SimpleNamespace(workspace=ws, hooks=None, _decide=allow)
            old, new = MUTATIONS[name]
            good = (REFERENCES | REFERENCE)[name]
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
            unresolved = counts[0].count("unverified")
            return dict(task=name, examples=len(counts[0]), unresolved=unresolved, correct=counts[0].count("passed"),
                        distinguishes_fault=any(a == "passed" and b == "failed"
                                               for a, b in zip(*counts, strict=True)))


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("trials", nargs="+", type=Path)
    for folder in parser.parse_args().trials:
        for path in sorted(folder.glob("*/adaptive/planned.json")):
            print(json.dumps(await audit(path)))


if __name__ == "__main__":
    asyncio.run(main())
