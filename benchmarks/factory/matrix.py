"""Run the frozen feature matrix in isolated workspaces. Requires a supported sandbox."""

import asyncio
import concurrent.futures
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

if os.getenv("KAOS_FEATURE_SUITE") == "december":
    from december import PROJECTS
elif not os.getenv("KAOS_FEATURE_SUITE"):
    from features import PROJECTS
else:
    raise ValueError("Unknown feature suite")

VERIFY = "python3 -m unittest discover"
ARMS = ("single", "swarm", "without", "factory")


def plan():
    cases = [
        (group, f[0], seed) for group, rows in PROJECTS.items() for f in rows for seed in range(3)
    ]
    random.Random(380).shuffle(cases)
    return cases


async def one(group, name, seed, arm):
    from kaos import Kaos
    from kaos.cli.harness import get_router
    from kaos.harness.factory import Factory
    from kaos.harness.team import Team
    from kaos.harness.session import Permissions, Session, make_backend
    from kaos.harness.workspace import Workspace

    home = Path(os.environ["KAOS_HOME"])
    home.mkdir(parents=True)
    root = home.parent / group
    root.mkdir()
    _, params, brief, examples = next(x for x in PROJECTS[group] if x[0] == name)
    cases = list(examples)
    random.Random(seed).shuffle(cases)
    initial = ["None", "0", "[]"][seed]
    for mod, args, _, _ in PROJECTS[group]:
        (root / f"{mod}.py").write_text(f"def {mod}({args}):\n    return {initial}\n")
    smoke = (
        "import unittest\nclass Smoke(unittest.TestCase):\n    def test_load(self):\n"
        + "".join("        import " + r[0] + "\n" for r in PROJECTS[group])
    )
    (root / "test_smoke.py").write_text(smoke)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Bench",
            "-c",
            "user.email=bench@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "fixture",
        ],
        cwd=root,
        check=True,
    )
    cfg = dict(
        models=dict(
            local=dict(
                provider="openai",
                endpoint=os.environ["LOCAL_URL"] + "/v1",
                model_id="default_model",
                timeout=180,
                max_context=32768,
            )
        ),
        router=dict(fallback_model="local", max_retries=0),
        harness=dict(verify=VERIFY),
    )
    path = home / "config.yaml"
    path.write_text(json.dumps(cfg))
    cfg["_path"] = str(path)
    db = Kaos(str(home / "state.db"))
    usage = {"calls": 0, "input": 0, "output": 0}
    router = get_router(cfg, "native:local")
    router.order = ["local"]
    route = router.route

    async def measured(*args, **kwargs):
        if usage["calls"] >= 8:
            from types import SimpleNamespace

            return SimpleNamespace(
                content="", stop_reason="budget", tool_calls=[], usage={}, model="local"
            )
        usage["calls"] += 1
        result = await route(*args, **kwargs)
        raw = result.usage or {}
        if not {"prompt_tokens", "completion_tokens"} <= raw.keys():
            usage["usage_incomplete"] = True
        usage["input"] += raw.get("prompt_tokens", 0)
        usage["output"] += raw.get("completion_tokens", 0)
        return result

    router.route = measured

    def backend(_):
        return make_backend("native:local", router=router)

    task = f"Fix {name}.py. {brief} Add a unittest in test_{name}.py."
    goal = (
        f"Implement the {group} feature. Preserve signatures and leave unrelated files unchanged."
    )
    prompt = goal + "\n" + task + "\nVerify with " + VERIFY
    start = time.monotonic()
    with Workspace(root, strict=True, network=False) as ws:
        before = ws.snapshot("before")
        if arm == "single":
            async with Session(
                db, ws, backend("local"), permissions=Permissions("auto"), learning=True, config=cfg
            ) as s:
                turn = await s.prompt(prompt)
                status = turn.stop_reason
                passed = s.verify(VERIFY)
        elif arm == "swarm":
            team = Team(db, ws, config=cfg, backend_factory=backend)
            r = await team.swarm(
                prompt, ["native:local", "native:local"], workers=2, verify_cmd=VERIFY
            )
            status = "landed" if r.passed else "failed"
            passed = bool(r.passed)
        else:
            mode = "off" if arm == "without" else "auto"
            f = Factory(db, backend, cfg)
            r = f.start(str(root), goal, [dict(model="local", task=task)], VERIFY, mode)
            await f.wait(r["id"])
            if r["state"] == "review":
                await f.apply(r["id"], mode)
            status = r["state"]
            passed = status == "applied"
        seconds = round(time.monotonic() - start, 2)
        after = ws.snapshot("result")
        changes = ws._shadow("diff", "--name-only", before, after).stdout.splitlines()
        scoped = set(changes) == {name + ".py", "test_" + name + ".py"}
        oracle = (
            "from "
            + name
            + " import "
            + name
            + "\n"
            + "\n".join(f"assert {name}(*{args!r}) == {out!r}" for *args, out in cases)
        )
        if os.getenv("KAOS_FEATURE_SUITE") == "december":
            # Standard Python equality conflates 0, 0.0 and False. Require exact
            # types, including inside a container, in both fresh evaluation arms.
            oracle = (
                f"from {name} import {name}\n"
                + """
def same(a, b):
    if type(a) is not type(b):
        return False
    if type(b) is list:
        return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    if type(b) is dict:
        return a.keys()==b.keys() and all(same(a[k],v) for k,v in b.items())
    return a==b
"""
                + "\n".join(f"assert same({name}(*{args!r}), {out!r})" for *args, out in cases)
            )
        result = ws.run_argv(
            [sys.executable, "-I", "-c", 'import sys;sys.path.insert(0,".")\n' + oracle], timeout=10
        )
        assert result.sandbox != "none"
        from kaos.harness import checks
        from kaos.harness.bank import MemoryBank

        count = len(list(checks.entries(MemoryBank(db._get_conn), ws.scope)))
        return dict(
            status=status,
            seconds=seconds,
            verified=bool(passed),
            oracle=result.returncode == 0,
            scoped=scoped,
            checks=count,
            **usage,
        )


def run(out, cell):
    group, name, seed, arm = cell
    base = out / f"{group}-{name}-{seed}-{arm}"
    row = base.with_suffix(".json")
    if row.exists():
        return
    args = [sys.executable, __file__, "cell", group, name, str(seed), arm]
    stamp = time.monotonic()
    with base.with_suffix(".log").open("x") as error:
        try:
            raw = subprocess.check_output(
                args, timeout=480, stderr=error, env=dict(os.environ, KAOS_HOME=str(base / "home"))
            )
            data = json.loads(raw.decode().strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            data = dict(status="timeout", seconds=round(time.monotonic() - stamp, 2))
        except (subprocess.SubprocessError, ValueError, IndexError):
            data = dict(status="error", seconds=round(time.monotonic() - stamp, 2))
    data.update(project=group, task=name, seed=seed, arm=arm)
    row.write_text(json.dumps(data))
    print(base.name, data["status"], data.get("seconds"), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "cell":
        _, _, project, name, seed, arm = sys.argv
        print(json.dumps(asyncio.run(one(project, name, int(seed), arm))))
    else:
        out = Path(sys.argv[1]).resolve()
        out.mkdir(exist_ok=True)
        arms = sys.argv[2:] or ARMS
        assert set(arms) <= set(ARMS)
        cells = [
            (*cell, arm) for i, cell in enumerate(plan()) for arm in (arms if i % 2 else arms[::-1])
        ]
        with concurrent.futures.ThreadPoolExecutor(int(os.getenv("JOBS", "3"))) as pool:
            list(pool.map(lambda c: run(out, c), cells))
