"""Exercise a small correction through the same session used by the desktop."""
import asyncio

import pytest

from kaos import Kaos
from kaos.harness import focused, regression
from kaos.harness.session import NativeBackend, Permissions, Session
from kaos.harness.workspace import Workspace
from tests.test_harness_harbor import ScriptedRouter, reply

COMMAND = "python3 -B -m unittest discover"
REQUEST = "Fix clamp.py. Negative numbers must become zero."
SOURCE = "def clamp(x):\n    return x\n"
FIX = "def clamp(x):\n    return max(x, 0)\n"
EXAMPLE = "from clamp import clamp\nassert clamp(5) == 5\n"
TEST = """import unittest
from clamp import clamp

class Bounds(unittest.TestCase):
    def test_negative(self):
        self.assertEqual(clamp(-3), 0, "KAOS_EXPECT:negative_values_become_zero")
"""
PROPOSAL = f"```python\n{TEST}```\n```python\n{FIX}```"
ADDED = "test_clamp_regression.py"


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    db = Kaos(str(tmp_path / "db"))
    with Workspace(root) as ws:
        ws.write_text("clamp.py", SOURCE)
        ws.write_text("test_clamp.py", EXAMPLE)
        yield db, ws
    db.close()


def session(project, router, permissions=None, limit=4, **kwargs):
    return Session(*project, NativeBackend(router, max_iterations=limit),
                   permissions=permissions or Permissions("auto"),
                   config={"harness": {"verify": COMMAND}}, **kwargs)


def offline(project):
    if project[1].check_sandbox == "none":
        pytest.skip("offline sandbox required")


@pytest.mark.asyncio
async def test_one_call_proposal_is_verified_and_learned(project):
    offline(project)
    router = ScriptedRouter([reply(PROPOSAL)])
    async with session(project, router, remote=True) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn"
        assert sorted(result.changed_files) == ["clamp.py", ADDED]
        assert router.tools_seen == [[]]
        message = router.seen[0][-1]["content"]
        assert "<kaos_project>" in message and "def clamp" in message
        assert s.usage_total["calls"] == 1
        assert s.workspace.read_text("clamp.py") == FIX
        assert s.workspace.read_text(ADDED) == TEST
        assert s.workspace.read_text("test_clamp.py") == EXAMPLE
        assert regression.active(s)[0][0].test == ADDED
        assert s.backend.conversation[-1]["content"] == result.text
        assert s.checked_correction


@pytest.mark.asyncio
async def test_unsuccessful_proposals_leave_files_untouched_and_consume_steps(project):
    offline(project)
    router = ScriptedRouter([reply(PROPOSAL.replace("max(x, 0)", "x+1"))] * 2 +
                            [reply(calls=[("read_file", {"path": "clamp.py"})]), reply("done")])
    async with session(project, router, limit=3) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "max_turn_requests"
        assert not result.changed_files
        assert len(router.seen) == 3 and router.tools_seen[2]
        assert "failed the suite" in router.seen[1][-1]["content"]
        assert not regression.active(s)


