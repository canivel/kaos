import json
import shutil

import pytest

from kaos.harness import acceptance_examples as cases, factory_simple
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import detect_sandbox
from tests import test_factory as fixtures
from tests.test_factory import Editor, VERIFY

from tests.test_harness_session import ScriptedRouter, reply

setup = fixtures.setup
EXAMPLE = {"file": "resume.py", "call": "advance", "args": [2, 3], "expect": 3}
sandbox = pytest.mark.skipif(detect_sandbox() == "none", reason="needs an offline sandbox")


@pytest.mark.parametrize("bad", [
    {"file": "../resume.py"}, {"file": "/tmp/x.py"}, {"file": "foo.py;exit"},
    {"call": "__import__"}, {"args": "void"}, {"expect": float("nan")}, {"command": "ls"},
])
def test_data_only(bad):
    with pytest.raises(ValueError):
        cases.validate([{**EXAMPLE, **bad}])
    with pytest.raises(ValueError):
        cases.validate([EXAMPLE, {**EXAMPLE, "expect": 5}])
    assert not cases.equal([True], [1])
    assert cases.equal({"a": [1.0]}, {"a": [1]})


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["passed", "failed", "unverified"])
async def test_planner_and_factory(setup, status):
    root, factory, agents = setup
    unit = dict(brief="Handle duplicate positions", files=["resume.py"], examples=[EXAMPLE])
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit])))])
    factory.backend = lambda _: NativeBackend(router, model="local")
    plan = await factory.plan(str(root), "Keep the maximum acknowledgment.", "a", "off")
    assert plan["assignments"][0]["examples"] == [EXAMPLE]
    factory.backend = agents.__getitem__
    agents["a"] = Editor({"resume.py": {
        "passed": "def advance(a,b): return max(a,b)",
        "failed": "def advance(a,b): return a + b",
        "unverified": "def skip(a,b): return 3",
    }[status] + "\n"})
    run = factory.start(str(root), "Fix uploads", plan["assignments"], VERIFY, "off")
    await factory.wait(run["id"])
    assert run["example_results"][0]["status"] == status, run.get("error")
    assert run["state"] == ("review" if status == "passed" else "failed")
    assert '"expect":' not in agents["a"].prompts[0]
    assert not list(root.glob(".kaos*probe*"))


@sandbox
@pytest.mark.asyncio
async def test_simple_examples_and_scoped_retry(setup, monkeypatch):
    from unittest.mock import AsyncMock
    root, factory, agents = setup
    edits = Editor({"resume.py": "def advance(a,b): return a+b  # wrong\n"},
                   {"resume.py": "def advance(a,b): return max(a,b)\n"})
    agents["a"] = edits
    (root / "smoke.py").write_text("import resume\n")
    jobs = [{"task": "Edit resume.py", "examples": [EXAMPLE]}]
    monkeypatch.setattr(factory, "plan", AsyncMock(return_value={"assignments": jobs}))
    run = await factory_simple.start(factory, str(root), "Make uploads resumable", "a", "off",
                                     approved=True, retry_acceptance=True)
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert run["recovery"]["status"] == "passed"
    assert len(edits.prompts) == 2 and '"expect":3' in edits.prompts[1]


@sandbox
@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
async def test_js_combined(setup):
    root, factory, agents = setup
    agents["c"] = Editor({"calc.mjs": "export const fee = async x => ({fee:x*2});"})
    sample = dict(file="calc.mjs", call="fee", args=[2], expect={"fee": 4})
    jobs = [dict(model="c", task="Build fee calculation", examples=json.dumps([sample]))]
    run = factory.start(str(root), "Fees", jobs, VERIFY, "off")
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert run["example_results"][0]["status"] == "passed"


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["auto", "review", "off"])
async def test_proof_after_apply_and_replay_without_prompt_injection(setup, mode):
    root, factory, agents = setup
    agents["a"] = Editor({"resume.py": "def advance(a,b): return max(a,b)\n"})
    jobs = [dict(model="a", task="Fix the upload position", examples=[EXAMPLE])]
    run = factory.start(str(root), "Handle retries", jobs, VERIFY, mode)
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert not cases.library(factory.afs, run["scope"], False)
    await factory.apply(run["id"], mode)
    assert run["state"] == "applied" and not run["error"]
    if mode == "off":
        assert not cases.library(factory.afs, run["scope"], False)
        return
    if mode == "review":
        assert not cases.library(factory.afs, run["scope"])
        cases.status(factory.afs, run["scope"], run["id"], "active")
    assert cases.library(factory.afs, run["scope"])[0]["examples"] == [EXAMPLE]
    agents["b"] = Editor({"resume.py": "def advance(a,b): return a+b\n"})
    later = factory.start(str(root), "Refactor", [dict(task="Refactor", model="b")], VERIFY, mode)
    await factory.wait(later["id"])
    assert later["state"] == "failed", later["error"]
    assert later["example_results"][0]["saved"] and later["example_results"][0]["status"] == "failed"
    assert '"expect":' not in agents["b"].prompts[0]
    with pytest.raises(ValueError, match="Conflicting examples"):
        factory.start(str(root), "Change", [dict(task="Change", model="b",
                      examples=[{**EXAMPLE, "expect": 5}])], VERIFY, mode)
    cases.status(factory.afs, run["scope"], run["id"], "retired")
    assert not cases.library(factory.afs, run["scope"])


@sandbox
@pytest.mark.asyncio
async def test_missing_original_cannot_qualify_a_check(setup):
    root, factory, agents = setup
    agents["a"] = Editor({"new.py": "def advance(a,b): return max(a,b)\n"})
    jobs = [dict(model="a", task="Implement advances", examples=[{**EXAMPLE, "file": "new.py"}])]
    run = factory.start(str(root), "Handle retries", jobs, VERIFY, "auto")
    await factory.wait(run["id"])
    assert run["state"] == "review" and not run["qualified_examples"]


