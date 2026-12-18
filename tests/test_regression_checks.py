"""The public session loop learns and reuses tests without model calls in CI."""
import json
import os
import shutil
import sys

import pytest

from kaos import Kaos
from kaos.harness import checks, regression
from kaos.harness.session import Permissions, Session
from kaos.harness.workspace import Workspace


class Editor:
    name = "scripted"

    def __init__(self, *changes):
        self.changes = iter(changes)
        self.prompts = []

    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        self.prompts.append(text)
        for path, source in next(self.changes).items():
            self.session.workspace.write_text(path, source)
        return "end_turn"

    def resume_token(self):
        return None

    async def close(self):
        pass


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "state"))
    root = tmp_path / "site"
    root.mkdir()
    db = Kaos(str(tmp_path / "test.db"))
    with Workspace(root) as ws:
        yield db, ws
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("extension", ["js", "rs", "md", "sql", "yaml", "json", "css", "txt", "kt", ""])
async def test_literal_check_any_text(project, extension):
    ext = "." + extension if extension else ""
    path = "site/index" + ext
    target = "site/routes/old" + ext
    project[1].write_text(path, "route /v1/users")
    async with Session(*project, Editor({path: "route /v2/users"})) as first:
        await first.prompt("Use `/v2/users` instead of `/v1/users`.")
        assert first.checked_correction and not first.bank.render(first.scope, "/v1/users")
        first.workspace.write_text("other/old" + ext, "/v1/users")
        first.workspace.write_text("site/other.xyz", "/v1/users")
        assert not checks.scan(first, ["other/old" + ext, "site/other.xyz"])["checked"]
    backend = Editor({target: "header\n/v1/users"}, {target: "/v2/users"})
    async with Session(*project, backend) as later:
        assert (await later.prompt("Add the API route.")).stop_reason == "end_turn"
        assert "/v1/users" not in backend.prompts[0]
        assert f"{target}:2" in backend.prompts[1]
        assert checks.timeline(later.afs, later.scope)[0]["recent"][0]["fixed"]


COMMAND = (f'& "{os.environ.get("KAOS_TEST_PYTHON", sys.executable)}" -m unittest discover'
           if os.name == "nt" else f'"{sys.executable}" -m unittest discover')
TEST = """import unittest
import json
from pathlib import Path
class Report(unittest.TestCase):
    def test_totals(self):
        data = json.loads(Path('report.json').read_text())
        self.assertEqual(sum(d['amount'] for d in data if d['visible']), 5, 'KAOS_EXPECT:only_visible_rows')
"""
BAD = '[{"amount":5,"visible":true},{"amount":9,"visible":true}]'
GOOD = BAD.replace("9,\"visible\":true", "9,\"visible\":false")
FIX = {"report.json": GOOD, "test_report.py": TEST}


def configured(project, *edits, mode="auto", command=COMMAND, permissions=None):
    if project[1].check_sandbox == "none":
        pytest.skip("regression validation requires an OS sandbox")
    return Session(*project, Editor(*edits), permissions=permissions or Permissions("auto"),
                   config={"harness": {"verify": command, "learning": mode}})


@pytest.mark.asyncio
async def test_red_green_and_replay_regression(project):
    project[1].write_text("report.json", BAD)
    async with configured(project, FIX) as first:
        await first.prompt("Fix the report. Hidden rows should be excluded.")
        assert "KAOS_EXPECT" in first.backend.prompts[0]
        assert first.checked_correction
        rule, entry = next(checks.entries(first.bank, first.scope))
        assert rule.test == "test_report.py"
        assert "unittest" not in entry["text"]
        assert first.bank.trace(entry["entry_id"])["events"][0]["payload"]["after_passes"] == 2
    async with configured(project, {"report.json": BAD}, {"report.json": GOOD}) as s:
        result = await s.prompt("Rebuild the report.")
        assert result.stop_reason == "end_turn"
        assert "only_visible" not in s.backend.prompts[0]
        assert "Only visible rows" in s.backend.prompts[1]
        assert checks.timeline(s.afs, s.scope)[0]["recent"][0]["fixed"]
        assert s.verify(COMMAND)
        assert not s.verify("echo ok")
    async with configured(project, {"test_report.py": "# disabled"}) as s:
        assert (await s.prompt("Rewrite a file.")).stop_reason == "check_failed"
        assert not s.verify(COMMAND)
        assert "changed or missing" in s.last_verify_output


@pytest.mark.asyncio
async def test_real_javascript_correct_api_wrong_result(project):
    if not shutil.which("node"):
        pytest.skip("needs Node")
    project[1].write_text("digest.js", "module.exports = rows => rows.map(x => x.name);")
    test = """const digest = require('./digest');
require('node:assert/strict').deepEqual(digest([
{name:'A',on:false},{name:'B',on:true}]), ['B'], 'KAOS_EXPECT:exclude_unsubscribed');
"""
    fixed = "module.exports = rows => rows.filter(x => x.on).map(x => x.name);"
    cmd = "node digest.test.js"
    async with configured(project, {"digest.js": fixed, "digest.test.js": test}, command=cmd) as s:
        await s.prompt("Fix unsubscribed customers.")
        assert s.checked_correction
    bad = {"digest.js": fixed.replace("x.on", "true")}
    async with configured(project, bad, bad, command=cmd) as s:
        assert (await s.prompt("Port an older function.")).stop_reason == "check_failed"
        assert len(s.backend.prompts) == 2
        assert not s.verify(cmd)


