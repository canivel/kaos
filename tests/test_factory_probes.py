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
