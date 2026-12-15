"""Two verified edits, one fresh clone and a controlled retirement test per project.

Run with a local OpenAI-compatible model on 127.0.0.1. Use a new directory
and a different model label for each run. Single-model runs stop at six calls. An explicit fallback is a separate trial
with a shared 12-call limit and acceptance evaluated for each worker.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from kaos import Kaos
from kaos.cli.harness import get_router
from kaos.harness import autopilot, checks, shared
from kaos.harness.bank import MemoryBank
from kaos.harness.factory import Factory
from kaos.harness.session import make_backend
from kaos.harness.workspace import Workspace


def git(path, *args):
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.email=bench@example.invalid",
            "-c",
            "user.name=Bench",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
    )


CASES = [
    (
        "warehouse",
        ["arrival", "returning"],
        "client",
        "receive",
        "receive_once",
        "Record a parcel once when a delivery notification is retried.",
    ),
    (
        "podcast",
        ["episode", "trailer"],
        "feed",
        "publish",
        "publish_unique",
        "Publish each clip only once, even if a client retries.",
    ),
]


async def run_case(folder, case, port, model, fallback_port=None, fallback_model=None):
    name, modules, owner, old, preferred, goal = case
    root = folder / name
    root.mkdir()
    git(root, "init", "-q")
    cfg = dict(
        models=dict(
            local=dict(
                provider="openai",
                endpoint=f"http://127.0.0.1:{port}/v1",
                model_id="default_model",
                timeout=180,
                max_context=32768,
            )
        ),
        router=dict(fallback_model="local", max_retries=0),
    )
    if fallback_port:
        cfg["models"]["backup"] = {
            **cfg["models"]["local"],
            "endpoint": f"http://127.0.0.1:{fallback_port}/v1",
        }
    config = folder / "home" / "config.yaml"
    config.write_text(json.dumps(cfg))
    cfg["_path"] = str(config)
    db = Kaos(str(folder / (name + ".db")))
    before = f"def handle({owner}, item):\n    return {owner}.{old}(item)\n"
    after = before.replace("." + old + "(", "." + preferred + "(")
    (root / "adapter.py").write_text(f"""class Adapter:
    def __init__(self):
        self.items = []

    def {old}(self, item):
        self.items.append(item)

    def {preferred}(self, item):
        if item not in self.items:
            self.{old}(item)