@pytest.mark.asyncio
async def test_review_deny_off_and_no_false_proof(project):
    project[1].write_text("report.json", GOOD)
    async with configured(project, FIX) as s:
        await s.prompt("Fix this.")
        assert not s.checked_correction  # no difference
    project[1].write_text("report.json", BAD)
    (project[1].root / "test_report.py").unlink()
    perms = Permissions("auto")
    perms.extra_deny = ["bash:*"]
    async with configured(project, FIX, permissions=perms) as s:
        await s.prompt("Fix this.")
        assert s.backend.prompts == ["Fix this."]
        assert not s.checked_correction
    for mode in ["off", "review"]:
        project[1].write_text("report.json", BAD)
        (project[1].root / "test_report.py").unlink()
        async with configured(project, FIX, mode=mode) as s:
            await s.prompt("Fix this.")
            assert not regression.active(s)
            if mode == "off":
                assert s.backend.prompts == ["Fix this."]
            else:
                _, entry = next(checks.entries(s.bank, s.scope, "pending"))
                s.bank.set_status(s.scope, entry["entry_id"], "active")
                assert regression.active(s)
                s.bank.set_status(s.scope, entry["entry_id"], "rejected")
                assert not regression.active(s)


def test_memory_cannot_install_a_command(project):
    from kaos.harness.bank import MemoryBank
    bank = MemoryBank(project[0]._get_conn)
    for invalid in [dict(kind="regression", command="echo ok"),
                    dict(kind="regression", test="../run", label="example",
                         content_hash="a"*64, command_hash="b"*64),
                    dict(kind="literal", target="", replacement="yes", directory=".", suffix="")]:
        assert not bank.add("x", "record", json.dumps(invalid), kind="check").accepted


@pytest.mark.asyncio
async def test_missing_test_gets_one_bounded_follow_up(project):
    project[1].write_text("report.json", BAD)
    async with configured(project, {"report.json": GOOD}, {"test_report.py": TEST}) as s:
        await s.prompt("Fix the report settings.")
        assert s.backend.prompts[1] == regression.FOLLOW_UP
        assert s.checked_correction
        assert regression.active(s)


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["Fix only report.json", "Fix it without new files.",
                                     "Fix the report and stop.", "Describe this project."])
async def test_follow_up_respects_scope(project, message):
    project[1].write_text("report.json", BAD)
    async with configured(project, {"report.json": GOOD}) as s:
        await s.prompt(message)
        assert len(s.backend.prompts) == 1
        assert not s.checked_correction


@pytest.mark.asyncio
async def test_unsupported_sandbox_never_runs_a_generated_test(project, monkeypatch):
    monkeypatch.setattr(project[1], "check_sandbox", "none")
    project[1].write_text("report.json", BAD)
    monkeypatch.setattr(regression, "_run", lambda *_: pytest.fail("unsandboxed command"))
    async with Session(*project, Editor(FIX), permissions=Permissions("auto"),
                       config={"harness": {"verify": COMMAND}}) as s:
        await s.prompt("Fix the weekly report.")
        assert not s.checked_correction
        assert s.backend.prompts == ["Fix the weekly report."]


@pytest.mark.asyncio
async def test_auto_refuses_a_follow_up_when_execution_denied(project):
    project[1].write_text("report.json", BAD)
    perms = Permissions("auto")
    perms.extra_deny = ["bash:*"]
    async with configured(project, {"report.json": GOOD}, permissions=perms) as s:
        await s.prompt("Fix this.")
        assert s.backend.prompts == ["Fix this."]


@pytest.mark.asyncio
async def test_flaky_assertion_is_not_learned(project, monkeypatch):
    from kaos.harness.workspace import CommandResult
    project[1].write_text("report.json", BAD)
    sequence = iter([CommandResult(1, "KAOS_EXPECT:only_visible_rows"),
                     CommandResult(0, ""), CommandResult(1, "unrelated failure")])
    monkeypatch.setattr(regression, "_run", lambda *_: next(sequence))
    async with configured(project, FIX) as s:
        await s.prompt("Fix this.")
        assert not regression.active(s)
        assert not s.checked_correction


