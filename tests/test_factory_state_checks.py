"""Independent examples for state transitions, projections and planner contradictions."""

from itertools import product
from types import SimpleNamespace

import pytest
from kaos.harness import decision_cases, state_checks

TRACE = "Start at 2. Apply signed changes in order. Clamp to [0, 4] after each step. Report the level after each step."
COUNT = "Uses path. Count visits to any previously visited level including the initial level."


def row(name, args, expected):
    return dict(file=name + ".py", call=name, args=args, expect=expected)


def infer(
    rule=TRACE, caller=COUNT, *, samples=(), saved=(), observed=None, names=None, params="steps"
):
    text = f"path.py: path({params}) {rule}\nsummary.py: summary({params}) {caller}"
    unit = SimpleNamespace(files=["path.py", "summary.py"], examples=list(samples))
    facts = observed or [("path", [[1, -2, 1]], [3, 1, 2])]
    audit = {}
    decision_cases.derived_examples(
        text, facts, [unit], saved, names or {"path": {"path.py"}}, audit=audit
    )
    return unit.examples, audit


def test_each_clamp_changes_the_next_step():
    model = state_checks.counter(TRACE)
    for xs in product([-6, -2, 0, 2, 6], repeat=4):
        expected = []
        level = 2
        for x in xs:
            level = sorted([0, level + x, 4])[1]
            expected.append(level)
        assert model.run([list(xs)]) == expected
    assert model.run([[False]]) is None
    assert model.run([[10**10]]) is None
    assert model.run([[1] * 65]) is None
    assert model.run([[], 0]) is None


def test_recalculate_guesses_without_using_proposed_answers():
    inputs = [[-3, 2], [4, -1, -1], [1, 0, 0]]
    samples = [row("summary", [x], 100) for x in inputs]
    examples, audit = infer(samples=samples)
    assert audit["corrected"] == 3
    assert [c["expect"] for c in examples] == [1, 1, 2]
    assert all(c["expect"] == 100 for c in samples)


@pytest.mark.parametrize(
    "changes",
    [
        dict(rule=TRACE + " Reset every fifth step."),
        dict(rule=TRACE.replace("signed", "positive")),
        dict(rule=TRACE.replace("[0, 4]", "[4, 0]")),
        dict(names={"path": {"unknown.py"}}),
        dict(names={"path": {"path.py", "b.py"}}),
        dict(observed=[("path", [[1, 2]], [3, 5])]),
        dict(saved=[dict(examples=[row("path", [[1, 2]], [3, 5])])]),
        dict(caller=COUNT + " Ignore the first event."),
        dict(saved=[dict(examples=[row("summary", [[1, -2, 1]], 99)])]),
    ],
)
def test_ambiguous_or_contradictory_rule_never_changes_caller(changes):
    sample = row("summary", [[3, -2]], 7)
    examples, audit = infer(samples=[sample], **changes)
    assert sample in examples and not audit


def test_pair_conflict_never_uses_model_as_an_oracle():
    helper = "For ordered [account,amount] pairs return the allocations per account entry."
    caller = "Calls path. Return total amount minus total allocations."
    observed = [("path", [[[1, 4], [1, 6]], 7], [4, 3])]
    args = [[[2, 3], [1, 4]], 6]
    a, b = row("path", args, [3, 4]), row("summary", args, 2)
    kwargs = dict(observed=observed, params="items,limit", samples=[a, b])
    examples, audit = infer(helper, caller, **kwargs)
    assert audit == {"inconsistent_pairs": 1}
    assert examples == [a, row("summary", observed[0][1], 3)]
    assert b in infer(helper, caller, **kwargs, saved=[dict(examples=[b])])[0]
    assert b in infer(helper, caller + " Plus tax.", **kwargs)[0]
    assert b in infer(helper, caller.replace("amount", "price"), **kwargs)[0]
    assert b in infer(helper.replace("account,amount", "amount,amount"), caller, **kwargs)[0]


@pytest.mark.parametrize(
    "rule,answer",
    [
        ("sum of absolute differences between adjacent values", 7),
        ("count increases between consecutive readings", 1),
        ("count decreases between consecutive readings", 1),
        ("number of duplicate results after their first appearance", 1),
        ("last output", 6),
    ],
)
def test_scalar_projections_on_observed_sequences(rule, answer):
    examples, _ = infer(
        "Compute the encoded samples.",
        "Uses path. Return the " + rule + ".",
        observed=[("path", ["source"], [3, 1, 1, 6])],
    )
    assert examples == [row("summary", ["source"], answer)]


def test_exhaustion_uses_a_confirmed_limit_without_guessing_partial_grants():
    helper = (
        "For ordered [team,request] integer pairs return the grant for each application. "
        "Requests are positive. Total grants for each team cannot exceed limit. A team may appear again."
    )
    caller = "Uses path. Return total request minus total grants."
    examples, _ = infer(
        helper,
        caller,
        observed=[("path", [[[7, 5], [8, 3], [7, 6]], 8], [4, 2, 4])],
        params="items,limit",
    )
    extra = [[[7, 5], [8, 3], [7, 6], [7, 5]], 8]
    assert row("path", extra, [4, 2, 4, 0]) in examples
    assert row("summary", extra, 9) in examples
    for desc in [helper + " Refunds allowed.", helper.replace("team may", "team may not")]:
        cases, _ = infer(
            desc, caller, observed=[("path", [[[7, 8]], 8], [8])], params="items,limit"
        )
        assert all(c["args"] != [[[7, 8], [7, 8]], 8] for c in cases)
