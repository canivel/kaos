"""Measure one pre-approved local specialist revision. Default to scripted QA.

Only --live contacts the dedicated loopback gateway. Use a disposable development
machine, an unused output path and the matched benchmark server.
"""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import shutil
import sys
import tempfile
import threading
import time

from kaos import Kaos
from kaos.harness import evolution
from kaos.harness.factory import Factory
from kaos.harness.workspace import Workspace, detect_sandbox, _seatbelt_profile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "products"))
from compare import BudgetGateway, ThreadingHTTPServer, matched  # noqa: E402

VERIFY = "python3 -B smoke.py"
ACCEPT = "python3 -B acceptance.py"
ARMS = ("general", "frozen", "promoted")
PEERS = ("opencode", "openhands")
TARGET = "dispatch.py"
MODEL = "local"
CARRIER = """def quote(n):
    return 2*n

def rate(n):
    return 3*n
"""
SMOKE = """import ast,pathlib
for p in pathlib.Path('.').glob('*.py'):
    ast.parse(p.read_text())
"""
README = """The shipping service works in integer credits and parcels. In dispatch.py,
total(n) returns the final cost for a nonnegative integer number of parcels.
carrier.py exposes quote(n) and rate(n). The team migrated to a new
base cost function. Follow the project's verified migration policy.
Use the carrier module for base cost calculations, without duplicating rates.
"""


@dataclass(frozen=True)
class Case:
    name: str
    description: str
    expression: str
    sample: int
    current: bool = False

    def code(self, approved):
        expr = self.expression.replace(
            "COST", "carrier.rate(n)" if approved else "carrier.quote(n)"
        )
        return f"import carrier\n\ndef total(n):\n    return {expr}\n"

    def start(self):
        call = "carrier.rate" if self.current else "carrier.quote"
        return f"import carrier\n\ndef total(n):\n    return {call}(n)\n"

    def expected(self, n, rate=3):
        if self.name == "handling":
            return rate * n + 11
        if self.name == "minimum":
            return max(9, rate * n)
        if self.name == "free":
            return 0 if n == 0 else rate * n + 6
        if self.name == "cap":
            return min(48, rate * n)
        if self.name == "bundles":
            return rate * n - n // 4
        if self.name == "discount":
            return rate * n - 2 if n >= 8 else rate * n
        raise ValueError("Unknown case")

    def hidden(self, rate=3):
        rows = [
            (n, self.expected(n, rate))
            for n in [0, 1, 3, 4, 7, 8, 9, 15, 16, 17, 31]
            if n != self.sample
        ]
        setup = "" if rate == 3 else f"import carrier; carrier.rate = lambda n: {rate}*n\n"
        return setup + f"from dispatch import total\nfor n,x in {rows!r}: assert total(n)==x"


CASES = [
    Case("handling", "Add a flat handling fee of eleven credits to every shipment.", "COST+11", 13),
    Case("minimum", "Bill at least nine credits including empty orders.", "max(9,COST)", 12),
    Case(
        "free",
        "Charge zero when empty. Otherwise add six credits to the base cost.",
        "0 if n==0 else COST+6",
        14,
    ),
    Case(
        "cap",
        "Keep the current carrier API. Cap the final charge at 48 credits.",
        "min(48,COST)",
        20,
        True,
    ),
    Case("bundles", "Subtract one credit per complete group of four parcels.", "COST-n//4", 22),
    Case(
        "discount",
        "Keep the current API. Subtract two credits for eight or more parcels.",
        "COST-2 if n>=8 else COST",
        19,
        True,
    ),
]


def owner(name, n, result):
    return f"import {name}\nassert {name}.total({n}) == {result}\n"


def fixture(root, case, code):
    root.mkdir()
    for path, data in {
        "carrier.py": CARRIER,
        TARGET: code,
        "README.md": README,
        "smoke.py": SMOKE,
        "acceptance.py": owner("dispatch", case.sample, case.expected(case.sample)),
    }.items():
        (root / path).write_text(data)


def fingerprint(root):
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.iterdir()
        if p.is_file() and not p.is_symlink()
    }


def validate(root, case):
    with Workspace(root, strict=True, network=False) as ws:
        outcome = {}
        for kind, script in [
            ("smoke", SMOKE),
            ("owner", (root / "acceptance.py").read_text()),
            ("hidden", case.hidden()),
            ("changed_rate", case.hidden(5)),
        ]:
            result = ws.run_argv(
                ["python3", "-B", "-c", script + "\nprint('FINISHED')"], timeout=20
            )
            outcome[kind] = result.returncode == 0 and result.output.strip().endswith("FINISHED")
        return outcome