@pytest.mark.asyncio
@pytest.mark.parametrize("path,original,edited,valid,invalid", [
    ("options.json", '{"drafts": true, "days": 30}', '{"drafts": false, "days": 7}',
     '{"days":7,"drafts":false}', '{"days":7,"drafts":0}'),
    ("profile.toml", '[reports]\ndays=30', '[reports]\ndays=7', '[reports]\ndays = 7', '[reports]\ndays=5'),
    ("site.yml", 'export:\n  drafts: true', 'export:\n  drafts: false',
     '{"export":{"drafts":false}}', 'export: {}'),
])
async def test_required_setting_follows_the_key(project, path, original, edited, valid, invalid):
    project[1].write_text(path, original)
    async with Session(*project, Editor({path: edited})) as s:
        await s.prompt("Fix the report. It must have seven days of history and exclude drafts.")
        assert s.checked_correction
        rules = list(checks.entries(s.bank, s.scope))
        assert rules and all(rule.kind == "setting" for rule, _ in rules)
        s.workspace.write_text(path, valid)
        assert not checks.scan(s, [path])["problems"]
        s.workspace.write_text(path, invalid)
        assert checks.scan(s, [path])["hits"]
        s.workspace.write_text(path, "{")
        assert checks.scan(s, [path])["problems"]
        (s.workspace.root / path).unlink()
        assert checks.scan(s, [path])["problems"]
        assert not checks.scan(s, ["other/" + path])["checked"]


@pytest.mark.asyncio
async def test_never_record_strings_or_unmentioned_settings(project):
    project[1].write_text("settings.json", '{"key":"aaa","interval":2}')
    async with Session(*project, Editor({"settings.json": '{"key":"bbb","interval":9}'})) as s:
        await s.prompt("The key must change. Update interval.")
        assert not list(checks.entries(s.bank, s.scope))


@pytest.mark.skipif(os.name != "nt", reason="requires a Windows AppContainer")
def test_windows_checks_isolated_from_workspace_and_host(project, monkeypatch):
    import socket
    ws = project[1]
    assert ws.sandbox == "none" and ws.check_sandbox == "appcontainer"
    monkeypatch.setenv("KAOS_PRIVATE_VALUE", "must stay private")
    ws.write_text("original.txt", "unchanged")
    private = ws.root.parent / "unrelated.txt"
    private.write_text("private")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        ws.write_text("probe.js", f"""
const fs = require('node:fs'), assert = require('node:assert');
assert(!process.env.KAOS_PRIVATE_VALUE);
assert.throws(() => fs.readFileSync({json.dumps(str(private))}), err => ['EPERM','EACCES'].includes(err.code));
assert.throws(() => fs.writeFileSync({json.dumps(str(private))},'modified'), err => ['EPERM','EACCES'].includes(err.code));
fs.writeFileSync('original.txt','copy');
const s = require('node:net').connect({port}, '127.0.0.1');
s.on('connect', () => process.exit(2));
s.on('error', () => console.log('isolated'));
""")
        result = regression._run(ws, ws.snapshot("sandbox probe"), "node probe.js")
    assert result.sandbox == "appcontainer"
    assert result.returncode == 0 and "isolated" in result.output, result
    assert private.read_text() == "private" and (ws.root / "original.txt").read_text() == "unchanged"


@pytest.mark.skipif(os.name != "nt", reason="requires a Windows AppContainer")
def test_windows_timeout_stops_the_command(tmp_path):
    from kaos.harness import wincheck
    with wincheck.profile(tmp_path) as sid:
        env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"]}
        result = wincheck.run(tmp_path, "Start-Sleep -Seconds 60", env, sid, timeout=1)
    assert result.timed_out and result.returncode == 124


def test_explicitly_unsandboxed_workspace_cannot_run_checks(tmp_path):
    from kaos.harness.workspace import WorkspaceError
    with Workspace(tmp_path, sandbox="none") as ws:
        assert ws.check_sandbox == "none"
        with pytest.raises(WorkspaceError):
            regression._run(ws, "invalid", "echo ignored")


def test_nested_snapshot_store_does_not_copy_itself(tmp_path, monkeypatch):
    home = tmp_path / "state [local]"
    monkeypatch.setenv("KAOS_HOME", str(home))
    ws = Workspace(tmp_path, sandbox="none")
    (tmp_path / "hello.txt").write_text("first")
    before = ws.snapshot()
    (tmp_path / "hello.txt").write_text("second")
    assert ws.changed_files(before) == ["hello.txt"]
    assert ws._shadow("ls-tree", "-r", "--name-only", "HEAD").stdout.splitlines() == ["hello.txt"]
    ws.restore(before)
    assert (tmp_path / "hello.txt").read_text() == "first"
    assert ws.has_snapshot(before)


@pytest.mark.asyncio
async def test_older_branch_replays_local_proof_without_restoring_file(project):
    db, ws = project
    ws.write_text("report.json", BAD)
    ws.write_text("test_smoke.py", "import unittest\nclass Smoke(unittest.TestCase):\n    def test_ok(self): pass\n")
    async with configured(project, FIX) as s:
        await s.prompt("Fix the report.")
        assert regression.active(s)
    (ws.root / "test_report.py").unlink()
    async with configured(project, {"report.json": BAD}, {"report.json": GOOD}) as s:
        result = await s.prompt("Refactor the report.")
        assert result.stop_reason == "end_turn"
        assert "Only visible rows" not in s.backend.prompts[0]
        assert "Only visible rows" in s.backend.prompts[1]
        assert not (ws.root / "test_report.py").exists()
        assert checks.timeline(s.afs, s.scope)[0]["recent"][0]["fixed"]
        assert s.verify(COMMAND)
        ws.write_text("report.json", BAD)
        assert not s.verify(COMMAND)


