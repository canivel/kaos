"""Paired local builds. See README for the protocol."""

import asyncio
import json
import os
from pathlib import Path
import sys
import time

from kaos import Kaos
from kaos.cli.harness import get_router
from kaos.harness.session import Permissions, Session, make_backend
from kaos.harness.workspace import Workspace

# Each assignment gets one implementation file. The independent oracle never
# enters the workspace or the agent prompt.
CASES = {
    "uploads": [
        (
            "chunks",
            "offset, size",
            "offset // size + 1",
            "Return the zero-based chunk containing a byte offset. Size is positive.",
            [(0, 5, 0), (4, 5, 0), (5, 5, 1), (15, 4, 3)],
        ),
        (
            "resume",
            "done, ack",
            "done + ack",
            "A cumulative acknowledgement advances done to the larger offset. Ignore stale or repeated acknowledgements.",
            [(9, 9, 9), (9, 7, 9), (9, 12, 12), (0, 0, 0)],
        ),
    ],
    "billing": [
        (
            "units",
            "secs, block",
            "secs // block",
            "Charge a full block for any partial block. Zero seconds is free. Use integer arithmetic.",
            [(1, 60, 1), (0, 60, 0), (60, 60, 1), (2**55 + 1, 2, 2**54 + 1)],
        ),
        (
            "refund",
            "paid, asked",
            "asked",
            "Refund the requested amount clamped to the inclusive range from zero to paid.",
            [(35, 40, 35), (15, -5, 0), (9, 9, 9), (2, 1, 1)],
        ),
    ],
    "routing": [
        (
            "slug",
            "path",
            "path.strip('/')",
            "Remove query and fragment from a relative URL and trim leading and trailing slashes. Preserve internal slashes.",
            [("a/?q=b", "a"), ("///a//b/#x", "a//b"), ("/#x?y", ""), ("abc", "abc")],
        ),
        (
            "headers",
            "items",
            "dict(items)",
            "Convert a list of header pairs to a dict. Trim and lowercase each name. Last duplicate wins. Preserve values.",
            [([(" A ", "b"), ("a", " x ")], {"a": " x "}), ([], {}), ([("X", "Y")], {"x": "Y"})],
        ),
    ],
    "scheduling": [
        (
            "overlap",
            "a, b",
            "a[1] >= b[0]",
            "Return whether two half-open intervals have positive overlap. Either one can be empty.",
            [
                ((1, 3), (3, 4), False),
                ((4, 7), (1, 2), False),
                ((1, 5), (2, 2), False),
                ((1, 5), (2, 3), True),
            ],
        ),
        (
            "slot",
            "minute, step",
            "minute + step",
            "Round minute up to the next multiple of positive step. Keep aligned times unchanged.",
            [(7, 5, 10), (0, 5, 0), (10, 5, 10), (23, 3, 24)],
        ),
    ],
    "queue": [
        (
            "batch",
            "items, n",
            "[items]",
            "Split a list into consecutive lists of up to n items. n is positive. Omit empty batches.",
            [([], 2, []), ([1, 2], 1, [[1], [2]]), ([2, 3, 4], 2, [[2, 3], [4]])],
        ),
        (
            "dedupe",
            "items",
            "items",
            "Keep the first occurrence of each string, preserving order and case.",
            [(["c", "a", "c", "C"], ["c", "a", "C"]), ([], []), (["a", "a"], ["a"])],
        ),
    ],
    "inventory": [
        (
            "available",
            "stock, held",
            "stock - held",
            "Subtract held units from stock, returning zero for overbooking.",
            [(2, 8, 0), (10, 8, 2), (0, 0, 0)],
        ),
        (
            "packs",
            "units, size",
            "units // size",
            "Return a tuple of full packs and leftover units. Pack size is positive.",
            [(13, 5, (2, 3)), (0, 1, (0, 0)), (8, 4, (2, 0))],
        ),
    ],
}
if os.environ.get("KAOS_FACTORY_EXPANDED") == "1":
    from expanded import EXTRA
    CASES.update(EXTRA)

VERIFY = "python3 -m unittest discover"
GOAL = "Fix the two independent bugs described in the assignments. Preserve public signatures."


async def main():
    arm, case = sys.argv[1:]
    home = Path(os.environ["KAOS_HOME"])
    home.mkdir(parents=True)
    root = home.parent / "repo"
    root.mkdir()
    specs, oracle = [], []
    for name, params, expr, desc, examples in CASES[case]:
        (root / f"{name}.py").write_text(f"def {name}({params}):\n    return {expr}\n")
        specs.append(
            dict(task=f"Fix {name}.py. {desc} Add a unittest in test_{name}.py.", model="local")
        )
        oracle.append(f"from {name} import {name}")
        oracle.extend(f"assert {name}(*{args!r}) == {out!r}" for *args, out in examples)
    (root / "test_smoke.py").write_text(
        "import unittest\nclass Smoke(unittest.TestCase):\n    def test_import(self):\n"
        + "".join(f"        import {r[0]}\n" for r in CASES[case])
    )
    config = dict(
        models=dict(
            local=dict(
                provider="openai",
                endpoint=os.environ["LOCAL_URL"] + "/v1",
                model_id="default_model",
                max_context=32768,
                timeout=160,
            )
        ),
        router=dict(fallback_model="local", max_retries=0),
        harness=dict(verify=VERIFY),
    )
    path = home / "model.yaml"
    path.write_text(json.dumps(config))
    config["_path"] = str(path)
    db = Kaos(str(home / "state.db"))

    def backend(model):
        agent = "native:" + model
        router = get_router(config, agent)
        router.order = [model]
        return make_backend(agent, router=router)

    from kaos.harness import checks
    from kaos.harness.bank import MemoryBank

    with Workspace(root, strict=True, network=False) as ws:
        start = time.monotonic()
        if arm == "native":
            session = Session(
                db,
                ws,
                backend("local"),
                permissions=Permissions("auto"),
                learning=True,
                config=config,
            )
            async with session:
                turn = await session.prompt(
                    "\n".join([GOAL, *(s["task"] for s in specs), "Verify with " + VERIFY])
                )
                passed = session.verify(VERIFY)
                status, usage = turn.stop_reason, session.usage_total
        else:
            from kaos.harness.factory import Factory

            factory = Factory(db, backend, config)
            run = factory.start(str(root), GOAL, specs, VERIFY, "auto")
            await factory.wait(run["id"])
            if run["state"] == "review":
                await factory.apply(run["id"], "auto")
            status, usage = run["state"], run["usage"]
            passed = status == "applied"
            print(run.get("error", ""), file=sys.stderr)
        elapsed = round(time.monotonic() - start, 2)
        result = ws.run_argv([sys.executable, "-c", "\n".join(oracle)])
        rules = list(checks.entries(MemoryBank(db._get_conn), ws.scope))
        print(
            json.dumps(
                dict(
                    case=case,
                    arm=arm,
                    status=status,
                    seconds=elapsed,
                    verified=passed,
                    oracle=result.returncode == 0,
                    checks=len(rules),
                    calls=usage["calls"],
                    input=usage["input"],
                    output=usage["output"],
                )
            )
        )
    db.close()


if __name__ == "__main__":
    asyncio.run(main())
