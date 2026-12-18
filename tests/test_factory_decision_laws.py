"""Use owner facts only where the project explicitly states an unconditional law."""

from types import SimpleNamespace

import pytest

from kaos.harness.decision_cases import derived_examples


def assertion(value, answer):
    return dict(file="limit.py", call="ok", args=[value], expect=answer)


def derive(rule, facts, examples=(), saved=()):
    unit = SimpleNamespace(files=["limit.py"], examples=list(examples))
    count = derived_examples(
        "limit.py: ok(x) " + rule,
        [("ok", [v], y) for v, y in facts],
        [unit],
        [dict(examples=saved)],
        {"ok": {"limit.py"}},
    )
    return count, unit.examples


@pytest.mark.parametrize(
    ("op", "triple"),
    [
        (">=", [True, False, True]),
        (">", [False, False, True]),
        ("==", [True, False, False]),
        ("!=", [False, True, True]),
        ("<=", [True, True, False]),
        ("<", [False, True, False]),
    ],
)
def test_integer_boundary_probes(op, triple):
    count, examples = derive(
        "accepts any integer. Return true iff x " + op + " -5.",
        [(20, triple[2])],
        [assertion(-5, not triple[0])],
    )
    assert count == 3
    assert examples == [assertion(x, y) for x, y in zip((-5, -6, -4), triple)]


@pytest.mark.parametrize(
    "rule",
    [
        "takes integers. Return x >= 10 unless exempt.",
        "takes integers. Return y >= 10.",
        "takes integers. Return x >= 10.2.",
        "takes integers. Return x >= 10. Except on holidays.",
        "takes positive integers. Return x >= 1.",
        "takes integers. Return true if x >= 10.",
        "takes integers. Return x >= limit().",
        "This function is idempotent for nonempty inputs.",
    ],
)
def test_ambiguous_predicate(rule):
    assert derive(rule, [(20, True)]) == (0, [])


def test_veto_inconsistent_facts_and_respect_saved_cases():
    rule = "takes integers. Return x >= 10."
    assert derive(rule, [(20, True), (15, False)]) == (0, [])
    assert derive(rule, [(20, True)], saved=[assertion(10, False)]) == (0, [])
    assert derive(rule, [(20, True)], saved=[assertion(10, True)]) == (
        2,
        [assertion(9, False), assertion(11, True)],
    )
    assert derive(rule, [(10, True)]) == (2, [assertion(9, False), assertion(11, True)])
    assert derive(rule, [(True, False)]) == (0, [])


def test_composition_and_contradiction():
    assert derive("This function is an involution.", [("ab", "ba")]) == (1, [assertion("ba", "ab")])
    assert derive("This function is idempotent.", [("ab", "AB")]) == (1, [assertion("AB", "AB")])
    assert derive("This function is idempotent.", [("ab", "AB"), ("AB", "other")]) == (0, [])
    assert derive("Input order does not matter.", [([1, 2], 1)], [assertion([2, 1], 2)]) == (
        1,
        [assertion([2, 1], 1)],
    )


@pytest.mark.parametrize("lang", ["py", "mjs"])
@pytest.mark.asyncio
async def test_project_boundary_prediction_replaced_before_workers(tmp_path, lang):
    import json
    import shutil
    from kaos import Kaos
    from kaos.harness.session import NativeBackend
    from kaos.harness.factory import Factory
    from kaos.harness.workspace import detect_sandbox
    from tests.test_harness_session import ScriptedRouter, reply
    from tests.test_factory import Editor

    if detect_sandbox() == "none" or lang == "mjs" and not shutil.which("node"):
        pytest.skip("Offline sandbox with selected runtime required")
    source = "limit." + lang
    root = tmp_path / "project"
    root.mkdir()
    (root / "smoke.py").write_text(
        "from pathlib import Path\nassert Path('%s').stat().st_size > 0\n" % source
    )
    (root / "README.md").write_text(f"{source}: ok(x) accepts integers. Return x >= 10.")
    if lang == "py":
        test = "from limit import ok\nassert ok(25)==True\n"
        code = "def ok(x): return x >= 10\n"
    else:
        script = "import assert from 'node:assert/strict';import {ok} from './limit.mjs';assert.equal(ok(25),true);"
        test = f"import subprocess\nsubprocess.run(['node','--input-type=module','-e',{script!r}],check=True)\n"
        code = "export function ok(x){return x >= 10}\n"
    (root / "owner.py").write_text(test)
    (root / source).write_text("")
    unit = dict(
        brief="Implement the predicate",
        files=[source],
        examples=[dict(assertion(10, False), file=source)],
    )
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit])))])
    db = Kaos(str(tmp_path / "test.db"))
    try:
        service = Factory(db, lambda _: NativeBackend(router, model="local"))
        goal = "Implement all contracts in README.md."
        command = "python3 -B owner.py"
        plan = await service.plan(str(root), goal, "local", "auto", acceptance=command)
        assert len(router.seen) == 1
        (job,) = plan["assignments"]
        assert plan["example_audit"]["derived"] == 3
        assert [(c["args"], c["expect"]) for c in job["examples"]] == [
            ([10], True),
            ([9], False),
            ([11], True),
        ]
        for patch, expected in [(code.replace(">=", ">"), "failed"), (code, "review")]:
            service.backend = lambda _, patch=patch: Editor({source: patch})
            run = service.start(
                str(root), goal, [job], "python3 -B smoke.py", "auto", acceptance=command
            )
            await service.wait(run["id"])
            assert run["state"] == expected, run.get("error")
            assert all(gate["passed"] for gate in run["gates"])
            assert not run.get("disputed_examples")
    finally:
        db.close()