@pytest.mark.asyncio
async def test_branch_replay_cannot_hide_deletion_or_modified_test(project):
    db, ws = project
    ws.write_text("report.json", BAD)
    async with configured(project, FIX) as s:
        await s.prompt("Fix the report.")
        (ws.root / "test_report.py").unlink()
        report = checks.scan(s, [])
        await regression.replay(s, ["test_report.py"], report)
        assert report["problems"] and "recovered" not in report
        ws.write_text("test_report.py", "# edited")
        report = checks.scan(s, [])
        await regression.replay(s, ["report.json"], report)
        assert report["problems"] and "recovered" not in report


@pytest.mark.asyncio
async def test_branch_replay_requires_matching_command_and_local_proof(project, monkeypatch):
    db, ws = project
    ws.write_text("report.json", BAD)
    async with configured(project, FIX) as s:
        await s.prompt("Fix the report.")
    (ws.root / "test_report.py").unlink()
    async with configured(project, command="echo changed") as s:
        report = checks.scan(s, [])
        await regression.replay(s, ["report.json"], report)
        assert report["problems"] and not report["checked"]
    async with configured(project) as s:
        monkeypatch.setattr(s.bank, "trace", lambda _: {})
        report = checks.scan(s, [])
        await regression.replay(s, ["report.json"], report)
        assert report["problems"] and not report["checked"]


def test_missing_test_diagnostics_are_bounded_and_marker_specific():
    detail = regression._assertion_detail
    assert detail("KAOS_EXPECT:limit\n  64 !== 60\n  private", "limit") == " Expected 60, got 64."
    assert detail("AssertionError: 1 != 7 : KAOS_EXPECT:limit", "limit") == (
        " The assertion compared 1 and 7.")
    assert not detail("KAOS_EXPECT:limit_other\n64 !== 60", "limit")
    assert not detail("KAOS_EXPECT:limit\nKAOS_EXPECT:other\n64 !== 60", "limit")
    assert not detail("KAOS_EXPECT:limit\nsecret !== data", "limit")


@pytest.mark.asyncio
async def test_proof_selects_actual_failure_after_passing_assertion(project):
    ws = project[1]
    ws.write_text("report.json", BAD)
    test = TEST.replace("        data =", "        self.assertTrue(True, 'KAOS_EXPECT:passing_case')\n        data =")
    async with configured(project, {**FIX, "test_report.py": test}) as first:
        await first.prompt("Fix the report.")
        rule, _ = regression.active(first)[0]
        assert rule.label == "only_visible_rows"
        assert "only_visible_rows" in test.splitlines()[rule.line - 1]
    (ws.root / "test_report.py").unlink()
    async with configured(project, {"report.json": BAD}, {"report.json": GOOD}) as second:
        result = await second.prompt("Refactor this.")
        assert result.stop_reason == "end_turn"
        assert "assertion_context" not in second.backend.prompts[0]
        assert "assertion_context" in second.backend.prompts[1]
        assert "self.assertEqual" in second.backend.prompts[1]
        assert not (ws.root / "test_report.py").exists()


@pytest.mark.asyncio
async def test_recovered_test_with_sensitive_fixture_is_not_quoted(project):
    ws = project[1]
    ws.write_text("report.json", BAD)
    test = "# password = synthetic_sample_12345\n" + TEST
    async with configured(project, {**FIX, "test_report.py": test}) as s:
        await s.prompt("Fix the report.")
        assert regression.active(s)
    (ws.root / "test_report.py").unlink()
    async with configured(project, {"report.json": BAD}, {"report.json": GOOD}) as s:
        assert (await s.prompt("Refactor this.")).stop_reason == "end_turn"
        assert "Only visible rows" in s.backend.prompts[1]
        assert "assertion_context" not in s.backend.prompts[1]
        assert "synthetic_sample" not in s.backend.prompts[1]


def test_marker_bounds_match_stored_rule():
    for size in (3, 63, 66, 127):
        label = "a" * size
        marker = b"KAOS_EXPECT:" + label.encode()
        rule = regression.Regression("regression", "suite.js", label, "1"*64, "2"*64, 1)
        assert regression._MARK.search(marker + b".")[1].decode() == rule.label
    for label in ("aa", "x" * 128, "x" * 127 + "-more"):
        assert not regression._MARK.search(b"KAOS_EXPECT:" + label.encode())
        with pytest.raises(ValueError):
            regression.Regression("regression", "suite.js", label, "1"*64, "2"*64, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["labels", "calendar"])