@sandbox
@pytest.mark.asyncio
async def test_simple_includes_planning_in_total_budget(setup):
    root, factory, _ = setup
    (root / "smoke.py").write_text("import resume\n")
    unit = dict(brief="Handle acknowledgments", files=["resume.py"], examples=[EXAMPLE])
    planner = ScriptedRouter([
        reply(calls=[("read_file", {"path": "resume.py"})]),
        reply(json.dumps(dict(units=[unit]))),
    ])
    workers = Editor({"resume.py": "def advance(a,b): return max(a,b)\n"})
    backends = iter([NativeBackend(planner, model="local"), workers])
    factory.backend = lambda _: next(backends)
    run = await factory_simple.start(factory, str(root), "Return the larger position", "local",
                                     "auto", "12 calls", approved=True)
    await factory.wait(run["id"])
    assert "JSON plan now" in planner.seen[-1][-1]["content"]
    assert run["state"] == "review", run["error"]
    assert run["usage"]["calls"] == 2
    assert run["example_results"][0]["status"] == "passed"


@sandbox
@pytest.mark.asyncio
async def test_correct_bad_assumption_without_rebuilding(setup):
    root, factory, agents = setup
    agents["a"] = Editor({"resume.py": "def advance(a,b): return max(a,b)\n"})
    jobs = [dict(model="a", task="Update calculation",
                 examples=[{**EXAMPLE, "expect": 99}, EXAMPLE | {"args": [1, 3]}])]
    run = factory.start(str(root), "Keep the larger position", jobs, VERIFY, "off")
    await factory.wait(run["id"])
    assert run["example_review"] and run["state"] == "failed"
    assert [r["status"] for r in run["example_results"]] == ["failed", "passed"]
    again = factory.recheck(run["id"], "off", revised_examples=[[EXAMPLE]])
    await factory.wait(again["id"])
    assert again["state"] == "review", again.get("error")
    assert again["example_results"][0]["status"] == "passed"
    assert again["patch"] == run["patch"] and len(agents["a"].prompts) == 1
    assert not again["usage"]["calls"]
    assert run["workers"][0]["examples"][0]["expect"] == 99


@sandbox
@pytest.mark.asyncio
async def test_failure_does_not_hide_another_result(setup):
    root, factory, agents = setup
    agents["a"] = Editor({"resume.py": "def advance(a,b): return max(a,b)\n"})
    jobs = [dict(model="a", task="Update", examples=[EXAMPLE, {**EXAMPLE, "call": "missing"}])]
    run = factory.start(str(root), "Update", jobs, VERIFY, "off")
    await factory.wait(run["id"])
    assert [r["status"] for r in run["example_results"]] == ["passed", "unverified"]
    assert run["state"] == "failed"


@pytest.mark.asyncio
async def test_only_share_small_explicit_documents(setup):
    from unittest.mock import AsyncMock
    from kaos.harness.workspace import Workspace
    root, _, _ = setup
    p = root / "requirements.md"
    p.write_text("The maximum position wins.")
    perms = AsyncMock()
    perms.decide.return_value = True
    with Workspace(root) as ws:
        goal = "Follow requirements.md"
        assert not await cases.brief(ws, "Do not follow requirements.md", perms, None)
        assert not await cases.brief(ws, goal + ".bak", perms, None)
        assert "maximum" in await cases.brief(ws, goal + ".", perms, None)
        assert not await cases.brief(ws, goal, perms, True)
        assert "maximum" in await cases.brief(ws, goal, perms, None)
        perms.decide.return_value = False
        assert not await cases.brief(ws, goal, perms, None)
        perms.decide.return_value = True
        p.write_text("a"*1501)
        assert not await cases.brief(ws, goal, perms, None)


@sandbox
@pytest.mark.asyncio
async def test_disagreeing_example_cannot_override_owner_or_spend_another_turn(setup):
    root, factory, agents = setup
    (root / "owner.py").write_text("from resume import advance\nassert advance(2,3) == 3\n")
    agents["a"] = Editor({"resume.py": "def advance(a,b): return max(a,b)\n"})
    jobs = [dict(model="a", task="Update", examples=[{**EXAMPLE, "expect": 4}])]
    run = factory.start(str(root), "Update", jobs, VERIFY, "off", acceptance="python3 -B owner.py",
                        retry_acceptance=True)
    await factory.wait(run["id"])
    assert run["state"] == "failed" and run["example_review"]
    assert run["gates"][0]["passed"] and "disagrees" in run["error"]
    assert len(agents["a"].prompts) == 1
    fixed = factory.recheck(run["id"], "off", revised_examples=[[EXAMPLE]])
    await factory.wait(fixed["id"])
    assert fixed["state"] == "review" and fixed["gates"][0]["passed"]
    assert fixed["usage"]["calls"] == 0


def test_schedule_seals_normalized_examples(setup):
    from kaos.harness.factory import _policy
    from kaos.harness.workspace import Workspace

    root, factory, _ = setup
    with Workspace(root) as ws:
        def seal(**kw):
            return _policy(ws, factory.config, [dict(number=1, model="a", **kw)])

        assert seal() == seal(examples="[]")
        assert seal(examples=json.dumps([EXAMPLE])) == seal(examples=[EXAMPLE])
        assert seal(examples=[EXAMPLE]) != seal(examples=[dict(EXAMPLE, expect=4)])
        with pytest.raises(ValueError):
            seal(examples={})
