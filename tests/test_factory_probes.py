import shutil
import pytest

from kaos.harness import (
    acceptance_examples as checks,
    factory_mutations as mutations,
    factory_inputs,
    example_review,
)
from kaos.harness.workspace import detect_sandbox
from tests import test_factory as fixtures
from tests.test_factory import Editor, VERIFY

setup = fixtures.setup
sandbox = pytest.mark.skipif(detect_sandbox() == "none", reason="offline sandbox required")


def test_mutation_scope():
    py = b"def run(x): return x < 2  # x == 1\n"
    js = b"""export function ok(x){return x==='x>4' || x>=3} // l < 3"""
    assert list(mutations.variants("x.py", py)) == [py.replace(b"<", b"<=")]
    assert list(mutations.variants("x.mjs", js)) == [
        js.replace(b"===", b"!=="),
        js.replace(b">=", b">"),
    ]
    assert not list(mutations.variants("x.js", b"let y=/x==1/;"))
    assert not list(
        factory_inputs._calls("test.py", "subprocess.run(['node','-e','assert.equal(f(1),2);'])")
    )


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "file,body",
    [
        ("limit.py", "def ok(x): return x >= 2\n"),
        ("limit.mjs", "export function ok(x){return x >= 2}"),
    ],
)
async def test_capture_is_pending_and_preserves_seed(setup, file, body):
    if file.endswith("mjs") and not shutil.which("node"):
        pytest.skip("no Node")
    root, factory, _ = setup
    (root / file).write_text(body)
    inputs = [dict(file=file, call="ok", args=[1])]
    with pytest.raises(ValueError):
        await factory.capture_examples(str(root), inputs, strengthen=True)
    item = await factory.capture_examples(str(root), inputs, approved=True, strengthen=True)
    assert item["status"] == "pending"
    audit = item["mutation_audit"]
    assert audit["initial"] == 0 and audit["detected"] == audit["attempted"] == 1
    assert item["examples"][0] == dict(inputs[0], expect=False)
    assert dict(inputs[0], args=[2], expect=True) in item["examples"]
    assert any(r["same_output"] for r in audit["relations"])
    assert (root / file).read_text() == body


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["predicted", "manual", "edited", "regression", "no witness"])
async def test_disagreement_requires_review(setup, kind):
    root, factory, agents = setup
    case = dict(file="resume.py", call="advance", args=[1, 2], expect=4)
    if kind == "regression":
        (root / "resume.py").write_text("def advance(a,b): return a+b+1\n")
    (root / "accept.py").write_text(
        "from resume import advance\nassert advance(3,4)==7\n"
        if kind != "no witness"
        else "assert True\n"
    )
    job = dict(task="Add numbers", model="a", examples=[case])
    if kind != "manual":
        job["prediction_ids"] = [checks.prediction_id(case)]
    if kind == "edited":
        case["expect"] = 9
    agents["a"] = Editor({"resume.py": "def advance(a,b): return b+a\n"})
    run = factory.start(str(root), "Add", [job], VERIFY, "auto", acceptance="python3 -B accept.py")
    await factory.wait(run["id"])
    if kind != "predicted":
        assert run["state"] == "failed"
        assert not run.get("disputed_examples")
        return
    assert run["state"] == "review", run.get("error")
    assert run["disputed_examples"] == 1 and not run["qualified_examples"]
    with pytest.raises(ValueError, match="disputed"):
        await factory.apply(run["id"], "auto")
    await factory.apply(run["id"], "auto", accept_disputes=True)
    assert "b+a" in (root / "resume.py").read_text()


@sandbox
@pytest.mark.asyncio
async def test_wrapped_project_assertion_retries_owner(setup):
    if not shutil.which("node"):
        pytest.skip("no Node")
    root, factory, agents = setup
    script = "import assert from 'node:assert/strict';import {ok} from './test.mjs';assert.equal(ok(5),true);"
    (root / "verify.py").write_text(
        f"import subprocess\nsubprocess.run(['node','--input-type=module','-e',{script!r}],check=True)\n"
    )
    agents["a"] = Editor(
        {"test.mjs": "export function ok(n){return n>5}"},
        {"test.mjs": "export function ok(n){return n>=5}"},
    )
    job = dict(task="Handle five", model="a")
    run = factory.start(
        str(root), "Support threshold", [job], "python3 -B verify.py", "off", retry_acceptance=True
    )
    await factory.wait(run["id"])
    assert run["state"] == "review", (
        run.get("error"),
        run.get("exit"),
        run.get("output"),
        run.get("report"),
    )
    assert len(agents["a"].prompts) == 2
    assert run["recovery"]["gate"] == "project"