async def test_recover_missing_assertion_from_followup_trial(project, name):
    """Replay the archived edits. No model call or score change."""
    from pathlib import Path
    if not shutil.which("node"):
        pytest.skip("needs Node")
    archive = Path(__file__).parents[1] / "benchmarks" / "branch_retention"
    prompt, command, path, tests, before, fault, control = json.loads(
        (archive / "fresh.json").read_text())[name]
    rows = json.loads((archive / "followup.json").read_text())
    files = next(row["files"] for row in rows if row["arm"] == "KAOS Sonnet"
                 and row["name"] == name and row["phase"] == "correction")
    ws = project[1]
    if os.name == "nt":
        # The default node --test subprocess runner times out in AppContainer.
        # Run the original smoke test and any recovered tests in one process.
        ws.write_text("suite.cjs", """const fs = require('node:fs');
for (const file of fs.readdirSync('.').sort()) {
  if (file.endsWith('.test.js')) require('./' + file);
}
""")
        command = "node suite.cjs"
    for file, data in {**tests, path: before}.items():
        ws.write_text(file, data)
    async with configured(project, files, command=command) as first:
        await first.prompt(prompt)
        assert regression.active(first), "The original test was not learned"
        rule, _ = regression.active(first)[0]
        if name == "labels":
            assert len(rule.label) == 66
    missing = ws.root / rule.test
    missing.unlink()
    async with configured(project, {path: fault}, {path: control}, command=command) as later:
        result = await later.prompt(f"Refactor {path} for readability.")
        assert result.stop_reason == "end_turn"
        assert rule.test in later.backend.prompts[1]
        if name == "calendar":
            assert "fiscal_year_starts_april_1_midnight_utc" in later.backend.prompts[1]
            assert regression.active(later)[0][0] == rule
        assert not missing.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("baseline,repeat", [(1, "alternate"), (0, "different"), (0, "")])
async def test_alternate_label_requires_isolated_repeat(project, monkeypatch, baseline, repeat):
    from types import SimpleNamespace
    rule = regression.Regression("regression", "test.py", "original", "a"*64, "b"*64, 1)
    rules = [(rule, {})]
    saved = [("test.py", b"KAOS_EXPECT:original\nKAOS_EXPECT:alternate")]
    failure = SimpleNamespace(returncode=1, output="KAOS_EXPECT:alternate")
    assert regression._alternate_failure(rules, saved, failure) == ("test.py", "alternate", 2)
    assert regression._alternate_failure(rules, saved * 2, failure) is None
    for output in ("KAOS_EXPECT:other", "KAOS_EXPECT:alternate KAOS_EXPECT:extra", "KAOS_EXPECT:original"):
        assert regression._alternate_failure(rules, saved, SimpleNamespace(returncode=1, output=output)) is None
    runs = iter([SimpleNamespace(returncode=baseline, output=""),
                 SimpleNamespace(returncode=int(bool(repeat)), output="KAOS_EXPECT:" + repeat)])
    monkeypatch.setattr(regression, "_run", lambda *_args, **_kwargs: next(runs))
    async with configured(project) as s:
        assert await regression._confirm_alternate(s, "snapshot", COMMAND, rules, saved, failure) == rules


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["repair", "tamper", "loop", "limit", "deny", "green"])
async def test_stuck_native_edit(project, action, monkeypatch):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_harbor import ScriptedRouter, reply

    db, ws = project
    if ws.check_sandbox == "none":
        pytest.skip("requires an offline sandbox")

    def write(path, data):
        return reply(calls=[("write_file", {"path": path, "content": data})])

    ws.write_text("report.json", "[]")
    repeat = [reply(calls=[("read_file", {"path": "report.json"})]) for _ in range(4)]
    start = [write("test_report.py", TEST), write("report.json", GOOD if action == "green" else BAD)]
    repair = {"tamper": [write("test_report.py", ""), reply("done")],
              "loop": repeat}.get(action, [write("report.json", GOOD), reply("done")])
    router = ScriptedRouter(start + repeat + repair)
    backend = NativeBackend(router, max_iterations=6 if action == "limit" else 30)
    if action == "deny":
        async def refuse(*args):
            return False
        monkeypatch.setattr(regression, "_permit", refuse)
    async with Session(db, ws, backend, permissions=Permissions("auto"),
                       config={"harness": {"verify": COMMAND}}) as session:
        result = await session.prompt("Fix the total for visible rows in report.json")
        assert result.stop_reason == {"repair": "end_turn", "tamper": "check_failed"}.get(action, "tool_loop")
        if action in ("green", "deny", "limit"):
            assert len(router.seen) == 6
        else:
            assert len(router.seen) == 6 + len(repair)
            assert "only_visible_rows" in router.seen[6][-1]["content"]
            assert not any(m["role"] == "tool" for m in router.seen[6])
            assert sum(m["role"] == "tool" for m in backend.conversation) == result.tool_calls
            assert session.checked_correction == (action == "repair")


@pytest.mark.asyncio
async def test_stalled_edit_failing_existing_suite(project):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_harbor import ScriptedRouter, reply

    db, ws = project
    if ws.check_sandbox == "none":
        pytest.skip("requires an offline sandbox")
    ws.write_text("report.json", "[]")
    ws.write_text("test_report.py", TEST.replace("KAOS_EXPECT:only_visible_rows", "existing"))
    router = ScriptedRouter([
        reply(calls=[("write_file", {"path": "report.json", "content": BAD})]),
        *[reply(calls=[("read_file", {"path": "report.json"})]) for _ in range(4)],
        reply(calls=[("write_file", {"path": "report.json", "content": GOOD})]),
        reply("done")])
    async with Session(db, ws, NativeBackend(router), permissions=Permissions("auto"),
                       config={"harness": {"verify": COMMAND}}) as session:
        result = await session.prompt("Fix visible totals in report.json")
        assert result.stop_reason == "end_turn"
        assert '"suite": "failed"' in router.seen[5][-1]["content"]
        assert ws.read_text("report.json") == GOOD