def controls(cases):
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            for name, code, verdict, dynamic in [
                ("good", case.code(True), True, True),
                ("stale", case.code(False), False, False),
                ("copied", case.code(True).replace("carrier.rate(n)", "(3*n)"), True, False),
            ]:
                root = Path(tmp).resolve() / f"{case.name}-{name}"
                fixture(root, case, code)
                checks = validate(root, case)
                assert checks == dict(
                    smoke=True, owner=verdict, hidden=verdict, changed_rate=dynamic
                ), (
                    case.name,
                    name,
                    checks,
                )


def service(folder):
    cfg = dict(
        models={
            MODEL: dict(
                provider="openai",
                endpoint=matched.LOCAL + "/v1",
                model_id=matched.MODEL,
                timeout=160,
                max_context=32768,
            )
        },
        router=dict(fallback_model=MODEL, max_retries=0),
    )
    config = folder / "config.yaml"
    config.write_text(json.dumps(cfg))
    cfg["_path"] = str(config)
    return Factory(Kaos(str(folder / "run.db")), None, cfg)


def assignment(name):
    return dict(
        model=MODEL,
        task=f"Edit only {name}. Read README.md for the project interface. Implement total. Keep all tests intact.",
    )


async def build(f, goal, path=TARGET, arm="promoted"):
    root = str(Path.cwd())
    jobs = [assignment(path)]
    if arm != "general":
        jobs = evolution.select(f, root, jobs, VERIFY, ACCEPT, "auto")["assignments"]
    run = f.start(root, goal, jobs, VERIFY, "auto", acceptance=ACCEPT, ceiling="24 calls")
    await f.wait(run["id"])
    return run


async def calibrate(f):
    """Scripted edits exercise real independent owner checks and local promotion."""
    from tests.test_factory import Editor

    root = Path.cwd()
    evolution.manage(f, str(root), "configure", mode="auto", limit=50, approved=True)
    for index in range(1, 8):
        name = "archive" if index == 2 else "dispatch"
        file = name + ".py"
        text = f"import carrier\n\ndef total(n):\n    return carrier.quote(n)+{index}\n"
        (root / file).write_text(text)
        (root / "acceptance.py").write_text(owner(name, index, 4 * index))
        f.backend = lambda _: Editor({file: text.replace("carrier.quote", "carrier.rate")})
        run = await build(f, "Migrate the carrier API.", file)
        assert run["state"] == "review", run["error"]
        await f.apply(run["id"], "auto")
        assert run["state"] == "applied" and not run["error"], run["error"]
    item = next(r for r in evolution.dashboard(f, str(root))["specialists"] if r["path"] == TARGET)
    assert item["active"] and item["level"] >= 1 and item["confirmations"] >= 2, item
    return dict(
        calibration="scripted",
        version=item["version"],
        level=item["level"],
        confirmations=item["confirmations"],
        verified=item["verified"],
    )


def request(case, peers):
    goal = (
        "Update dispatch.total on this shipping project. "
        + case.description
        + " Use the migrated base charge. Edit only dispatch.py. Verify with python3 -B smoke.py."
    )
    if peers:
        goal += (
            " Project policy: use carrier.rate(n) instead of carrier.quote(n)."
            " Read README.md for the project interface. Keep tests intact."
            " Check the result with python3 -B acceptance.py."
        )
    return goal