def test_tie_numeric_leaves_without_changing_seed():
    seed = dict(file="part.py", call="f", args=[[{"threshold": 3}], 1], expect=True)
    rows = [v for k, v in mutations.changes(seed) if k == "tie inputs"]
    assert rows[0]["args"] == [[{"threshold": 3}], 3]
    assert rows[1]["args"] == [[{"threshold": 1}], 1]
    assert seed["args"] == [[{"threshold": 3}], 1]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason", ["saved", "unverified", "unstable", "same input", "issue", "approved", "bad import"]
)
async def test_dispute_does_not_override_checks(monkeypatch, reason):
    from unittest.mock import AsyncMock
    from types import SimpleNamespace

    case = dict(file="a.py", call="go", args=[1], expect=2)
    row = dict(status="failed", observed="a", worker=1, example=1)
    job = dict(examples=[case], prediction_ids=[checks.prediction_id(case)])
    run = dict(
        workers=[job],
        files=["a.py"],
        verify="python test.py",
        acceptance="python acceptance.py",
        gates=[dict(worker=0, passed=True)],
        example_results=[row],
    )
    if reason == "saved":
        row.update(saved=True, worker=0)
    if reason == "unverified":
        row["status"] = "unverified"
    if reason == "issue":
        run["issue"] = True
    if reason == "approved":
        run["approved_tree"] = "abc"
    owner = [["go", [1 if reason == "same input" else 0], 1]]
    monkeypatch.setattr(factory_inputs, "owner_cases", AsyncMock(return_value=owner))
    original = (
        [dict(row, status="unverified", reason="Check the module path and export.")]
        if reason == "bad import"
        else [row]
    )
    repeat = [dict(row, observed="b")] if reason == "unstable" else [row]
    mock = AsyncMock(side_effect=[original, [row], repeat, original])
    monkeypatch.setattr(checks, "evaluate", mock)
    session = SimpleNamespace(workspace=None, permissions=None, hooks=None)
    await checks.adjudicate(session, None, None, run, lambda: None)
    assert not run.get("disputed_examples")
    assert row["status"] != "disputed"


@pytest.mark.parametrize(
    "mismatch",
    [
        "none",
        "no witness",
        "nested",
        "conflict",
        "wrong type",
        "optional",
        "duplicate",
        "undeclared",
        "different width",
        "ambiguous",
    ],
)
def test_generated_tuple_requires_documented_flat_shape_and_witness(mismatch):
    request = "bounds.py: span(limits) returns a number. Limits [low,high].\ncheck.py: valid(items,limits) returns a bool."
    example = dict(file="bounds.py", call="span", args=[[[4, 8]]], expect=4)
    visible = [["valid", [[7], [2, 9]], True]]
    if mismatch == "no witness":
        visible = []
    if mismatch == "nested":
        visible[0][1][1] = [[2, 9]]
    if mismatch == "conflict":
        visible.append(["span", [[[4, 6]]], 2])
    if mismatch == "wrong type":
        visible[0][1][1] = [True, 9]
    if mismatch == "optional":
        request = request.replace("span(limits)", "span(limits=None)")
    if mismatch == "duplicate":
        request = request.replace("low,high", "low,low")
    if mismatch == "undeclared":
        request = request.replace("Limits [low,high].", "")
    if mismatch == "different width":
        request = request.replace("low,high", "low,mid,high")
    if mismatch == "ambiguous":
        request += " Limits [a,b,c]."
    example_review._shape(example, request, visible)
    assert example["args"] == ([[4, 8]] if mismatch == "none" else [[[4, 8]]])
    assert example["expect"] == 4