def test_recurring_assertion_ignores_command_and_timing_but_requires_failure():
    from types import SimpleNamespace
    guard = regression.TestFeedback()

    def observe(kind, code, marker, elapsed):
        return guard.observe([SimpleNamespace(name=kind)], [
            {"content": f"KAOS_EXPECT:{marker}\nRan tests in {elapsed}s\n[exit code {code}]"}
        ])

    assert not observe("bash", 1, "36_hours", .03)
    assert not observe("bash", 0, "36_hours", .05)
    assert not observe("read_file", 1, "36_hours", .06)
    assert not observe("bash", 1, "another", .07)
    assert observe("bash", 1, "36_hours", .12)
    assert not observe("bash", 1, "36_hours", .13)


@pytest.mark.asyncio
async def test_learn_new_test_with_numeric_label(project):
    db, ws = project
    ws.write_text("report.json", BAD)
    fix = dict(FIX, **{"test_report.py": TEST.replace("only_visible_rows", "5_visible_total")})
    async with configured(project, fix) as session:
        await session.prompt("Fix the report")
        assert regression.active(session)[0][0].label == "5_visible_total"


def test_import_error_hint_is_bounded():
    from types import SimpleNamespace
    guard = regression.TestFeedback()
    calls = [SimpleNamespace(name="bash")]
    results = [{"content": "ImportError: cannot import name 'new'\n[exit code 1]"}]
    assert "original entry point" in guard.observe(calls, results)
    assert not guard.observe(calls, results)


def test_success_hint_requires_a_prior_problem_and_the_project_command():
    from types import SimpleNamespace
    guard = regression.TestFeedback("node --test")

    def observe(cmd, result):
        return guard.observe([SimpleNamespace(name="bash", input={"command": cmd})],
                             [{"content": result}])

    assert not observe("node --test", "# fail 0")
    assert observe("node --test", "ImportError: cannot import name 'foo'\n[exit code 1]")
    assert not observe("echo OK", "OK")
    assert not observe("node --test", "# fail 0\n[exit code 2]")
    assert "finish" in observe("node --test", "# fail 0")
    assert not observe("node --test", "# fail 0")


@pytest.mark.asyncio
@pytest.mark.parametrize("correct", [True, False])
async def test_native_agent_cannot_override_a_failing_suite_by_saying_done(project, correct):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_harbor import ScriptedRouter, reply

    db, ws = project
    if ws.check_sandbox == "none":
        pytest.skip("requires an offline sandbox")
    ws.write_text("test_report.py", TEST)
    ws.write_text("report.json", "[]")
    router = ScriptedRouter([
        reply(calls=[("write_file", {"path": "report.json", "content": BAD})]),
        reply(calls=[("bash", {"command": COMMAND})]),
        reply(calls=[("bash", {"command": COMMAND})]),
        reply(calls=[("write_file", {"path": "report.json", "content": GOOD if correct else BAD})]),
        reply("done"), reply("done")])
    async with Session(db, ws, NativeBackend(router), permissions=Permissions("auto"),
                       config={"harness": {"verify": COMMAND}}) as session:
        result = await session.prompt("Fix the report for visible totals")
        assert result.stop_reason == ("end_turn" if correct else "check_failed")
        if not correct:
            assert session.outcome == "fail"


# A zero exit status can come from a missing fixture, not a passing assertion.
CONDITIONAL = TEST.replace("        data =", """        if Path('offline').exists():
            self.skipTest('fixture unavailable')
        data =""")


@pytest.mark.asyncio
async def test_all_skipped_cannot_prove_a_correction(project):
    project[1].write_text("report.json", BAD)
    async with configured(project, {**FIX, "offline": "1", "test_report.py": CONDITIONAL}) as s:
        await s.prompt("Fix hidden totals.")
        assert not regression.active(s)
        assert not s.checked_correction


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [False, True])
async def test_no_repair_prompt_or_receipt_when_all_regressions_skipped(project, missing):
    _, ws = project
    ws.write_text("report.json", BAD)
    async with configured(project, {**FIX, "test_report.py": CONDITIONAL}) as s:
        await s.prompt("Fix hidden totals.")
        assert regression.active(s)
    if missing:
        (ws.root / "test_report.py").unlink()
    async with configured(project, {"offline": "1", "report.json": BAD}) as s:
        result = await s.prompt("Change the export.")
        assert result.stop_reason == "check_failed"
        assert len(s.backend.prompts) == 1
        assert "only_visible_rows" not in s.backend.prompts[0]
        assert not s._replay_receipt
        assert not s.verify(COMMAND)
        assert not checks.timeline(s.afs, s.scope)[0]["recent"]


