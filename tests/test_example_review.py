"""General cases for the Factory planner's evidence and prior behavior."""

import json
from types import SimpleNamespace

import pytest

from kaos.harness import acceptance_examples, example_review
from kaos.harness.session import NativeBackend
from kaos.harness.team import Unit
from kaos.harness.workspace import Workspace, detect_sandbox
from tests import test_factory as fixtures
from tests.test_factory import Editor, VERIFY
from tests.test_harness_session import ScriptedRouter, reply

setup = fixtures.setup
sandbox = pytest.mark.skipif(detect_sandbox() == "none", reason="needs an offline sandbox")
RULE = "Keep the highest acknowledged position."
CASE = dict(file="part.py", call="advance", args=[1, 3], expect=3)


def test_plan_scalars_and_syntax():
    source = r'{"name":"None True \"False\"","values":[None,null,True,false,False]}'
    assert example_review.plan_object(source) == {
        "name": 'None True "False"',
        "values": [None, None, True, False, False],
    }
    assert not example_review.plan_object('{"units": [run()]}')
    assert not example_review.plan_object('{"units": [1+2]}')


@pytest.mark.asyncio
async def test_plan_blind_batch_preserves_authoritative_examples(setup):
    root, service, _ = setup
    (root / "owner.py").write_text("assert advance(1,3) == 3\n")
    cases = [CASE, dict(CASE, args=[0, 7], expect=987654), dict(CASE, args=[4, 2], expect=4)]
    unit = dict(brief="TEST_PRIVATE_PLANNER_TEXT", files=["part.py"], examples=cases)
    answer = {"1": 7, "2": 4}
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit]))), reply(json.dumps(answer))])
    service.backend = lambda _: NativeBackend(router, model="local")
    result = await service.plan(
        str(root),
        RULE,
        "local",
        "auto",
        "6 calls",
        acceptance="python owner.py",
        review_examples=True,
    )
    assert result["usage"]["calls"] == 2 and result["usage"]["tokens"] == 20
    assert result["assignments"][0]["examples"] == [cases[2]]
    assert result["example_audit"]["repeated"] == result["example_audit"]["disputed"] == 1
    assert result["example_audit"]["agreed"] == 1
    review = str(router.seen[-1])
    assert "987654" not in review and unit["brief"] not in review
    assert len(router.seen[-1]) == 2


@pytest.mark.parametrize(
    "text",
    [
        '{"1":{"rule":"some rule","value":0},"1":{"rule":"some rule","value":1}}',
        '{"2":{"rule":"some rule","value":1}}',
        '{"1":{"rule":"some rule","value":NaN}}',
        '{"1":"[3]","2":null}',
        "oops",
    ],
)
def test_ambiguous_answer_cannot_confirm(text):
    with pytest.raises(ValueError):
        example_review._parse(reply(text), 1)


@pytest.mark.asyncio
async def test_limits_and_saved_precedence():
    unit = Unit("unit", "work", examples=[CASE, dict(CASE, args=[0, 2], expect=2)])
    ledger = SimpleNamespace(gate=lambda: None, lines=lambda: [("conversation", "calls", 4, 5)])
    stats = await example_review.screen(
        [unit],
        RULE,
        [],
        None,
        ledger,
        "id",
        saved=[dict(examples=[dict(CASE, expect=17)])],
        review=True,
    )
    assert stats["protected"] == 1 and stats["status"] == "budget"
    assert unit.examples == [dict(CASE, args=[0, 2], expect=2)]


