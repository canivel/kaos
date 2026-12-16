"""Checks are judged by the edits they cause, not by unrelated session outcomes."""
import json
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.harness import autopilot, check_credit, checks, plasticity, regression
from kaos.harness.bank import MemoryBank
from kaos.harness.session import Permissions, Session
from kaos.harness.workspace import Workspace
from tests.test_regression_checks import COMMAND, Editor


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "app"
    root.mkdir()
    db = Kaos(str(tmp_path / "k.db"))
    with Workspace(root) as ws:
        yield db, ws
    db.close()


def add_check(bank, scope, target="jpeg"):
    return bank.add(scope, "record", json.dumps(dict(kind="literal", directory=".",
                    suffix=".txt", target=target, replacement="avif"), sort_keys=True),
                    subject="codec.txt", kind="check").entry_id


def evaluate(bank, scope, eid, sid, before=True, after=False):
    return bank.apply(scope, dict(operation="EVALUATE", target=eid, before_pass=before,
                                  after_pass=after), sid)


def session(db, scope):
    sid = db.spawn("measurement")
    db.conn.execute("INSERT INTO harness_sessions (session_id,scope,backend) VALUES (?,?,?)",
                    (sid, scope, "scripted"))
    db.conn.commit()
    return sid


def test_negative_evidence_review_restoration_and_bank_replay(project):
    db, ws = project
    bank, scope = MemoryBank(db._get_conn), ws.scope
    eid = add_check(bank, scope)
    assert not evaluate(bank, scope, eid, "missing").accepted
    assert not evaluate(bank, scope, eid, session(db, "another")).accepted
    for _ in range(2):
        sid = session(db, scope)
        assert evaluate(bank, scope, eid, sid).accepted
        assert not evaluate(bank, scope, eid, sid).accepted
    assert not autopilot.cycle(db, scope)["retired"]
    evaluate(bank, scope, eid, session(db, scope))
    assert not autopilot.cycle(db, scope, "off")["review"]
    decision = autopilot.cycle(db, scope, "review")
    assert not decision["retired"] and decision["review"][0]["kind"] == "check"
    assert bank.get(eid)["status"] == "active"
    assert bank.replay(scope)[0]["credit"] == -1
    assert not bank.replay(scope, without_entry=eid)
    assert autopilot.cycle(db, scope)["retired"][0]["entry_id"] == eid
    assert not list(checks.entries(bank, scope))
    assert not autopilot.cycle(db, scope)["retired"]
    row = checks.timeline(db, scope)[0]
    assert row["retired"] and row["worse"] == 3 and row["reason"]
    assert bank.set_status(scope, eid, "active").accepted
    assert not autopilot.cycle(db, scope)["retired"]
    assert bank.replay(scope)[0]["credit_n"] == bank.get(eid)["credit_n"] == 0
    assert len([op for op in bank.trace(eid)["ops"]
                if op["operation"] == "EVALUATE" and op["accepted"]]) == 3


def test_checks_rank_without_entering_context_or_decaying_from_disuse(project):
    db, ws = project
    bank, scope = MemoryBank(db._get_conn), ws.scope
    useful, quiet, mixed = (add_check(bank, scope, s) for s in ["jpeg", "png", "gif"])
    evaluate(bank, scope, useful, session(db, scope), False, True)
    for delta in [-1, -1, 0, -1]:
        evaluate(bank, scope, mixed, session(db, scope), True, delta == 0)
    assert not plasticity.dream_proposals(db, scope, run_cycle=False)["review"]
    assert [e["entry_id"] for _, e in checks.entries(bank, scope)] == [useful, quiet, mixed]
    assert not bank.render(scope, "jpeg")
    assert bank.get(quiet)["credit"] is None
    assert not bank.apply(scope, dict(operation="EVALUATE", target=quiet,
                                      before_pass=1, after_pass=False), session(db, scope)).accepted


@pytest.mark.parametrize("codes, expected", [
    ([1, 0, 0, 1], (False, True)), ([0, 1, 1, 0], (True, False)),
    ([0, 0, 0, 0], (True, True)), ([0, 1, 0, 1], None),
    ([1, 1], None), ([0, 124], None), ([127], None), ([0, 2], None)])
def test_only_repeated_results_count(monkeypatch, codes, expected):
    results = iter(codes)
    monkeypatch.setattr(regression, "_run", lambda *a, **k: SimpleNamespace(
        returncode=next(results), output="AssertionError"))
    assert check_credit.compare(None, "a", "b", "test") == expected