@pytest.mark.asyncio
async def test_receipt_for_recovered_test_survives_empty_live_branch(project, monkeypatch):
    _, ws = project
    ws.write_text("report.json", BAD)
    async with configured(project, FIX) as s:
        await s.prompt("Fix hidden totals.")
    (ws.root / "test_report.py").unlink()
    async with configured(project, {"report.json": GOOD + "\n"}) as s:
        assert (await s.prompt("Format the export.")).stop_reason == "end_turn"
        # Some runners exit zero when no tests are present in the live tree.
        from kaos.harness.workspace import CommandResult
        report = checks.scan(s, [])
        regression.verify(s, COMMAND, CommandResult(0, "Ran 0 tests in 0.00s"), report)
        assert report["recovered"] == ["test_report.py"] and not report["problems"]
        assert not (ws.root / "test_report.py").exists()
        # Python 3.12 returns 5 for empty discovery. Exercise both runner policies.
        for code in (5, 0):
            monkeypatch.setattr(ws, "run", lambda *a, **kw: CommandResult(code, "Ran 0 tests in 0.00s"))
            assert s.verify(COMMAND) is (code == 0)
        assert not s.verify(COMMAND + " -v")
        ws.write_text("report.json", BAD)
        assert not s.verify(COMMAND)


@pytest.mark.asyncio
@pytest.mark.parametrize("repeat,permitted", [
    ("KAOS_EXPECT:second KAOS_EXPECT:first", True),
    ("KAOS_EXPECT:first", False),
    ("KAOS_EXPECT:first KAOS_EXPECT:second KAOS_EXPECT:unknown", False),
    ("", False),
])
async def test_recovered_multiple_assertions_require_same_complete_set(project, monkeypatch, repeat, permitted):
    from kaos.harness.workspace import CommandResult
    rule = regression.Regression("regression", "test.py", "original", "a"*64, "b"*64, 1)
    rules = [(rule, {})]
    data = b"KAOS_EXPECT:original\nKAOS_EXPECT:first\nKAOS_EXPECT:second"
    saved = [("test.py", data)]
    failure = CommandResult(1, "KAOS_EXPECT:first KAOS_EXPECT:second")
    runs = iter([CommandResult(0, "1 passed"), CommandResult(int(bool(repeat)), repeat)])
    monkeypatch.setattr(regression, "_run", lambda *_args, **_kwargs: next(runs))
    async with configured(project) as s:
        confirmed = await regression._confirm_alternate(s, "s", COMMAND, rules, saved, failure)
    assert confirmed[0][0].label == ("first" if permitted else "original")
    assert rules[0][0] == rule
    assert regression._alternate_failure(rules, [("test.py", data + b"\nKAOS_EXPECT:first")], failure) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("learning", [True, False])
async def test_verify_needs_nonempty_evidence_even_without_checks(project, monkeypatch, learning):
    from kaos.harness.workspace import CommandResult
    async with Session(*project, Editor(), learning=learning) as s:
        for output in ("Ran 0 tests in 0.001s\nOK", "3 skipped in 0.2s"):
            monkeypatch.setattr(s.workspace, "run", lambda *a, **kw: CommandResult(0, output))
            assert not s.verify(COMMAND)
            assert s.outcome == "fail" and "no tests" in s.last_verify_output.lower()
        for output in ("", "1 passed, 1 skipped in 0.2s"):
            monkeypatch.setattr(s.workspace, "run", lambda *a, **kw: CommandResult(0, output))
            assert s.verify(COMMAND)


@pytest.mark.asyncio
async def test_failed_discovery_neither_penalizes_memory_nor_calls_a_reviewer(project, monkeypatch):
    from kaos.harness import autopilot, learning, plasticity
    from kaos.harness.workspace import CommandResult

    async with Session(*project, Editor({})) as s:
        await s.prompt("Check the report")
        s.applied_entries = ["test-memory"]
        monkeypatch.setattr(s.bank, "record_use", lambda *args: pytest.fail("counted missing tests"))
        monkeypatch.setattr(plasticity, "record_session_outcome", lambda *args: pytest.fail("scored a skill"))
        monkeypatch.setattr(learning, "reflect", lambda *a, **kw: pytest.fail("called the reviewer"))
        monkeypatch.setattr(s.workspace, "run", lambda *a, **kw: CommandResult(0, "2 skipped in 0.03s"))
        assert not s.verify(COMMAND)
        assert s.outcome == "fail" and s.outcome_source == "empty_suite"
        assert not (await autopilot.wrap_up(s, mode="auto"))["cards"]
    db = project[0]
    curve = learning.improvement_curve(db, s.scope)
    assert curve["sessions"][0]["outcome"] is None
    assert curve["sessions"][0]["outcome_source"] == "empty_suite"
    rates = plasticity.lesson_pass_rates(db.conn, s.scope, "test-memory")
    assert rates == {"with": (None, 0), "without": (None, 0)}