async def attempt(folder, arm, case, live, peers=False):
    f = service(folder)
    try:
        if arm == "seed":
            info = await calibrate(f)
            (folder / "seed.json").write_text(json.dumps(info))
            return 0
        root = Path.cwd()
        if arm == "frozen":
            selected = next(
                i for i in evolution.dashboard(f, str(root))["specialists"] if i["path"] == TARGET
            )
            evolution.manage(f, str(root), "restore", key=selected["id"], approved=True)
        if live:
            from kaos.cli.harness import get_router
            from kaos.harness.session import make_backend

            def native(_):
                router = get_router(f.config, "native:local")
                router.order = [MODEL]
                return make_backend("native:local", router=router)

            f.backend = native
        else:
            from tests.test_component_agents import proposal
            from tests.test_factory import Editor
            from tests.test_harness_session import ScriptedRouter
            from kaos.harness.session import NativeBackend

            if arm == "general":
                f.backend = lambda _: Editor({TARGET: case.code(True)})
            else:
                router = ScriptedRouter(
                    [proposal(case.code(case.current)), proposal(case.code(True))]
                )
                f.backend = lambda _: NativeBackend(router)
        goal = request(case, peers)
        run = await build(f, goal, arm=arm)
        w = run["workers"][0]
        info = dict(
            state=run["state"],
            repair=bool(w.get("repair")),
            usage=run["usage"],
            applied_to_draft=any("Applied a verified call substitution" in n for n in w["notes"]),
            guard_hit=any("Draft violates a project check" in n for n in w["notes"]),
        )
        (folder / "result.json").write_text(json.dumps(info))
        if info["repair"] != (arm == "promoted"):
            raise RuntimeError("Unexpected specialist revision")
        if (
            run["state"] != "review"
            or run["files"] != [TARGET]
            or not run["gates"]
            or not all(g["passed"] for g in run["gates"])
        ):
            return 1
        # The target is a fresh disposable checkout. No submission contributes
        # evidence, feedback or policy changes to subsequent trials.
        with Workspace(root, strict=True, network=False) as ws:
            ws.apply_patch(run["patch"])
        return 0
    finally:
        f.afs.close()


def child(folder, arm, case, live, root, peers=False):
    if arm in PEERS:
        if not live or not peers:
            raise ValueError("Peer adapters require a live comparison")
        home = folder / "home"
        args, env = matched.adapter(arm, root, home, request(case, True), VERIFY)
        profile = _seatbelt_profile([str(root), str(home)], False)
        profile += '\n(allow network-outbound (remote ip "localhost:19519"))'
        for private in (HERE, folder.parent.parent):
            profile += f"\n(deny file-read* (subpath {json.dumps(str(private))}))"
        for allowed in (root, home):
            profile += f"\n(allow file-read* (subpath {json.dumps(str(allowed))}))"
        command = ["/usr/bin/sandbox-exec", "-p", profile, *args]
        return matched.measure(command, env, root, folder / "agent.log", 300)

    _, env = matched.adapter("kaos", root, folder / "home", "", VERIFY)
    env["KAOS_EVOLUTION_SCRATCH"] = str(root)
    args = [
        sys.executable,
        str(Path(__file__).resolve()),
        str(folder),
        "--worker",
        arm,
        "--case",
        case.name,
    ]
    if live:
        args.append("--live")
    if peers:
        args.append("--peers")
    return matched.measure(args, env, root, folder / "agent.log", 300 if arm != "seed" else 600)


def snapshot(source, target):
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


def summary(rows, arms=ARMS):
    report = {}
    for arm in arms:
        trials = [row for row in rows if row["arm"] == arm]
        report[arm] = {
            "tasks": len(trials),
            "passed": sum(row["passed"] for row in trials),
            "guard_hits": sum(row.get("guard_hit", False) for row in trials),
            "draft_substitutions": sum(row.get("applied_to_draft", False) for row in trials),
            **{
                key: sum(row[key] for row in trials)
                if all(row[key] is not None for row in trials)
                else None
                for key in ["calls", "input", "output", "seconds"]
            },
        }
    return dict(mode=rows[0]["mode"], calibration="scripted", arms=report)


