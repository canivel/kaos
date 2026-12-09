"""Team-memory probe: lock integrity, gates, falsification, the two-member build."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))

from kaos.eval.harness import LockTamperError, compute_verdict, load_lock  # noqa: E402
from kaos.eval.harness.types import ArmResults, QueryResult  # noqa: E402
from team_memory import gates as G  # noqa: E402
from team_memory.probe import SCOPE, TeamMemoryProbe, build  # noqa: E402

P, T = "1" * 64, "2" * 64
MANIFEST = {"personal_sha256": P, "team_sha256": T, "transport_lossless": True}


def arm(name, labels: dict[str, list[int]], **extra):
    base = {"B0": {"valid": True, "arm": "off"},
            "PERSONAL": {"valid": True, "arm": "frozen", "library_sha256": P,
                         "task_in_library": False},
            "TEAM": {"valid": True, "arm": "frozen", "library_sha256": T,
                     "task_in_library": False}}[name]
    return ArmResults(name, [
        QueryResult(qid=f"{name}-{t}-{i}", qclass=t, correct=bool(ok),
                    extras={**base, **extra.get(t, {})})
        for t, ls in labels.items() for i, ok in enumerate(ls)])


def tasks(n, labels):
    return {f"t{i}": list(labels) for i in range(n)}


def verdict(b0, personal, team, manifest=MANIFEST):
    out = G.compute({"B0": arm("B0", b0), "PERSONAL": personal, "TEAM": team}, manifest)
    return compute_verdict(out, judge_kappa=None), {g.gate: g for g in out}


def test_lock_is_registered_and_tamper_evident(tmp_path):
    assert G.load()["probe"] == "team-memory-harness"
    edited = tmp_path / "ISA.lock.json"
    edited.write_text(G.LOCK_PATH.read_text().replace("0.03", "0.0"))
    with pytest.raises(LockTamperError):
        load_lock(edited, G.KNOWN_LOCK_SHA256)


def test_falsification_team_equals_personal_is_rejected_on_g1():
    outcomes, v = TeamMemoryProbe().falsify()
    assert v.startswith("REJECT") and "G1" in v
    assert {g.gate: g.passed for g in outcomes} == {"G0": True, "G1": False, "G2": True,
                                                    "G3": True}


def test_accept_only_when_the_team_adds_to_personal_memory():
    half = tasks(40, [1, 1, 0, 0, 0])
    v, g = verdict(half, arm("PERSONAL", half), arm("TEAM", tasks(40, [1, 1, 1, 1, 0])))
    assert v.startswith("ACCEPT"), v
    # better than no memory, but no better than what the member already had
    v, g = verdict(tasks(40, [0, 0, 0, 0, 1]), arm("PERSONAL", half), arm("TEAM", half))
    assert v.startswith("REJECT") and not g["G1"].passed


def test_leakage_and_regression_are_kill_gates():
    base = tasks(40, [1, 1, 1, 0, 0])
    leaky = arm("TEAM", tasks(40, [1, 1, 1, 1, 1]), t0={"task_in_library": True})
    v, g = verdict(base, arm("PERSONAL", base), leaky)
    assert v.startswith("REJECT") and not g["G2"].passed
    worse = {**tasks(30, [1, 1, 1, 1, 1]), **{f"t{i}": [0, 0, 0, 0, 0] for i in range(30, 40)}}
    v, g = verdict(base, arm("PERSONAL", base), arm("TEAM", worse))
    assert not g["G3"].passed


def test_sanity_failures_void_the_run():
    base = tasks(40, [1, 1, 0, 0, 0])
    good = arm("TEAM", tasks(40, [1, 1, 1, 1, 0]))
    for manifest in ({**MANIFEST, "transport_lossless": False},
                     {**MANIFEST, "team_sha256": P},
                     {**MANIFEST, "team_sha256": "f" * 64}, {}):
        assert verdict(base, arm("PERSONAL", base), good, manifest)[0].startswith("VOID")
    assert verdict(tasks(10, [1, 0, 0, 0, 0]), arm("PERSONAL", tasks(10, [1, 0, 0, 0, 0])),
                   arm("TEAM", tasks(10, [1, 1, 1, 1, 1])))[0].startswith("VOID")
    assert verdict(tasks(40, [0, 0, 0, 0, 0]), arm("PERSONAL", base), good)[0].startswith("VOID")


def test_build_splits_the_library_and_carries_one_half_through_git(tmp_path, monkeypatch):
    from kaos.core import Kaos
    from kaos.harness.bank import MemoryBank
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    lib = str(tmp_path / "lib.db")
    k = Kaos(lib)
    bank = MemoryBank(k._get_conn)
    for task in ("alpha", "bravo", "charlie", "delta"):
        for n in range(2):
            bank.add(SCOPE, "record", f"Lesson {n} learned on {task}.", kind="lesson",
                     subject=f"task:{task}")
    k.close()
    m = build(lib, tmp_path / "team")
    assert m["tasks_a"] == ["alpha", "charlie"] and m["tasks_b"] == ["bravo", "delta"]
    assert m["entries"] == {"a": 4, "b": 4, "b_team": 8} and m["imported"] == 4
    assert m["transport_lossless"] and m["personal_sha256"] != m["team_sha256"]
    files = list((tmp_path / "team/a-repo/.kaos/team/memory").glob("*/*.json"))
    assert {json.loads(f.read_text())["subject"] for f in files} == \
        {"task:alpha", "task:charlie"}
    with pytest.raises(SystemExit):
        build(lib, tmp_path / "team")                    # a build is made once


def test_verify_recomputes_the_stored_verdict(tmp_path):
    base = tasks(40, [1, 1, 0, 0, 0])
    arms = {"B0": arm("B0", base), "PERSONAL": arm("PERSONAL", base),
            "TEAM": arm("TEAM", tasks(40, [1, 1, 1, 1, 0]))}
    out = G.compute(arms, MANIFEST)
    path = tmp_path / "results.json"
    path.write_text(json.dumps({
        "verdict": compute_verdict(out, judge_kappa=None), "judge_kappa": None,
        "manifest": MANIFEST,
        "arms": {n: {"per_query": [q.__dict__ for q in a.per_query]} for n, a in arms.items()}}))
    assert TeamMemoryProbe().verify(path).startswith("ACCEPT")