@pytest.mark.asyncio
@pytest.mark.parametrize("after_repair", [False, True])
async def test_stalled_edit_without_verification_evidence(project, monkeypatch, after_repair):
    from kaos.harness.workspace import CommandResult
    ws = project[1]
    ws.write_text("report.json", "[]")
    empty = CommandResult(0, "1 skipped in 0.02s") if after_repair else CommandResult(5, "Ran 0 tests")
    outcomes = [CommandResult(1, "AssertionError"), empty] if after_repair else [empty]
    monkeypatch.setattr(regression, "_run", lambda *args, **kwargs: outcomes.pop(0))
    calls = []

    async def repair(prompt):
        calls.append(prompt)
        ws.write_text("report.json", GOOD)
        return "end_turn"

    async with configured(project) as s:
        monkeypatch.setattr(s.backend, "retry_loop", repair, raising=False)
        ws.write_text("report.json", BAD)
        assert await regression.retry_loop(s, s.start_snapshot, COMMAND) == "check_failed"
        assert s.outcome == "fail" and s.outcome_source == "empty_suite"
        assert len(calls) == int(after_repair) and not outcomes


@pytest.mark.asyncio
async def test_chat_identifies_secondary_assertion_among_recovered_files(project):
    ws = project[1]
    ws.write_text("report.json", BAD)
    ws.write_text("other.json", BAD)
    detail = TEST + """        self.assertEqual(len(data), 2, 'KAOS_EXPECT:retain_hidden_rows')
"""
    async with configured(project, {**FIX, "test_report.py": detail}) as s:
        await s.prompt("Fix the report. Only count visible rows and retain all rows.")
    other = TEST.replace("report.json", "other.json").replace("only_visible_rows", "other_visible_rows")
    async with configured(project, {"other.json": GOOD, "test_other.py": other}) as s:
        await s.prompt("Fix the other report. Only count visible rows.")
        original = regression.active(s)
        assert len(original) == 2
    for rule, _ in original:
        (ws.root / rule.test).unlink()
    async with configured(project, {"report.json": '[{"amount":5,"visible":true}]'},
                          {"report.json": GOOD}) as s:
        result = await s.prompt("Refactor the report.")
        assert result.stop_reason == "end_turn"
        assert "retain_hidden_rows" not in s.backend.prompts[0]
        assert "Retain hidden rows" in s.backend.prompts[1]
        assert "test_other.py" not in s.backend.prompts[1]
        assert {r for r, _ in original} == {r for r, _ in regression.active(s)}
        assert not any((ws.root / rule.test).exists() for rule, _ in original)


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", [
    "known", "collision", "split", "unknown", "timeout", "empty", "denied",
    "broken_control", "skipped_control", "interrupted", "drift", "confirmed",
])
async def test_multi_file_replay_requires_unique_stable_failure(project, monkeypatch, scenario):
    from kaos.harness.workspace import CommandResult
    from types import SimpleNamespace

    def rule(path, label):
        return regression.Regression("regression", path, label, "a"*64, "b"*64, 1)

    left = rule("test_left.py", "left")
    right = rule("test_right.py", "right")
    rules = [(left, {}), (right, {})]
    saved = [(left.test, b"KAOS_EXPECT:left\nKAOS_EXPECT:boundary"),
             (right.test, b"KAOS_EXPECT:right\nKAOS_EXPECT:separate")]
    if scenario == "collision":
        saved[1] = (right.test, saved[1][1] + b"\nKAOS_EXPECT:boundary")
    output = "KAOS_EXPECT:boundary" + {
        "known": " KAOS_EXPECT:right", "split": " KAOS_EXPECT:separate",
        "unknown": " KAOS_EXPECT:unknown", "empty": "\nRan 0 tests in 0.0s",
    }.get(scenario, "")
    failure = CommandResult(124 if scenario == "timeout" else 1, output)
    calls = []

    def runner(*args, recovered):
        calls.append(recovered)
        if len(calls) == 1:
            assert recovered == [saved[1]]
            if scenario == "skipped_control":
                return CommandResult(0, "3 skipped in 0.2s")
            return CommandResult(int(scenario == "broken_control"), "control")
        assert recovered == saved
        return CommandResult(1, "KAOS_EXPECT:separate") if scenario == "drift" else failure

    async def permit(*args):
        return scenario != "denied"

    def checkpoint():
        if calls and scenario == "interrupted":
            raise InterruptedError

    monkeypatch.setattr(regression, "_run", runner)
    monkeypatch.setattr(regression, "_permit", permit)
    attempt = regression._confirm_alternate(
        SimpleNamespace(workspace=project[1]), "snapshot", COMMAND, rules, saved, failure, checkpoint=checkpoint)
    if scenario == "interrupted":
        with pytest.raises(InterruptedError):
            await attempt
        assert len(calls) == 1
        return
    confirmed = await attempt
    assert len(calls) == {"broken_control": 1, "skipped_control": 1, "drift": 2, "confirmed": 2}.get(scenario, 0)
    assert confirmed[0][0].label == ("boundary" if scenario == "confirmed" else "left")
    assert confirmed[1][0] == right
    assert left.label == "left"
