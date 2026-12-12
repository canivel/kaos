"""End-to-end learning, enforcement and counterexamples, with no live model."""
import ast
import sys

import pytest

from kaos import Kaos
from kaos.harness import checks, learning
from kaos.harness.session import Session
from kaos.harness.workspace import Workspace


class Edits:
    name = "fixture"

    def __init__(self, *edits):
        self.edits = list(edits)
        self.prompts = []

    def resume_token(self):
        return None

    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        self.prompts.append(text)
        path, source = self.edits.pop(0)
        self.session.workspace.write_text(path, source)
        return "end_turn"

    async def close(self):
        pass


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "repo"
    (root / "web").mkdir(parents=True)
    (root / "web/a.py").write_text("import sqlite3\n")
    db = Kaos(str(tmp_path / "db"))
    yield db, Workspace(root, sandbox="none")
    db.close()


async def correct(project, mode="auto", text="Never import sqlite3 here.", new="import accounts"):
    s = Session(*project, Edits(("web/a.py", new)), config={"harness": {"learning": mode}})
    await s.start()
    await s.prompt(text)
    return s


@pytest.mark.asyncio
async def test_correct_then_repair_a_different_file(project):
    first = await correct(project)
    assert first.checked_correction
    assert await learning.reflect(first, auto_accept=True) == []
    assert len(first.backend.prompts) == 1
    assert learning.build_preface(first.bank, first.scope, "sqlite3", select=True) == ("", [])
    assert not first.bank.render(first.scope, "sqlite3")
    rule, entry = next(checks.entries(first.bank, first.scope))
    assert first.bank.trace(entry["entry_id"])["events"][0]["payload"]["line"] == 1
    assert not list(checks.entries(first.bank, "different project"))
    await first.close()
    backend = Edits(("web/sub/b.py", "from sqlite3 import connect as db"),
                    ("web/sub/b.py", "from accounts import names"))
    events = []
    async with Session(*project, backend, on_event=events.append) as second:
        result = await second.prompt("Port the old export.")
        assert result.stop_reason == "end_turn"
        assert second.turns == 1
        assert "sqlite3" not in backend.prompts[0]
        assert "web/sub/b.py:1" in backend.prompts[1]
        assert [bool(e.data["problems"]) for e in events if e.type == "project_check"] == [True, False]
        assert second.undo()
        assert not (second.workspace.root / "web/sub/b.py").exists()


@pytest.mark.asyncio
async def test_unresolved_fails_even_with_green_suite(project):
    first = await correct(project)
    await first.close()
    bad = ("web/b.py", "import sqlite3 as db")
    async with Session(*project, Edits(bad, bad)) as s:
        result = await s.prompt("Port the old export.")
        assert result.stop_reason == "check_failed"
        assert len(s.backend.prompts) == 2
        assert not s.verify(f'"{sys.executable}" -c pass')
        assert "web/b.py:1" in s.last_verify_output
        assert s.outcome == "fail"


@pytest.mark.asyncio
async def test_review_and_disable(project):
    s = await correct(project, "review")
    path = "web/b.py"
    s.workspace.write_text(path, "import sqlite3")
    _, entry = next(checks.entries(s.bank, s.scope, "pending"))
    assert not checks.scan(s, [path])["checked"]
    s.bank.set_status(s.scope, entry["entry_id"], "active")
    assert checks.scan(s, [path])["problems"]
    s.bank.set_status(s.scope, entry["entry_id"], "rejected")
    assert not checks.scan(s, [path])["checked"]
    await s.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,text,new", [
    ("off", "Never import sqlite3", "import accounts"),
    ("auto", "Fix the list.", "import accounts"),
    ("auto", "Never import sqlite3", "from sqlite3 import connect"),
    ("auto", "Never import sqlite3", "import ("),
    ("auto", "Never import os", "import accounts"),
])
async def test_no_unproven_rule(project, mode, text, new):
    s = await correct(project, mode, text, new)
    assert not list(checks.entries(s.bank, s.scope, None))
    await s.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("text,before,after,regression", [
    ("Always pass timeout to requests.get", "requests.get(url)", "requests.get(url, timeout=5)",
     "from requests import get as fetch\nfetch(url)"),
    ("Don't call datetime.utcnow()", "datetime.utcnow()", "clock.now()", "datetime.utcnow()"),
])
async def test_other_corrections(project, text, before, after, regression):
    project[1].write_text("web/a.py", before)
    s = await correct(project, text=text, new=after)
    s.workspace.write_text("web/b.py", regression)
    assert checks.scan(s, ["web/b.py"])["problems"]
    await s.close()


def test_structural_match():
    rule = checks.Rule("web", "import", "sqlite3")
    assert not rule.applies("website/new.py")
    assert not list(rule.violations(ast.parse('# import sqlite3\n"import sqlite3"\nimport sqlite30')))
    assert list(rule.violations(ast.parse("import os, sqlite3.dbapi2 as db"))) == [1]


@pytest.mark.asyncio
async def test_replacement_must_be_observed_and_activity_records_a_recurrence(project):
    project[1].write_text("web/a.py", "db.execute('query')")
    text = "Use accounts.active_names instead of db.execute."
    unrelated = await correct(project, text=text, new="other()")
    assert not unrelated.checked_correction
    await unrelated.close()
    project[1].write_text("web/a.py", "db.execute('query')")
    first = await correct(project, text=text,
                          new="from accounts import active_names as names\nnames(db)")
    assert first.checked_correction
    await first.close()
    backend = Edits(("web/export.py", "db.execute(query)"),
                    ("web/export.py", "accounts.active_names(db)"))
    async with Session(*project, backend) as s:
        await s.prompt("Add an export")
        assert "accounts.active_names" not in backend.prompts[0]
        assert "accounts.active_names" in backend.prompts[1]
        history = checks.timeline(s.afs, s.scope)
        assert history[0]["recent"][0]["fixed"]
        assert history[0]["recent"][0]["file"] == "web/export.py"
        assert not await learning.reflect(s)


@pytest.mark.asyncio
async def test_bad_input_cannot_pass_and_deleted_file_is_skipped(project):
    s = await correct(project)
    path = "web/b.py"
    s.workspace.write_text(path, "if")
    assert checks.scan(s, [path])["problems"]
    (s.workspace.root / path).unlink()
    assert not checks.scan(s, [path])["problems"]
    await s.close()


def test_not_from_sample_code_or_invalid_rule(project):
    from kaos.harness.bank import MemoryBank
    assert not list(checks.candidates("Show an example. ```Never import os```"))
    bank = MemoryBank(project[0]._get_conn)
    assert not bank.add("x", "record", '{"kind":"shell"}', kind="check").accepted
