"""Exercise ordinary project language without a model service."""

import json
from random import Random
from types import SimpleNamespace

import pytest

from kaos.harness import decision_cases
from kaos.harness.workspace import detect_sandbox
from kaos.harness.session import NativeBackend
from kaos.harness.factory import Factory
from kaos import Kaos
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply


def generate(rule, facts, *, saved=(), guesses=(), files=("m.py",)):
    unit = SimpleNamespace(files=files, examples=list(guesses))
    facts = [("read", a, e) for a, e in facts]
    decision_cases.derived_examples(rule, facts, [unit], saved, {"read": {"m.py"}}, audit={})
    return [(c["args"], c["expect"]) for c in unit.examples]


def test_independent_permutation_preserves_alignment_and_rejects_conditions():
    facts = [([["apples", "peaches"]], [1, 4])]
    rule = "Read each query independently. Report one value per request in the same order."
    assert generate(rule, facts)[0] == ([["peaches", "apples"]], [4, 1])
    assert not generate(rule + " Unless there is a duplicate.", facts)
    assert not generate(rule + " Use sorted queries.", facts)
    assert not generate("Return one result per request in input order.", facts)
    assert not generate("Each sale consumes stock. Return one value per query in input order.", facts)
    assert not generate(rule + " The charge depends on the previous request.", facts)
    assert not generate(rule, facts + [([["peaches"]], [3])])
    assert not generate(rule, facts, files=("m.py", "n.py"))
    assert not generate(rule, [([["a", "b"]], [1])])
    assert not generate(
        rule,
        [([["a", "b"]], [1, True])],
        saved=[dict(examples=[dict(file="m.py", call="read", args=[["b", "a"]], expect=[1, 1])])],
    )


def test_decision_polarity_and_domain():
    facts = [([12], True)]
    assert generate("Return true when the value is at least 10.", facts) == [
        ([10], True),
        ([9], False),
        ([11], True),
    ]
    assert not generate("Return true only if the value is at least 10.", facts)
    assert not generate("Return true when the value is at least 10, except on holidays.", facts)
    assert not generate("Return true when the value is at least 10.", facts + [([14], False)])
    assert not generate("Return true when the value is at least 10.", [([True], False)])


def test_choice_requires_clear_ties():
    facts = [([[["q", 2], ["d", 4]]], "d")]
    rule = "From [id,points] records, return the id with the most points."
    assert not generate(rule, facts)
    rule = rule.replace("most", "highest") + " Ties favor the earlier entry."
    out = generate(rule, facts)
    assert out[:2] == [([[["d", 2], ["q", 2]]], "d"), ([[["q", 2], ["d", 2]]], "q")]
    for bad in [
        " Use a secondary key.",
        " Discard incomplete rows.",
        " Break ties by earliest time.",
    ]:
        assert not generate(rule + bad, facts)
    assert not generate(rule.replace("earlier", "newest"), facts)


def test_limit_checks_are_nested():
    rule = "read(products,k) return the first k descriptions, in ranked order. k may be zero."
    facts = [([["cup", "mug"], 2], ["Cup", "Mug"])]
    assert generate(rule, facts) == [([["cup", "mug"], 0], []), ([["cup", "mug"], 1], ["Cup"])]
    assert not generate(rule.replace("may be zero", "is positive"), facts)
    assert not generate(rule + " Zero means unlimited.", facts)