@pytest.mark.asyncio
async def test_real_rule_becomes_obsolete_after_the_project_changes(project):
    db, ws = project
    if ws.check_sandbox == "none":
        pytest.skip("requires offline sandbox")
    ws.write_text("test_viewer.py", """import unittest
from pathlib import Path
class Viewer(unittest.TestCase):
    def test_supported_format(self):
        self.assertEqual(Path('codec.txt').read_text().split()[0], Path('supported').read_text())
""")
    ws.write_text("supported", "avif")
    ws.write_text("codec.txt", "jpeg")
    async with Session(db, ws, Editor({"codec.txt": "avif"})) as s:
        await s.prompt("Replace `jpeg` with `avif`.")
        rule, item = next(checks.entries(s.bank, s.scope))
        assert rule.kind == "literal"
    config = {"harness": {"verify": COMMAND, "auto": {"credit_per_day": 8}}}
    for i in range(4):
        if i == 1:
            ws.write_text("supported", "jpeg")
        editor = Editor({"codec.txt": f"jpeg {i}"}, {"codec.txt": f"avif {i}"})
        async with Session(db, ws, editor, config=config, permissions=Permissions("auto")) as later:
            r = await later.prompt("Integrate a camera viewer.")
            assert len(editor.prompts) == 2
            assert r.stop_reason == ("check_failed" if i else "end_turn")
        row = checks.timeline(db, ws.scope)[0]
        assert (row["improved"], row["worse"]) == (1, i)
        assert bool(autopilot.cycle(db, ws.scope)["retired"]) == (i == 3)
    assert autopilot._credit_runs_today(db) == 4
    async with Session(db, ws, Editor({"codec.txt": "jpeg final"}), config=config) as last:
        assert (await last.prompt("Connect a new camera.")).stop_reason == "end_turn"
        assert len(last.backend.prompts) == 1 and last.bank.get(item["entry_id"])["status"] == "rejected"


@pytest.mark.asyncio
async def test_no_automatic_replay_without_budget_or_unique_cause(project, monkeypatch):
    db, ws = project
    async with Session(db, ws, Editor({}), config={"harness": {"auto": {"credit_per_day": 0}}}) as s:
        eid = add_check(s.bank, s.scope)
        report = dict(hits=[{"entry_id": eid}], problems=["issue"])
        assert check_credit.candidate(s, report, COMMAND) is None
        s.config = {"harness": {"auto": {"credit_per_day": 5}}}
        report["hits"].append({"entry_id": add_check(s.bank, s.scope, "png")})
        report["problems"].append("second")
        assert check_credit.candidate(s, report, COMMAND) is None


@pytest.mark.asyncio
async def test_independent_regression_holdout(project):
    from tests.test_regression_checks import BAD, FIX, GOOD, TEST, configured
    db, ws = project
    ws.write_text("report.json", BAD)
    async with configured(project, FIX) as first:
        await first.prompt("Fix the report. Hidden rows should be excluded.")
        assert first.checked_correction
    ws.write_text("test_contract.py", TEST.replace("5, 'KAOS_EXPECT:only_visible_rows'", "14"))
    async with configured(project, {"report.json": BAD}, {"report.json": GOOD}) as s:
        result = await s.prompt("Rebuild the report.")
        assert result.stop_reason == "check_failed"
        row = checks.timeline(db, ws.scope)[0]
        assert row["worse"] == 1 and row["recent"][0]["impact"] == -1
        assert (ws.root / "test_report.py").read_text() == TEST


@pytest.mark.parametrize("output", ["Ran 0 tests in 0.01s", "# tests 0", "no tests ran"])
def test_empty_suites_are_not_evidence(output):
    assert check_credit._score(SimpleNamespace(returncode=0, output=output)) is None
    assert check_credit._score(SimpleNamespace(returncode=1, output="not ok 1 - missing module")) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("skip", ["permission", "unrelated", "test"])
