"""Meta-harness candidates (model-written code) run in a child process with a
timeout that is actually enforced, not inside the search process."""

from __future__ import annotations

import asyncio
import os
import time
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.metaharness.benchmarks.base import Problem
from kaos.metaharness.evaluator import HarnessEvaluator
from kaos.metaharness.harness import HarnessCandidate


class _Bench:
    name = "stub"
    objectives = ["+accuracy"]

    def __init__(self, n=2):
        self.n = n

    def get_search_set(self):
        return [Problem(problem_id=f"p{i}", input={"i": i, "text": f"t{i}"},
                        expected="x", metadata={}) for i in range(self.n)]

    def score(self, problem, output):
        return {"accuracy": 1.0 if output.get("prediction") == "x" else 0.0}

    def aggregate_scores(self, per_problem):
        if not per_problem:
            return {}
        return {k: sum(s[k] for s in per_problem) / len(per_problem)
                for k in per_problem[0]}


@pytest.fixture
def afs(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_DREAM_AUTO", "0")
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    k.close()


def _eval(afs, source, *, router=None, timeout=20, n=2, isolation="subprocess"):
    ev = HarnessEvaluator(afs, router=router, benchmark=_Bench(n),
                          timeout_seconds=timeout, isolation=isolation)
    h = HarnessCandidate(harness_id=HarnessCandidate.new_id(), source_code=source)
    return asyncio.run(ev.evaluate(h))


def test_candidate_runs_in_another_process(afs):
    res = _eval(afs, '''
import os
def run(problem):
    return {"prediction": "x", "pid": os.getpid()}
''')
    assert res.error is None
    assert res.scores == {"accuracy": 1.0}
    pids = {p["output"]["pid"] for p in res.per_problem}
    assert len(pids) == 1 and os.getpid() not in pids


def test_candidate_cannot_change_the_search_process(afs, monkeypatch):
    monkeypatch.setenv("KAOS_PROBE_VALUE", "untouched")
    res = _eval(afs, '''
import os, sys, builtins
os.environ["KAOS_PROBE_VALUE"] = "clobbered"
builtins.kaos_candidate_was_here = True
sys.modules["json"] = None
def run(problem):
    return {"prediction": "x"}
''')
    assert res.scores == {"accuracy": 1.0}
    import builtins
    import json
    assert os.environ["KAOS_PROBE_VALUE"] == "untouched"
    assert not hasattr(builtins, "kaos_candidate_was_here")
    assert json.dumps({}) == "{}"


def test_a_hung_candidate_is_killed_and_the_next_problem_still_runs(afs, tmp_path):
    marker = tmp_path / "pids.txt"
    source = f'''
import os, time
def run(problem):
    with open({str(marker)!r}, "a") as f:
        f.write(str(os.getpid()) + "\\n")
    if problem["i"] == 0:
        while True:
            time.sleep(0.05)
    return {{"prediction": "x"}}
'''
    t0 = time.perf_counter()
    res = _eval(afs, source, timeout=1)
    elapsed = time.perf_counter() - t0
    assert elapsed < 10
    assert res.error is None
    assert [p.get("error") for p in res.per_problem] == ["timeout", None]
    assert res.per_problem[1]["correct"] is True
    pids = [int(x) for x in marker.read_text().split()]
    assert len(pids) == 2 and pids[0] != pids[1]      # restarted after the kill
    time.sleep(0.2)
    for pid in pids:
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)                           # no child left behind


def test_sys_exit_or_crash_in_a_candidate_is_one_failed_problem(afs):
    res = _eval(afs, '''
import os
def run(problem):
    if problem["i"] == 0:
        os._exit(7)
    return {"prediction": "x"}
''')
    assert res.error is None
    assert "exited (code 7)" in res.per_problem[0]["error"]
    assert res.per_problem[1]["correct"] is True


def test_exception_in_run_reports_the_candidates_own_traceback(afs):
    res = _eval(afs, '''
def helper():
    raise KeyError("missing-thing")
def run(problem):
    return helper()
''', n=1)
    assert "KeyError" in res.per_problem[0]["error"]
    tb = res.trace[0]["traceback"]
    assert "helper" in tb and "<harness:" in tb


@pytest.mark.parametrize("source,needle", [
    ("def nope(problem):\n    return 1\n", "does not define a run() function"),
    ("def run(problem:\n", "SyntaxError"),
    ("import sys\nsys.exit(3)\n", "SystemExit"),
])
def test_unloadable_candidate_fails_the_evaluation_cleanly(afs, source, needle):
    res = _eval(afs, source)
    assert res.scores == {}
    assert needle in res.error


def test_llm_calls_are_answered_by_the_parent_router(afs):
    seen = []

    class _Client:
        async def chat(self, model, messages, temperature, max_tokens):
            seen.append((model, messages[0]["content"], max_tokens))
            msg = SimpleNamespace(content="x")
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    router = SimpleNamespace(
        fallback_model="m", clients={"m": _Client()},
        models={"m": SimpleNamespace(model_id="model-id", timeout=30)})
    # verify_evaluation also takes the router; keep it out of the way
    import kaos.metaharness.verifier as verifier
    orig = verifier.verify_evaluation
    verifier.verify_evaluation = lambda hid, pp, router=None: orig(hid, pp, router=None)
    try:
        res = _eval(afs, '''
def run(problem):
    return {"prediction": llm("classify " + problem["text"], max_tokens=7)}
''', router=router)
    finally:
        verifier.verify_evaluation = orig
    assert res.error is None, res.error
    assert res.scores == {"accuracy": 1.0}
    assert seen == [("model-id", "classify t0", 7), ("model-id", "classify t1", 7)]


def test_async_run_and_print_do_not_break_the_protocol(afs, capfd):
    res = _eval(afs, '''
import asyncio
async def run(problem):
    print("noise on stdout")
    await asyncio.sleep(0)
    return {"prediction": "x"}
''')
    assert res.scores == {"accuracy": 1.0}


def test_inprocess_mode_is_still_available(afs):
    res = _eval(afs, '''
import os
def run(problem):
    return {"prediction": "x", "pid": os.getpid()}
''', isolation="inprocess")
    assert {p["output"]["pid"] for p in res.per_problem} == {os.getpid()}
    with pytest.raises(ValueError):
        HarnessEvaluator(afs, router=None, benchmark=_Bench(), isolation="docker")
