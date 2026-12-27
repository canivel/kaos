"""Focused planning changes discovery, never application or review authority."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from kaos.harness import factory_review, factory_simple, focused_plan
from kaos.harness.factory import Factory
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import Workspace, detect_sandbox
from tests import test_factory_review as fixture
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply

project = fixture.project
pytestmark = pytest.mark.asyncio
GOAL = "Fix label.py so tidy(text) trims surrounding whitespace."
CHECKS = {
    "examples": [{"args": [" b  "], "expect": "b"}, {"args": ["one two "], "expect": "one two"}]
}
VERIFY = "python smoke.py"
ACCEPT = "python acceptance.py"


async def select(root, goal=GOAL, verify=VERIFY, acceptance=ACCEPT, allow=True, hooks=None):
    with Workspace(root, network=False) as ws:
        perms = SimpleNamespace(decide=AsyncMock(return_value=allow))
        return await focused_plan.select(
            ws, [p.name for p in root.iterdir()], goal, verify, acceptance, perms, hooks
        )


@pytest.mark.parametrize(
    "change",
    [
        {"goal": "Fix label.py and second.py."},
        {"goal": "Refactor label.py."},
        {"goal": "Fix ../label.py."},
        {"goal": "Fix the label."},
        {"goal": "Change label.py and index.html."},
        {"verify": ""},
        {"acceptance": ""},
        {"verify": "python smoke.py && pwd"},
        {"verify": ACCEPT},
        {"allow": False},
        {"hooks": [True]},
        {"goal": "Change label.py and migrate its callers."},
    ],
)
async def test_ambiguous_or_unsafe_requests_use_the_normal_planner(project, change):
    root, _ = project
    assert await select(root)
    assert not await select(root, **change)


@pytest.mark.parametrize(
    "path,source",
    [
        ("label.py", "from helper import a\ndef tidy(s):return a(s)"),
        ("label.py", "def tidy(s=None):return s"),
        ("label.py", "def tidy(s):return s\ndef extra(s): return s"),
        ("label.py", "@decorate\ndef tidy(s):return s"),
        ("label.py", "def tidy(s):return s\n" + "#x" * 2000),
        ("label.py", "bad syntax!"),
        ("smoke.py", 'from helper import tidy\nassert tidy("b")=="b"'),
        ("acceptance.py", 'from label import tidy\nassert tidy("a")=="a"'),
        ("acceptance.py", 'from label import tidy\nassert tidy("b",3)=="b"'),
        ("acceptance.py", 'from label import tidy\nassert tidy(text)=="a"'),
    ],
)
async def test_requires_two_bound_checks_and_an_unambiguous_interface(project, path, source):
    root, _ = project
    (root / path).write_text(source)
    assert not await select(root)


async def test_static_js_evidence(project):
    root, _ = project
    (root / "names.mjs").write_text("export function short(s) { return s; }")
    for name, value in (("fast", "abc"), ("other", "xyz")):
        (root / f"{name}.mjs").write_text(
            'import {short} from "./names.mjs";\n'
            + f'assert.strictEqual(short("{value}"),"{value[0]}");'
        )
    assert await select(
        root, "Fix names.mjs", "node fast.mjs", "node other.mjs"
    ) == focused_plan.Focus("names.mjs", "short", ("s",))


class Recorder(ScriptedRouter):
    def __init__(self, replies):
        super().__init__(replies)
        self.menus = []

    async def route(self, agent_id, messages, tools, config):
        self.menus.append(tools)
        return await super().route(agent_id, messages, tools, config)


@pytest.mark.parametrize(
    "data",
    [
        {"expand": True},
        {},
        {"examples": [dict(args=[], expect=1)]},
        {"examples": [dict(args=[" a "], expect="a")]},
        {"examples": [dict(args=["x"], expect="b", file="extra.py")]},
        {"units": [{"brief": "Take over", "files": ["unrelated.py"]}]},
    ],
)
async def test_invalid_probe_falls_back_with_tools_and_preserves_metering(project, data):
    root, d = project
    second = {"units": [{"brief": "Normal plan", "files": ["label.py"]}]}
    router = Recorder([reply(json.dumps(x)) for x in (data, second)])
    f = Factory(d.afs, lambda m: NativeBackend(router, model="m"))
    plan = await f.plan(str(root), GOAL, "m", "review", acceptance=ACCEPT, _verify=VERIFY)
    assert plan["planning_mode"] == "expanded"
    assert plan["assignments"][0]["task"].startswith("Normal plan")
    assert not router.menus[0] and router.menus[1]
    assert plan["usage"]["calls"] == 2


async def test_plan_has_no_file_bodies_or_tool_calls(project):
    root, d = project
    (root / "label.py").write_text(fixture.OLD + "# internal comment never sent\n")
    router = Recorder([reply(json.dumps(CHECKS))])
    f = Factory(d.afs, lambda m: NativeBackend(router, model="m"))
    plan = await f.plan(str(root), GOAL, "m", "review", acceptance=ACCEPT, _verify=VERIFY)
    assert plan["planning_mode"] == "focused"
    assert plan["usage"]["calls"] == 1 and not router.menus[0]
    assert "internal comment" not in str(router.seen)
    (item,) = plan["assignments"]
    assert len(item["examples"]) == len(item["prediction_ids"]) == 2
    assert item["task"].endswith("Files: label.py")


@pytest.mark.skipif(detect_sandbox() == "none", reason="needs verifier")
@pytest.mark.parametrize("case", ["safe", "material", "failed", "protected", "uncertain"])
async def test_independent_acceptance_and_review_still_run(project, case):
    root, d = project
    p = fixture.save(d.afs, root, protected="label.py" if case == "protected" else "")
    ticket = factory_review.desktop(
        d, str(root), dict(business_review=True, allow_routine=True, review_revision=p["revision"])
    )
    a = dict(fixture.GOOD)
    if case == "material":
        a.update(risk="material", effect="possible")
    if case == "uncertain":
        a.update(correct="uncertain")
    review = Recorder([reply(json.dumps(a))])
    review.models = {"m": object()}
    edit = Editor(
        {"label.py": fixture.NEW if case != "failed" else "def tidy(text): return text.rstrip()\n"}
    )
    edit.router = review
    plan = Recorder([reply(json.dumps(CHECKS))])
    it = iter([NativeBackend(plan, model="m"), edit])
    f = Factory(d.afs, lambda m: next(it, edit))
    job = await factory_simple.start(
        f, str(root), GOAL, "m", "review", approved=True, _review=ticket
    )
    run = await f.wait(job["id"])
    assert run["simple"]["planning_mode"] == "focused"
    assert run["simple"]["planning_usage"]["calls"] == 1
    assert run["acceptance"] == ACCEPT
    if case == "failed":
        assert run["state"] == "failed" and not review.seen
    else:
        assert len(review.seen) == 1 and "Misread rate" in str(review.seen)
        assert len(run["example_results"]) == 2
        assert run["state"] == "review"  # unchecked predictions still require a decision
        if case != "safe":
            assert run["impact"]["action"] == "ask"
    assert (root / "label.py").read_text() == fixture.OLD


async def test_project_context_is_preserved_but_never_binds_a_target(project):
    root, d = project
    scope = "Project background only. Recently edited elsewhere.py"
    router = Recorder([reply(json.dumps(CHECKS))])
    f = Factory(d.afs, lambda m: NativeBackend(router, model="m"))
    result = await f.plan(
        str(root), GOAL, "m", "review", _guidance=scope, _verify=VERIFY, acceptance=ACCEPT
    )
    assert result["planning_target"] == "label.py" and scope in str(router.seen)
    assert "beyond" in factory_review.blockers(
        dict(files=["label.py", "unexpected.py"], patch="", simple={"planning_target": "label.py"}),
        factory_review.DEFAULT,
    )


async def test_saved_workflow_keeps_full_planning(project):
    root, d = project
    router = Recorder(
        [reply(json.dumps({"units": [{"brief": "Review workflow", "files": ["label.py"]}]}))]
    )
    f = Factory(d.afs, lambda m: NativeBackend(router, model="m"))
    result = await f.plan(
        str(root),
        GOAL,
        "m",
        "review",
        _guidance="Follow the selected workflow.",
        _pattern=True,
        _verify=VERIFY,
        acceptance=ACCEPT,
    )
    assert "planning_mode" not in result and router.menus[0]


async def test_focused_suggestion_cannot_replace_a_saved_business_rule(project):
    from kaos.harness import acceptance_examples

    root, desk = project
    with Workspace(root, network=False) as snapshot:
        scope = snapshot.scope
    original = dict(file="label.py", call="tidy", args=[" b  "], expect="b")
    rid = desk.afs.spawn("recorded-check", config={"scope": scope})
    record = dict(scope=scope, status="active", examples=[original])
    desk.afs.set_state(rid, acceptance_examples.KEY, record)
    conflicting = {"examples": [dict(args=original["args"], expect="wrong"), CHECKS["examples"][1]]}
    router = Recorder([reply(json.dumps(conflicting))])
    factory = Factory(desk.afs, lambda m: NativeBackend(router, model="m"))
    plan = await factory.plan(str(root), GOAL, "m", "review", acceptance=ACCEPT, _verify=VERIFY)
    assert plan["planning_mode"] == "focused"
    assert plan["example_audit"]["protected"] == 1
    (case,) = plan["assignments"][0]["examples"]
    assert case["args"] == ["one two "]
    assert acceptance_examples.library(desk.afs, scope) == [record]


async def test_independent_example_review_must_not_take_the_shorter_path(project):
    root, desk = project
    router = Recorder(
        [reply(json.dumps({"units": [{"brief": "Plan normally", "files": ["label.py"]}]}))]
    )
    factory = Factory(desk.afs, lambda m: NativeBackend(router, model="m"))
    plan = await factory.plan(
        str(root), GOAL, "m", "review", acceptance=ACCEPT, _verify=VERIFY, review_examples=True
    )
    assert "planning_mode" not in plan
    assert len(router.menus) == 1 and router.menus[0]


@pytest.mark.parametrize(
    "condition",
    ["allow", "hooks", "ambiguous", "hidden", "sensitive", "denied", "oversized", "conflict"],
)
async def test_worker_reads_only_approved_dependency_group(project, condition):
    root, _ = project
    (root / "label.py").write_text(
        "from settings import WIDTH\ndef tidy(text): return text[:WIDTH]\n"
    )
    (root / "settings.py").write_text(
        {"sensitive": "# address@example.invalid", "oversized": "#" * 1500}.get(
            condition, "WIDTH=6"
        )
    )
    run = dict(workers=[{}], goal="Fix label.py", verify=VERIFY, acceptance=ACCEPT)
    task = "Use the project setting.\nFiles: label.py"
    if condition == "ambiguous":
        run["goal"] += " and tools.py"
    if condition == "hidden":
        run["goal"] = "Make an edit"
    if condition == "conflict":
        task = "Edit only other.py.\nFiles: label.py"
    with Workspace(root, network=False) as ws:
        session = SimpleNamespace(
            workspace=ws,
            hooks=condition == "hooks",
            permissions=SimpleNamespace(decide=AsyncMock(return_value=condition != "denied")),
        )
        text = await focused_plan.related_reads(session, dict(task=task), run)
    if condition == "allow":
        assert "WIDTH=6" in text and "acceptance.py" in text
    else:
        assert not text


@pytest.mark.parametrize(
    "kind", ["allow", "secret", "text", "wrong_import", "failed", "edited", "denied", "skipped"]
)
async def test_business_review_uses_only_bounded_owner_evidence(project, kind):
    root, _ = project
    script = "from label import tidy\nassert tidy(3,7)==True\nassert tidy(2,7)==False\n"
    if kind == "secret":
        script += "# private@example.invalid"
    if kind == "text":
        script = 'from label import tidy\nassert tidy("text")=="leak"'
    if kind == "wrong_import":
        script = script.replace("from label", "from helper")
    (root / "acceptance.py").write_text(script)
    run = dict(
        acceptance=ACCEPT,
        verify=VERIFY,
        files=["label.py"],
        exit=0,
        gates=[
            dict(
                worker=0,
                exit=0,
                passed=kind != "failed",
                output="1 skipped" if kind == "skipped" else "",
            )
        ],
    )
    if kind == "edited":
        run["files"].append("acceptance.py")
    with Workspace(root, network=False) as ws:
        gate = SimpleNamespace(
            workspace=ws,
            hooks=None,
            permissions=SimpleNamespace(decide=AsyncMock(return_value=kind != "denied")),
        )
        rows = await factory_review.contract_samples(gate, run)
    if kind == "allow":
        assert rows == [["tidy", [3, 7], True], ["tidy", [2, 7], False]]
    else:
        assert not rows


@pytest.mark.parametrize(
    "case",
    [
        "pass",
        "wrong_file",
        "extra_file",
        "partial",
        "cancelled",
        "hook",
        "no_permission",
        "smoke_fails",
        "acceptance_fails",
        "empty",
        "stale",
    ],
)
async def test_early_worker_finish_requires_two_checks_on_one_tree(case, monkeypatch):
    from kaos.harness.factory_finish import CheckedSubmission
    from kaos.harness import regression

    handoff = CheckedSubmission("target.py", VERIFY, ACCEPT)
    calls = []
    ws = SimpleNamespace(
        snapshot=lambda _: "candidate",
        changed_files=lambda ref: (
            (["target.py", "added.py"] if case == "extra_file" else ["target.py"])
            if ref == "before"
            else (["target.py"] if case == "stale" and len(calls) == 2 else [])
        ),
    )
    session = SimpleNamespace(
        start_snapshot="before",
        workspace=ws,
        hooks=case == "hook",
        permissions=SimpleNamespace(last_refusal=None),
    )

    async def guard(task):
        return await task

    backend = SimpleNamespace(_session=session, _guard=guard, _cancelled=case == "cancelled")
    tool = SimpleNamespace(
        name="write_file",
        input={"path": "other.py" if case == "wrong_file" else "target.py"},
    )
    response = [{"content": "wrote target.py"}]
    if case == "partial":
        from kaos.harness import factory_inputs

        monkeypatch.setattr(factory_inputs, "_read", AsyncMock(return_value="line one\nline two"))
        tool.input["new_string"] = "line one"
        tool.name = "edit_file"
        response = [{"content": "edited target.py"}]

    def run(workspace, tree, command):
        calls.append((tree, command))
        fail = (
            command == VERIFY
            and case == "smoke_fails"
            or command == ACCEPT
            and case == "acceptance_fails"
        )
        return SimpleNamespace(
            returncode=int(fail),
            timed_out=False,
            interrupted=False,
            output="no tests ran" if case == "empty" and command == ACCEPT else "",
        )

    monkeypatch.setattr(regression, "_run", run)
    monkeypatch.setattr(
        regression, "_permit", AsyncMock(side_effect=[True, case != "no_permission"])
    )
    assert await handoff.ready(backend, [tool], response) == (case == "pass")
    if case == "pass":
        assert calls == [("candidate", VERIFY), ("candidate", ACCEPT)]
    if case in ("partial", "wrong_file", "extra_file", "hook", "cancelled"):
        assert not calls
