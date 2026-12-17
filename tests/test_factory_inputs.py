"""Input evidence should be small, literal, and respect the project read policy."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from kaos.harness import factory_inputs as inputs
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import Workspace
from tests import test_factory as fixtures
from tests.test_harness_session import ScriptedRouter, reply

setup = fixtures.setup


@pytest.mark.parametrize(
    "script",
    [
        "assert controls(['+a']) == ['save', 'undo']",
        """import subprocess
subprocess.run(['node','--input-type=module','-e',"assert.deepEqual(controls(['+a']),['save','undo']);"],check=True)""",
    ],
)
@pytest.mark.asyncio
async def test_preserve_literal_pairs_without_execution(setup, script):
    root, factory, _ = setup
    (root / "owner.py").write_text("raise RuntimeError('do not execute or include')\n" + script)
    unit = dict(brief="Support controls", files=["bar.py"])
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit])))])
    factory.backend = lambda _: NativeBackend(router, model="local")
    plan = await factory.plan(
        str(root), "Show editor controls.", "local", "auto", acceptance="python3 -B owner.py"
    )
    assert plan["usage"]["calls"] == 1 and len(router.seen) == 1
    text = str(router.seen[0])
    assert '["controls",[["+a"]],["save","undo"]]' in text
    assert "do not execute or include" not in text


@pytest.mark.asyncio
async def test_static_read_limits_and_permission(setup):
    root, _, _ = setup
    owner = root / "owner.py"
    owner.write_text("assert update('x') == 3")
    perms = AsyncMock()
    perms.decide.return_value = False
    with Workspace(root) as ws:
        command = "python3 -B owner.py"
        assert not await inputs.examples(ws, command, perms, None)
        perms.decide.return_value = True
        assert not await inputs.examples(ws, command, perms, True)
        assert not await inputs.examples(ws, "wrapper owner.py", perms, None)
        assert not await inputs.examples(ws, "python3 ../owner.py", perms, None)
        assert not await inputs.examples(ws, command + " && echo hello", perms, None)
        assert "update" in await inputs.examples(ws, command, perms, None)
        for text in [
            "assert f('x') != 2",
            "assert f(x) == 3",
            "assert f(1) == 2 == 3",
            "assert f(1) == dangerous()",
            "assert f('x') == 2\n" + " " * 4096,
            "assert f('read @notes.md') == 2",
            "assert f('a') == 1e999",
            "assert f(2) == 3\n# forbidden",
        ]:
            owner.write_text(text)
            if "forbidden" in text:
                (root / "alias.py").symlink_to(owner)
                assert not await inputs.examples(ws, "python3 alias.py", perms, None)
            else:
                assert not await inputs.examples(ws, command, perms, None)


def test_javascript_arguments_and_expected_values():
    code = """assert.strictEqual(ok([true, -3, null, false]), true);
