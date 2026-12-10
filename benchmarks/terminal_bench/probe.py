"""Terminal-Bench probe: does the learned library help the KAOS harness?

    # 1. build the library on DEVELOPMENT tasks only (lessons land pending)
    python -m terminal_bench.probe learn   --config kaos.yaml --library lib.db
    # 2. freeze it: accept every proposal as-is, write the manifest
    python -m terminal_bench.probe freeze  --library lib.db
    # 3. gate-first self-test — must print REJECT (G1)
    python -m terminal_bench.probe falsify
    # 4. the binding run on held-out tasks, both arms
    python -m terminal_bench.probe run     --config kaos.yaml --library lib.db --out results/
    # 5. re-derive the verdict from the saved labels
    python -m terminal_bench.probe verify  results/results.json

Run from the repository's ``benchmarks/`` directory (or with it on PYTHONPATH)
in an environment that has both ``kaos-harness`` and ``harbor`` installed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from kaos.eval.harness import Probe, compute_verdict
from kaos.eval.harness.types import ArmResults, QueryResult

from terminal_bench import gates as G

SCOPE = "terminal-bench"
AGENT = "kaos.harness.harbor_agent:KaosAgent"


# ── library ─────────────────────────────────────────────────────────


def library_manifest(library_db: str) -> dict:
    """What the frozen library is and where each lesson came from."""
    from kaos.harness.harbor_agent import frozen_preface
    text, ids, sha = frozen_preface(library_db, SCOPE)
    import sqlite3
    conn = sqlite3.connect(f"file:{library_db}?mode=ro", uri=True)
    try:
        subjects = [r[0] for r in conn.execute(
            "SELECT subject FROM memory_bank WHERE scope = ? AND kind = 'lesson' "
            "AND status = 'active'", (SCOPE,)).fetchall()]
    finally:
        conn.close()
    tasks = sorted({s.split("task:", 1)[1] for s in subjects if s.startswith("task:")})
    return {"library_sha256": sha, "entries": len(ids), "rendered_chars": len(text),
            "source_tasks": tasks}


def freeze_library(library_db: str) -> dict:
    """Apply the pre-registered acceptance rule (accept every proposal as-is)
    and write the manifest next to the database."""
    from kaos.core import Kaos
    from kaos.harness.bank import MemoryBank
    k = Kaos(library_db)
    try:
        bank = MemoryBank(k._get_conn)
        for e in bank.entries(SCOPE, kind="lesson", status="pending", limit=10000):
            bank.set_status(SCOPE, e["entry_id"], "active")
    finally:
        k.close()
    manifest = library_manifest(library_db)
    manifest["frozen_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    Path(library_db + ".manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


# ── harbor ──────────────────────────────────────────────────────────


def harbor_cmd(dataset: str, out: Path, *, config: str, memory: str, k: int,
               library: str | None, n_concurrent: int, n_tasks: int | None,
               extra: list[str] | None = None) -> list[str]:
    cmd = ["harbor", "run", "-d", dataset, "-a", AGENT, "-k", str(k),
           "-n", str(n_concurrent), "-o", str(out),
           "--ak", f"kaos_config={config}", "--ak", f"memory={memory}",
           "--ak", f"bank_scope={SCOPE}"]
    if library:
        cmd += ["--ak", f"bank_db={library}"]
    if n_tasks:
        cmd += ["-l", str(n_tasks)]
    return cmd + (extra or [])


def collect(jobs_dir: Path, arm: str, library_tasks: set[str], threshold: float) -> ArmResults:
    """Read every Harbor trial result under ``jobs_dir`` into per-trial labels."""
    rows: list[QueryResult] = []
    for path in sorted(jobs_dir.glob("*/*/result.json")):
        d = json.loads(path.read_text())
        task = str(d.get("task_name") or path.parent.name.rsplit("__", 1)[0])
        short = task.split("/")[-1]
        rewards = (d.get("verifier_result") or {}).get("rewards") or {}
        reward = rewards.get("reward")
        valid = d.get("exception_info") is None and reward is not None \
            and d.get("reward_valid", True) is not False
        meta = ((d.get("agent_result") or {}).get("metadata") or {}).get("kaos") or {}
        rows.append(QueryResult(
            qid=str(d.get("trial_name") or path.parent.name), qclass=short,
            correct=bool(valid and float(reward) >= threshold), split="in_dist",
            extras={"valid": valid, "arm": meta.get("arm"),
                    "library_sha256": meta.get("library_sha256"),
                    "task_in_library": short in library_tasks or task in library_tasks,
                    "tool_calls": meta.get("tool_calls"),
                    "tool_errors": meta.get("tool_errors")}))
    return ArmResults(arm=arm, per_query=rows)


# ── the probe ───────────────────────────────────────────────────────


class TerminalBenchProbe(Probe):
    lock_path = G.LOCK_PATH
    known_sha256 = G.KNOWN_LOCK_SHA256

    def arms(self) -> list[str]:
        return ["B0", "FULL"]

    def gates(self, arms: dict[str, ArmResults]):
        return G.compute(arms)

    def run(self, *, out_dir: str | Path, config: str, library: str,
            n_concurrent: int = 4, n_tasks: int | None = None,
            harbor_extra: list[str] | None = None, **kw: Any) -> dict:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        manifest_path = Path(library + ".manifest.json")
        if not manifest_path.exists():
            raise SystemExit("library is not frozen: run `probe freeze --library ...` first")
        manifest = json.loads(manifest_path.read_text())
        live = library_manifest(library)
        if live["library_sha256"] != manifest["library_sha256"]:
            raise SystemExit("[VOID: library changed after freeze] "
                             f"{live['library_sha256']} != {manifest['library_sha256']}")
        proto, ds = self.lock["protocol"], self.lock["datasets"]
        if manifest["entries"] < proto["library"]["min_entries"]:
            raise SystemExit(f"[VOID: empty library] {manifest['entries']} active lessons; "
                             "FULL would be indistinguishable from B0")
        t0 = time.time()
        results: dict[str, ArmResults] = {}
        for arm, spec in self.lock["arms"].items():
            jobs = out / f"jobs-{arm}"
            cmd = harbor_cmd(ds["held_out"], jobs, config=config, memory=spec["memory"],
                             k=proto["samples_per_task"],
                             library=library if spec["memory"] == "frozen" else None,
                             n_concurrent=n_concurrent, n_tasks=n_tasks, extra=harbor_extra)
            (out / f"{arm}.cmd.txt").write_text(" ".join(cmd))
            rc = subprocess.run(cmd).returncode
            if rc != 0:
                raise SystemExit(f"[VOID: harbor exited {rc} for arm {arm}]")
            results[arm] = collect(jobs, arm, set(manifest["source_tasks"]),
                                   proto["pass_threshold"])
        outcomes = self.gates(results)
        verdict = compute_verdict(outcomes, judge_kappa=None, kappa_min=self.kappa_min)
        data = {
            "probe": self.lock["probe"], "lock_sha256": G.load_lock_sha(),
            "verdict": verdict, "judge_kappa": None,
            "library": manifest, "duration_s": round(time.time() - t0),
            "gates": [g.__dict__ for g in outcomes],
            "arms": {name: {"per_query": [q.__dict__ for q in r.per_query]}
                     for name, r in results.items()},
            "pass_rates": {name: {t: v[0] for t, v in G.task_rates(r).items()}
                           for name, r in results.items()},
        }
        (out / "results.json").write_text(json.dumps(data, indent=2))
        return data

    def _stub_arms_for_falsification(self) -> dict[str, ArmResults]:
        """FULL := B0. Forty synthetic tasks, five samples each, identical
        labels in both arms: G0 passes, so only the kill gate can stop it."""
        import random
        rng = random.Random(7)
        k = self.lock["protocol"]["samples_per_task"]
        b0, full = [], []
        for t in range(40):
            p = rng.choice([0.0, 0.2, 0.6, 1.0])
            for i in range(k):
                ok = rng.random() < p
                common = dict(qclass=f"task-{t}", correct=ok)
                b0.append(QueryResult(qid=f"b0-{t}-{i}", **common,
                                      extras={"valid": True, "arm": "off"}))
                full.append(QueryResult(qid=f"full-{t}-{i}", **common,
                                        extras={"valid": True, "arm": "frozen",
                                                "library_sha256": "0" * 64,
                                                "task_in_library": False}))
        return {"B0": ArmResults("B0", b0), "FULL": ArmResults("FULL", full)}

    def falsify(self):
        arms = self._stub_arms_for_falsification()
        outcomes = self.gates(arms)
        return outcomes, compute_verdict(outcomes, judge_kappa=None, kappa_min=self.kappa_min)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="terminal_bench.probe", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("learn", "run"):
        p = sub.add_parser(name)
        p.add_argument("--config", required=True, help="kaos.yaml with model providers")
        p.add_argument("--library", required=True, help="library database path")
        p.add_argument("--out", default="results")
        p.add_argument("-n", "--n-concurrent", type=int, default=4)
        p.add_argument("-l", "--n-tasks", type=int, default=None)
    sub.add_parser("freeze").add_argument("--library", required=True)
    sub.add_parser("falsify")
    sub.add_parser("verify").add_argument("results")
    a = ap.parse_args(argv)
    probe = TerminalBenchProbe()
    if a.cmd == "falsify":
        outcomes, verdict = probe.falsify()
        for g in outcomes:
            print(f"  {g.gate} {'pass' if g.passed else 'FAIL'}  {g.detail}")
        print(verdict)
        ok = verdict.startswith("REJECT") and "G1" in verdict
        print("falsification self-test:", "OK — the harness can kill the feature" if ok
              else "INADMISSIBLE — FULL := B0 was not rejected")
        return 0 if ok else 1
    if a.cmd == "freeze":
        print(json.dumps(freeze_library(a.library), indent=2))
        return 0
    if a.cmd == "verify":
        print(probe.verify(a.results))
        return 0
    if a.cmd in ("learn", "run") and G.retired():
        raise SystemExit(f"this probe's lock is {G.retired()}")
    if a.cmd == "learn":
        ds = probe.lock["datasets"]
        if Path(a.library + ".manifest.json").exists():
            raise SystemExit("this library is already frozen; start a new one")
        cmd = harbor_cmd(ds["development"], Path(a.out) / "jobs-learn", config=a.config,
                         memory="learn", k=1, library=a.library,
                         n_concurrent=a.n_concurrent, n_tasks=a.n_tasks)
        print(" ".join(cmd))
        return subprocess.run(cmd).returncode
    data = probe.run(out_dir=a.out, config=a.config, library=a.library,
                     n_concurrent=a.n_concurrent, n_tasks=a.n_tasks)
    for g in data["gates"]:
        print(f"  {g['gate']} {'pass' if g['passed'] else 'FAIL'}  {g['detail']}")
    print(data["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