""")
    for m in modules:
        (root / (m + ".py")).write_text(before)
    git(root, "add", ".")
    git(root, "commit", "-qm", "fixture")
    verifier = f'"{sys.executable}" -B -c "import adapter, {modules[0]}, {modules[1]}"'
    report = dict(
        project=name,
        model=model,
        attempts=[],
        proposed=False,
        transfer=False,
        retired=False,
        restored=False,
    )
    if fallback_port:
        report["fallback"] = fallback_model
    try:

        def backend(name):
            # Isolate the endpoints so only Factory can reassign this job.
            one = dict(
                cfg,
                models={name: cfg["models"][name]},
                router=dict(fallback_model=name, max_retries=0),
            )
            router = get_router(one, "native:" + name)
            router.order = [name]
            return make_backend("native:" + name, router=router)

        service = Factory(db, backend, cfg)
        for module in modules:
            check = f"from adapter import Adapter; from {module} import handle; a=Adapter(); handle(a,3); handle(a,1); handle(a,3); assert a.items==[3,1]"
            acceptance = f'"{sys.executable}" -B -c "{check}"'
            with Workspace(root, strict=True, network=False) as ws:
                bad = ws.run(acceptance)
                assert bad.returncode == 1 and "AssertionError" in bad.output
            task = f"Edit only {module}.py. Switch handle to the existing idempotent method of Adapter in adapter.py. Preserve the return, parameter names and arguments. Do not edit tests or add files."
            assignment = dict(model="local", task=task)
            if fallback_port:
                assignment.update(fallback="backup", acceptance=acceptance)
            job = service.start(
                str(root),
                goal,
                [assignment],
                verifier,
                "auto",
                ceiling="12 calls" if fallback_port else "6 calls",
                acceptance="" if fallback_port else acceptance,
            )
            await service.wait(job["id"])
            entry = dict(module=module, state=job["state"], usage=job["usage"])
            entry["workers"] = [
                {k: a[k] for k in ("model", "served", "slot", "passed", "usage") if k in a}
                for a in job["workers"][0]["attempts"]
            ]
            if job["state"] == "failed":
                entry["error"] = job["error"]
            report["attempts"].append(entry)
            if job["state"] != "review" or job["files"] != [module + ".py"]:
                continue
            await service.apply(job["id"], "auto")
            entry.update(
                state=job["state"], canonical=(root / (module + ".py")).read_text() == after
            )
            with Workspace(root, strict=True, network=False) as ws:
                assert ws.run(acceptance).returncode == 0
        scope = job["scope"]
        proposals = [c for c in checks.timeline(db, scope) if c["status"] == "pending"]
        if len(proposals) != 1:
            return report
        eid = proposals[0]["entry_id"]
        assert not list(checks.entries(service.bank, scope))
        report["proposed"] = True
        # Approve the known fixture only in this temporary scope.
        assert service.bank.set_status(scope, eid, "active").accepted
        shared.init(root)
        assert len(shared.share(service.bank, scope, root)["shared"]) == 1
        git(root, "add", "-f", ".kaos/team")
        git(root, "add", "*.py")
        git(root, "commit", "-qm", "local learning fixture")
        peer = folder / (name + "-clone")
        git(folder, "clone", "-q", str(root), str(peer))
        recipient = Kaos(str(folder / (name + "-clone.db")))
        try:
            with Workspace(peer, strict=True, network=False) as ws:
                bank = MemoryBank(recipient._get_conn)
                obj = SimpleNamespace(scope=ws.scope, bank=bank, workspace=ws)
                path = "another.py"
                f = peer / path
                f.write_text(before)
                assert not checks.scan(obj, [path])["hits"]
                assert shared.sync(bank, ws.scope, peer)["imported"] == 1
                assert shared.sync(bank, ws.scope, peer)["imported"] == 0
                assert len(checks.scan(obj, [path])["hits"]) == 1
                f.write_text(after + f"# {owner}.{old}(item)\n")
                assert not checks.scan(obj, [path])["hits"]
                report["transfer"] = True
        finally:
            recipient.close()
        # Fixed negative outcomes are injected to exercise the lifecycle,
        # never counted as measured model performance.
        for _ in range(3):
            sid = db.spawn("measurement")
            db.conn.execute(
                "INSERT INTO harness_sessions (session_id,scope,backend) VALUES (?,?,?)",
                (sid, scope, "fixture"),
            )
            db.conn.commit()
            assert service.bank.apply(
                scope,
                dict(operation="EVALUATE", target=eid, before_pass=True, after_pass=False),
                sid,
            ).accepted
        assert autopilot.cycle(db, scope)["retired"] and not list(
            checks.entries(service.bank, scope)
        )
        report["retired"] = True
        assert service.bank.set_status(scope, eid, "active").accepted
        assert not autopilot.cycle(db, scope)["retired"]
        report["restored"] = len(list(checks.entries(service.bank, scope))) == 1
        return report
    finally:
        db.close()
        (folder / (name + ".json")).write_text(json.dumps(report, indent=2) + "\n")


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("model")
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--fallback-port", type=int)
    p.add_argument("--fallback-model")
    a = p.parse_args()
    if bool(a.fallback_port) != bool(a.fallback_model) or a.fallback_port == a.port:
        p.error("Use a distinct --fallback-port with --fallback-model")
    root = a.out.resolve()
    root.mkdir(exist_ok=False, parents=True)
    (root / "home").mkdir()
    os.environ.update(KAOS_HOME=str(root / "home"), OPENAI_API_KEY="local-only")
    for case in CASES:
        print(
            json.dumps(
                await run_case(root, case, a.port, a.model, a.fallback_port, a.fallback_model)
            ),
            flush=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
