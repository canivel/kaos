"""New inputs must be small, reviewable and deterministic."""

import json

import pytest

from kaos.harness.example_review import boundaries


def call(*args):
    return dict(file="read.py", call="read", args=list(args))


def test_check_record_ties_reordering_and_duplicates():
    rows = [["a", 5, "a"], ["a", 8, "b"]]
    data = [call(rows)]
    stored = json.dumps(data)
    result = boundaries(data)
    assert result == [
        call([["a", 5, "a"], ["a", 5, "b"]]),
        call([["a", 8, "b"], ["a", 5, "a"]]),
        call([*rows, rows[1]]),
    ]
    assert json.dumps(data) == stored
    assert boundaries(data) == result
    assert all("expect" not in item for item in result)


def test_check_adjacent_intervals_and_thresholds():
    assert call([[0, 2], [2, 6]]) in boundaries([call([[0, 2], [3, 6]])])
    result = boundaries([call([11, 15], 7)])
    assert result[:2] == [call([11, 15], 11), call([11, 15], 4)]
    assert len(result) == 3


@pytest.mark.parametrize(
    "values",
    [
        [None, None],
        [],
        [[], [1]],
        ["s", "t"],
        [1, False, 4],
        [[False], [True]],
        [[None], [None]],
        [[0, 0], [0, 0], [0, 0]],
        ["A" * 3000],
        [1, 2**60],
        [1, 1, 1],
    ],
)
def test_keep_nearby_suggestions_distinct_and_within_limits(values):
    seeds = [call(values, 1), call(values, 0)]
    result = boundaries(seeds)
    assert len(result) <= 3 and len(set(map(json.dumps, result))) == len(result)
    assert not any(row in seeds for row in result)
    assert len(json.dumps(result, separators=(",", ":"))) <= 3800
    if values == [1, False, 4]:
        assert all(type(row["args"][1]) is int for row in result)


@pytest.mark.asyncio
async def test_plan_from_explicit_stub_inventory(tmp_path):
    from unittest.mock import AsyncMock
    from kaos.harness import factory_inputs
    from kaos.harness.workspace import Workspace

    perms = AsyncMock()
    perms.decide.return_value = True
    goal = "Use brief.md. Check with python test.py."
    names = ["brief.md", "pkg/size.py", "test.py"]
    spec = "- `pkg/size.py`: scale(x) returns x+1."
    with Workspace(tmp_path, strict=True, network=False) as ws:
        ws.write_text("pkg/size.py", "# pending\n")

        async def eligible(paths=names, text=spec, hooks=None):
            return await factory_inputs.documented_stubs(
                ws, paths, goal, text, perms, hooks
            )

        assert await eligible()
        assert not await eligible(names + ["unmentioned.txt"])
        assert not await eligible(names + ["notbrief.md"])
        assert not await eligible(hooks=object())
        assert not await eligible(text=spec + "\n" + spec)
        perms.decide.return_value = False
        assert not await eligible()
        perms.decide.return_value = True
        ws.write_text("pkg/size.py", "def scale(x):return x")
        assert not await eligible()