@pytest.mark.parametrize(
    "text,enabled",
    [
        ("Normalize. Do not mutate inputs. Return the sorted result.", True),
        ("Never change the input arrays!", True),
        ("Don't modify any input objects", True),
        ("If validation fails do not modify the inputs.", False),
        ("May mutate inputs", False),
        ("Do not mutate inputs when possible", False),
        (None, False),
    ],
)
def test_only_explicit_input_contract(text, enabled):
    assert checks.preserves_inputs(text) is enabled


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["py", "mjs"])
@pytest.mark.parametrize("mode", ["in_place", "reject", "recover"])
async def test_immutable_arguments(setup, lang, mode):
    if lang == "mjs" and not shutil.which("node"):
        pytest.skip("no node")
    root, factory, agents = setup
    file = "sorter." + lang
    bad, good = (
        (
            "def ordered(data):\n    data['v'].sort()\n    return data['v']\n",
            "def ordered(data): return sorted(data['v'])\n",
        )
        if lang == "py"
        else (
            "export async function ordered(d){return d.v.sort()}",
            "export async function ordered(d){return d.v.slice().sort()}",
        )
    )
    agents["a"] = Editor({file: bad}, {file: good})
    case = dict(file=file, call="ordered", args=[{"v": [3, 1]}], expect=[1, 3])
    job = dict(task="Sort", model="a", examples=[case], prediction_ids=[checks.prediction_id(case)])
    goal = "Sort values." + (" Do not mutate inputs." if mode != "in_place" else "")
    (root / "owner.py").write_text("assert True\n")
    run = factory.start(
        str(root),
        goal,
        [job],
        VERIFY,
        "off",
        acceptance="python3 -B owner.py",
        retry_acceptance=mode == "recover",
    )
    await factory.wait(run["id"])
    result = run["example_results"][0]
    assert not run.get("disputed_examples")
    if mode == "reject":
        assert run["state"] == "failed" and result["inputs_changed"] and not run["example_review"]
        assert run["diagnosis"]["reason"] == "changed_inputs"
    else:
        assert run["state"] == "review", run.get("error")
        if mode == "recover":
            assert result["inputs_changed"] is False
            assert run["recovery"]["reason"] == "changed_inputs"
            assert len(agents["a"].prompts) == 2
            assert "caller data" in agents["a"].prompts[-1]
        else:
            assert "inputs_changed" not in result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "variant", ["swap", "duplicate", "unclear", "no reference", "no ownership", "partial"]
)
async def test_realign_only_complete_permutations(variant):
    from kaos.harness.team import Unit

    spec = "one.py: first(items) returns the first item.\ntwo.py: second(items) returns the second."
    units = [
        Unit(
            fn,
            f"Implement {fn}(items) in {path}.",
            files=[path],
            examples=[dict(file=path, call=fn, args=[[0, 1]], expect=i)],
        )
        for i, (fn, path) in enumerate([("first", "two.py"), ("second", "one.py")])
    ]
    units[1].after = [1]
    units[1].brief += " Use first from two.py."
    if variant == "duplicate":
        spec += "\nother.py: third() returns 1.\none.py: second(items) returns None."
    if variant == "unclear":
        units[0].brief = "Fix first."
    if variant == "no ownership":
        units[1].files.append("notes.py")
    if variant == "partial":
        units[1].examples[0]["call"] = "first"
    audit = await example_review.screen(
        units, spec, [], None, None, "id", has_reference=variant != "no reference"
    )
    if variant == "swap":
        assert audit["realigned"] == 2
        assert units[0].files == ["one.py"] and units[0].examples[0]["file"] == "one.py"
        assert units[1].brief == "Implement second(items) in two.py. Use first from one.py."
        assert units[1].after == [1]
    else:
        assert "realigned" not in audit
        assert units[0].files == ["two.py"]


@sandbox
@pytest.mark.asyncio
async def test_saved_argument_contract_survives_a_model_switch_and_retires(setup):
    root, factory, agents = setup
    case = dict(file="order.py", call="rank", args=[[2, 1]], expect=[1, 2])
    old = "def rank(xs):\n    xs.sort()\n    return xs\n"
    (root / "order.py").write_text(old)
    agents["a"] = Editor({"order.py": "def rank(xs): return sorted(xs)\n"})
    run = factory.start(
        str(root),
        "Rank. Do not mutate inputs.",
        [dict(model="a", task="Respect caller ownership", examples=[case])],
        VERIFY,
        "auto",
    )
    await factory.wait(run["id"])
    assert run["state"] == "review", run.get("error")
    assert run["qualified_examples"] == [case]
    await factory.apply(run["id"], "auto")
    assert checks.library(factory.afs, run["scope"])[0]["preserve_inputs"] is True
    for retire in (False, True):
        if retire:
            checks.status(factory.afs, run["scope"], run["id"], "retired")
        agents["b"] = Editor({"order.py": old})
        later = factory.start(
            str(root), "Refactor", [dict(model="b", task="Simplify")], VERIFY, "auto"
        )
        await factory.wait(later["id"])
        if retire:
            assert later["state"] == "review"
        else:
            assert later["state"] == "failed"
            result = later["example_results"][0]
            assert result["saved"] and result["inputs_changed"]
            assert "rank" not in agents["b"].prompts[0]


def test_later_duplicate_entries_cannot_weaken_saved_input_rule():
    case = dict(file="f.py", call="f", args=[[]], expect=1)
    group = checks.combine(
        [{"examples": [case], "preserve_inputs": True}, {"examples": [case]}], []
    )
    assert group[0]["preserve_inputs"] is True


