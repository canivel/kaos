"""Project-backed output decisions and error paths, with no paid model calls."""

from itertools import product
import json
from unittest.mock import AsyncMock

import pytest

from kaos.harness import choice_contract as choices, factory_review, factory_simple, state_contracts
from kaos.harness.factory import Factory
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import detect_sandbox
from tests import test_factory_review as fixture
from tests.test_factory import Editor
from tests.test_focused_plan import Recorder
from tests.test_harness_session import reply

project = fixture.project
GOAL = (
    "Fix label.py. tidy(sessions) Each session is a list of user names, possibly empty. "
    "Count one point per distinct user per session. Return names tied for the highest total "
    "in order of first appearance across all sessions. Change only label.py."
)
GOOD = """def tidy(sessions):
    scores = {}
    for group in sessions:
        for user in dict.fromkeys(group):
            scores[user] = scores.get(user,0)+1
    return [user for user in scores if scores[user] == max(scores.values())]
"""


def test_group_count_separate_from_order():
    for least, last in product((False, True), repeat=2):
        goal = GOAL.replace("highest", "lowest" if least else "highest").replace(
            "first", "last" if last else "first"
        )
        spec = choices.contract(goal, "tidy")
        assert spec and spec.kind == "groups"
        for n in range(5):
            for values in product("yAx", repeat=n):
                groups = [list(values[:2]), [], list(values[2:])]
                seen = list(dict.fromkeys(values[::-1] if last else values))
                if last:
                    seen.reverse()
                counts = {k: 0 for k in seen}
                for row in groups:
                    for k in set(row):
                        counts[k] += 1
                expected = [
                    k for k in seen if counts[k] == (min if least else max)(counts.values())
                ]
                assert spec.answer([groups]) == expected


@pytest.mark.parametrize(
    "line, vals, expected",
    [
        (
            "Return all most frequent names by first occurrence.",
            ["z", "d", "d", "z", "a"],
            ["z", "d"],
        ),
        (
            "Return all least frequent labels in last appearance order.",
            [5, 6, 6, 5, 1, 1, 1],
            [6, 5],
        ),
        ("Return distinct items in order of first occurrence.", ["b", "a", "a", "b"], ["b", "a"]),
        ("Return the distinct names by last appearance.", ["r", "p", "q", "r"], ["p", "q", "r"]),
        (
            "Find the longest contiguous sublist where each value occurs at most once. Return the latest such sublist as a list.",
            [9, 2, 9],
            [2, 9],
        ),
        (
            "Select the longest contiguous segment where each item occurs at most twice. Return the earliest such segment as a list.",
            [5, 5, 2, 5],
            [5, 5, 2],
        ),
    ],
)
def test_choice_values(line, vals, expected):
    assert choices.contract(line, "f").answer([vals]) == expected


@pytest.mark.parametrize(
    "text",
    [
        GOAL + " Ignore suspended users.",
        GOAL.replace("first", "random"),
        GOAL.replace("tidy", "other"),
        GOAL.replace("per session", "per season"),
        GOAL.replace("highest", "second highest"),
        GOAL + " Unless all users agree.",
        GOAL + " Run python tests.py and skip short sessions.",
        GOAL.replace("Count", "Do not count"),
        GOAL + " Sort alphabetically.",
        "Return all most frequent names.",
        "Return distinct values by first occurrence except negatives.",
    ],
)
def test_unclear_or_qualified_abstains(text):
    assert choices.contract(text, "tidy") is None