@sandbox
@pytest.mark.asyncio
async def test_capture_then_enable_and_replay_without_model(setup):
    root, service, agents = setup
    (root / "part.py").write_text("def advance(a,b):return max(a,b)\n")
    with pytest.raises(ValueError, match="Approve"):
        await service.capture_examples(str(root), [CASE])
    item = await service.capture_examples(str(root), [dict(CASE, expect=-1)], approved=True)
    assert item["examples"] == [CASE] and item["status"] == "pending"
    with Workspace(root) as ws:
        assert not acceptance_examples.library(service.afs, ws.scope)
        acceptance_examples.status(service.afs, ws.scope, item["id"], "active")
    agents["a"] = Editor({"part.py": "def advance(a,b):return a+b\n"})
    run = service.start(
        str(root), "Refactor", [dict(model="a", task="Refactor part.py")], VERIFY, "auto"
    )
    await service.wait(run["id"])
    assert run["state"] == "failed" and run["example_results"][0]["saved"]
    assert '"expect"' not in agents["a"].prompts[0]


@sandbox
@pytest.mark.asyncio
async def test_capture_refuses_unstable_results_and_code_injection(setup):
    root, service, _ = setup
    (root / "part.py").write_text("import secrets\ndef advance(a,b):return secrets.randbits(64)\n")
    for calls in ([CASE], [dict(CASE, file="../part.py")], [dict(CASE, command="true")], []):
        with pytest.raises(ValueError):
            await service.capture_examples(str(root), calls, approved=True)
    with Workspace(root) as ws:
        assert not acceptance_examples.library(service.afs, ws.scope, False)


def test_salvage_planner_only_reject_conflicts_and_overflow():
    good = [dict(CASE, args=[i, 0], expect=i) for i in range(4)]
    broken = [CASE, dict(CASE, expect=-1), {}, *good]
    assert acceptance_examples.proposals(broken) == good[:3]
    with pytest.raises(ValueError):
        acceptance_examples.validate(broken)
    assert acceptance_examples.proposals([CASE] * 33) == []


@pytest.mark.parametrize(
    "contract,expected",
    [
        ("advance(a,b) returns max", [1, 3]),
        ("advance(pair) consumes an array", [[1, 3]]),
        ("advance(a,b) or advance(a,b,c)", [[1, 3]]),
        ("advance(a,b=1)", [[1, 3]]),
        ("advance(a,b) or advance(pair)", [[1, 3]]),
    ],
)
def test_signature_repair(contract, expected):
    case = dict(CASE, args=[[1, 3]])
    example_review._shape(case, contract)
    assert case["args"] == expected


@pytest.mark.asyncio
async def test_screen_strict_types_and_omissions(setup):
    root, service, _ = setup
    cases = [dict(CASE, args=[True, 0], expect=True), dict(CASE, args=[1, 0], expect=1)]
    unit = dict(brief="Implement advance", files=["part.py"], examples=cases)
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit]))), reply('{"1":true,"2":true}')])
    service.backend = lambda _: NativeBackend(router, model="local")
    result = await service.plan(str(root), RULE, "local", "auto", "6 calls", review_examples=True)
    chosen = result["assignments"][0]["examples"]
    assert len(chosen) == 1 and chosen[0]["expect"] is True
    assert result["example_audit"]["disputed"] == 1


@sandbox
def test_capture_cli_requires_consent(tmp_path, monkeypatch):
    from click.testing import CliRunner
    from kaos.cli.factory import factory

    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    (root / "part.py").write_text("def advance(a,b):return max(a,b)\n")
    inputs = tmp_path / "calls.json"
    inputs.write_text(json.dumps([dict(file="part.py", call="advance", args=[1, 3])]))
    args = ["--db", str(tmp_path / "db"), "capture", str(inputs), "--cwd", str(root)]
    runner = CliRunner()
    assert runner.invoke(factory, args).exit_code == 2
    result = runner.invoke(factory, [*args, "--approve"])
    assert result.exit_code == 0, (result.exception, result.output)
    data = json.loads(result.output)
    assert data["examples"] == [CASE] and data["status"] == "pending"


