"""Run with PYTHONPATH=. python benchmarks/factory/science/run.py NEW_FOLDER --model REV."""

import argparse
import asyncio
import hashlib
import json
import os
import random
import re
import shlex
import time
from pathlib import Path

from cases import cases
from pipelines import pipelines, oracle
from kaos.harness import evolution
from kaos import Kaos
from kaos.cli.harness import get_router
from kaos.harness.factory import Factory
from kaos.harness.session import make_backend
from kaos.harness.workspace import Workspace

ARMS = ["general", "science/0", "science/1"]
# Avoid producing pycache as a worker change.
VERIFY = "python3 -B -c \"import ast,pathlib;[ast.parse(p.read_text()) for p in pathlib.Path.cwd().glob('*.py')]\""
LIMIT = "18 calls 65000 tokens"


def variant(case, seed):
    # Distinct API names are visible to workers. The numerical examples remain sealed.
    for p in case.parts:
        f = re.search(r"def (\w+)\(", p.solution)[1]

        def rename(s):
            return re.sub(r"(?<!from )\b" + f + r"\b", f + "_" + str(seed), s)

        for q in case.parts:
            q.starter, q.spec, q.solution = map(rename, [q.starter, q.spec, q.solution])
        case.check = rename(case.check)
    return case


def fixture(folder, case):
    folder.mkdir()
    for part in case.parts:
        if part.starter:
            (folder / part.path).write_text(part.starter + "\n")
    (folder / "README.md").write_text(
        "Local Python 3.11+ project. Use the standard library only.\n"
    )
    return "python3 -B -c " + shlex.quote(case.check)


def controls(root, case):
    check = fixture(root, case)
    assert len(check) < 300 and "\n" not in check
    with Workspace(root, strict=True, network=False) as ws:
        bad = ws.run(check)
        assert bad.returncode == 1 and any(
            t in bad.output for t in ("AssertionError", "ModuleNotFoundError", "TypeError")
        ), bad
        if hasattr(case, "samples"):
            assert ws.run(oracle(case)).returncode == 1
        for p in case.parts:
            (root / p.path).write_text(p.solution + "\n")
        good = ws.run(check)
        if hasattr(case, "samples"):
            outcome = ws.run(oracle(case))
            assert outcome.returncode == 0, (case.name, outcome.output)
        assert good.returncode == 0, (case.name, good.output)