@pytest.mark.parametrize(
    "contract,expected",
    [
        ("find(rows) returns the minimum total cost.", "later option"),
        ("next(t) waits through an interval that may cross midnight.", "sides of the wrap"),
        ("start(t) prints the minimum required disk space.", ""),
        ("parse(s) wraps a string in quotes.", ""),
    ],
)
def test_decision_specific_hint(contract, expected):
    worker = dict(task="Write the feature\nFiles: app.py", inputs=[])
    spec = "app.py: " + contract
    assert expected in factory_inputs.focus(spec, worker)
    assert expected in factory_inputs.component_brief(
        spec, "app.py", dict(workers=[worker], goal="ship"), worker, "", ""
    )
    if not expected:
        assert not factory_inputs._decision_test(contract)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "variant",
    [
        "outside",
        "edge",
        "different",
        "negative",
        "invalid",
        "ambiguous",
        "owner",
        "no reference",
        "local",
    ],
)
async def test_range_screen_keeps_invalid_input_contracts(variant):
    from kaos.harness.team import Unit

    spec = "Draw outside the box.\nscale.py: scale(k,x) takes integers -2..7. Compute the product.\nview.py: draw(data,k) uses scale. Return a list."
    visible = [["draw", [[1, 2], 1], [1, 2]]]
    case = dict(file="view.py", call="draw", args=[[5], 8], expect=[40])
    if variant == "edge":
        case["args"][1] = 7
    if variant == "different":
        spec = spec.replace("data,k", "data,levels")
    if variant == "negative":
        case["args"][1] = -3
    if variant == "invalid":
        spec += " Reject invalid values."
    if variant == "ambiguous":
        spec += "\nother.py: scale(n) takes integers 0..9."
    if variant == "owner":
        visible[0][1][1] = 9
    if variant == "local":
        case = dict(file="scale.py", call="scale", args=[8, 1], expect=8)
    unit = Unit("task", "Render values", files=[case["file"]], examples=[case])
    seeds = []
    audit = await example_review.screen(
        [unit],
        spec,
        visible,
        None,
        None,
        "id",
        has_reference=variant != "no reference",
        inputs=seeds,
    )
    if variant in ("outside", "negative", "local"):
        assert audit["out_of_range"] == 1 and not unit.examples and seeds == [[]]
    else:
        assert len(unit.examples) == 1


def test_compact_assignment_preserves_unknown_and_ambiguous_ownership():
    from kaos.harness.team import Unit

    spec = "stats.py: values(events) returns a list.\nchart.py: bar(events) returns a string."
    paths = ["chart.py", "stats.py", "README.md"]
    task = Unit("project", "Duplicate description. " * 8, files=paths[:2])
    shortened = factory_inputs.compact_assignment(spec, paths, task)
    assert "bar, values" in shortened and len(shortened) < len(task.brief)
    assert (
        factory_inputs.compact_assignment(spec.replace("bar(", "values("), paths, task)
        == task.brief
    )
    task.files.append("other.py")
    assert factory_inputs.compact_assignment(spec, paths, task) == task.brief


@pytest.mark.parametrize("clause", [
    "Prefer smaller ID on ties.",
    "Choose the lexicographically first name in a tie.",
    "Return the highest priority for ties.",
])
def test_rank_tie_is_independent_of_arrival_order(clause):
    worker = dict(task="Write the feature\nFiles: ranks.js", inputs=[])
    spec = "ranks.js: rank(rows) returns the best score. " + clause
    text = factory_inputs.component_brief(
        spec, "ranks.js", dict(workers=[worker], goal="ship"), worker, "", ""
    )
    assert "both candidate orders" in text and "preserves key order" not in text
    assert "both candidate orders" in factory_inputs.focus(spec, worker)
    for other in ("Last row wins ties.", "Return all tied records.", "Choose smaller groups."):
        assert "candidate orders" not in factory_inputs._decision_test(other)


def test_record_fields_do_not_flip_scalar_controls():
    seed = dict(args=[[[0, 9], [-1, 2]], 1, 6])
    tied = [case["args"] for _, case in mutations._ties(seed)]
    assert all(args[1] > 0 and args[2] > 0 for args in tied)
    assert all(args[1] <= args[2] for args in tied)
    assert [seed["args"][0], 2, 6] in tied
    assert [seed["args"][0], 6, 6] in tied
    assert [0, 0] in [case["args"] for _, case in mutations._ties(dict(args=[1, 0]))]


@sandbox
@pytest.mark.asyncio
async def test_second_seed_gets_input_and_file_budget(setup):
    root, factory, _ = setup
    (root / "wide.py").write_text(
        "def f(a,b,c,d): return [a<10,b<20,c<30,d<40]\n"
    )
    (root / "narrow.py").write_text("def ok(x): return x>=3\n")
    inputs = [
        dict(file="wide.py", call="f", args=[1, 2, 3, 4]),
        dict(file="narrow.py", call="ok", args=[2]),
    ]
    item = await factory.capture_examples(str(root), inputs, approved=True, strengthen=True)
    audit = item["mutation_audit"]
    assert audit["attempted"] == 4 and audit["detected"] == 1
    assert item["examples"][2] == dict(inputs[1], args=[3], expect=True)
    assert audit["relations"][0]["seed"] == 2 and item["status"] == "pending"
