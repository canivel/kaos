"""Matched product trials on an isolated Mac. See README.md for local prerequisites."""

import argparse
import tempfile
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import threading
import time

from cases import CASES
from browser import journey
from kaos.harness.workspace import Workspace, _seatbelt_profile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "matched"))
import run as matched  # noqa: E402
from gateway import Gateway, ThreadingHTTPServer  # noqa: E402

ARMS = ("adaptive", "general", "opencode", "openhands")
RECOVERY = False
LIMIT = 24
SECONDS = 300


class BudgetGateway(Gateway):
    def do_POST(self):
        if self.path.split("?")[0] != "/v1/chat/completions":
            return self.send_error(404)
        with self.server.lock:
            if self.server.left <= 0:
                # Budget exhaustion is permanent. A transient 429 rewards
                # clients with shorter backoffs and wastes trial time.
                return self.send_error(400, "Model call budget exhausted")
            self.server.left -= 1
        super().do_POST()

    def do_GET(self):
        if self.path != "/v1/models":
            return self.send_error(404)
        super().do_GET()


def fingerprint(root):
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.iterdir()
        if p.is_file() and not p.is_symlink()
    }


def prepare(case, folder, arm):
    root = folder / "project"
    case.seed(root)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    # The fixed control receives one task per file. The adaptive arm spends
    # part of the same model-call and wall-clock budget on a read-only plan.
    jobs = None
    if arm == "general":
        jobs = [
            dict(
                model="local",
                after=list(range(1, i + 1)),
                task=f"Edit only {name}. Read README.md for the project interface. Implement its {name} contract. Run python3 -B smoke.py once. Do not edit tests.",
            )
            for i, name in enumerate(case.files)
        ]
        assert len(jobs) == len(case.files)
    goal = (
        case.goal
        + " Implement all contracts in README.md. Edit only "
        + ", ".join(case.files)
        + ". Do not modify tests. Verify with python3 -B smoke.py and the combined result with python3 -B acceptance.py."
    )
    home = folder / "home"
    args, env = matched.adapter(
        "kaos" if arm in ARMS[:2] else arm, root, home, goal, "python3 -B smoke.py"
    )
    if arm in ARMS[:2]:
        (folder / "plan.json").write_text(json.dumps(dict(goal=goal, jobs=jobs, limit=LIMIT, recovery=RECOVERY)))
        args = [sys.executable, str(HERE / "worker.py"), str(folder)]
    else:
        # Restrict competing agents to disposable paths and one loopback model.
        # The evaluator, other submissions and the server log are outside their view.
        profile = _seatbelt_profile([str(root), str(home)], False)
        profile += '\n(allow network-outbound (remote ip "localhost:19519"))'
        for private in [HERE, folder.parent.parent]:
            profile += f"\n(deny file-read* (subpath {json.dumps(str(private))}))"
        for allowed in (root, home):
            profile += f"\n(allow file-read* (subpath {json.dumps(str(allowed))}))"
        args = ["/usr/bin/sandbox-exec", "-p", profile, *args]
    return root, args, env


def grade(root, case, initial):
    changed = {
        p.name
        for p in root.iterdir()
        if p.name not in (".git", "__pycache__")
        and (
            p.is_symlink()
            or not p.is_file()
            or p.stat().st_size > 256000
            or hashlib.sha256(p.read_bytes()).hexdigest() != initial.get(p.name)
        )
    }
    if changed != set(case.files) or not all(
        (root / p).is_file() and not (root / p).is_symlink() for p in initial
    ):
        return dict(scope=False, owner=False, hidden=False)
    with Workspace(root, strict=True, network=False) as ws:
        results = {}
        for key, script in (
            ("smoke", case.smoke),
            ("owner", case.acceptance),
            ("hidden", case.hidden),
        ):
            result = ws.run_argv(["python3", "-B", "-c", script + "\nprint('END_OK')"], timeout=35)
            results[key] = result.returncode == 0 and result.output.strip().endswith("END_OK")
            if not results[key]:
                (root.parent / (key + ".log")).write_text(result.output)
    if case is CASES["costs"] and all(results.values()):
        try:
            journey(root)
            results["browser"] = True
        except (OSError, ValueError, AssertionError, subprocess.SubprocessError):
            results["browser"] = False
    return dict(scope=True, **results)


def one(gateway, path, name, arm, position, log):
    folder = path / name / arm
    if (folder / "score.json").exists():
        return
    folder.mkdir(parents=True)
    case = CASES[name]
    root, args, env = prepare(case, folder, arm)
    initial = fingerprint(root)
    signature = hashlib.sha256(
        json.dumps([initial, case.hidden], sort_keys=True).encode()
    ).hexdigest()
    matched.server("slots/0?action=erase", b"")
    offset = log.stat().st_size
    gateway.calls.clear()
    gateway.left = LIMIT
    print("Start", name, arm, time.ctime(), flush=True)
    code, seconds, _ = matched.measure(args, env, root, folder / "agent.log", SECONDS)
    for _ in range(100):
        if not any(slot["is_processing"] for slot in json.loads(matched.server("slots"))):
            break
        time.sleep(0.2)
    else:
        raise RuntimeError("Busy model")
    with log.open("rb") as stream:
        stream.seek(offset)
        lines = stream.read().decode(errors="replace")
    (folder / "meter.log").write_text(lines)
    calls = len(gateway.calls)
    if not calls:
        raise RuntimeError(f"No inference from {arm}. Check adapter before scoring.")
    try:
        meter = matched.meter(lines, calls)
    except ValueError:
        meter = dict(input=None, output=None)
    checks = grade(root, case, initial)
    submission = {
        k: (root / k).read_text(errors="replace")
        for k in case.files
        if (root / k).is_file()
        and not (root / k).is_symlink()
        and (root / k).stat().st_size < 256000
    }
    (folder / "submission.json").write_text(json.dumps(submission))
    score = dict(
        task=name,
        module=case.module,
        arm=arm,
        position=position,
        contract=signature,
        calls=calls,
        seconds=seconds,
        input=meter["input"],
        output=meter["output"],
        exit=code,
        checks=checks,
        passed=code == 0 and all(checks.values()),
    )
    (folder / "score.json").write_text(json.dumps(score))
    print(score, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("names", nargs="+", choices=list(CASES))
    parser.add_argument("--arms", nargs="+", default=ARMS, choices=ARMS)
    args = parser.parse_args()
    log = Path(os.environ["RUN"]) / "server.log"
    path = args.path.resolve()
    if sys.platform != "darwin":
        raise SystemExit("Run in the documented isolated Mac environment.")
    with tempfile.TemporaryDirectory() as controls:
        for name in args.names:
            case = CASES[name]
            root = Path(controls) / name
            case.seed(root)
            with Workspace(root, strict=True, network=False) as ws:
                assert ws.run("python3 -B smoke.py").returncode == 0, name
                assert ws.run("python3 -B acceptance.py").returncode != 0, name
                assert ws.run_argv(["python3", "-B", "-c", case.hidden]).returncode != 0, name
    gateway = ThreadingHTTPServer(("127.0.0.1", 19519), BudgetGateway)
    gateway.calls = []
    gateway.lock = threading.Lock()
    gateway.left = 0
    threading.Thread(target=gateway.serve_forever, daemon=True).start()
    try:
        arms = list(args.arms)
        random.Random(313).shuffle(arms)
        for name in args.names:
            for i, arm in enumerate(arms):
                one(gateway, path, name, arm, i + 1, log)
            arms = arms[1:] + arms[:1]
    finally:
        gateway.shutdown()


if __name__ == "__main__":
    main()