@pytest.mark.asyncio
async def test_default_plan_is_local_and_preserves_probes_without_predictions(setup):
    root, service, _ = setup
    (root / "owner.py").write_text("assert advance(1,3)==3\n")
    cases = [dict(CASE, expect=-1), dict(CASE, args=[[4, 2]], expect=4)]
    unit = dict(brief="Implement advance", files=["part.py"], examples=cases)
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit])))])
    service.backend = lambda _: NativeBackend(router, model="local")
    result = await service.plan(
        str(root),
        "Implement advance(a,b). " + RULE,
        "local",
        "auto",
        "6 calls",
        acceptance="python owner.py",
    )
    assert result["usage"]["calls"] == len(router.seen) == 1
    assert result["example_audit"]["disputed"] == 1
    assert result["example_audit"]["unchecked"] == 1
    assert result["assignments"][0]["examples"] == [dict(CASE, args=[4, 2], expect=4)]
    assert result["reference_calls"][0][1]["args"] == [4, 2]
    assert result["boundary_calls"][0]
    assert all(
        "expect" not in c
        for group in ("boundary_calls", "reference_calls")
        for c in result[group][0]
    )


def test_variants_are_bounded_deterministic_and_do_not_mutate_inputs():
    calls = [dict(file="m.py", call="run", args=[arg]) for arg in [False, 2, [1, 2], "a", {"k": 1}]]
    frozen = json.dumps(calls)
    result = example_review.boundaries(calls)
    assert json.dumps(calls) == frozen
    assert [r["args"] for r in result] == [[3], [[1, 1]], ["aa"]]
    assert result == example_review.boundaries(calls)
    assert example_review.boundaries([dict(calls[0], args=[True])]) == []


@pytest.mark.asyncio
async def test_ambiguous_module_cannot_claim_coverage_or_match_saved_call():
    other = dict(CASE, file="other.py")
    units = [Unit("a", "a", examples=[CASE.copy()]), Unit("b", "b", examples=[other])]
    stats = await example_review.screen(
        units, RULE, [["advance", [1, 3], 3]], None, None, "id", saved=[dict(examples=[CASE])]
    )
    assert stats["protected"] == 1 and stats["unchecked"] == 1
    assert units[1].examples == [other]


@pytest.mark.asyncio
async def test_invalid_reviewer_is_charged_and_cannot_confirm(setup):
    root, service, _ = setup
    unit = dict(
        brief="Implement advance", files=["part.py"], examples=[CASE, dict(CASE, args=[2, 3])]
    )
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit]))), reply("oops")])
    service.backend = lambda _: NativeBackend(router, model="local")
    result = await service.plan(str(root), RULE, "local", "auto", "6 calls", review_examples=True)
    assert result["usage"]["calls"] == 2
    assert result["example_audit"]["status"] == "invalid_response"
    assert result["example_audit"]["unchecked"] == 2 and result["example_audit"]["agreed"] == 0


@sandbox
@pytest.mark.asyncio
async def test_simple_unchecked_prediction_stays_pending_after_repeated_proof(setup, monkeypatch):
    from unittest.mock import AsyncMock

    from kaos.harness import factory_simple

    root, service, agents = setup
    agents["a"] = Editor({"resume.py": "def advance(a,b):return max(a,b)\n"})
    jobs = [dict(task="Correct the position", examples=[dict(CASE, file="resume.py")])]
    audit = dict(status="local", proposed=1, agreed=0, unchecked=1)
    monkeypatch.setattr(
        service, "plan", AsyncMock(return_value=dict(assignments=jobs, example_audit=audit))
    )
    (root / "smoke.py").write_text("import resume\n")
    run = await factory_simple.start(
        service, str(root), "Fix acknowledgments", "a", "auto", approved=True
    )
    await service.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert run["example_audit"] == audit and run["qualified_examples"]
    await service.apply(run["id"], "auto")
    assert run["savedExampleStatus"] == "pending"
    assert not acceptance_examples.library(service.afs, run["scope"])