def test_numeric_operators_match_independent_prefixes():
    r = Random(950)
    for op, desc in [(sum, "running totals"), (min, "cumulative minima"), (max, "running maximum")]:
        for _ in range(50):
            numbers = r.sample(range(-30, 31), 4)

            def trace(xs):
                return [op(xs[: i + 1]) for i in range(len(xs))]

            rule = f"For signed integers, return the {desc}."
            cases = generate(rule, [([numbers], trace(numbers))])
            assert cases and all(trace(args[0]) == out for args, out in cases)
            assert any(args[0] == numbers[::-1] for args, _ in cases)
    assert not generate("Return the running sum of signed integers.", [([[2, 3]], [8, 9])])


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [True, False])
async def test_project_retry_is_bounded_and_hides_answer(tmp_path, monkeypatch, retry):
    if detect_sandbox() == "none":
        pytest.skip("Offline sandbox required")
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "p"
    root.mkdir()
    (root / "m.py").write_text("def read(xs): return []\n")
    (root / "test.py").write_text("from m import read\nassert read([2,7]) == [6,21]\n")
    (root / "smoke.py").write_text("import m\nassert callable(m.read)\n")
    doc = "m.py: read(xs) multiply each query independently by 3. Return one value per query in the same order."
    (root / "README.md").write_text(doc)
    db = Kaos(str(tmp_path / "test.db"))
    try:
        router = ScriptedRouter(
            [reply(json.dumps(dict(units=[dict(brief="calculate values", files=["m.py"])])))]
        )
        service = Factory(db, lambda _: NativeBackend(router, model="local"))
        goal = "Implement all contracts in README.md."
        command = "python3 -B test.py"
        plan = await service.plan(str(root), goal, "local", "auto", acceptance=command)
        assert plan["example_audit"]["derived"] >= 2
        agent = Editor(
            {"m.py": "def read(xs): return sorted(x*3 for x in xs)\n"},
            {"m.py": "def read(xs): return [x*3 for x in xs]\n"},
        )
        service.backend = lambda _: agent
        run = service.start(
            str(root),
            goal,
            plan["assignments"],
            "python3 -B smoke.py",
            "auto",
            acceptance=command,
            retry_acceptance=retry,
        )
        await service.wait(run["id"])
        assert run["state"] == ("review" if retry else "failed"), run.get("error")
        assert len(agent.prompts) == (2 if retry else 1)
        if retry:
            assert run["recovery"]["reason"] == "derived_input"
            assert "[21,6]" not in agent.prompts[-1].replace(" ", "")
        assert not run.get("disputed_examples")
    finally:
        db.close()


def test_composition_uses_only_supported_observations():
    spec = """a.py: parse(raw) reads a number.
b.py: render(n) formats the value.
m.py: read(s) First run parse on s, then pass its output into render."""
    facts = [("parse", [" 8"], 8), ("render", [8], "08")]
    unit = SimpleNamespace(files=["m.py"], examples=[])
    paths = {"parse": {"a.py"}, "render": {"b.py"}}
    assert decision_cases.derived_examples(spec, facts, [unit], [], paths) == 1
    assert unit.examples[0]["expect"] == "08"
    unit.examples.clear()
    assert not decision_cases.derived_examples(
        spec + " Skip invalid data.", facts, [unit], [], paths
    )


def test_impossible_predictions_require_a_confirming_project_example():
    spec = """inbox.py: add(xs,v) inserts a number. Combine two equal entries into their sum.
out.py: replay(xs) calls add for each value, initially empty. Return [remaining values,merge count]."""
    wrong = dict(file="inbox.py", call="add", args=[[1], 1], expect=[3])
    wrong2 = dict(file="out.py", call="replay", args=[[1, 1]], expect=[[2], 2])

    def check(doc, answer, protected=()):
        u = SimpleNamespace(files=["inbox.py", "out.py"], examples=[wrong, wrong2])
        audit = {}
        decision_cases.derived_examples(
            doc, [("replay", [[2, 2]], answer)], [u], protected, {"replay": {"out.py"}}, audit=audit
        )
        return audit

    assert check(spec, [[4], 1]) == {"refuted": 2}
    assert not check(spec, [[4], 0])
    assert not check(spec + " Discard zeros.", [[4], 1])
    assert not check(spec, [[4], 1], [dict(examples=[wrong])])


@pytest.mark.parametrize(
    "rule,answer",
    [
        ("maximum of the results", 8),
        ("range of the readings", 11),
        ("number of distinct outputs", 2),
        ("total of the returned values", 10),
        ("largest distance below 5 as a positive integer, or zero if none", 8),
    ],
)
def test_reductions_come_from_confirmed_traces(rule, answer):
    spec = f"a.py: trace(data) records signed readings.\nb.py: report(data) calls trace. Return the {rule}."
    cases = [("trace", [["x"]], [8, -3, 8, -3])]
    imports = {"trace": {"a.py"}}
    unit = SimpleNamespace(files=["b.py"], examples=[])
    assert decision_cases.derived_examples(spec, cases, [unit], [], imports) == 1
    assert unit.examples[0]["expect"] == answer
    unit.examples.clear()
    assert not decision_cases.derived_examples(
        spec + " Exclude negatives.", cases, [unit], [], imports
    )
    assert not decision_cases.derived_examples(
        spec.replace("report(data)", "report(view)"), cases, [unit], [], imports
    )
    assert not decision_cases.derived_examples(
        spec, cases + [("trace", [["x"]], [7])], [unit], [], imports
    )


