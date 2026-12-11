"""Team-memory probe: does a teammate's memory help a member who has their own?

    # 1. one library on DEVELOPMENT tasks, as in the terminal_bench probe
    python -m terminal_bench.probe learn  --config kaos.yaml --library lib.db
    python -m terminal_bench.probe freeze --library lib.db
    # 2. split it between two members and carry A's half to B through a git
    #    repository of team files (no model is called)
    python -m team_memory.probe build   --library lib.db --out team/
    # 3. gate-first self-test — must print REJECT (G1)
    python -m team_memory.probe falsify
    # 4. the binding run on held-out tasks, three arms
    python -m team_memory.probe run     --config kaos.yaml --out team/
    # 5. re-derive the verdict from the saved labels
    python -m team_memory.probe verify  team/results.json

Run from the repository's ``benchmarks/`` directory (or with it on PYTHONPATH)
in an environment that has both ``kaos-harness`` and ``harbor`` installed.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from kaos.eval.harness import Probe, compute_verdict
from kaos.eval.harness.types import ArmResults, QueryResult

from team_memory import gates as G
from terminal_bench.probe import SCOPE, collect, harbor_cmd, library_manifest


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=probe",
                    "-c", "user.email=probe@localhost", *args],
                   check=True, capture_output=True)


def _lessons(db: str) -> list[dict]:
    from kaos.core import Kaos
    from kaos.harness.bank import MemoryBank
    k = Kaos(db)
    try:
        return MemoryBank(k._get_conn).entries(SCOPE, kind="lesson", status="active",
                                               limit=100000)
    finally:
        k.close()


def _task(e: dict) -> str:
    s = e.get("subject") or ""
    return s.split("task:", 1)[1] if s.startswith("task:") else ""


def build(library_db: str, out_dir: str | Path) -> dict:
    """Split the frozen library between two members by the pre-registered
    rule, have A share through team files in a git repository, have B clone
    and import, and write the manifest. Deterministic; calls no model."""
    from kaos.core import Kaos
    from kaos.harness import shared
    from kaos.harness.bank import MemoryBank
    out = Path(out_dir)
    if (out / "manifest.json").exists():
        raise SystemExit("this directory already holds a build; start a new one")
    out.mkdir(parents=True, exist_ok=True)
    lessons = sorted(_lessons(library_db), key=lambda e: e["entry_id"])
    tasks = sorted({_task(e) for e in lessons if _task(e)})
    side = {t: "a" if i % 2 == 0 else "b" for i, t in enumerate(tasks)}
    banks: dict[str, Any] = {}
    for who in ("a", "b"):
        k = Kaos(str(out / f"{who}.db"))
        bank = MemoryBank(k._get_conn)
        for e in lessons:
            if side.get(_task(e)) == who:
                bank.apply(SCOPE, {"operation": "ADD", "layer": e["layer"], "kind": "lesson",
                                   "subject": e["subject"], "text": e["text"]},
                           _entry_id=e["entry_id"])
        banks[who] = (k, bank)
    # A shares: files in a repository, committed to its default branch
    origin, a_repo, b_repo = out / "team.git", out / "a-repo", out / "b-repo"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(a_repo)], check=True,
                   capture_output=True)
    _git(a_repo, "checkout", "-q", "-b", "main")
    shared.init(a_repo, "probe")
    shared_now = shared.share(banks["a"][1], SCOPE, a_repo)
    if shared_now["refused"]:
        raise SystemExit(f"[VOID: {len(shared_now['refused'])} of A's lessons were refused "
                         "by the secret check; transport would not be lossless]")
    _git(a_repo, "add", "-A")
    _git(a_repo, "commit", "-q", "-m", "team memory")
    _git(a_repo, "push", "-q", "-u", "origin", "main")
    # B imports into a copy of their own bank
    subprocess.run(["git", "clone", "-q", str(origin), str(b_repo)], check=True,
                   capture_output=True)
    for k, _ in banks.values():
        k.close()
    shutil.copyfile(out / "b.db", out / "b_team.db")
    k = Kaos(str(out / "b_team.db"))
    try:
        got = shared.sync(MemoryBank(k._get_conn), SCOPE, b_repo)
    finally:
        k.close()
    a_texts = {e["text"] for e in _lessons(str(out / "a.db"))}
    team_texts = {e["text"] for e in _lessons(str(out / "b_team.db"))}
    personal, team = library_manifest(str(out / "b.db")), library_manifest(str(out / "b_team.db"))
    manifest = {
        "source_library_sha256": library_manifest(library_db)["library_sha256"],
        "personal_sha256": personal["library_sha256"], "team_sha256": team["library_sha256"],
        "entries": {"a": len(a_texts), "b": personal["entries"], "b_team": team["entries"]},
        "imported": got["imported"],
        "transport_lossless": bool(a_texts) and a_texts <= team_texts,
        "source_tasks": sorted(set(personal["source_tasks"]) | set(team["source_tasks"])),
        "tasks_a": sorted(t for t, s in side.items() if s == "a"),
        "tasks_b": sorted(t for t, s in side.items() if s == "b"),
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


class TeamMemoryProbe(Probe):
    lock_path = G.LOCK_PATH
    known_sha256 = G.KNOWN_LOCK_SHA256

    def arms(self) -> list[str]:
        return ["B0", "PERSONAL", "TEAM"]

    def gates(self, arms: dict[str, ArmResults], manifest: dict | None = None):
        return G.compute(arms, manifest if manifest is not None
                         else getattr(self, "_manifest", None))

    def run(self, *, out_dir: str | Path, config: str, n_concurrent: int = 4,
            n_tasks: int | None = None, harbor_extra: list[str] | None = None,
            **kw: Any) -> dict:
        out = Path(out_dir)
        path = out / "manifest.json"
        if not path.exists():
            raise SystemExit("nothing is built here: run `probe build --library ...` first")
        manifest = json.loads(path.read_text())
        for name, key in (("b", "personal_sha256"), ("b_team", "team_sha256")):
            if library_manifest(str(out / f"{name}.db"))["library_sha256"] != manifest[key]:
                raise SystemExit(f"[VOID: library {name} changed after the build]")
        need = self.lock["protocol"]["library"]["min_entries_per_member"]
        if min(manifest["entries"]["a"], manifest["entries"]["b"]) < need:
            raise SystemExit("[VOID: a member has no lessons] TEAM and PERSONAL would not "
                             "be a comparison of anything")
        if not manifest["transport_lossless"]:
            raise SystemExit("[VOID: member A's lessons did not all arrive in B's bank]")
        proto, ds = self.lock["protocol"], self.lock["datasets"]
        t0 = time.time()
        results: dict[str, ArmResults] = {}
        for arm, spec in self.lock["arms"].items():
            jobs = out / f"jobs-{arm}"
            library = str(out / f"{spec['library']}.db") if spec.get("library") else None
            cmd = harbor_cmd(ds["held_out"], jobs, config=config, memory=spec["memory"],
                             k=proto["samples_per_task"], library=library,
                             n_concurrent=n_concurrent, n_tasks=n_tasks, extra=harbor_extra)
            (out / f"{arm}.cmd.txt").write_text(" ".join(cmd))
            rc = subprocess.run(cmd).returncode
            if rc != 0:
                raise SystemExit(f"[VOID: harbor exited {rc} for arm {arm}]")
            results[arm] = collect(jobs, arm, set(manifest["source_tasks"]),
                                   proto["pass_threshold"])
        outcomes = self.gates(results, manifest)
        verdict = compute_verdict(outcomes, judge_kappa=None, kappa_min=self.kappa_min)
        data = {
            "probe": self.lock["probe"], "lock_sha256": G.load_lock_sha(),
            "verdict": verdict, "judge_kappa": None, "manifest": manifest,
            "duration_s": round(time.time() - t0),
            "gates": [g.__dict__ for g in outcomes],
            "arms": {name: {"per_query": [q.__dict__ for q in r.per_query]}
                     for name, r in results.items()},
        }
        (out / "results.json").write_text(json.dumps(data, indent=2))
        return data

    STUB_MANIFEST = {"personal_sha256": "1" * 64, "team_sha256": "2" * 64,
                     "transport_lossless": True}

    def _stub_arms_for_falsification(self) -> dict[str, ArmResults]:
        """TEAM := PERSONAL. Forty synthetic tasks, five samples each, with
        identical labels in the two memory arms: G0 passes, so only the kill
        gate can stop it."""
        import random
        rng = random.Random(9)
        k = self.lock["protocol"]["samples_per_task"]
        rows: dict[str, list[QueryResult]] = {"B0": [], "PERSONAL": [], "TEAM": []}
        for t in range(40):
            p = rng.choice([0.0, 0.2, 0.6, 1.0])
            for i in range(k):
                ok = rng.random() < p
                rows["B0"].append(QueryResult(qid=f"b0-{t}-{i}", qclass=f"task-{t}",
                                              correct=ok,
                                              extras={"valid": True, "arm": "off"}))
                for name, sha in (("PERSONAL", "1" * 64), ("TEAM", "2" * 64)):
                    rows[name].append(QueryResult(
                        qid=f"{name}-{t}-{i}", qclass=f"task-{t}", correct=ok,
                        extras={"valid": True, "arm": "frozen", "library_sha256": sha,
                                "task_in_library": False}))
        return {n: ArmResults(n, r) for n, r in rows.items()}

    def falsify(self):
        outcomes = self.gates(self._stub_arms_for_falsification(), self.STUB_MANIFEST)
        return outcomes, compute_verdict(outcomes, judge_kappa=None, kappa_min=self.kappa_min)

    def verify(self, results_path: str | Path) -> str:
        self._manifest = json.loads(Path(results_path).read_text()).get("manifest") or {}
        return super().verify(results_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="team_memory.probe", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--library", required=True, help="the frozen library database")
    b.add_argument("--out", required=True)
    r = sub.add_parser("run")
    r.add_argument("--config", required=True, help="kaos.yaml with model providers")
    r.add_argument("--out", required=True, help="the directory `build` wrote")
    r.add_argument("-n", "--n-concurrent", type=int, default=4)
    r.add_argument("-l", "--n-tasks", type=int, default=None)
    sub.add_parser("falsify")
    sub.add_parser("verify").add_argument("results")
    a = ap.parse_args(argv)
    probe = TeamMemoryProbe()
    if a.cmd == "falsify":
        outcomes, verdict = probe.falsify()
        for g in outcomes:
            print(f"  {g.gate} {'pass' if g.passed else 'FAIL'}  {g.detail}")
        print(verdict)
        ok = verdict.startswith("REJECT") and "G1" in verdict
        print("falsification self-test:", "OK — the harness can kill the feature" if ok
              else "INADMISSIBLE — TEAM := PERSONAL was not rejected")
        return 0 if ok else 1
    if a.cmd == "build":
        if not Path(a.library + ".manifest.json").exists():
            raise SystemExit("the library is not frozen: run "
                             "`python -m terminal_bench.probe freeze --library ...` first")
        print(json.dumps(build(a.library, a.out), indent=2))
        return 0
    if a.cmd == "verify":
        print(probe.verify(a.results))
        return 0
    data = probe.run(out_dir=a.out, config=a.config, n_concurrent=a.n_concurrent,
                     n_tasks=a.n_tasks)
    for g in data["gates"]:
        print(f"  {g['gate']} {'pass' if g['passed'] else 'FAIL'}  {g['detail']}")
    print(data["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
