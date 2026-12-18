"""Production guards for shape normalization and combined assertion routing."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from kaos.harness import acceptance_examples, example_review, factory_recovery
from kaos.harness.session import NativeBackend
from tests import test_factory as fixtures
from tests.test_harness_session import ScriptedRouter, reply


@pytest.mark.parametrize(
    "values",
    [
        [[1, "p"], [2, "q"]],
        [{"date": 12}, {"date": 18}],
    ],
)
def test_call_with_records_needs_one_argument(values):
    candidate = dict(call="process", args=values)
    example_review._shape(candidate, "export process(items) handles sensor readings")
    assert candidate["args"] == [values]
    example_review._shape(candidate, "export process(items) handles sensor readings")
    assert candidate["args"] == [values]


@pytest.mark.parametrize(
    ("spec", "args"),
    [
        ("process(items)", [1, 2]),
        ("process(items)", [["x"], "y"]),
        ("process(items)", [[["x"], ["y"]]]),
        ("process(a,b)", [["x"], ["y"]]),
        ("process(items) or process(a,b)", [["x"], ["y"]]),
        ("process(...items)", [["x"], ["y"]]),
        ("process(items=())", [["x"], ["y"]]),
        ("preprocess(items)", [["x"], ["y"]]),
    ],
)
def test_no_guess_on_ambiguous_inputs(spec, args):
    candidate = dict(call="process", args=args)
    example_review._shape(candidate, spec)
    assert candidate["args"] == args


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("responses", "owner"),
    [
        ([dict(worker=1, status="failed")], 1),
        (
            [
                dict(
                    worker=1,
                    status="unverified",
                    reason="Command denied or offline sandbox unavailable.",
                )
            ],
            3,
        ),
        (
            [
                dict(
                    worker=1,
                    status="unverified",
                    reason="Function raised an error or returned unsupported data.",
                )
            ],
            1,
        ),
        ([dict(worker=1, status="failed"), dict(worker=2, status="failed")], 3),
        ([dict(worker=2, status="passed")], 3),
    ],
)
async def test_retry_guided_by_failed_prerequisite(monkeypatch, responses, owner):
    evaluate = AsyncMock(return_value=responses)
    monkeypatch.setattr(acceptance_examples, "evaluate", evaluate)
    workers = [
        dict(
            number=n,
            files=[f"{n}.py"],
            examples=[dict(file=f"{n}.py"), dict(file="other.py")],
        )
        for n in range(1, 5)
    ]
    workers[2]["inputs"] = [1, 2]
    result = await factory_recovery.responsible_stage(
        SimpleNamespace(), "tree", dict(workers=workers), 3, lambda: None
    )
    assert result == owner
    assert evaluate.await_args.args[2] == [
        dict(number=n, examples=[dict(file=f"{n}.py")]) for n in (1, 2)
    ]


setup = fixtures.setup


@pytest.mark.asyncio
async def test_failed_producer_is_rebuilt_before_consumer(setup):
    from kaos.harness.workspace import detect_sandbox

    if detect_sandbox() == "none":
        pytest.skip("Requires sandbox")
    root, factory, _ = setup
    for path in ("units.py", "display.py"):
        (root / path).write_text("# TODO\n")
    (root / "requirements.md").write_text(
        "units.py: double(x) returns x times two.\n"
        "display.py: render(x) returns double(x) as a string."
    )
    (root / "owner.py").write_text(
        "from display import render\nassert render(5)=='10', 'TEST_MESSAGE'"
    )
    (root / "verify.py").write_text("import units\n")

    render = "from units import double\ndef render(x):return str(double(x))"
    router = ScriptedRouter(
        [
            reply("```python\n" + source + "\n```")
            for source in [
                "def double(x):return x",
                render,
                "def double(x):return x*2",
                render,
            ]
        ]
    )
    factory.backend = lambda _: NativeBackend(router, model="local")
    run = factory.start(
        str(root),
        "Follow requirements.md.",
        [
            dict(
                task="Create converter\nFiles: units.py",
                model="local",
                examples=[dict(file="units.py", call="double", args=[6], expect=12)],
            ),
            dict(task="Create display\nFiles: display.py", model="local", after=[1]),
        ],
        "python3 -B verify.py",
        "auto",
        ceiling="7 calls",
        acceptance="python3 -B owner.py",
        retry_acceptance=True,
    )
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert run["recovery"]["reason"] == "prerequisite_probe"
    assert run["recovery"]["rerun"] == [1, 2]
    assert run["example_results"][0]["status"] == "passed"
    assert len(router.seen) == 4
    assert "TEST_MESSAGE" not in str(router.seen)
    assert (root / "units.py").read_text() == "# TODO\n"


def test_markdown_interface_with_direct_paths_and_nested_lists():
    from kaos.harness import factory_inputs as inputs

    task = dict(task="Write code\nFiles: pkg/a.py", inputs=[])
    other = dict(task="Write code\nFiles: a.py")
    run = dict(goal="Follow rules.md", workers=[task, other])
    data = "\n- `pkg/a.py`: `f(x)` returns lists of lists.\n* a.py: f(x) uses strings."
    text = inputs.component_brief(data, "pkg/a.py", run, task, "", "")
    assert "lists of lists" in text and "uses strings" not in text
    assert "Use [a,b]" in text
    assert inputs.interface_example(data, "pkg/a.py", [["f", [0], []]])
    assert inputs.focus(data, task) != data
    assert inputs.focus(data + "\npkg/a.py: duplicate", task) == data + "\npkg/a.py: duplicate"
    assert "Use [a,b]" not in inputs.component_brief(
        data.replace("of lists", "of tuples"), "pkg/a.py", run, task, "", ""
    )


@pytest.mark.asyncio
async def test_tuple_projection_is_visible_without_changing_saved_json_semantics(
    tmp_path,
):
    from kaos.harness.workspace import Workspace, detect_sandbox

    if detect_sandbox() == "none":
        pytest.skip("Requires sandbox")
    with Workspace(tmp_path, strict=True, network=False) as ws:
        ws.write_text("convert.py", "def read(x):return [(1,2)] if x else [[1,2]]")
        snap = ws.snapshot("original")
        rows = [
            dict(file="convert.py", call="read", args=[arg], expect=[[1, 2]])
            for arg in (True, False)
        ]
        session = SimpleNamespace(workspace=ws, hooks=None, _decide=AsyncMock(return_value=True))
        reports = await acceptance_examples.evaluate(
            session, snap, [dict(number=1, examples=rows)], lambda: None
        )
        assert [r["status"] for r in reports] == ["passed", "passed"]
        assert "tuple" in reports[0]["reason"] and "reason" not in reports[1]


@pytest.mark.parametrize(
    ("observed", "expected", "hint"),
    [
        ([[3, 7]], [[3, 4]], "result[0][1] is too high"),
        ([3], [3, 5], "result has too few items"),
        ({"SECRET_KEY": "SECRET_VALUE"}, {"a": 1}, "result has different keys"),
        (["SECRET_VALUE"], [0], "result[0] has the wrong type"),
        (True, 1, "result has the wrong type"),
        ([1], [1], ""),
    ],
)
def test_public_difference_never_quotes_observed_data(observed, expected, hint):
    from kaos.harness.factory_inputs import _difference

    assert _difference(observed, expected) == hint


@pytest.mark.parametrize("key", ["issue", "approved_tree", "recheck_of", "reconciled", "recovery"])
def test_restricted_builds_and_exhausted_budgets_skip_extra_probes(key):
    ledger = SimpleNamespace(gate=lambda: None)
    run = {"retry_acceptance": True}
    assert factory_recovery.eligible(run, 1, ledger)
    assert not factory_recovery.eligible({**run, key: True}, 1, ledger)
    assert not factory_recovery.eligible(run, 2, ledger)
    assert not factory_recovery.eligible(run, 1, SimpleNamespace(gate=lambda: "spent"))


def test_non_json_map_keys_isolated_to_the_offending_proposal():
    import json

    good = dict(file="read.py", call="read", args=[1], expect={"1": 4})
    unit = dict(brief='Keep {1: 2} and "None" as text', files=["read.py"], examples=[good, "bad"])
    raw = json.dumps({"units": [unit]}).replace('"bad"', '{"expect": {-5: None, 8: True}}')
    assert example_review.plan_object(raw) == {"units": [dict(unit, examples=[good])]}
    assert not example_review.plan_object('{"units":[{"files":{1: "a"}}]}')
    assert not example_review.plan_object('{"units":[{"examples":[{"expect":{1: run()}}]}]}')


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("second", "expected"),
    [
        ("b.py: other(x)", "a.py"),
        ("b.py: compute(x)", "wrong.py"),
        ("wrong.py: compute(x)", "wrong.py"),
    ],
)
async def test_only_reassign_a_unique_documented_export(second, expected):
    case = dict(file="wrong.py", call="compute", args=[1], expect=2)
    unit = SimpleNamespace(examples=[case], files=["a.py"])
    other = SimpleNamespace(examples=[], files=["b.py"])
    await example_review.screen([unit, other], "a.py: compute(x)\n" + second, [], None, None, "rid")
    assert case["file"] == expected


@pytest.mark.parametrize(
    ("candidate", "visible", "conflict"),
    [
        ([{}], [[[]]], True),
        ([[]], [[{}]], True),
        ([[["a", 10]]], [[[[5, 8]]]], True),
        ([[[1.1, True]]], [[[[5, False]]]], False),
        ([[[1, None]]], [[[[5, 8]]]], False),
        ([[[1, "s"]]], [[[[5, 8], [6, "z"]]]], False),
        ([[["a"]]], [[[[5, 8]]]], False),
        ([[["a", 0]]], [[]], False),
        ([{}], [[[]], [{}]], False),
        ([{}], [], False),
    ],
)
def test_only_confident_container_and_record_mismatches(candidate, visible, conflict):
    assert example_review._input_conflict(candidate, visible) is conflict


@pytest.mark.asyncio
async def test_mismatched_prediction_does_not_replace_owner_or_seed_capture():
    unit = SimpleNamespace(
        files=["tool.py"], examples=[dict(file="tool.py", call="read", args=[[["a", 3]]], expect=3)]
    )
    visible = [["read", [[[1, 3]]], 3]]
    inputs = []
    stats = await example_review.screen(
        [unit], "tool.py: read(rows)", visible, None, None, "run", inputs=inputs
    )
    assert stats["uncertain"] == 1
    assert unit.examples == [] and inputs == [[]] and visible == [["read", [[[1, 3]]], 3]]


@pytest.mark.parametrize(
    ("contract", "should_hint"),
    [
        ("lookup(x) earlier entry wins ties.", True),
        ("lookup(x) last record on ties.", True),
        ("lookup(x) stores the last entry. Sort ties alphabetically.", False),
        ("lookup(x) duplicate entries are allowed.", False),
    ],
)
def test_tie_guidance_stays_on_the_specified_assignment(contract, should_hint):
    from kaos.harness.factory_inputs import component_brief

    worker = dict(task="New module\nFiles: core.py", inputs=[])
    dep = dict(task="Use it\nFiles: view.py", inputs=[1])
    run = dict(goal="Follow rules.md", workers=[worker, dep])
    instructions = "core.py: " + contract + "\nview.py: show(x) displays the value."
    text = component_brief(instructions, "core.py", run, worker, "", "")
    assert ("stored item on equality" in text) is should_hint
    assert "view.py: show" not in text
    consumer = component_brief(instructions, "view.py", run, dep, "", "")
    assert contract in consumer and "stored item on equality" not in consumer
