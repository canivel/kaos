"""No new source of authority from a planner, the tested code or the review model."""

import json
from unittest.mock import AsyncMock
import pytest

from kaos.harness import (
    acceptance_examples as checks,
    factory_review,
    factory_simple,
    input_evidence,
)
from kaos.harness.factory import Factory
from kaos.harness.focused_plan import Focus
from kaos.harness.plan_checks import requested_file
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import detect_sandbox
from kaos.ui.project_work import _summary
from tests import test_factory_review as fixture
from tests.test_factory import Editor
from tests.test_focused_plan import Recorder
from tests.test_harness_session import reply

project = fixture.project
offline = pytest.mark.skipif(detect_sandbox() == "none", reason="needs offline verifier")
goal = "Fix label.py. tidy(text) trims surrounding whitespace. Change only label.py."


def test_inputs_are_bounded_and_cannot_supply_answers():
    focus = Focus("f.py", "f", ("v",))
    expected = [dict(file="f.py", call="f", args=["val"])]
    assert input_evidence.proposals(focus, [["a"], ["val"]], [("f", ["a"], "ok")]) == expected
    for cases in [
        None,
        [],
        [{}],
        [[1], [1]],
        [[1, 2]],
        [[1], [2], [3], [4]],
        [["a@b.com"]],
        [{"args": [1], "expect": 2}],
        [[float("inf")]],
    ]:
        assert input_evidence.proposals(focus, cases, []) == []


@pytest.mark.parametrize(
    "text,target",
    [
        ("Edit only foo/bar.ts.", "foo/bar.ts"),
        ("Keep the interface. Change only foo.py. Check output.", "foo.py"),
        ("Please update only the file `app/lib.rs`.", "app/lib.rs"),
        ("Do not edit only app.py.", None),
        ("Edit only ./main.go!", "main.go"),
        ("Only remove blank lines.", None),
        ("Change only a.py and b.py.", None),
        ("Modify only a.py. Edit only b.py.", None),
        ("Edit only ../other.py.", None),
        ("Edit only /other.py.", None),
    ],
)
def test_file_limits_belong_to_original_request(text, target):
    assert requested_file(text) == target


def test_owner_tuple_structure_preserved():
    sample = dict(args=[[["one", 2]], 40])
    assert input_evidence.tuple_paths(
        dict(args=[[["a", 3], ["b", 4]], 3]), [(sample, [[0, 0]])]
    ) == [[0, 0], [0, 1]]
    with pytest.raises(ValueError):
        input_evidence.tuple_paths(dict(args=[[["a", 3, 4]], 3]), [(sample, [[0, 0]])])


@offline
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    ["unknown", "crash", "unstable", "authority", "scope", "weak", "manual", "blocked", "confirm"],
)
async def test_gate_flow(project, case, monkeypatch):
    root, d = project
    policy = fixture.save(d.afs, root)
    ticket = factory_review.desktop(
        d,
        str(root),
        dict(business_review=True, allow_routine=True, review_revision=policy["revision"]),
    )
    if case == "weak":
        (root / "acceptance.py").write_text('from label import tidy\nassert tidy("foo")=="foo"\n')
    proposed = [[" x "], [" two words "]]
    if case in ("authority", "blocked"):
        proposed = [["a"]]
    plan = Recorder([reply(json.dumps(dict(inputs=proposed)))])
    router = Recorder([reply(json.dumps(fixture.GOOD))])
    router.models = {"m": object()}
    edits = {"label.py": fixture.NEW}
    if case == "crash":
        edits["label.py"] = "def tidy(s): return 1/0 if s==' x ' else s.strip()\n"
    if case == "scope":
        edits["extra.py"] = "pass\n"
    if case == "blocked":
        edits["label.py"] = "def tidy(s): return 'bad' if s=='a' else s.strip()\n"
    editor = Editor(edits)
    editor.router = router
    it = iter([NativeBackend(plan, model="m"), editor])
    service = Factory(d.afs, lambda _: next(it, editor))
    if case == "unstable":
        original = checks.evaluate
        count = 0

        async def unstable(*a, **kw):
            nonlocal count
            rows = await original(*a, **kw)
            if kw.get("observe_only"):
                count += 1
                rows[0]["captured"] = count
            return rows

        monkeypatch.setattr(checks, "evaluate", unstable)
    if case == "manual":
        ticket = None
    job = await factory_simple.start(
        service, str(root), goal, "m", "review", approved=True, _review=ticket
    )
    run = await service.wait(job["id"])
    assert run["simple"].get("input_plan"), run.get("error")
    assert all("expect" not in x for x in run["simple"]["input_plan"])
    assert not plan.menus[0] and "Never predict answers" in str(plan.seen)
    if case == "authority":
        assert not run["pending_inputs"] and run["input_checks"][0]["status"] == "confirmed"
        assert run["state"] == "applied" and (root / "label.py").read_text() == fixture.NEW
        return
    assert (root / "label.py").read_text() == fixture.OLD and not (root / "extra.py").exists()
    if case in ("weak", "scope", "unstable", "crash", "blocked"):
        assert run["state"] == "failed", run
        assert not run.get("input_observations")
        return
    assert run["state"] == "review", run.get("error")
    assert run["pending_inputs"] == 2 and "observed outputs" in _summary(run)["note"]
    if ticket:
        assert run["impact"]["action"] == "ask"
    assert run["input_observations"][0]["observed"] == "x"
    with pytest.raises(ValueError, match="explicitly"):
        await service.apply(run["id"], "review")
    if case == "confirm":
        await service.apply(run["id"], "review", accept_disputes=True)
        assert (root / "label.py").read_text() == fixture.NEW
        assert all(
            c["args"] not in proposed
            for item in checks.library(d.afs, run["scope"], False)
            for c in item["examples"]
        )


