"""A contradicted generated answer can reach review only with independent evidence."""

from itertools import product
import json
from unittest.mock import AsyncMock

import pytest
from kaos.harness import acceptance_examples, factory_review, factory_simple
from kaos.harness import output_constraints as constraints
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox
from kaos.ui.project_work import _summary
from tests import test_factory_review as fixture
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply

project = fixture.project


@pytest.mark.parametrize(
    "params,rule,args,valid,wrong",
    [
        (["xs", "marker"], "omit marker", [["AB", "B"], "AB"], ["B"], ["AB", "B"]),
        (["a", "limit"], "skip null and return the original position", [[None, 9, 3], 2], 2, 0),
        (
            ["points"],
            "return ranks in input order. lowest ranks 0.",
            [[3, -2, -2, 1]],
            [3, 0, 0, 2],
            [3, 1, 0, 2],
        ),
        (
            ["items", "bound"],
            "greedily group in order until next would exceed bound",
            [[1, 2, 6, 0], 3],
            [[1, 2], [6], [0]],
            [[1], [2], [6], [0]],
        ),
        (
            ["amount", "tick", "base"],
            "find the smallest base + n * tick at least amount for any integer n",
            [-24, 5, 3],
            -22,
            -17,
        ),
        (
            ["fromday", "count", "holidays"],
            "day zero friday. add days after fromday. skip weekends and holidays.",
            [0, 2, [3, 3]],
            5,
            4,
        ),
    ],
)
def test_order_and_membership_contradiction_needs_all_calls(params, rule, args, valid, wrong):
    [(_, relation)] = list(constraints.relations(rule, params))
    owner = dict(args=args, expect=valid)
    predicted = dict(args=args, expect=wrong)
    assert constraints.contradicts(relation, [owner], [predicted], [valid])
    assert not constraints.contradicts(relation, [owner], [predicted, owner], [valid, valid])
    assert not constraints.contradicts(relation, [owner, predicted], [predicted], [valid])
    assert not constraints.contradicts(relation, [], [predicted], [valid])
    assert not constraints.contradicts(relation, [owner], [predicted], [wrong])
    assert not constraints.contradicts(relation, [owner], [predicted], [])


@pytest.mark.parametrize(
    "rule",
    [
        "do not omit id",
        "never skip null. return original index",
        "exclude id unless it is selected",
        "greedily pack in order until adding would exceed max. maximum count 3.",
        "return original position without excluding null. skip null only if first.",
    ],
)
def test_ambiguous_relations_abstain(rule):
    assert not list(constraints.relations(rule, ["id", "other"]))


def test_calendar_and_rank_refuse_unknown_domains():
    predicate = next(
        constraints.relations(
            "day 0 sunday. count days after start. skip weekends and closed dates.",
            ["start", "n", "closures"],
        )
    )[1]
    assert predicate([0, 0, []], 0) is None
    assert predicate([1, 3, []], 10**12) is None
    assert constraints._ordering([[True, False]], [1, 2], True, 1) is None
    assert constraints._groups([[1, -3], 2], [[1, -3]]) is None


def test_greedy_boundaries_across_small_inputs():
    for values in product(range(4), repeat=4):
        for bound in range(4):
            groups = []
            for v in values:
                if not groups or sum(groups[-1]) + v > bound:
                    groups.append([])
                groups[-1].append(v)
            args = [list(values), bound]
            assert constraints._groups(args, groups)
            assert constraints._groups(args, groups + [[0]]) is False