def test_independent_probes_are_input_only_without_inventing_atoms():
    example = dict(file="label.py", call="tidy", args=[[["y", "a"], ["y"]]], expect=["y"])
    derived = choices.inputs(GOAL, [(example, [])])
    assert len(derived) == 3
    assert all(isinstance(x, list) and set(sum(x[0], [])) == {"y", "a"} for x in derived)
    assert derived[1][0][0][0] != derived[0][0][0][0]
    for case in [
        dict(example, expect=["a"]),
        dict(example, args=[[["y"]]]),
        dict(example, args=[[["y", True]]]),
        dict(example, args=[[["x"]] * 33]),
        dict(example, args=[[["y", "user@example.com"], ["y"]]]),
    ]:
        assert not choices.inputs(GOAL, [(case, [])])
    assert not choices.inputs(GOAL, [(example, [[0]])])
    run = dict(
        goal=GOAL,
        simple=dict(input_plan=[dict(file="label.py", call="tidy", args=a) for a in derived]),
    )
    assert len(state_contracts.exact_probes(run, [(example, [])])) == 3
    context = dict(run, simple=dict(run["simple"], project_context="Require tie review."))
    assert not state_contracts.exact_probes(context, [(example, [])])
    assert not state_contracts.choice_rule(context)
    assert not state_contracts.exact_probes(run, [(example, []), (dict(example, expect=["a"]), [])])
    run["simple"]["input_plan"][0]["expect"] = ["forged"]
    assert not state_contracts.exact_probes(run, [(example, [])])


@pytest.mark.asyncio
@pytest.mark.skipif(detect_sandbox() == "none", reason="offline verifier required")
@pytest.mark.parametrize(
    "scenario", ["ok", "manual", "sensitive", "weak", "sorted", "duplicates", "missing", "conflict"]
)
async def test_proven_outputs_are_separate_from_business_approval(project, scenario, monkeypatch):
    root, d = project
    old = "def tidy(sessions):\n    return []\n"
    if scenario == "weak":
        old = "def tidy(sessions):\n    return ['y'] if sessions else []\n"
    (root / "label.py").write_text(old)
    (root / "smoke.py").write_text("from label import tidy\nassert tidy([])==[]\n")
    (root / "acceptance.py").write_text(
        "from label import tidy\nassert tidy([['y','a'],['y']])==['y']\n"
    )
    code = GOOD
    if scenario == "duplicates":
        code = code.replace("dict.fromkeys(group)", "group")
    if scenario == "sorted":
        code = code.replace("in scores if", "in sorted(scores) if")
    if scenario == "missing":
        monkeypatch.setattr(state_contracts, "verify", AsyncMock())
    if scenario == "conflict":
        code = code.replace("in scores if", "in sorted(scores) if")
        original = state_contracts.exercise

        async def simulated(*args):
            rows = await original(*args)
            for row in rows:
                row.update(status="passed", reason="")
            return rows

        monkeypatch.setattr(state_contracts, "exercise", simulated)
    policy = fixture.save(d.afs, root)
    ticket = factory_review.desktop(
        d,
        str(root),
        dict(
            business_review=True,
            allow_routine=scenario != "manual",
            review_revision=policy["revision"],
        ),
    )
    planner = Recorder([])
    editor = Editor({"label.py": code})
    editor.router = Recorder([reply(json.dumps(fixture.GOOD))])
    editor.router.models = {"m": object()}
    it = iter((NativeBackend(planner, model="m"), editor))
    factory = Factory(d.afs, lambda _: next(it, editor))
    job = await factory_simple.start(
        factory,
        str(root),
        GOAL if scenario == "sensitive" else GOAL.replace("session", "round"),
        "m",
        "review",
        approved=True,
        _review=ticket,
    )
    run = await factory.wait(job["id"])
    assert not planner.seen and len(run["simple"]["input_plan"]) == 3, run.get("error")
    assert all("expect" not in c for c in run["simple"]["input_plan"])
    if scenario == "ok":
        assert run["state"] == "applied", run.get("impact")
        assert (root / "label.py").read_text() == code
    else:
        assert (root / "label.py").read_text() == old
    if scenario == "sensitive":
        assert "sensitive" in run["impact"]["reason"]
    if scenario in ("manual", "ok", "sensitive"):
        assert run["state"] == ("applied" if scenario == "ok" else "review"), run["error"]
        assert run["pending_inputs"] == 0
        assert len(run["input_checks"]) == 3
        assert all(c["source"] == "requirement" for c in run["input_checks"])
        assert not run["input_observations"]
        assert [c["result"] for c in run["input_confirmations"]] == [["y", "a"], ["a", "y"], ["a"]]
        assert all(
            set(row) == {"number", "properties", "source", "status"} for row in run["input_checks"]
        )
    elif scenario == "missing":
        assert run["state"] == "review" and run["pending_inputs"] == 3
    else:
        assert run["state"] == "failed", run["error"]