@pytest.mark.asyncio
async def test_passing_test_on_broken_code_requires_another_proposal(project):
    offline(project)
    router = ScriptedRouter([reply(PROPOSAL.replace("clamp(-3)", "clamp(0)")), reply(PROPOSAL)])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "fail on the original" in router.seen[1][-1]["content"]
        assert s.usage_total["calls"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("deny", ["clamp.py", ADDED, COMMAND])
async def test_declined_permission_does_not_run_or_write(project, deny, monkeypatch):
    offline(project)
    requests = []

    async def ask(request):
        requests.append(request)
        return request["detail"].get("path", request["detail"].get("command")) != deny

    monkeypatch.setattr(regression, "_run", lambda *_a, **_k: pytest.fail("ran without permission"))
    router = ScriptedRouter([reply(PROPOSAL)])
    async with session(project, router, Permissions("ask", ask=ask)) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "cancelled" and not result.changed_files
        assert deny in requests[-1]["detail"].values()
        assert "new file" in requests[0]["preview"]
        assert len(router.seen) == 1


@pytest.mark.asyncio
async def test_user_edit_while_drafting_is_preserved(project):
    offline(project)

    class EditingRouter(ScriptedRouter):
        async def route(self, **kwargs):
            project[1].write_text(ADDED, "user content")
            return await super().route(**kwargs)

    async with session(project, EditingRouter([reply(PROPOSAL)])) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "check_failed"
        assert s.workspace.read_text(ADDED) == "user content"
        assert s.workspace.read_text("clamp.py") == SOURCE


@pytest.mark.asyncio
async def test_cancel_before_verifying(project):
    offline(project)
    ready = asyncio.Event()

    class SlowRouter(ScriptedRouter):
        async def route(self, **kwargs):
            ready.set()
            await asyncio.sleep(30)
            return reply(PROPOSAL)

    async with session(project, SlowRouter([])) as s:
        task = asyncio.create_task(s.prompt(REQUEST))
        await asyncio.wait_for(ready.wait(), timeout=3)
        await s.cancel()
        result = await task
        assert result.stop_reason == "cancelled" and not result.changed_files


@pytest.mark.asyncio
@pytest.mark.parametrize("message", [
    "Fix only clamp.py.", "Fix clamp.py without adding files.", "Fix clamp.py and lib.py",
    "Fix clamp.py and commit it.", "Fix ../clamp.py", "Explain the error in clamp.py",
    "Fix clamp.py. Don't change tests.", "Fix clamp.py then wait for approval.",
])
async def test_restricted_or_multiple_requests_keep_the_tool_loop(project, message):
    router = ScriptedRouter([reply("ok")])
    async with session(project, router) as s:
        await s.prompt(message)
        assert router.tools_seen[0]


def test_ambiguous_targets_and_existing_test_are_not_overwritten(project):
    _, ws = project
    assert focused.target(ws, REQUEST).test == ADDED
    ws.write_text(ADDED, "existing")
    assert not focused.target(ws, REQUEST)
    with pytest.raises(FileExistsError):
        ws.write_text(ADDED, "new", create=True)
    assert ws.read_text(ADDED) == "existing"
    ws.write_text("lib/format.test.js", "data")
    ws.write_text("lib/format.js", "source")
    assert focused.target(ws, "Fix lib/format.js").test == "lib/format_regression.test.js"
    assert not focused.target(ws, "Fix .git/config.py")


def test_restrictions_apply_to_scope_not_data():
    assert not regression._restricted("Fix photo.py. Include only visible photos.")
    assert regression._restricted("Fix only photo.py. Include only visible photos.")
    assert regression._restricted("Process only these files.")


@pytest.mark.asyncio
async def test_project_instructions_and_preface_survive_drafting(project):
    offline(project)
    project[1].write_text("AGENTS.md", "Keep the public names.")
    router = ScriptedRouter([reply(PROPOSAL)])
    async with session(project, router) as s:
        s.preface = "A previous session found an off-by-one."
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn"
        system, user = router.seen[0]
        assert "Keep the public names" in system["content"]
        assert "You have tools" not in system["content"]
        assert s.backend.conversation[0]["content"].startswith("You are a coding agent")
        assert "off-by-one" in user["content"]


@pytest.mark.asyncio
async def test_invalid_or_truncated_drafts_are_never_written(project):
    offline(project)
    partial = reply(PROPOSAL)
    partial.stop_reason = "max_tokens"
    router = ScriptedRouter([partial, reply("Need more information")])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert result.text == "Need more information"
        assert not result.changed_files
        assert not router.tools_seen[0] and router.tools_seen[1]


@pytest.mark.asyncio
async def test_drafting_preserves_hooks_and_planning(project):
    offline(project)
    from kaos.harness.hooks import Hooks
    router = ScriptedRouter([reply("plan")])
    async with session(project, router, hooks=Hooks({"pre_tool": [object()]})) as s:
        await s.prompt(REQUEST)
        assert router.tools_seen[0]
    router = ScriptedRouter([reply("plan")])
    async with session(project, router) as s:
        s.backend.plan = True
        await s.prompt(REQUEST)
        assert router.tools_seen[0]


@pytest.mark.asyncio
async def test_another_file_cannot_be_used_via_symlink(project, tmp_path):
    _, ws = project
    other = tmp_path / "elsewhere.py"
    other.write_text(SOURCE)
    (ws.root / "clamp.py").unlink()
    try:
        (ws.root / "clamp.py").symlink_to(other)
    except OSError:
        pytest.skip("symlink creation unavailable")
    router = ScriptedRouter([reply("skipped")])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert not result.changed_files
        assert router.tools_seen[0]
        assert other.read_text() == SOURCE


def example_proposal(data, code):
    import json
    return reply(f"```json\n{json.dumps(data)}\n```\n```\n{code}\n```")


@pytest.mark.asyncio
async def test_literal_examples_use_the_original_public_function(project):
    offline(project)
    data = {"rule": "negative_values_become_zero",
            "cases": [{"args": [-1], "expected": 0}, {"args": [2], "expected": 2}]}
    router = ScriptedRouter([example_proposal(data, FIX)])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn"
        assert "from clamp import clamp" in router.seen[0][-1]["content"]
        assert "from clamp import clamp" in s.workspace.read_text(ADDED)
        assert regression.active(s)[0][0].label == data["rule"]


@pytest.mark.asyncio
async def test_malformed_examples_get_one_retry_without_running(project):
    offline(project)
    bad = {"rule": "wrong_argument_count", "cases": [{"args": [], "expected": 0}] * 2}
    router = ScriptedRouter([example_proposal(bad, FIX), reply(PROPOSAL)])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "Invalid examples" in router.seen[1][-1]["content"]
        assert len(router.seen) == 2


@pytest.mark.asyncio
async def test_node_examples_validate_before_and_after_and_persist(project):
    import os
    import shutil
    offline(project)
    if not shutil.which("node"):
        pytest.skip("node unavailable")
    _, ws = project
    ws.write_text("ids.js", "module.exports = (rows) => rows;\n")
    ws.write_text("ids.test.js", """const ids = require('./ids');
require('node:test')('empty', () => require('node:assert/strict').deepEqual(ids([]), []));
""")
    command = "node --test"
    if os.name == "nt":
        # As in test_regression_checks, AppContainer needs a single-process
        # runner. Discover both the original and the proposed test on each run.
        ws.write_text("suite.cjs", """const fs = require('node:fs');
for (const file of fs.readdirSync('.').sort()) {
  if (file.endsWith('.test.js')) require('./' + file);
}
""")
        command = "node suite.cjs"
    data = {"rule": "get_record_ids", "cases": [
        {"args": [[{"id": "';process.exit(1)//"}]], "expected": ["';process.exit(1)//"]},
        {"args": [[{"id": 1}, {"id": 1}]], "expected": [1, 1]}]}
    answer = example_proposal(data, "module.exports = (rows) => rows.map(r=>r.id);")
    router = ScriptedRouter([answer])
    async with Session(*project, NativeBackend(router), permissions=Permissions("auto"),
                       config={"harness": {"verify": command}}) as s:
        result = await s.prompt("Fix ids.js. Return each object's ID in order.")
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "require('./ids')" in ws.read_text("ids_regression.test.js")


@pytest.mark.parametrize("value", ['"wrong"', 'null', '{}', '[]', 'NaN', '1e400'])
def test_invalid_tables_are_rejected(value):
    from kaos.harness.example_tests import Entry
    with pytest.raises(ValueError):
        Entry("clamp", "clamp", 1).render(value)


def test_ambiguous_api_still_uses_model_written_tests():
    from kaos.harness.example_tests import entry
    item = focused.Target("clamp.py", "test_clamp.py", ADDED)
    assert not entry(item, SOURCE + "\ndef second(): pass", EXAMPLE)
    assert not entry(item, SOURCE, "from elsewhere import clamp")
    assert not entry(item, "async " + SOURCE, EXAMPLE)


@pytest.mark.asyncio
async def test_verified_finish_requires_stable_red_green_and_unchanged_files(project):
    offline(project)
    router = ScriptedRouter([
        reply("DEFER"),
        reply(calls=[("write_file", {"path": ADDED, "content": TEST})]),
        reply(calls=[("write_file", {"path": "clamp.py", "content": FIX})]),
        reply(calls=[("bash", {"command": COMMAND})]),
        reply("Final summary", calls=[("bash", {"command": COMMAND})]),
        reply("Should not need another call"),
    ])
    async with session(project, router, limit=8) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "failed twice" in result.text and len(router.seen) == 5


@pytest.mark.asyncio
async def test_repeating_a_weak_test_does_not_conclude_the_turn(project):
    offline(project)
    weak = TEST.replace("clamp(-3)", "clamp(0)")
    router = ScriptedRouter([
        reply("DEFER"),
        reply(calls=[("write_file", {"path": ADDED, "content": weak})]),
        reply(calls=[("write_file", {"path": "clamp.py", "content": FIX})]),
        reply(calls=[("bash", {"command": COMMAND})]),
        reply("Final summary", calls=[("bash", {"command": COMMAND})]),
        reply("Check still needs work"),
    ])
    async with session(project, router, limit=8) as s:
        result = await s.prompt(REQUEST)
        assert "Check still needs work" in result.text and not regression.active(s)


def code_reply(code):
    return reply(f"```python\n{code}\n```")


def reference_reply(code, inputs):
    import json
    data = json.dumps({"rule": "negative_numbers_become_zero", "inputs": inputs})
    return reply(code_reply(code).content + f"\n```json\n{data}\n```")


@pytest.mark.asyncio
async def test_independent_reference_uses_fresh_context_and_leaves_literals(project):
    offline(project)
    alt = "def clamp(x):\n    return 0 if x < 0 else x\n"
    router = ScriptedRouter([code_reply(FIX), reference_reply(alt, [[2], [-3], [0]])])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert s.workspace.read_text("clamp.py").strip() == FIX.strip()
        assert "[-3], 0" in s.workspace.read_text(ADDED)
        assert "if x <" not in s.workspace.read_text(ADDED)
        assert all("max(x, 0)" not in m["content"] for m in router.seen[1])
        assert s.usage_total["calls"] == 2


@pytest.mark.asyncio
async def test_divergent_reference_and_candidate_do_not_write(project):
    offline(project)
    router = ScriptedRouter([code_reply(FIX), reference_reply("def clamp(x):\n    return abs(x)", [[2], [-3]]),
                             reply("Need help")])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert not result.changed_files and not regression.active(s)
        assert router.tools_seen[-1] and result.text == "Need help"


@pytest.mark.asyncio
async def test_reference_probe_obeys_denial(project, monkeypatch):
    offline(project)

    async def deny(request):
        assert request["kind"] == "execute" and "KAOS_CASE" in request["preview"]
        return False

    monkeypatch.setattr(regression, "_run", lambda *_a, **_k: pytest.fail("ran without permission"))
    router = ScriptedRouter([code_reply(FIX), reference_reply(FIX, [[2], [-3]])])
    async with session(project, router, Permissions("ask", ask=deny)) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "cancelled" and not result.changed_files


def test_literal_inputs_never_evaluate_expressions():
    from kaos.harness.example_tests import Entry
    entry = Entry("clamp", "clamp", 1)
    with pytest.raises((ValueError, SyntaxError)):
        entry.inputs('{"rule":"invalid","inputs":[[1],[danger()]]}')
    assert entry.inputs('{"rule":"arrays","inputs":[[1,2],[3]]}')[1] == [[[1, 2]], [[3]]]


@pytest.mark.asyncio
@pytest.mark.parametrize("malformed", [True, False])
async def test_example_label_and_input_recovery(project, malformed):
    offline(project)
    reference = reference_reply(FIX, [[2], [-3]]).content
    reference = reference.replace("negative_numbers_become_zero", "descriptive_snake_case")
    if malformed:
        reference = reference.replace("[-3]", "[bad()]")
    router = ScriptedRouter([code_reply(FIX), reply(reference), reply("```jsonl\n[2]\n[-3]\n```")])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "KAOS_EXPECT:clamp_regression_examples" in s.workspace.read_text(ADDED)
        assert len(router.seen) == (3 if malformed else 2)


def test_negative_requirements_do_not_relax_edit_restrictions(project):
    ws = project[1]
    assert focused.target(ws, "Fix clamp.py. Do not count values outside [start, stop).")
    assert not focused.target(ws, "Fix clamp.py. Do not include changes to tests.")
    assert not focused.target(ws, "Fix clamp.py. Do not count zero. Stop after planning.")
    assert not focused.target(ws, "Fix clamp.py. Don't edit anything.")


def test_named_arguments_keep_nested_arrays_and_parameter_order():
    from kaos.harness.example_tests import Entry
    entry = Entry("widgets", "match", 2, ("rows", "time"))
    raw = '{"time": 4,\n "rows": [[5,2],[1,2]]}\n{"rows": [], "time": 0}'
    expected = [[[[5, 2], [1, 2]], 4], [[], 0]]
    assert entry.named_inputs(raw, "boundary")[1] == expected
    assert entry.inputs('{"rule":"boundary","inputs":[[[5,2],[1,2]],4,[],0]}')[1] == expected
    for text in ('{"rows": []}', '{"rows": [], "time":1, "extra":0}', raw + 'ignore()', raw * 200):
        with pytest.raises(ValueError):
            entry.named_inputs(text, "boundary")


@pytest.mark.asyncio
async def test_reference_retry_checks_same_inputs_in_a_separate_context(project):
    offline(project)
    broken = "def clamp(x):\n    raise ValueError()"
    router = ScriptedRouter([code_reply(FIX), reference_reply(broken, [[2], [-3]]),
                             reply('{"x": 2}\n{"x": -3}'), code_reply(FIX)])
    async with session(project, router, limit=6) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "[-3], 0" in s.workspace.read_text(ADDED)
        assert len(router.seen) == 4
        assert all("max(x, 0)" not in m["content"] for m in router.seen[3])


@pytest.mark.asyncio
async def test_two_disagreeing_drafts_require_another_verified_solution(project):
    offline(project)
    wrong = "def clamp(x):\n    return abs(x)"
    router = ScriptedRouter([code_reply(wrong), reference_reply(FIX, [[2], [-3]]), code_reply(FIX)])
    async with session(project, router, limit=6) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "[-3], 0" in s.workspace.read_text(ADDED)
        assert s.workspace.read_text("clamp.py").strip() == FIX.strip()
        assert all("abs(x)" not in m["content"] and "max(x, 0)" not in m["content"]
                   for m in router.seen[2])


def test_precision_and_encoding_guidance_stays_scoped_to_the_problem_and_language():
    from kaos.harness.example_tests import Entry
    js = Entry("./process", "", 1)
    py = Entry("process", "process", 1)
    assert "BigInt" in focused._representation_hints(js, "Compare exact integers.")
    assert "BigInt" not in focused._representation_hints(py, "Compare exact integers.")
    assert "code points" in focused._representation_hints(js, "Measure UTF-8 length.")
    assert "collision" in focused._representation_hints(js, "Merge unique pairs.")
    assert not focused._representation_hints(js, "Sum the amounts.")


@pytest.mark.asyncio
async def test_weak_reference_table_gets_a_fresh_counterexample_request(project):
    offline(project)
    router = ScriptedRouter([code_reply(FIX), reference_reply(FIX, [[2], [4]]), reply('{"x": 2}\n{"x": -3}')])
    async with session(project, router, limit=6) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "counterexample" in router.seen[2][0]["content"]
        assert "[-3], 0" in s.workspace.read_text(ADDED)


@pytest.mark.parametrize("alias", ["import clamp", "import unittest, clamp", "import clamp as subject"])
def test_qualified_calls_need_a_matching_import_and_function(alias):
    from kaos.harness.example_tests import entry
    item = focused.Target("clamp.py", "test_clamp.py", ADDED)
    module = "subject" if "as subject" in alias else "clamp"
    call = f"{alias}\nassert {module}.clamp(5) == 5"
    result = entry(item, SOURCE, call)
    assert result and result.parameters == ("x",) and result.module == "clamp"
    assert not entry(item, SOURCE, f"{alias}\nassert {module}.other(5) == 5")
    assert not entry(item, SOURCE, f"{alias}\nassert other.clamp(5) == 5")
    assert not entry(item, SOURCE, "from alternate.clamp import clamp\n" + call)


def test_bare_arrow_is_distinct_from_a_reference_or_destructuring():
    from kaos.harness.example_tests import entry
    item = focused.Target("text.js", "text.test.js", "text_regression.test.js")
    example = "require('node:test')('test',()=>require('./text')('foo'));"
    result = entry(item, "module.exports = name => name.trim();", example)
    assert result and result.parameters == ("name",)
    for source in ("module.exports = trim;", "module.exports = ({name}) => name;"):
        assert not entry(item, source, example)


def test_filtering_blanks_is_distinct_from_skipping_validation(project):
    ws = project[1]
    assert focused.target(ws, "Fix clamp.py. Skip empty values.")
    for restriction in ("Skip tests", "Skip empty files", "Skip any checks", "Skip verification"):
        assert not focused.target(ws, f"Fix clamp.py. {restriction}.")


def test_named_inputs_preserve_quoted_constants_and_reject_expressions():
    from kaos.harness.example_tests import Entry
    py = Entry("text", "value", 1, ("x",))
    js = Entry("./text", "", 1, ("x",))
    stream = '{"x": None}\n{"x": "True, None"}\n{"x": [False, True]}'
    assert py.named_inputs(stream, "sample")[1] == [[None], ["True, None"], [[False, True]]]
    with pytest.raises(ValueError):
        js.named_inputs(stream, "sample")
    with pytest.raises(ValueError):
        py.named_inputs(stream + '{"x": call()}', "sample")


@pytest.mark.asyncio
async def test_reconsider_single_expression_without_copying_wrong_return(project):
    offline(project)
    wrong = "def clamp(x):\n    return abs(x)"
    router = ScriptedRouter([code_reply(wrong), reference_reply(FIX, [[4], [5]]),
                             reply('{"x": -2}\n{"x": 5}'), code_reply(FIX)])
    async with session(project, router, limit=6) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert len(router.seen) == 4
        retry = router.seen[3][-1]["content"]
        assert "def clamp(x):" in retry and "return x" not in retry
        assert "abs(x)" not in retry and "max(x, 0)" not in retry
        assert REQUEST in retry and EXAMPLE in retry


def test_rounding_probes_vary_tie_parity_and_stay_in_range():
    from kaos.harness.example_tests import neighbors
    rows = [[0], [100], [200]]
    extra = neighbors(rows, percent=25)
    assert rows == [[0], [100], [200]]
    assert [1] in extra and [2] in extra and [6] in extra
    assert len(extra) <= 10 and all(0 <= row[0] <= 200 for row in extra)
    for unsupported in ([[True], [False]], [[1.5], [2]], [[1, 2], [3, 4]]):
        assert neighbors(unsupported) == unsupported


@pytest.mark.asyncio
async def test_rounding_probe_rejects_truncation_even_when_original_examples_agree(project):
    project[1].write_text("test_clamp.py", "from clamp import clamp\nassert clamp(0) == 0\n")
    offline(project)
    wrong = "def clamp(x):\n    return x // 4"
    correct = "def clamp(x):\n    return (x + 2) // 4"
    router = ScriptedRouter([code_reply(wrong), reference_reply(correct, [[0], [40]]), code_reply(correct)])
    async with session(project, router, limit=6) as s:
        result = await s.prompt("Fix clamp.py. Return 25 percent of a nonnegative integer. Round half up.")
        assert result.stop_reason == "end_turn" and regression.active(s)
        assert "[2], 1" in s.workspace.read_text(ADDED)
        assert s.workspace.read_text("clamp.py").strip() == correct
        assert len(router.seen) == 3


def test_sequence_qualifiers_preserve_instructions_about_edits_and_stopping(project):
    ws = project[1]
    task = "Fix clamp.py. Insert a space between tokens only. Stop at the first token that exceeds the size."
    assert not regression._restricted(task) and focused.target(ws, task)
    assert regression._restricted("Fix clamp.py. Move data between files only.")
    for suffix in ("Stop at the first failure.", "Stop at the first test that fails.",
                   "Stop at the first error that needs attention.", "Stop before editing."):
        assert not focused.target(ws, "Fix clamp.py. " + suffix)


def test_unused_inputs_only_flags_missing_required_inputs_in_stubs():
    source = b"def calc(first, second, /, _dummy, default=1, *, tax, price=2): return []"
    assert focused._unused_inputs(source, source.replace(b"[]", b"first + tax")) == ("second",)
    assert not focused._unused_inputs(source, source.replace(b"[]", b"first + tax + second"))
    assert not focused._unused_inputs(b"def calc(x): return x", b"def calc(x): return 5")
    assert not focused._unused_inputs(source, b"invalid draft!")
    assert not focused._unused_inputs(b"def calc(x): return [1]", b"def calc(x): return 5")


@pytest.mark.asyncio
@pytest.mark.parametrize("unused", [False, True])
async def test_factory_reports_unused_inputs_without_spending_another_call(project, unused, monkeypatch):
    offline(project)
    ws = project[1]
    ws.write_text("counter.py", "def next_count(start, step): return None\n")
    assignment = ("Fix counter.py. " + ("Always advance by one." if unused else "Advance by step.")
                  + " Add a unittest in test_counter.py.")
    def proposal(step, expected):
        return ("\x60\x60\x60python\nimport unittest\nfrom counter import next_count\n"
                "class Increment(unittest.TestCase):\n"
                "    def test_next(self):\n"
                "        self.assertEqual(next_count(2,1), 3, 'KAOS_EXPECT:basic')\n"
                f"        self.assertEqual(next_count(2,3), {expected}, 'KAOS_EXPECT:larger')\n"
                f"\x60\x60\x60\n\x60\x60\x60python\ndef next_count(start, step): return start + {step}\n\x60\x60\x60")
    fixed = "1" if unused else "step"
    router = ScriptedRouter([reply(proposal(fixed, 3 if unused else 5))])
    async with session(project, router) as s:
        notes = []
        record = s._check_event
        def collect(**data):
            notes.append(data.get("note", ""))
            record(**data)
        monkeypatch.setattr(s, "_check_event", collect)
        s.factory_assignment = assignment
        result = await s.prompt(assignment)
        assert result.stop_reason == "end_turn"
        assert router.tools_seen == [[]]
        assert any("required inputs: step" in text for text in notes) is unused
        assert ws.read_text("counter.py").endswith("start + " + fixed + "\n")


@pytest.mark.parametrize("name", ["wait", "skip", "review", "plan", "commit", "approve"])
def test_worker_distinguishes_filenames_from_actions(project, name):
    from kaos.harness.team import _paired_change

    ws = project[1]
    ws.write_text(name + ".py", SOURCE)
    task = f"Fix {name}.py. Preserve order. Add a test in test_{name}.py."
    assert focused.assigned_target(ws, "  " + task).path == name + ".py"
    assert _paired_change(ws, "Preserve the signature.\n" + task)[1] == task
    for limit in ("Wait for review.", "Skip edits.", "Do not edit.", "Commit the result."):
        assert not focused.assigned_target(ws, task + " " + limit)
        assert not _paired_change(ws, task + " " + limit)
    assert not _paired_change(ws, "Wait for review.\n" + task)
    assert not _paired_change(ws, task + "\nUse separate workers.")


@pytest.mark.asyncio
@pytest.mark.parametrize("summary", ["Ran 0 tests in 0.0s\nOK", "1 skipped in 0.03s"])
async def test_unexecuted_proposal_never_writes_or_retries(project, monkeypatch, summary):
    from kaos.harness.workspace import CommandResult
    offline(project)
    def check(*args, **kwargs):
        if "replacement" in kwargs:
            return CommandResult(0, summary)
        return CommandResult(1, "KAOS_EXPECT:negative_values_become_zero")
    monkeypatch.setattr(regression, "_run", check)
    router = ScriptedRouter([reply(PROPOSAL)])
    async with session(project, router) as s:
        result = await s.prompt(REQUEST)
        assert result.stop_reason == "check_failed" and "no tests" in result.text.lower()
        assert not result.changed_files and len(router.seen) == 1
        assert s.workspace.read_text("clamp.py") == SOURCE
        assert not (s.workspace.root / ADDED).exists()


@pytest.mark.asyncio
async def test_component_with_skipped_suite_cannot_write(project, monkeypatch):
    from kaos.harness.workspace import CommandResult
    offline(project)
    monkeypatch.setattr(regression, "_run", lambda *a, **kw: CommandResult(0, "1 skipped in 0.01s"))
    router = ScriptedRouter([code_reply(FIX)])
    async with session(project, router) as s:
        s.factory_assignment = "Update clamp.py"
        s.component = dict(path="clamp.py", inputs=[], command=COMMAND, original=REQUEST, brief=REQUEST)
        with pytest.raises(regression.EmptySuite, match="no tests"):
            await s.prompt("Update clamp.py")
        assert s.workspace.read_text("clamp.py") == SOURCE and len(router.seen) == 1