@pytest.mark.asyncio
@pytest.mark.skipif(detect_sandbox() == "none", reason="needs offline sandbox")
@pytest.mark.parametrize(
    "scenario", ["disputed", "manual", "unchanged", "wrong", "other", "hidden", "skipped"]
)
async def test_refuted_prediction_still_requires_confirmation(project, monkeypatch, scenario):
    root, desk = project
    policy = fixture.save(desk.afs, root)
    original = "def tidy(words, marker): return words[:1]\n"
    (root / "label.py").write_text(original)
    (root / "smoke.py").write_text("from label import tidy\nassert tidy([], 'A')==[]\n")
    test = "from label import tidy\nassert tidy(['a','b'],'a') == ['b']\n"
    if scenario == "unchanged":
        test = "from label import tidy\nassert tidy(['a','b'],'b') == ['a']\n"
    if scenario == "skipped":
        test += "print('1 skipped')\n"
    (root / "acceptance.py").write_text(test)
    sample = dict(file="label.py", call="tidy", args=[["t", "s", "z"], "s"], expect=["t", "s"])
    if scenario == "hidden":
        sample["expect"] = ["t"]
    code = "def tidy(words, marker): return [v for v in words if v != marker]\n"
    if scenario == "wrong":
        code = "def tidy(words, marker): return words[1:]\n"
    editor = Editor({"label.py": code})
    router = ScriptedRouter([reply(json.dumps(fixture.GOOD))])
    router.models = {"m": object()}
    editor.router = router
    service = Factory(desk.afs, lambda _: editor)
    ticket = factory_review.desktop(
        desk,
        str(root),
        dict(business_review=True, allow_routine=True, review_revision=policy["revision"]),
    )
    task = dict(
        task="Edit label.py",
        examples=[sample],
        prediction_ids=[] if scenario == "manual" else [acceptance_examples.prediction_id(sample)],
    )
    monkeypatch.setattr(
        service,
        "plan",
        AsyncMock(
            return_value=dict(
                assignments=[task], example_audit=dict(proposed=1, status="local", unchecked=1)
            )
        ),
    )
    blind = AsyncMock(return_value=None)
    monkeypatch.setattr("kaos.harness.prediction_conflict._predict", blind)
    goal = "tidy(words,marker) Return all words in order excluding marker."
    if scenario == "other":
        goal = goal.replace("tidy", "another")
    job = await factory_simple.start(
        service, str(root), goal, "m", "review", approved=True, _review=ticket
    )
    run = await service.wait(job["id"])
    assert (root / "label.py").read_text() == original
    assert not run.get("qualified_examples")
    if scenario != "disputed":
        assert run["state"] == "failed", run.get("example_results")
        assert not run.get("disputed_examples")
        return
    blind.assert_not_awaited()
    assert run["state"] == "review", run["error"]
    assert run["disputed_examples"] == 1 and run["impact"]["action"] == "ask"
    assert run["example_results"][0]["constraint"] is True
    assert "Excluded argument" in _summary(run)["note"]
    with pytest.raises(ValueError, match="disputed"):
        await service.apply(run["id"], "review")
    assert not acceptance_examples.library(desk.afs, run["scope"], False)


@pytest.mark.asyncio
@pytest.mark.skipif(detect_sandbox() == "none", reason="needs offline sandbox")
@pytest.mark.parametrize("mode", ["unique", "ambiguous", "unrelated", "modified"])
async def test_existing_project_key_must_be_unambiguous_and_unchanged(project, monkeypatch, mode):
    from kaos.harness.workspace import Workspace
    from types import SimpleNamespace

    root, _ = project
    source = "from util import fold\ndef tidy(tags,value): return []\n"
    (root / "label.py").write_text(source)
    (root / "util.py").write_text("def fold(word): return word.upper()\n")
    with Workspace(root) as ws:
        snapshot = ws.snapshot("baseline")
        if mode == "ambiguous":
            (root / "label.py").write_text("from other import fold\n" + source)
        if mode == "modified":
            (root / "util.py").write_text("def fold(word): return word.lower()\n")
        session = SimpleNamespace(
            workspace=ws,
            permissions=SimpleNamespace(
                decide=AsyncMock(return_value=True), rules=lambda: {"deny": []}
            ),
            hooks=[],
        )
        monkeypatch.setattr("kaos.harness.regression._permit", AsyncMock(return_value=True))
        owner = dict(file="label.py", call="tidy", args=[["One"], "one"], expect=["One"])
        case = dict(file="label.py", call="tidy", args=[["B", "a", "A", "a"], "A"], expect=["A"])
        rule = "return tags matching value using fold in original order without exact duplicates."
        if mode == "unrelated":
            rule = rule.replace("without", "including")
        relation = await constraints._projection(
            session, snapshot, rule, [owner], [case], lambda: None
        )
        if mode == "unique":
            assert relation and constraints.contradicts(relation, [owner], [case], [["a", "A"]])
        else:
            assert relation is None