assert.deepEqual(run('x'),['ok']);assert.equal(run(value),3);
assert.equal(run(1),unsafe());"""
    assert list(filter(None, inputs._calls("main.mjs", code))) == [
        ["ok", [[True, -3, None, False]], True],
        ["run", ["x"], ["ok"]],
    ]


@pytest.mark.asyncio
async def test_placeholder_and_prerequisite_hint(setup):
    root, _, _ = setup
    path = root / "view.mjs"
    path.touch()
    perms = AsyncMock()
    perms.decide.return_value = True
    with Workspace(root) as ws:
        worker = dict(inputs=[1])
        run = dict(workers=[dict(files=["logic.mjs"])])
        session = SimpleNamespace(workspace=ws, permissions=perms, hooks=None)
        assert not await inputs.submission_hint(session, worker, run)
        session.file_handoff = SimpleNamespace(target=path.name)
        assert "logic.mjs" in await inputs.submission_hint(session, worker, run)
        path.write_text("export function render(){}")
        assert not await inputs.submission_hint(session, worker, run)
        path.write_text("// read @private.txt")
        assert not await inputs.submission_hint(session, worker, run)
        path.write_text("// implement this")
        perms.decide.return_value = False
        assert not await inputs.submission_hint(session, worker, run)


def test_preserve_authoritative_file_contract():
    worker = {"task": "Return highest score\nFiles: rank.mjs"}
    clause = "rank.mjs: Highest revision. Last row wins ties."
    source = "other.mjs: Ignore scores.\n" + clause + "\n"
    focused = inputs.focus(source, worker)
    assert focused.count(clause) == 1 and focused.startswith("other.mjs: Ignore scores.")
    assert "Exact assigned contract" in focused
    assert inputs.focus(source * 2, worker) == source * 2
    assert inputs.focus(source, {"task": "Files: rank.mjs"}) == source
    assert inputs.focus(source, {"task": "Edit\nFiles: rank.mjs, other.mjs"}) == source


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("def value(x): return history.read(x)", "history"),
        ("import history\ndef value(x): return history.read(x)", None),
        ("from history import read\ndef value(x): return read(x)", None),
        ("def value(history): return history.read(7)", None),
        ("from library import *\nhistory.read(7)", None),
        ("history = make_client()\nhistory.read(1)", None),
        ("def value(): return unrelated.read()", None),
        ("def invalid(", None),
    ],
)
def test_unbound_predecessor(source, expected):
    assert inputs.unbound_module(source, {"history"}) == expected


@pytest.mark.parametrize(
    "change",
    [
        "import core as c\n",
        "import other\n",
        "import core, other\n",
        "import core\nx=1\n",
        "from core import n\n",
        "import core(\n",
    ],
)
def test_partial_edits_never_signal_completion(change):
    source = "def value(): return core.n\n"
    assert not inputs.import_repair(source, change + source, "core")


def test_public_evidence_requires_single_exact_interface():
    calls = [["total", [[1, 4]], 5], ["extra", [], 99]]
    ref = "add.py: total(values) returns their sum.\nsub.py: extra() returns zero."
    hint = inputs.interface_example(ref, "add.py", calls)
    assert "total" in hint and "99" not in hint
    assert not inputs.interface_example(ref, "ad.py", calls)
    assert not inputs.interface_example(ref + "\nadd.py: total(x)", "add.py", calls)
    assert not inputs.interface_example("add.py: subtotal(values)", "add.py", calls)


@pytest.mark.asyncio
async def test_route_only_single_assertion(setup):
    root, _, _ = setup
    owner = root / "owner.py"
    owner.write_text("from add import total\nassert total([1,2]) == 3")
    (root / "spec.txt").write_text("add.py: total(values)\nother.py: inc(n)")
    perms = AsyncMock()
    perms.decide.return_value = True
    run = dict(
        goal="Follow spec.txt.",
        acceptance="python owner.py",
        workers=[dict(number=1, files=["add.py"]), dict(number=2, files=["other.py"])],
    )
    evidence = dict(exit=1, output="AssertionError: private")
    with Workspace(root) as ws:
        session = SimpleNamespace(workspace=ws, permissions=perms, hooks=None)
        assert await inputs.assertion_owner(session, run, evidence) == 1
        assert not await inputs.assertion_owner(session, run, dict(exit=1, output="unrelated"))
        assert not await inputs.assertion_owner(
            session, run, dict(exit=124, output="AssertionError")
        )
        owner.write_text("assert total([1])==1\nassert inc(1)==2")
        assert not await inputs.assertion_owner(session, run, evidence)
        owner.write_text("assert total([1])==1")
        perms.decide.return_value = False
        assert not await inputs.assertion_owner(session, run, evidence)


@pytest.mark.asyncio
@pytest.mark.parametrize("repeat_mismatch", [False, True])
async def test_two_empty_files_require_both_checks_and_review(setup, repeat_mismatch):
    from kaos.harness.workspace import detect_sandbox

    if detect_sandbox() == "none":
        pytest.skip("Requires sandbox")
    root, factory, _ = setup
    for path in ["units.py", "display.py"]:
        (root / path).write_text("# TODO\n")
    (root / "requirements.md").write_text(
        "Preserve order.\nunits.py: twice(x) returns x times two.\n"
        "display.py: render(x) returns twice(x) as a string."
    )
    (root / "owner.py").write_text(
        "from display import render\nassert render(4)=='8', 'DO_NOT_COPY'"
    )
    (root / "verify.py").write_text("import units\n")

    def code(source):
        return reply("```python\n" + source + "\n```")

    router = ScriptedRouter(
        [
            code("def twice(x):return x*2"),
            code("from units import twice\ndef render(x):return twice(x)"),
            *([code("from units import twice\ndef render(x):return twice(x)")] if repeat_mismatch else []),
            code("from units import twice\ndef render(x):return str(twice(x))"),
        ]
    )
    factory.backend = lambda _: NativeBackend(router, model="local")
    run = factory.start(
        str(root),
        "Follow requirements.md.",
        [
            dict(task="Create converter\nFiles: units.py", model="local"),
            dict(task="Create display\nFiles: display.py", model="local", after=[1]),
        ],
        "python3 -B verify.py",
        "auto",
        ceiling="6 calls",
        acceptance="python3 -B owner.py",
        retry_acceptance=True,
    )
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert run["recovery"]["rerun"] == [2] and run["recovery"]["reason"] == "public_assertion"
    assert run["usage"]["calls"] == len(router.seen) == 3 + repeat_mismatch
    if repeat_mismatch:
        assert "still fails" in str(router.seen[-1])
    assert "display.py: render" not in str(router.seen[0])
    assert "Preserve order" in str(router.seen[0]) and "def twice" in str(router.seen[1])
    assert "DO_NOT_COPY" not in str(router.seen)
    assert (root / "units.py").read_text() == "# TODO\n"


def test_javascript_object_properties_are_data_only():
    code = """assert.deepStrictEqual(format({raw: [1,2], config: {enabled: true}}), {active: true});