async def one(folder, case, seed, arm, opts):
    d = folder / (case.name + "-" + str(seed) + "-" + arm.replace("/", ""))
    d.mkdir()
    root = d / "src"
    check = fixture(root, case)
    cfg = dict(
        models=dict(
            local=dict(
                provider="openai",
                endpoint=f"http://127.0.0.1:{opts.port}/v1",
                model_id="default_model",
                timeout=150,
                max_context=32768,
            )
        ),
        router=dict(fallback_model="local", max_retries=0),
    )
    path = d / "config.yaml"
    path.write_text(json.dumps(cfg))
    cfg["_path"] = str(path)
    db = Kaos(str(d / "build.db"))

    def backend(_):
        router = get_router(cfg, "native:local")
        router.order = ["local"]
        return make_backend("native:local", router=router)

    jobs = []
    for i, p in enumerate(case.parts):
        task = f"Edit only {p.path}. {p.spec} No new tests or other files. Verify once and finish."
        job = dict(task=task, model="local", after=[i] if i else [])
        if arm not in ("general", "science/3"):
            job.update(role=p.role, procedure=arm, outputs=[p.path])
        jobs.append(job)
    goal = "Implement this Python data science component. " + " ".join(
        p.path + ": " + p.spec for p in case.parts
    )
    trace = []
    pending = {}
    seen = {}

    class MeasuredFactory(Factory):
        def _worker_event(self, run, worker, event):
            data = event.data
            if event.type == "tool_call":
                key = (
                    worker["number"],
                    data.get("title", "").split(" ")[0],
                    json.dumps(data.get("input"), sort_keys=True),
                )
                pending[data["id"]] = key
            elif event.type == "tool_update" and data["id"] in pending:
                key = pending.pop(data["id"])
                number, tool, _ = key
                out = data.get("output", "")
                status = (
                    "ok"
                    if data["ok"]
                    and not re.search(
                        r"\[(?:exit code -?\d+|command timed out|interrupted)\]\s*$", out
                    )
                    else "error"
                )
                marker = seen.setdefault(key, len(seen) + 1)
                trace.append([number, tool, marker, status])
            super()._worker_event(run, worker, event)

    service = MeasuredFactory(db, backend, cfg)
    start = time.monotonic()
    result = dict(
        family=case.name,
        kind=case.kind,
        seed=seed,
        arm=arm,
        model=opts.model,
        contract=hashlib.sha256((goal + check + VERIFY).encode()).hexdigest(),
    )
    try:
        hard = case.kind == "pipeline"
        if arm == "science/3":
            selected = evolution.select(service, str(root), jobs, VERIFY, check, "auto")
            jobs = selected["assignments"]
            result["selection"] = [a["source"] for a in selected["selection"]]
        run = service.start(
            str(root),
            goal,
            jobs,
            VERIFY,
            "auto" if hard else "off",
            ceiling="42 calls 125000 tokens" if hard else LIMIT,
            acceptance=check,
        )
        try:
            await asyncio.wait_for(asyncio.shield(service.wait(run["id"])), 600 if hard else 240)
        except asyncio.TimeoutError:
            await service.stop(run["id"])
            await service.wait(run["id"])
            result["timeout"] = True
        result.update(
            seconds=round(time.monotonic() - start, 3),
            state=run["state"],
            passed=run["state"] == "review"
            and bool(run["gates"])
            and all(g["passed"] for g in run["gates"])
            and set(run["files"]) == {p.path for p in case.parts},
            trace=trace,
            direct=sum(
                any(
                    n.startswith("Verified ") and n.endswith(" in an isolated copy.")
                    for n in worker["notes"]
                )
                for worker in run["workers"]
            ),
            workers=len(run["workers"]),
            calls=run["usage"]["calls"],
            tokens=run["usage"]["tokens"],
            error=run["error"][:180].replace(str(folder), "<run>"),
        )
        if hard:
            result["verified"] = sum(
                w.get("evaluation", {}).get("verdict") == "verified" for w in run["workers"]
            )
            result["owner_pass"] = result["passed"]
            result["holdout"] = False
            if run["patch"]:
                with Workspace(root, strict=True, network=False) as ws:
                    ws.apply_patch(run["patch"])
                    outcome = ws.run(oracle(case))
                    result["holdout"] = outcome.returncode == 0
                    (d / "audit.txt").write_text(outcome.output)
            result["passed"] = result["owner_pass"] and result["holdout"]
        (d / "result.json").write_text(json.dumps(run, default=str))
        return result
    finally:
        db.close()


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, default=19974)
    parser.add_argument(
        "--matrix",
        choices=("original", "regression", "fresh", "diagnosis", "pipelines"),
        default="original",
    )
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=108)
    parser.add_argument("--parallel", type=int, default=1)
    opts = parser.parse_args()
    folder = opts.folder.resolve()
    folder.mkdir()
    os.environ.update(KAOS_HOME=str(folder / "home"), OPENAI_API_KEY="local-only")
    schedule = []
    if opts.matrix == "pipelines":
        for i, c in enumerate(pipelines()):
            arms = ["general", "science/2", "science/3"]
            random.Random(312 + i).shuffle(arms)
            schedule.extend((c, 312, arm) for arm in arms)
    elif opts.matrix == "fresh":
        from fresh import fresh

        for i, case in enumerate(fresh()):
            arms = ["general", "science/2"]
            random.Random(131 + i).shuffle(arms)
            schedule.extend((case, 131, arm) for arm in arms)
    elif opts.matrix == "diagnosis":
        for family, seed in [("invalid", 67), ("asof", 97), ("invalid", 43), ("quality", 67)]:
            case = variant(next(c for c in cases(seed) if c.name == family), seed)
            arms = ARMS.copy()
            random.Random(seed).shuffle(arms)
            schedule.extend((case, seed, arm) for arm in arms)
    else:
        for seed in [43, 67, 97]:
            for i, c in enumerate(cases(seed)):
                case = variant(c, seed)
                arms = ["science/2"] if opts.matrix == "regression" else ARMS.copy()
                random.Random(seed + i).shuffle(arms)
                schedule.extend((case, seed, arm) for arm in arms)
    subset = schedule[opts.offset :][: opts.limit]
    checked = set()
    for c, seed, _ in subset:
        if (c.name, seed) not in checked:
            controls(folder / (c.name + str(seed)), c)
            checked.add((c.name, seed))
    print("Validated controls", len(checked), flush=True)
    sem = asyncio.Semaphore(opts.parallel)

    async def execute(item):
        async with sem:
            result = await one(folder, *item, opts)
            print(result, flush=True)
            with (folder / "rows.jsonl").open("a") as out:
                print(json.dumps(result), file=out)

    await asyncio.gather(*(execute(item) for item in subset))


if __name__ == "__main__":
    asyncio.run(main())
