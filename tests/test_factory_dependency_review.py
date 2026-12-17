"""Only an independently relevant repair may turn a conflicting prediction into review."""

import shutil
import pytest
from kaos.harness import acceptance_examples as checks
from tests import test_factory as fixtures
from tests.test_factory import Editor, VERIFY
from tests.test_factory_probes import sandbox

setup = fixtures.setup


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    [
        "python",
        "node",
        "unrelated",
        "different input",
        "crash",
        "unnecessary",
        "manual",
        "regression",
        "unrelated import",
    ],
)
async def test_review_dependency_with_only_one_file_reverted(setup, case):
    root, factory, agents = setup
    path = "delta.py"
    previous = "def inc(x): return x - 1\n"
    changed = "def inc(x): return x + 1\n"
    caller = "from delta import inc\ndef next_id(x): return 2 * inc(x)\n"
    command = "from service import next_id\nassert next_id(3) == 8\n"
    if case == "node":
        if not shutil.which("node"):
            pytest.skip("Need Node")
        path = "delta.mjs"
        previous = "export function inc(x){return x-1}"
        changed = "export function inc(x){return x+1}"
        (root / "service.mjs").write_text(
            "import {inc} from './delta.mjs';export function next_id(x){return inc(x)*2}"
        )
        script = "import assert from 'node:assert/strict';import {next_id} from './service.mjs';assert.equal(next_id(3),8);"
        command = f"import subprocess\nsubprocess.run(['node','--input-type=module','-e',{script!r}],check=True)\n"
    if case == "different input":
        command = "from service import next_id\nassert next_id(7) == 16\n"
    if case == "unrelated":
        caller = "def next_id(x): return x*2+2\n"
    if case == "unnecessary":
        caller = "from delta import inc\ndef next_id(x):return 8\n"
    if case == "unrelated import":
        (root / "other.py").write_text(changed)
        caller = "from other import inc\ndef next_id(x):return inc(x)*2\n"
    if case == "crash":
        previous = "def inc(x): return x-1\n"
        caller = "from delta import inc\ndef next_id(x):return {4:8}[inc(x)]\n"
    (root / path).write_text(previous)
    (root / "service.py").write_text(caller)
    (root / "check.py").write_text(command)
    example = dict(file=path, call="inc", args=[3], expect=2 if case == "regression" else 6)
    job = dict(task="Fix helper", model="a", examples=[example])
    if case != "manual":
        job["prediction_ids"] = [checks.prediction_id(example)]
    agents["a"] = Editor({path: changed})
    run = factory.start(
        str(root),
        "Fix new IDs",
        [job],
        VERIFY,
        "auto",
        acceptance="python3 -B check.py",
    )
    await factory.wait(run["id"])
    if case in {"node", "python"}:
        assert run["state"] == "review", run["error"]
        assert run["disputed_examples"] == 1
        assert "helper" in run["example_results"][0]["reason"]
        with pytest.raises(ValueError, match="disputed"):
            await factory.apply(run["id"], "auto")
    else:
        assert run["state"] == "failed"
        assert not run.get("disputed_examples")
    assert not run.get("qualified_examples")
    assert (root / path).read_text() == previous


@pytest.mark.parametrize(
    "args,label,expected",
    [
        ([[1, 3, 7], 4], "pair boundary", [[1, 3, 7], 2]),
        ([[2, 5, 8], 3], "pair boundary", [[2, 5, 8], 7]),
        ([[2, 5, 8]], "equal elements", [[2, 2, 8]]),
        ([[["x", 2], ["y", 5]]], "repeat key", [[["x", 2], ["x", 5]]]),
        ([[[1, 4], [5, 8]]], "touching intervals", [[[1, 4], [4, 8]]]),
    ],
)
def test_observed_pair_transformations(args, label, expected):
    import copy
    from kaos.harness.factory_mutations import changes

    original = copy.deepcopy(args)
    assert any(
        kind == label and case["args"] == expected for kind, case in changes(dict(args=args))
    )
    assert args == original


def test_unknown_and_mixed_record_types_do_not_create_interactions():
    from kaos.harness.factory_mutations import _interactions

    for v in [
        [True, 2],
        [[1, 4], ["2", 4]],
        [["a", 1], ["b"]],
        [{}, []],
        [[True, 1], [0, 1]],
    ]:
        assert not list(_interactions(dict(args=[v])))