@offline
@pytest.mark.asyncio
async def test_active_rule_beats_input_only_plan(project):
    root, d = project
    service = Factory(d.afs, None)
    rule = dict(file="label.py", call="tidy", args=[" b "], expect="B")
    from kaos.harness.workspace import Workspace

    with Workspace(root) as ws:
        scope = ws.scope
    rid = d.afs.spawn("factory-reference", config={"scope": scope})
    d.afs.set_state(rid, checks.KEY, dict(id=rid, status="active", scope=scope, examples=[rule]))
    edit = Editor({"label.py": fixture.NEW})
    service = Factory(d.afs, lambda _: edit)
    service.plan = AsyncMock(
        return_value=dict(
            planning_target="label.py",
            input_plan=[dict(file="label.py", call="tidy", args=[" b "])],
            assignments=[dict(task="Trim labels")],
        )
    )
    job = await factory_simple.start(service, str(root), goal, "m", "review", approved=True)
    run = await service.wait(job["id"])
    assert run["state"] == "failed" and run["example_results"][0]["saved"]


def test_equivalence_does_not_invent_an_answer_or_chain():
    def case(args, expected):
        return dict(file="local.py", call="score", args=args, expect=expected)

    rule = "This function is commutative."
    seed = case([2, 7], 14)
    other = case([7, 2], None)
    unseen = case([5, 6], None)
    key = checks._key(other)
    values, origin = input_evidence.bind(rule, [other, unseen], [(seed, [])], [])
    assert origin[key] == "equivalence" and values[key] == 14
    assert checks._key(unseen) not in origin
    assert input_evidence.contrasts(rule, [other]) == [(0, dict(other, args=[2, 7]))]
    for spec in ["This function is not commutative.", rule + " Except for negatives."]:
        _, source = input_evidence.bind(spec, [other], [(seed, [])], [])
        assert key not in source
    with pytest.raises(ValueError, match="conflicts"):
        input_evidence.bind(rule, [other], [(seed, [])], [dict(examples=[dict(other, expect=99)])])
    with pytest.raises(ValueError, match="disagree"):
        input_evidence.bind(rule, [other], [(seed, [])], [dict(examples=[dict(seed, expect=9)])])
    assert input_evidence.equivalent("Input order does not matter.", [[3, 1]]) == [[1, 3]]
    assert input_evidence.equivalent("Duplicate entries do not affect the result.", [["r"]]) == [
        ["r", "r"]
    ]
    assert input_evidence.equivalent("This function is case insensitive.", ["aBc"]) == ["AbC"]


