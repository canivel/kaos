"""Collect a planner-only baseline with the same tasks, server and execution budget."""

import argparse
import asyncio
import json
from pathlib import Path
import threading

from audit_examples import audit
import branches
import compare
import frontiers


def run(folder, suite, source):
    if not (source / "kaos/harness/factory.py").is_file():
        raise ValueError("Supply an unpacked copy of the baseline package")
    compare.LIMIT = 24
    compare.RECOVERY = True
    gateway = compare.ThreadingHTTPServer(("127.0.0.1", 19519), compare.BudgetGateway)
    gateway.lock = threading.Lock()
    thread = threading.Thread(target=gateway.serve_forever, daemon=True)
    thread.start()
    try:
        for key, case in suite.TASKS.items():
            path = folder / key / "adaptive"
            path.mkdir(parents=True)
            root, args, env = compare.prepare(case, path, "adaptive")
            env["PYTHONPATH"] = str(source)
            plan = path / "plan.json"
            plan.write_text(json.dumps(dict(json.loads(plan.read_text()), plan_only=True)))
            compare.matched.server("slots/0?action=erase", b"")
            gateway.calls = []
            gateway.left = compare.LIMIT
            code, seconds, _ = compare.matched.measure(args, env, root, path / "agent.log", 180)
            (path / "attempt.json").write_text(
                json.dumps(dict(exit=code, seconds=seconds, calls=len(gateway.calls)))
            )
            print(key, code, flush=True)
    finally:
        gateway.shutdown()
        thread.join()
        gateway.server_close()


async def grade(folder, suite):
    results = {}
    for name in suite.TASKS:
        root = folder / name / "adaptive"
        attempt = json.loads((root / "attempt.json").read_text())
        path = root / "planned.json"
        if not attempt["calls"]:
            raise ValueError("No inference")
        if attempt["exit"] or not path.exists():
            results[name] = {"attempt": attempt, "proposed": None}
            continue
        result = await audit(path, suite=suite)
        result["tokens"] = json.loads(path.read_text())["usage"]["tokens"]
        results[name] = {"attempt": attempt, "proposed": result}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--prose", action="store_true")
    group.add_argument("--interactions", action="store_true")
    group.add_argument("--branches", action="store_true")
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    suite = branches if args.branches else frontiers
    if args.interactions:
        import interactions as suite
    if args.prose:
        import prose as suite
    if args.source:
        run(args.folder.resolve(), suite, args.source.resolve())
    else:
        print(json.dumps(asyncio.run(grade(args.folder.resolve(), suite)), indent=2))
