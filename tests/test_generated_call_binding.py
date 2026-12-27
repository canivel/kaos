"""Evidence for repairing argument shape must predate the generated patch."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from kaos.harness import factory_inputs
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import Workspace
from tests import test_factory as fixtures
from tests.test_harness_session import ScriptedRouter, reply

setup = fixtures.setup
SOURCE = "def score(values): return len(values)\n"
TEST = "from metric import score\nassert score([])==0 and score([9])==1\n"
CASE = dict(file="metric.py", call="score", args=[], expect=0)


@pytest.mark.asyncio
async def test_empty_list_call_is_bound_in_the_plan_before_worker_edits(setup):
    root, factory, _ = setup
    (root / "metric.py").write_text(SOURCE)
    (root / "smoke.py").write_text(TEST)
    unit = dict(brief="Correct the metric", files=["metric.py"], examples=[CASE])
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit])))])
    factory.backend = lambda _: NativeBackend(router, model="local")
    plan = await factory.plan(
        str(root), "Correct this metric.", "local", "review", _verify="python -B smoke.py"
    )
    assert plan["assignments"][0]["examples"] == [dict(CASE, args=[[]])]
    assert plan["example_audit"]["bound_calls"] == 1
    assert len(router.seen) == 1 and (root / "smoke.py").read_text() == TEST


@pytest.mark.parametrize(
    ("target", "assertion", "allow", "hooks", "extra"),
    [
        ("def score(): return 0", TEST, True, None, None),
        ("def score(v=None): return 0", TEST, True, None, None),
        ("def score(v,*a): return 0", TEST, True, None, None),
        ("def score(a,b): return 0", TEST, True, None, None),
        ("def score(a,*,b): return 0", TEST, True, None, None),
        (SOURCE + "score = other", TEST, True, None, None),
        (SOURCE, TEST.replace("metric", "another"), True, None, None),
        (SOURCE, TEST.replace("==0", "==False"), True, None, None),
        (SOURCE, TEST.replace("and", "or"), True, None, None),
        (SOURCE, TEST + "assert score([])==1", True, None, None),
        (SOURCE, TEST.replace("[]", "[0]"), True, None, None),
        (SOURCE, TEST, False, None, None),
        (SOURCE, TEST, True, True, None),
        (SOURCE, TEST, True, None, dict(CASE, args=[[]])),
        (SOURCE, "invalid syntax!", True, None, None),
    ],
)
@pytest.mark.asyncio
async def test_no_guessing(tmp_path, target, assertion, allow, hooks, extra, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "work"
    root.mkdir()
    (root / "metric.py").write_text(target)
    (root / "test.py").write_text(assertion)
    perms = SimpleNamespace(decide=AsyncMock(return_value=allow))
    case = CASE.copy()
    unit = SimpleNamespace(examples=[case] + ([extra] if extra else []))
    with Workspace(root, network=False) as ws:
        assert not await factory_inputs.bind_predicted_lists(
            ws, [unit], ["python test.py"], perms, hooks
        )
    assert case == CASE


@pytest.mark.asyncio
async def test_unwrapped_nonempty_list_requires_exact_owner_evidence(setup):
    root, _, _ = setup
    (root / "metric.py").write_text(SOURCE)
    (root / "probe.py").write_text("from metric import score\nassert score([4,9]) == 2\n")
    perms = SimpleNamespace(decide=AsyncMock(return_value=True))
    case = dict(CASE, args=[4, 9], expect=2)
    unit = SimpleNamespace(examples=[case])
    with Workspace(root, network=False) as ws:
        assert (
            await factory_inputs.bind_predicted_lists(ws, [unit], ["python probe.py"], perms, None)
            == 1
        )
    assert case["args"] == [[4, 9]]