@offline
@pytest.mark.asyncio
@pytest.mark.parametrize("bug", ["order", "mutates", "none"])
async def test_new_input_compared_to_transformed_input_and_owner(project, bug):
    root, d = project
    (root / "label.py").write_text("def tidy(seq):return 0\n")
    (root / "smoke.py").write_text("from label import tidy\nassert tidy([])==0\n")
    (root / "acceptance.py").write_text("from label import tidy\nassert tidy([2,1])==3\n")
    impl = {
        "order": "return 0 if seq==[9,7] else sum(seq)",
        "mutates": "seq.sort();return sum(seq)",
        "none": "return sum(seq)",
    }[bug]
    edit = Editor({"label.py": "def tidy(seq):" + impl + "\n"})
    service = Factory(d.afs, lambda _: edit)
    service.plan = AsyncMock(
        return_value=dict(
            planning_target="label.py",
            input_plan=[dict(file="label.py", call="tidy", args=[v]) for v in ([1, 2], [7, 9])],
            assignments=[dict(task="Sum numbers")],
        )
    )
    job = await factory_simple.start(
        service,
        str(root),
        "Compute totals. Input order does not matter.",
        "m",
        "review",
        approved=True,
    )
    run = await service.wait(job["id"])
    if bug != "none":
        assert run["state"] == "failed"
        assert ("mutation" if bug == "mutates" else "Equivalent inputs") in run["error"]
    else:
        assert run["state"] == "review", run.get("error")
        assert run["pending_inputs"] == 1
        assert run["input_checks"] == [
            dict(number=1, source="equivalence", properties=1, status="confirmed"),
            dict(number=2, source="observation", properties=1, status="review"),
        ]


@offline
@pytest.mark.asyncio
async def test_input_planner_preserves_literal_tuple_arguments(project):
    root, d = project
    (root / "label.py").write_text("def tidy(rows): return 0\n")
    (root / "smoke.py").write_text("from label import tidy\nassert tidy([])==0\n")
    (root / "acceptance.py").write_text("from label import tidy\nassert tidy([('m', 4)])==4\n")
    router = Recorder([reply(json.dumps(dict(inputs=[[[["y", 2], ["a", 7]]]])))])
    editor = Editor(
        {
            "label.py": "def tidy(rows):\n    assert all(type(item) is tuple for item in rows)\n    return sum(n for k,n in rows)\n"
        }
    )
    it = iter([NativeBackend(router, model="m"), editor])
    service = Factory(d.afs, lambda _: next(it, editor))
    job = await factory_simple.start(
        service,
        str(root),
        "Sum the amounts in (category, amount) pairs. Change only label.py.",
        "m",
        "review",
        approved=True,
    )
    run = await service.wait(job["id"])
    assert run["state"] == "review", run["error"]
    assert run["input_observations"] == [dict(number=1, observed=9)]
    assert len(router.seen) == 1 and not router.menus[0]
    assert run["simple"]["planning_mode"] == "focused"


def test_state_and_dimension_suggestions_are_regular_review_prompts():
    from kaos.harness.case_plan import suggestions

    assert "dimensions" in {r["kind"] for r in suggestions("Limit uploads per team and month.")}
    assert "shortest_span" in {
        r["kind"] for r in suggestions("Report the shortest consecutive window.")
    }
    for other in (
        "Sort by date and name.",
        "Find shortest paths in this graph.",
        "Do not cap prices.",
    ):
        assert not {"dimensions", "shortest_span"} & {r["kind"] for r in suggestions(other)}


def test_malformed_inputs_expand_before_observing_the_build():
    focus = Focus("chart.py", "chart", ("points", "name"))
    seen = [("chart", [[], "empty"], None), ("chart", [[[1, 3]], "pair"], 2)]
    good = [[[], [2, 9, 4]], "valid"]
    bad = [[2, 9, 4], "flat"]
    assert not input_evidence.proposals(focus, [bad, good], seen)
    assert not input_evidence.proposals(focus, [[[[1]], ["label"]]], seen)
    assert input_evidence.proposals(focus, [good], seen)[0]["args"] == good
    mixed = [("chart", [["title", [2, 3]], "varied"], 1)]
    assert input_evidence.proposals(focus, [bad], mixed)
    assert input_evidence.proposals(focus, [[[], "new"]], seen)


def test_saved_list_does_not_authorize_a_python_tuple_observation():
    project = dict(file="lookup.py", call="lookup", args=[[["x", 1]]], expect=2)
    novel = dict(project, args=[[["y", 3]]], expect=None)
    saved = dict(examples=[dict(novel, expect=6)])
    witnessed = [(project, [[0, 0]])]
    key = checks._key(novel)
    assert key not in input_evidence.bind("", [novel], witnessed, [saved])[0]
    saved["owner_proof"] = {"tuples": [[[0, 0]]]}
    assert input_evidence.bind("", [novel], witnessed, [saved])[0][key] == 6