@sandbox
@pytest.mark.asyncio
async def test_duplicate_key_capture_stays_pending(setup):
    root, factory, _ = setup
    source = "def prices(rows):\n    return min(p for k,p in rows)\n"
    (root / "cost.py").write_text(source)
    seed = dict(file="cost.py", call="prices", args=[[["a", 2], ["b", 8]]])
    record = await factory.capture_examples(str(root), [seed], approved=True, strengthen=True)
    assert record["status"] == "pending"
    assert any(c["args"] == [[["a", 2], ["a", 8]]] and c["expect"] == 2 for c in record["examples"])
    assert (root / "cost.py").read_text() == source


@pytest.mark.parametrize(
    "rule,prediction,actual,wrong",
    [
        ("values in ascending order.", [1, 2], [2, 1], True),
        ("values in descending order.", [3, 2], [2, 3], True),
        ("strings in lexicographic order.", ["a", "b"], ["b", "a"], True),
        (
            "coordinates [row,column] in row-major order.",
            [[0, 2], [1, 1]],
            [[1, 1], [0, 2]],
            True,
        ),
        (
            "coordinates [x,y] in row-major order.",
            [[0, 2], [1, 1]],
            [[1, 1], [0, 2]],
            False,
        ),
        ("indices in ascending order.", [1, 3], [2, 1], False),
        ("values in ascending order. Reverse when set.", [1, 2], [2, 1], False),
        ("values in descending order of arrival.", [2, 1], [1, 2], False),
        ("values in ascending order.", [0, 1], [True, False], False),
        ("values in descending order.", [2, 1], [2, 1], False),
    ],
)
def test_explicit_order(rule, prediction, actual, wrong):
    from kaos.harness.decision_cases import wrong_order

    doc = "order.py: sort(xs) returns " + rule
    case = dict(file="order.py", call="sort", expect=prediction)
    assert wrong_order(doc, case, actual) is wrong
    assert not wrong_order(doc, dict(case, file="other.py"), actual)


@sandbox
@pytest.mark.asyncio
async def test_order_breach_blocks_a_patch_without_a_previous_export(setup):
    root, factory, agents = setup
    (root / "owner.py").write_text("from numberset import rank\nassert rank([1])==[1]\n")
    (root / "spec.md").write_text(
        "numberset.py: rank(xs) returns unique values in ascending order."
    )
    agents["a"] = Editor({"numberset.py": "def rank(xs):return xs\n"})
    example = dict(file="numberset.py", call="rank", args=[[7, 3]], expect=[3, 7])
    job = dict(
        model="a",
        task="Implement rank",
        examples=[example],
        prediction_ids=[checks.prediction_id(example)],
    )
    run = factory.start(
        str(root),
        "Follow spec.md.",
        [job],
        VERIFY,
        "auto",
        acceptance="python3 -B owner.py",
    )
    await factory.wait(run["id"])
    assert run["state"] == "failed"
    assert "output order" in run["example_results"][0]["reason"]
    assert "captured" not in run["example_results"][0]
    assert not run.get("disputed_examples")


def test_planner_shares_slots_across_modules_and_functions():
    def case(file, name, i):
        return dict(file=file, call=name, args=[i], expect=i)

    group = [case("util.py", "first", i) for i in range(4)]
    second = case("util.py", "second", 5)
    third = case("other.py", "first", 6)
    assert checks.proposals([*group, second, third]) == [group[0], second, third]
    assert checks.proposals([*group, second]) == [*group[:2], second]
    assert checks.proposals([*group, second, dict(second, expect=7), third]) == [*group[:2], third]
    assert checks.proposals([*group, {}]) == group[:3]
    with pytest.raises(ValueError):
        checks.validate([*group, second])


def test_late_examples_survive_known_inputs_and_repeated_key_variations():
    first = dict(file="batch.py", call="apply", args=[[["a", 1], ["b", 2]]], expect=1)
    second = dict(first, args=[[["x", 0], ["y", 0]]])
    clash = dict(first, args=[[["a", 1], ["a", 0]]])
    covered = dict(file="query.py", call="lookup", args=[[3]], expect=4)
    new = dict(covered, args=[[4]], expect=5)
    rows = [first, second, clash, covered, new]
    assert checks.proposals(rows, covered=[["lookup", [[3]], 4]]) == [first, clash, new]
    assert checks.proposals([first, second, clash]) == [first, second, clash]