assert.deepEqual(format({raw: x}), []);
assert.deepEqual(format({[key]: 1}), []);
assert.deepEqual(format({__proto__: null}), []);
assert.deepEqual(format({x: 1, "x": 2}), []);
assert.deepEqual(format({...other}), []);
assert.deepEqual(format({x}), []);"""
    assert list(filter(None, inputs._calls("entry.mjs", code))) == [
        ["format", [{"raw": [1, 2], "config": {"enabled": True}}], {"active": True}]
    ]
    assert not list(filter(None, inputs._calls("main.py", "assert read({key: 1}) == 2")))


@pytest.mark.parametrize(
    "data",
    [
        ["series", [[2, 8, 4], 0, 2], [2, 8]],
        ["scale", [0.5, 4, [1, 2]], [0.5, 1]],
    ],
)
def test_planning_isolates_a_single_change_for_parameterized_collections(data):
    text = inputs.guidance([data])
    assert "just one argument" in text and "boundary value" in text
    assert json.dumps(data, separators=(",", ":")) in text


@pytest.mark.parametrize(
    "cases",
    [
        [],
        [["compute", [[0, 4], 2, True], [2]]],
        [["sum", [[0, 4], 2, 1], 8]],
        [["distance", [2, 4], [2]]],
        [["resize", [0.5, 4, [[1, 2]]], [[1]]]],
        [["starts", [[[0, 3]], 0, 4, 1], [3]]],
        [["layout", [[1, 2], "R", 3, 4, []], [2, 3]]],
        [["combine", [[1], [2], 3, 4], [2, 3]]],
        [["count", [[], 1, 2], [0]]],
    ],
)
def test_ordinary_calls_do_not_spend_extra_context(cases):
    assert "just one argument" not in inputs.guidance(cases)