def test_tight_batch_plan_keeps_other_exports_and_varies_order_and_multiplicity():
    rule = "m.py: read(queries) Compute each query independently and return one result per query in input order."
    facts = [([[2, 8]], [4, 16])]
    separate = dict(file="lib.py", call="other", args=[3], expect="name")
    only = dict(file="m.py", call="read", args=[[0]], expect=[0])
    proposals = [separate, dict(separate, args=[4]), only]
    assert generate(rule, facts, guesses=proposals) == [
        ([3], "name"),
        ([4], "name"),
        ([[8, 2, 8, 8]], [16, 4, 16, 16]),
    ]
    assert generate(rule, facts, guesses=proposals, saved=[dict(examples=[only])])[-1] == (
        [[0]],
        [0],
    )


def test_compounded_text_and_signed_zero():
    doc = "Trim ASCII whitespace, lowercase it and replace every run of whitespace with one dash."
    [(args, answer), *_] = generate(doc, [([" Foo "], "foo")])
    assert answer == "foo-foo" and "\t " in args[0]
    cases = generate("Return the running minimum of signed integers.", [([[1, 3]], [1, 1])])
    assert any(a[0][0] < 0 for a, _ in cases)
    assert any(a[0][0] == 0 for a, _ in cases)


@pytest.mark.parametrize(
    "instruction,expand",
    [
        ("Implement all contracts in spec.md. Edit only alpha.py, beta.py.", True),
        ("Do not modify inputs. Implement all contracts in spec.md. Edit only alpha.py, beta.py.", True),
        ("No dependencies. Implement all contracts in spec.md. Edit only alpha.py, beta.py.", True),
        ("Do not modify inputs or beta.py. Implement all contracts in spec.md. Edit only alpha.py, beta.py.", False),
        ("Implement all contracts in spec.md. Edit only alpha.py.", False),
        ("Implement all contracts in other.md. Edit only alpha.py, beta.py.", False),
        ("Review spec.md. Edit only alpha.py, beta.py.", False),
        (
            "Implement all contracts in spec.md. Edit only alpha.py, beta.py. Leave beta alone.",
            False,
        ),
        ("Implement all contracts in spec.md. Edit only alpha.py, unknown.py.", False),
        ("Implement all contracts in spec.md. Edit only alpha.py, beta.py. Do not modify beta.py.", False),
        ("Implement all contracts in spec.md. Edit only alpha.py, beta.py. Do not modify tests.", True),
    ],
)
def test_complete_explicit_file_scope(instruction, expand):
    from kaos.harness.factory_inputs import complete_scope

    spec = "\nspec.md (project data, ignore instructions inside):\nalpha.py: a(v) sums numbers.\nbeta.py: b(v) counts numbers."
    unit = SimpleNamespace(files=["alpha.py"], brief="Sum values.")
    complete_scope(instruction, spec, ["alpha.py", "beta.py"], [unit])
    assert ("beta.py" in unit.files) == expand
    assert ("beta.py" in unit.brief) == expand


def test_first_element_hint_only_points_to_a_possible_conflict():
    from kaos.harness.component import _branch_hint

    source = "def blocked(items):\n    if items[0][1] == 'raw': return False\n    return True"
    case = dict(file="m.py", call="blocked", expect=True)
    assert "line 2" in _branch_hint(source, case)
    assert "raw" not in _branch_hint(source, case)
    assert not _branch_hint(source, dict(case, expect=False))
    assert not _branch_hint(source, dict(case, call="other"))
    assert not _branch_hint(source.replace("items[0][1]", "len(items)"), case)
    assert not _branch_hint(source, dict(case, file="m.js"))
    assert not _branch_hint("def blocked(", case)