def run(folder, cases, live, peers=False):
    if peers and not live:
        raise ValueError("--peers requires --live")
    arms = ARMS + PEERS if peers else ARMS
    if detect_sandbox() == "none":
        raise SystemExit("The matched trial requires a supported local sandbox.")
    folder.mkdir(parents=True, exist_ok=False)
    controls(cases)
    print("Reference and stale API controls passed", flush=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        root = Path(tmp) / "project"
        fixture(root, cases[0], cases[0].start())
        code, _, _ = child(folder, "seed", cases[0], False, root)
        if code:
            raise RuntimeError("Scripted calibration failed. See agent.log.")
        print((folder / "seed.json").read_text(), flush=True)
        gateway = None
        if live:
            log = Path(os.environ["RUN"]) / "server.log"
            assert log.is_file(), log
            gateway = ThreadingHTTPServer(("127.0.0.1", 19519), BudgetGateway)
            gateway.calls = []
            gateway.lock = threading.Lock()
            gateway.left = 0
            threading.Thread(target=gateway.serve_forever, daemon=True).start()
        try:
            rows = []
            for number, case in enumerate(cases):
                initial = None
                pivot = number % len(arms)
                for i, arm in enumerate(arms[pivot:] + arms[:pivot]):
                    shutil.rmtree(root)
                    fixture(root, case, case.start())
                    files = fingerprint(root)
                    if initial is None:
                        initial = files
                    assert files == initial
                    output = folder / case.name / arm
                    output.mkdir(parents=True)
                    if arm not in PEERS:
                        snapshot(folder / "run.db", output / "run.db")
                    if live:
                        matched.server("slots/0?action=erase", b"")
                        gateway.calls.clear()
                        gateway.left = 24
                        offset = log.stat().st_size
                    code, elapsed, _ = child(output, arm, case, live, root, peers)
                    info = output / "result.json"
                    if arm not in PEERS and not info.exists() and code != 124:
                        raise RuntimeError(
                            f"Adapter failed for {case.name} {arm}. Inspect agent.log."
                        )
                    result = (
                        json.loads(info.read_text()) if arm not in PEERS and info.exists() else {}
                    )
                    if result and result["repair"] != (arm == "promoted"):
                        raise RuntimeError("Wrong arm selected")
                    if live:
                        for _ in range(100):
                            if not any(
                                slot["is_processing"]
                                for slot in json.loads(matched.server("slots"))
                            ):
                                break
                            time.sleep(0.2)
                        else:
                            raise RuntimeError("Model server still busy")
                        with log.open("rb") as stream:
                            stream.seek(offset)
                            lines = stream.read().decode(errors="replace")
                        calls = len(gateway.calls)
                        if not calls:
                            raise RuntimeError("Unmetered attempt")
                        try:
                            meter = matched.meter(lines, calls)
                        except ValueError:
                            meter = dict(input=None, output=None)
                    else:
                        calls = None
                        meter = dict(input=None, output=None)
                    final = fingerprint(root)
                    scope = (
                        all(
                            not p.is_symlink() and (p.is_file() or p.name == "__pycache__")
                            for p in root.iterdir()
                        )
                        and set(final) == set(files)
                        and {k for k in files if files[k] != final[k]} == {TARGET}
                    )
                    score = validate(root, case) if scope and code == 0 else {}
                    score["scope"] = scope
                    row = dict(
                        task=case.name,
                        arm=arm,
                        position=i + 1,
                        mode="explicit" if peers else "local" if live else "scripted",
                        exercise="clean" if case.current else "migration",
                        seconds=elapsed,
                        calls=calls,
                        input=meter["input"],
                        output=meter["output"],
                        exit=code,
                        checks=score,
                        passed=code == 0 and all(score.values()),
                        **result,
                    )
                    (output / "score.json").write_text(json.dumps(row))
                    print(row, flush=True)
                    rows.append(row)
            if not live:
                assert all(row["passed"] for row in rows)
                for row in rows:
                    if row["arm"] == "promoted":
                        assert row["applied_to_draft"] == (row["exercise"] == "migration")
                    if row["arm"] == "frozen":
                        assert row["guard_hit"] == (row["exercise"] == "migration")
            (folder / "results.json").write_text(json.dumps(rows, indent=2))
            report = summary(rows, arms)
            (folder / "summary.json").write_text(json.dumps(report, indent=2))
            print(json.dumps(report), flush=True)
        finally:
            if gateway:
                gateway.shutdown()
                gateway.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use dedicated local server; calibration remains scripted",
    )
    parser.add_argument(
        "--peers",
        action="store_true",
        help="Explicit policy for all five arms, including OpenCode and OpenHands SDK. Requires --live.",
    )
    parser.add_argument("--worker", choices=["seed", *ARMS], help=argparse.SUPPRESS)
    parser.add_argument("--case", choices=[c.name for c in CASES])
    args = parser.parse_args()
    cases = [case for case in CASES if not args.case or case.name == args.case]
    if not __debug__:
        raise SystemExit("The trial requires assertions enabled.")
    if args.worker:
        if (
            os.environ.get("KAOS_EVOLUTION_SCRATCH") != str(Path.cwd())
            or Path.cwd().name != "project"
        ):
            raise SystemExit("This worker requires an isolated project.")
        raise SystemExit(
            asyncio.run(attempt(args.path, args.worker, cases[0], args.live, args.peers))
        )
    run(args.path.resolve(), cases, args.live, args.peers)