@pytest.mark.parametrize(
    ("contract", "observed", "args"),
    [
        ("parse(items)", [[[1, 2]]], [[]]),
        ("parse()", [[[1, 2]]], []),
        ("parse(items)", [], []),
        ("parse(items)", [[[1]], ["x"]], []),
        ("parse(items,cut)", [[[1], 2]], []),
    ],
)
def test_empty_argument_requires_corroboration(contract, observed, args):
    from kaos.harness.example_review import _shape

    case = dict(call="parse", args=[])
    _shape(case, contract, [("parse", a, 1) for a in observed])
    assert case["args"] == args


@pytest.mark.parametrize(
    ("rule", "args", "next_args"),
    [
        ("total(events) uses half-open intervals.", [[[1, 3], [2, 7]]], [[[1, 3], [3, 7]]]),
        ("total(pairs) resolves ties.", [[["r", 3], ["q", 7]]], [[["r", 3], ["q", 3]]]),
        ("total(strings) is case sensitive.", [["Red", "Blue"]], [["Red", "rED"]]),
    ],
)
def test_one_boundary_input_no_answer(rule, args, next_args):
    from kaos.harness.decision_cases import challenge
    from kaos.harness.acceptance_examples import encode

    task = "mix.py: " + rule
    examples = [("total", args, "secret-result")]
    hint = challenge(task, examples)
    assert encode(["total", next_args]) in hint
    assert "secret-result" not in hint
    assert not challenge(task, examples + [("total", next_args, "x")])
    assert not challenge(task + "\nother.js: " + rule, examples)
    assert not challenge("other.js: total(x) returns x", examples)


def test_no_unrelated_numeric_perturbation():
    from kaos.harness.decision_cases import challenge

    assert not challenge(
        "cost.mjs: rate(amount,weights) returns prorated shares.", [("rate", [4, [1, 2]], None)]
    )
    assert not challenge("mix.py: mix(rows) accepts pairs.", [("mix", [[[0, 4], [2, 6]]], [])])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("spec", "args", "expected", "observed", "reason"),
    [
        ("labels(a,b) returns tags.", [[1]], [1], [[1]], "arity"),
        ("labels(a,b) accepts optional b.", [[1]], [1], [[1]], None),
        (
            "labels(a,b) returns only batches with at least 3 items.",
            [[1], 1],
            [[1, 2]],
            [[2, 3, 4]],
            "cardinality",
        ),
        (
            "labels(a,b) returns only groups containing at least two distinct items.",
            [[1], 1],
            [[1]],
            [[1, 2]],
            "cardinality",
        ),
        (
            "labels(a,b) returns only groups containing at least two items unless requested.",
            [[1], 1],
            [[1]],
            [[1, 2]],
            None,
        ),
        (
            "labels(a,b) returns only groups containing at least two items.",
            [[1], 1],
            [[1]],
            [[1]],
            None,
        ),
        (
            "labels(a,b) returns only groups containing at least two items.",
            [[1], 1],
            [[1]],
            [],
            None,
        ),
        (
            "labels(a,b) returns [city,size]. Order by size ascending then ASCII city descending.",
            [[1], 1],
            [["X", 4], ["A", 1], ["B", 1]],
            [["C", 1], ["D", 2]],
            "ordering",
        ),
        (
            "labels(a,b) returns [city,size]. Order by size ascending.",
            [[1], 1],
            [["X", 4], ["A", 1]],
            [["C", 2], ["D", 1]],
            None,
        ),
        (
            "labels(a,b) returns [city,size]. Order by size ascending.",
            [[1], 1],
            [["X", 4], ["A", True]],
            [["C", 1], ["D", 2]],
            None,
        ),
        (
            "labels(a,b) returns [city,size]. Order by size ascending.",
            [[1], 1],
            [["X", 4], ["A", 1]],
            [["C", 1], ["D", 1]],
            None,
        ),
        (
            "labels(a,b) returns [size,size estimate]. Order by size ascending.",
            [[1], 1],
            [[2, 4], [1, 1]],
            [[1, 1], [2, 2]],
            None,
        ),
    ],
)
async def test_only_contradicted_model_outputs_are_reconciled(
    spec, args, expected, observed, reason
):
    from kaos.harness.example_review import screen
    from kaos.harness.team import Unit

    c = dict(file="text.py", call="labels", args=args, expect=expected)
    job = Unit(name="index", brief="group", files=["text.py"], examples=[c])
    stats = await screen(
        [job],
        "text.py: " + spec,
        [("labels", [[3], 2], observed)],
        None,
        None,
        None,
        has_reference=True,
    )
    if reason:
        assert stats[reason] == 1
    if reason in {"arity", "cardinality"}:
        assert not job.examples and stats["uncertain"] == 1
    elif reason == "ordering":
        assert job.examples[0]["expect"] == [["B", 1], ["A", 1], ["X", 4]]
    else:
        assert job.examples[0]["expect"] == expected


@pytest.mark.asyncio
async def test_saved_call_beats_automatic_output_screen():
    from kaos.harness.example_review import screen
    from kaos.harness.team import Unit

    c = dict(file="feed.py", call="feed", args=[1], expect=[[3], [1]])
    job = Unit(name="items", brief="list", files=["feed.py"], examples=[dict(c)])
    stats = await screen(
        [job],
        "feed.py: feed(n) returns [v,count]. Order by count ascending.",
        [("feed", [5], [[4, 1], [3, 2]])],
        None,
        None,
        None,
        has_reference=True,
        saved=[dict(examples=[c])],
    )
    assert not job.examples and stats["protected"] == 1
    assert c["expect"] == [[3], [1]]
