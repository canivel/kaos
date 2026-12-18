"""An unchanged literal and a refuted placeholder are different kinds of evidence."""

import shutil

import pytest

from kaos.harness import acceptance_examples as checks, placeholder_review
from tests import test_factory as fixtures
from tests.test_factory import Editor, VERIFY
from tests.test_factory_probes import sandbox

setup = fixtures.setup


@pytest.mark.parametrize(
    "body",
    [
        "def f(a): return [a]",
        "def f(a): return [] if a else [2]",
        "def f(a): return []\nf = alternate",
        "def f(a=0): return []",
        "def f(a): return other()",
        "def f(a): return [0]",
        "def g(a): return []",
        "@wrap\ndef f(a): return []",
        "export function f(a){return [] || a}",
        "export function f(a){return [];} export function g(){}",
    ],
)
def test_constant_is_conservative(body):
    path = "f.mjs" if body.startswith("export") else "f.py"
    assert not placeholder_review.constant(body, dict(file=path, call="f", args=[3], expect=[]))


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["python", "node", "manual", "different", "real", "owner agrees"])
async def test_placeholder_review_requires_independent_witness(setup, kind):
    root, factory, agents = setup
    path = "score.py"
    old = "def f(a): return []\n"
    new = "def f(a): return [a]\n"
    test = "from score import f\nassert f(3)==[3]\n"
    if kind == "node":
        if not shutil.which("node"):
            pytest.skip("Need Node")
        path = "score.mjs"
        old, new = "export function f(a){return []}", "export function f(a){return [a]}"
        script = "import assert from 'node:assert/strict';import {f} from './score.mjs';assert.deepEqual(f(3),[3]);"
        test = f"import subprocess\nsubprocess.run(['node','--input-type=module','-e',{script!r}],check=True)\n"
    if kind == "different":
        (root / "other.py").write_text(new)
        test = test.replace("score", "other")
    if kind == "real":
        old = "def f(a): return [a] if a>1 else []\n"
    if kind == "owner agrees":
        new = "def f(a): return [] if a==3 else [a]\n"
        test = test.replace("==[3]", "==[]")
    (root / path).write_text(old)
    (root / "accept.py").write_text(test)
    case = dict(file=path, call="f", args=[1], expect=[])
    job = dict(task="Implement score", model="a", examples=[case])
    if kind != "manual":
        job["prediction_ids"] = [checks.prediction_id(case)]
    agents["a"] = Editor({path: new})
    run = factory.start(
        str(root), "Implement score", [job], VERIFY, "auto", acceptance="python3 -B accept.py"
    )
    await factory.wait(run["id"])
    assert not run.get("qualified_examples")
    if kind in {"python", "node"}:
        assert run["state"] == "review", run.get("error")
        assert run["disputed_examples"] == 1
        with pytest.raises(ValueError, match="disputed"):
            await factory.apply(run["id"], "auto")
    else:
        assert run["state"] == "failed"
        assert not run.get("disputed_examples")
    assert (root / path).read_text() == old


def test_decision_cases_are_scoped_and_bounded():
    from kaos.harness.decision_cases import planner_prompt

    assert planner_prompt("Keep the latest document", "same") == "same"
    text = (
        "a.py: price(q) give the minimum total cost.\n"
        "b.mjs: run(xs) choose the last row per ID.\n"
        "c.py: valid(a) allow a>=123.5.\n"
        "d.js: wait(s) reset on s>=300 or a tie.\n"
        "e.mjs: inverse(x) inverse of f.\n"
        "\nProject assertions [function]\nother.js: admin(x) handle ties."
    )
    message = planner_prompt(text, "same")
    assert "price(" in message and "run(" in message and "wait(" in message
    assert "admin" not in message and "valid(" not in message and "inverse(" not in message
    assert "exactly 300" in planner_prompt("x.py: read(x) handle x>=300 safely", "same")
    assert "PRIVATE" not in planner_prompt("x.py: read(x) PRIVATE ties.", "same")


def test_repair_flat_records_only_with_corroboration():
    from kaos.harness.example_review import _record_lists

    item = [["test", 1]]
    obs = [[item, item]]
    args = [[item], item]
    assert _record_lists(args, obs)
    assert args == [item, item]
    assert not _record_lists([[item]], [[item]])
    assert not _record_lists([[item], item], [[item, [1]]])
    assert not _record_lists([[item], item], [[[["test", True]], item]])
    assert not _record_lists([[item], item], [[item, item], [[], item]])
    assert not _record_lists([[[item]], item], obs)
    assert not _record_lists([item, item], obs)


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario", ["order", "duplicate", "conditional", "other module", "not named", "contradiction"]
)
async def test_assertion_relations_generate_real_checks(setup, scenario):
    import json
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    root, factory, agents = setup
    statement = "Input order does not matter."
    if scenario == "duplicate":
        statement = "Duplicate entries do not affect the result."
    if scenario == "conditional":
        statement = "Input order does not matter unless entries have equal weight."
    (root / "README.md").write_text("rank.py: rank(xs) returns sorted unique numbers. " + statement)
    module = "other" if scenario == "other module" else "rank"
    test = f"from {module} import rank\nassert rank([1,2])==[1,2]\n"
    if scenario == "contradiction":
        test += "assert rank([2,1])==[2,1]\n"
    (root / "owner.py").write_text(test)
    (root / "rank.py").write_text("def rank(xs):return []\n")
    router = ScriptedRouter(
        [reply(json.dumps(dict(units=[dict(brief="Improve rank", files=["rank.py"])])))]
    )
    old = factory.backend
    factory.backend = lambda _: NativeBackend(router, model="local")
    goal = "Update rank." if scenario == "not named" else "Implement all contracts in README.md."
    plan = await factory.plan(str(root), goal, "local", "auto", acceptance="python3 -B owner.py")
    assert len(router.seen) == 1
    job = plan["assignments"][0]
    if scenario not in {"order", "duplicate"}:
        assert not job.get("examples")
        return
    assert plan["example_audit"]["derived"] == 1
    args = [2, 1] if scenario == "order" else [1, 1, 2]
    assert job["examples"] == [dict(file="rank.py", call="rank", args=[args], expect=[1, 2])]
    factory.backend = old
    job["model"] = "a"
    agents["a"] = Editor({"rank.py": "def rank(xs):return xs\n"})
    run = factory.start(str(root), goal, [job], VERIFY, "auto", acceptance="python3 -B owner.py")
    await factory.wait(run["id"])
    assert run["state"] == "failed", run.get("error")
    assert run["example_results"][0]["status"] == "failed"
    assert not run.get("qualified_examples")
    assert all(gate["passed"] for gate in run["gates"])
    agents["a"] = Editor({"rank.py": "def rank(xs):return sorted(set(xs))\n"})
    fixed = factory.start(str(root), goal, [job], VERIFY, "auto", acceptance="python3 -B owner.py")
    await factory.wait(fixed["id"])
    assert fixed["state"] == "review", fixed.get("error")
    assert fixed["example_results"][0]["status"] == "passed"