async def test_skipped_comparison_does_not_spend_budget_or_change_rank(project, monkeypatch, skip):
    db, ws = project
    perms = Permissions("auto")
    repair = {"codec.txt": "avif"}
    if skip == "permission":
        perms.extra_deny = ["bash:*"]
    else:
        repair["test_viewer.py" if skip == "test" else "notes.md"] = "updated"
    monkeypatch.setattr(check_credit, "compare", lambda *args: pytest.fail("unexpected replay"))
    editor = Editor({"codec.txt": "jpeg"}, repair)
    async with Session(db, ws, editor, permissions=perms, config={"harness": {"verify": COMMAND}}) as s:
        eid = add_check(s.bank, ws.scope)
        assert (await s.prompt("Integrate a new camera.")).stop_reason == "end_turn"
        assert len(editor.prompts) == 2
        assert s.bank.get(eid)["credit_n"] == autopilot._credit_runs_today(db) == 0


@pytest.mark.asyncio
async def test_retire_obsolete_recovered_check_after_three_independent_losses(project):
    """A new contract on an older branch must be able to overrule a stale snapshot."""
    from tests.test_regression_checks import BAD, FIX, GOOD, TEST, configured
    db, ws = project
    ws.write_text("report.json", BAD)
    async with configured(project, FIX) as first:
        await first.prompt("Fix the report.")
        _, entry = regression.active(first)[0]
    (ws.root / "test_report.py").unlink()
    ws.write_text("test_contract.py", TEST.replace("5, 'KAOS_EXPECT:only_visible_rows'", "14"))
    for count in range(1, 4):
        async with configured(project, {"report.json": BAD}, {"report.json": GOOD}) as s:
            s.config["harness"]["auto"] = {"credit_per_day": 3}
            assert (await s.prompt("Rebuild the report.")).stop_reason == "check_failed"
            row = checks.timeline(db, ws.scope)[0]
            assert row["worse"] == count
            assert row["recent"][0]["impact"] == -1
        if count < 3:
            assert not autopilot.cycle(db, ws.scope)["retired"]
    autopilot.cycle(db, ws.scope)
    assert checks.timeline(db, ws.scope)[0]["retired"]
    async with configured(project, {"report.json": BAD}) as s:
        assert (await s.prompt("Rebuild the report.")).stop_reason == "end_turn"
        assert len(s.backend.prompts) == 1 and not regression.active(s)
        assert s.verify(COMMAND)
        assert s.bank.set_status(ws.scope, entry["entry_id"], "active").accepted
        report = checks.scan(s, ["report.json"])
        await regression.replay(s, ["report.json"], report)
        assert report["recovered"] == ["test_report.py"] and report["hits"]
        assert not (ws.root / "test_report.py").exists()


@pytest.mark.parametrize("output", [
    "1 skipped in 0.04s",
    "=== 2 skipped, 1 xfailed, 1 warning in 0.06s ===",
    "\033[33m2 skipped\033[0m in 0.01s\r\n",
    "Ran 1 test in 0.001s\n\nOK (skipped=1)",
    "Ran 12 tests in 0.001s\r\n\r\nOK (skipped=12)\r\n",
    "# tests 2\n# pass 0\n# fail 0\n# skipped 2",
    "ℹ tests 2\nℹ pass 0\nℹ skipped 2",
    "Tests:  1 skipped, 1 todo, 2 total",
])
def test_no_credit_for_all_skipped_success(monkeypatch, output):
    skip = SimpleNamespace(output=output, returncode=0)
    failure = SimpleNamespace(output="AssertionError", returncode=1)
    assert check_credit._score(skip) is None
    for first, second in ((skip, failure), (failure, skip)):
        results = iter([first, second, second, first])
        monkeypatch.setattr(regression, "_run", lambda *a, **k: next(results))
        assert check_credit.compare(None, "before", "after", "test") is None


@pytest.mark.parametrize("output", [
    "2 passed, 1 skipped in 0.02s",
    "=== 1 skipped, 2 passed in 0.001s ===",
    "Ran 12 tests in 0.004s\n\nOK (skipped=1)",
    "# pass 10\n# skipped 1",
    "Tests: 1 skipped, 1 passed, 2 total",
    "Custom assertion completed.",
])
def test_partial_skips_do_not_erase_success(output):
    assert check_credit._score(SimpleNamespace(output=output, returncode=0)) is True


def test_zero_passes_with_real_assertion_failure():
    result = SimpleNamespace(output="ERR_ASSERTION\n# pass 0\n# fail 1", returncode=1)
    assert check_credit._score(result) is False


def test_a_quoted_error_in_a_pass_is_not_an_empty_suite():
    result = SimpleNamespace(returncode=0, output="Checking error message 'No tests found'\n# pass 1")
    assert check_credit._score(result) is True
