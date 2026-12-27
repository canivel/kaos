from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from kaos.harness import interval_contract as intervals, state_contracts as state

GOAL = "Return the length of the shortest nonempty contiguous slice with sum equal to 5."


@pytest.mark.parametrize(
    "goal,values,expected",
    [
        (GOAL, [2, 3, 0, 5], 1),
        (
            "Find length of longest non-empty contiguous window whose product is at most 6.",
            [1, 3, 2, 3],
            3,
        ),
        (
            "Compute the length of shortest nonempty contiguous subarray with minimum less than -2.",
            [3, -3],
            1,
        ),
        (
            "Return length of longest nonempty contiguous segment with maximum exactly 2.",
            [3, 1, 2, 1, 3],
            3,
        ),
        (
            "Find length of shortest nonempty contiguous window whose sum is at least 4.",
            [-4, 3, 2],
            2,
        ),
        ("Find length of longest nonempty contiguous slice whose sum is zero.", [2, -2, -2, 2], 4),
    ],
)
def test_exhaustive_lengths(goal, values, expected):
    spec = intervals.contract(goal.lower())
    assert intervals.length(spec, [values]) == expected
    for unsupported in [[], [[True]], [[1.2]], [[0] * 25], [[3], 5], [[-(10**12)]]]:
        assert intervals.length(spec, unsupported) is None


def test_ambiguous_or_missing_contract_abstains():
    for text in [
        "Do not " + GOAL,
        GOAL + " Exclude singletons.",
        GOAL + " Circular input.",
        GOAL + GOAL,
        GOAL.replace("5", "5.9"),
        GOAL.replace("nonempty ", ""),
    ]:
        assert not intervals.contract(text.lower())
    assert intervals.length(intervals.contract(GOAL.lower()), [[1, 1]]) is None


@pytest.mark.asyncio
async def test_only_prove_inputs_for_witnessed_interface(monkeypatch):
    sample = dict(file="src.py", call="size", args=[[1, 4, 0, 5]])
    session = SimpleNamespace(workspace=None, hooks=[], permissions=None)
    run = dict(goal=GOAL, simple=dict(input_plan=[sample]), acceptance="python acceptance.py")
    read = AsyncMock(return_value="from src import size\nassert size([4,1])==2\n")
    monkeypatch.setattr(state.factory_inputs, "_read", read)

    async def probes():
        return await state.derive(session, run, ["src.py"])

    (proof,) = await probes()
    assert proof.example == dict(sample, expect=1)
    run["saved_examples"] = [dict(examples=[dict(sample, expect=7)])]
    assert not await probes()
    run["saved_examples"] = []
    read.return_value += "assert size([0,5])==2\n"
    assert not await probes()
    read.return_value = "from src import other\nassert other([4,1])==2\n"
    assert not await probes()


def test_unrelated_target_and_extra_conditions_do_not_prove_an_output():
    goal = "rank(values) " + GOAL.lower() + " run python -b test.py and python -b verify.py."
    assert intervals.contract(goal, "rank")
    assert not intervals.contract(goal, "other")
    assert not intervals.contract(
        goal.replace("python -b verify.py", "skip negative values"), "rank"
    )


def test_signed_boundaries_against_pairwise_reference():
    from itertools import product
    from operator import le, ge, lt, gt, eq
    from random import Random

    rng = Random(19113)
    for longest, later, one_based, exclusive in product([False, True], repeat=4):
        for words, op in [
            ("at least", ge),
            ("at most", le),
            ("less than", lt),
            ("greater than", gt),
            ("exactly", eq),
        ]:
            goal = (
                "select_range(data, cutoff) Find [start, end] of the "
                + ("longest" if longest else "shortest")
                + " nonempty contiguous segment with sum "
                + words
                + " cutoff. Data are signed integers. Use "
                + ("one" if one_based else "zero")
                + "-based "
                + ("half-open" if exclusive else "inclusive")
                + " indices and prefer the "
                + ("latest" if later else "earliest")
                + " start on ties. Return [] if there is no match."
            )
            check = intervals.bounds(goal, "select_range")
            for _ in range(50):
                xs = [rng.randrange(-5, 6) for i in range(rng.randrange(12))]
                cutoff = rng.randrange(-4, 5)
                scores = []
                for i in range(len(xs)):
                    n = 0
                    for j in range(i, len(xs)):
                        n += xs[j]
                        if op(n, cutoff):
                            scores.append(
                                (
                                    (1 if longest else -1) * (j - i),
                                    i if later else -i,
                                    [i + one_based, j + one_based + exclusive],
                                )
                            )
                expected = max(scores)[2] if scores else []
                assert check.answer([xs, cutoff]) == expected


def test_bounds_require_agreement_on_interface_domain_and_ties():
    goal = (
        "region(xs,maxval) Return [start,end] for the longest nonempty consecutive window "
        "with sum at most maxval. Use zero-based inclusive indices and prefer a later start on ties. Return [] if none qualifies."
    )
    rule = intervals.bounds(goal, "region")
    assert rule.answer([[7, -4], 3]) == [0, 1]
    assert rule.answer([[3, 4, 3], 3]) == [2, 2]
    for unknown in [
        goal.replace("maxval.", "other."),
        goal.replace("inclusive", "exclusive"),
        goal.replace("later", "random"),
        goal + " Do not count refunds.",
        goal.replace("region", "unknown"),
    ]:
        assert not intervals.bounds(unknown, "region")
    for data in [[True], [3.2], ["4"], [0] * 25]:
        assert rule.answer([data, 5]) is None
    call = dict(file="api.py", call="region", args=[[8, -6], 4])
    run = dict(goal=goal, simple=dict(input_plan=[call]))
    owner = dict(call, args=[[3, 2, 7], 6], expect=[0, 1])
    assert state.exact_probes(run, [(owner, [])])[0].example["expect"] == [0, 1]
    assert not state.exact_probes(run, [(dict(owner, expect=[1, 2]), [])])
    assert not state.exact_probes(run, [(dict(owner, args=[[], 5], expect=[]), [])])
