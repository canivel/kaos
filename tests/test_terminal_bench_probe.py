"""Terminal-Bench probe: lock integrity, gates, falsification, collection."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))

from kaos.eval.harness import LockTamperError, compute_verdict, load_lock  # noqa: E402
from kaos.eval.harness.types import ArmResults, QueryResult  # noqa: E402
from terminal_bench import gates as G  # noqa: E402
from terminal_bench.probe import TerminalBenchProbe, collect  # noqa: E402

SHA = "a" * 64


def arm(name, rates: dict[str, list[int]], **extra):
    rows = []
    for task, labels in rates.items():
        for i, ok in enumerate(labels):
            ex = {"valid": True, "arm": "off"} if name == "B0" else \
                {"valid": True, "arm": "frozen", "library_sha256": SHA, "task_in_library": False}
            ex.update(extra.get(task, {}))
            rows.append(QueryResult(qid=f"{name}-{task}-{i}", qclass=task, correct=bool(ok),
                                    extras=ex))
    return ArmResults(name, rows)


def verdict(b0, full):
    out = G.compute({"B0": b0, "FULL": full})
    return compute_verdict(out, judge_kappa=None), {g.gate: g for g in out}


def tasks(n, labels):
    return {f"t{i}": list(labels) for i in range(n)}


def test_lock_is_registered_and_tamper_evident(tmp_path):
    assert G.load()["probe"] == "terminal-bench-harness-learning"
    edited = tmp_path / "ISA.lock.json"
    edited.write_text(G.LOCK_PATH.read_text().replace("0.03", "0.001"))
    with pytest.raises(LockTamperError):
        load_lock(edited, G.KNOWN_LOCK_SHA256)


def test_falsification_full_equals_b0_is_rejected_on_g1():
    outcomes, v = TerminalBenchProbe().falsify()
    assert v == "REJECT: kill gate(s) failed: G1"
    assert {g.gate: g.passed for g in outcomes} == {"G0": True, "G1": False, "G2": True, "G3": True}


def test_accept_when_learning_clearly_helps():
    b0 = {**tasks(20, [0, 0, 0, 0, 0]), **{f"s{i}": [1, 1, 1, 1, 1] for i in range(20)}}
    full = {**tasks(20, [1, 1, 1, 0, 0]), **{f"s{i}": [1, 1, 1, 1, 1] for i in range(20)}}
    v, g = verdict(arm("B0", b0), arm("FULL", full))
    assert v == "ACCEPT" and "+0.3000" in g["G1"].detail


def test_noise_sized_gain_is_rejected():
    b0 = {**tasks(39, [1, 0, 1, 0, 0]), "x": [0, 0, 0, 0, 0]}
    full = {**tasks(39, [1, 0, 1, 0, 0]), "x": [1, 0, 0, 0, 0]}     # +0.005 mean
    v, g = verdict(arm("B0", b0), arm("FULL", full))
    assert v.startswith("REJECT") and not g["G1"].passed


def test_leakage_and_regression_are_kill_gates():
    b0 = {**tasks(20, [0, 0, 0, 0, 0]), **{f"s{i}": [1, 1, 1, 1, 1] for i in range(20)}}
    full_ok = {**tasks(20, [1, 1, 1, 1, 1]), **{f"s{i}": [1, 1, 1, 1, 1] for i in range(20)}}
    v, g = verdict(arm("B0", b0), arm("FULL", full_ok, t0={"task_in_library": True}))
    assert v == "REJECT: kill gate(s) failed: G2" and "t0" in g["G2"].detail
    # FULL gains a lot but breaks 5 of the 20 tasks B0 solved -> 75% retention
    full_reg = {**tasks(20, [1, 1, 1, 1, 1]),
                **{f"s{i}": ([0, 0, 0, 0, 0] if i < 5 else [1, 1, 1, 1, 1]) for i in range(20)}}
    v, g = verdict(arm("B0", b0), arm("FULL", full_reg))
    assert v == "REJECT: kill gate(s) failed: G3" and "15/20" in g["G3"].detail


def test_sanity_failures_void_the_run():
    good = {**tasks(20, [0, 0, 0, 0, 0]), **{f"s{i}": [1, 1, 1, 1, 1] for i in range(20)}}
    assert verdict(arm("B0", tasks(40, [0, 0, 0, 0, 0])),
                   arm("FULL", tasks(40, [1, 1, 1, 1, 1])))[0].startswith("VOID")  # dead baseline
    assert verdict(arm("B0", tasks(5, [1, 0, 1, 0, 1])),
                   arm("FULL", tasks(5, [1, 1, 1, 1, 1])))[0].startswith("VOID")   # too few tasks
    two = arm("FULL", good, t0={"library_sha256": "b" * 64})
    assert verdict(arm("B0", good), two)[0].startswith("VOID")                     # two libraries
    assert verdict(arm("B0", good), arm("FULL", {k: v for k, v in good.items() if k != "t0"})
                   )[0].startswith("VOID")                                        # task sets differ
    thin = arm("B0", {k: v[:2] for k, v in good.items()})
    assert verdict(thin, arm("FULL", good))[0].startswith("VOID")                  # too few samples


def test_collect_reads_harbor_trial_results(tmp_path):
    def trial(name, task, reward, meta, exc=None):
        d = tmp_path / "job1" / name
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps({
            "task_name": task, "trial_name": name, "exception_info": exc,
            "verifier_result": {"rewards": {"reward": reward}} if reward is not None else None,
            "agent_result": {"metadata": {"kaos": meta}}}))
    trial("a__1", "tb/fix-git", 1.0, {"arm": "frozen", "library_sha256": SHA, "tool_calls": 4})
    trial("a__2", "tb/fix-git", 0.0, {"arm": "frozen", "library_sha256": SHA})
    trial("b__1", "tb/build-x", None, {"arm": "frozen", "library_sha256": SHA}, exc={"type": "Timeout"})
    r = collect(tmp_path, "FULL", {"build-x"}, 1.0)
    by = {q.qid: q for q in r.per_query}
    assert by["a__1"].correct and not by["a__2"].correct and by["a__1"].qclass == "fix-git"
    assert by["b__1"].extras["valid"] is False and not by["b__1"].correct
    assert by["b__1"].extras["task_in_library"] is True
    assert G.task_rates(r) == {"fix-git": (0.5, 2)}      # invalid trials are not counted


def test_verify_recomputes_the_stored_verdict(tmp_path):
    p = TerminalBenchProbe()
    arms = p._stub_arms_for_falsification()
    path = tmp_path / "results.json"
    path.write_text(json.dumps({
        "verdict": "REJECT: kill gate(s) failed: G1", "judge_kappa": None,
        "arms": {n: {"per_query": [q.__dict__ for q in a.per_query]} for n, a in arms.items()}}))
    assert p.verify(path) == "REJECT: kill gate(s) failed: G1"


def test_the_retired_lock_refuses_to_learn_or_run_and_says_why(capsys):
    """Retired unrun on 2026-12-10: the lock stays registered and its
    self-test still works, but no trial may be started under it."""
    from terminal_bench.probe import main
    assert G.retired() and "retired unrun" in G.retired()
    for cmd in ("learn", "run"):
        with pytest.raises(SystemExit) as stop:
            main([cmd, "--config", "kaos.yaml", "--library", "lib.db"])
        assert "retired unrun on 2026-12-10" in str(stop.value)
    assert main(["falsify"]) == 0                    # the record is still checkable