@sandbox
@pytest.mark.asyncio
async def test_capture_rejects_credentials_in_results(setup):
    root, service, _ = setup
    (root / "part.py").write_text("def advance(a,b):return 'sk-'+'x'*24\n")
    with pytest.raises(ValueError, match="credentials"):
        await service.capture_examples(str(root), [CASE], approved=True)
    with Workspace(root) as ws:
        assert not acceptance_examples.library(service.afs, ws.scope, False)


@pytest.mark.asyncio
async def test_shape_repair_cannot_choose_between_inconsistent_proposals():
    calls = []
    unit = Unit("worker", "task", examples=[CASE.copy(), dict(CASE, args=[[1, 3]], expect=4)])
    stats = await example_review.screen(
        [unit], "Use advance(a,b)", [], None, None, "id", inputs=calls
    )
    assert stats["disputed"] == 2 and unit.examples == []
    assert calls == [[dict(file="part.py", call="advance", args=[1, 3])]]


def test_nearby_inputs_vary_later_arguments_too():
    seeds = [dict(file="sales.py", call="forecast", args=[5, n, 0]) for n in (1, 3, 6)]
    assert [row["args"] for row in example_review.boundaries(seeds)] == [
        [6, 1, 0],
        [5, 4, 0],
        [5, 6, 1],
    ]


def segment_case(source, expected):
    return dict(file="parser.mjs", call="extract", args=[source], expect=expected)


async def check_plan(case, rule, **kwargs):
    unit = Unit("unit", "work", files=["parser.mjs"], examples=[case])
    request = "parser.mjs: export extract(source) " + rule
    stats = await example_review.screen(
        [unit], request, kwargs.pop("visible", []), None, None, "id", **kwargs
    )
    return stats, unit.examples


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rule,source,parts,result",
    [
        ("yields maximal sequences of digits", "324,86", ["3", "24", "86"], ["324", "86"]),
        (
            "returns an uppercase array of maximal runs of letters or underscores.",
            "x_a",
            ["X", "_", "A"],
            ["X_A"],
        ),
        (
            "returns a lowercase list of maximal blocks of alphanumerics, underscores, or hyphens",
            "Q-9_B",
            ["q", "-9", "_b"],
            ["q-9_b"],
        ),
        ("returns maximal groups of ASCII letters or digits", "i2V", ["i", "2", "V"], ["i2V"]),
    ],
)
async def test_repartition_only_proposed_groups(rule, source, parts, result):
    stats, examples = await check_plan(segment_case(source, parts), rule)
    assert stats["partition_repairs"] == 1 and stats["unchecked"] == 1
    assert examples == [segment_case(source, result)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rule,source,parts",
    [
        ("returns maximal sequences of digits unless the delimiter is escaped", "234", ["2", "34"]),
        ("returns maximal runs of ascending numbers", "23", ["2", "3"]),
        ("returns maximal runs of digits", "42", ["3", "2"]),
        ("returns maximal runs of letters", "Ab", ["a", "b"]),
        ("returns maximal runs of digits", "1,2", ["1", "2"]),
        ("returns maximal runs of letters", "éB", ["é", "B"]),
        ("returns maximal runs of digits", "012", ["01", "2"]),
    ],
)
async def test_repartition_does_not_guess(rule, source, parts):
    case = segment_case(source, parts)
    if source == "012":
        case["call"] = "other"
    stats, examples = await check_plan(case, rule)
    assert "partition_repairs" not in stats and examples[0]["expect"] == parts


@pytest.mark.asyncio
async def test_repartition_respects_prior_evidence():
    rule = "returns maximal runs of digits"
    saved = segment_case("26", ["2", "6"])
    stats, examples = await check_plan(
        segment_case("26", ["2", "6"]), rule, saved=[dict(examples=[saved])]
    )
    assert not examples and stats["protected"] == 1 and saved["expect"] == ["2", "6"]
    stats, examples = await check_plan(
        segment_case("26", ["2", "6"]), rule, visible=[["extract", ["26"], ["2", "6"]]]
    )
    assert not examples and stats["repeated"] == 1
