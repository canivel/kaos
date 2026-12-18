"""Factory task adapter. One isolated process and DB per attempt."""

import asyncio
import json
import os
import sys
from pathlib import Path

from kaos import Kaos
from kaos.cli.harness import get_router
from kaos.harness.factory import Factory
from kaos.harness.session import make_backend
from kaos.harness.workspace import Workspace


async def main(folder, goal, jobs, limit=24, recovery=False, plan_only=False):
    cfg = dict(
        models=dict(
            local=dict(
                provider="openai",
                endpoint=os.environ["LOCAL_URL"] + "/v1",
                model_id=os.environ.get("BENCH_MODEL", "qwen3-coder"),
                timeout=160,
                max_context=32768,
            )
        ),
        router=dict(fallback_model="local", max_retries=0),
    )
    config = folder / "config.yaml"
    config.write_text(json.dumps(cfg))
    cfg["_path"] = str(config)
    db = Kaos(str(folder / "run.db"))

    def backend(_):
        router = get_router(cfg, "native:local")
        router.order = ["local"]
        return make_backend("native:local", router=router)

    factory = Factory(db, backend, cfg)
    try:
        remaining = limit
        if jobs is None:
            planned = await factory.plan(
                str(Path.cwd()), goal, "local", "auto", ceiling=f"{remaining} calls",
                acceptance="python3 -B acceptance.py" if recovery else "",
            )
            remaining -= planned["usage"]["calls"]
            if remaining <= 0:
                return 1
            jobs = planned["assignments"]
            (folder / "planned.json").write_text(json.dumps(planned, default=str))
        if plan_only:
            return 0
        run = factory.start(
            str(Path.cwd()),
            goal,
            jobs,
            "python3 -B smoke.py",
            "auto",
            acceptance="python3 -B acceptance.py",
            retry_acceptance=recovery,
            ceiling=f"{remaining} calls",
        )
        await factory.wait(run["id"])
        (folder / "factory.json").write_text(json.dumps(run, default=str))
        print("Factory", run["state"], run.get("error"), run["usage"], flush=True)
        if (
            run["state"] != "review"
            or not run["gates"]
            or not all(g["passed"] for g in run["gates"])
        ):
            return 1
        with Workspace(Path.cwd(), strict=True, network=False) as ws:
            ws.apply_patch(run["patch"])
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    sys.exit(asyncio.run(main(folder, **json.loads((folder / "plan.json").read_text()))))
