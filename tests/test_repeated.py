import ast
import sys

import pytest

from kaos.harness import checks, repeated
from kaos.harness.factory import Factory
from tests.test_factory import Editor, VERIFY
from tests.test_factory38 import project, sandbox  # noqa: F401

OLD = "return client.unsafeSave(photo)"
NEW = "return client.saveOnce(photo)"


@pytest.mark.parametrize("extension", ["ts", "rs", "kt", "swift", "go", "js", "py", "cs"])
def test_replacement(extension):
    file = "api/upload." + extension
    rule = repeated.replacement(file, OLD, NEW)
    parse = ast.parse if extension == "py" else str
    assert rule.applies(file)
    assert list(rule.violations(parse(OLD))) == [1]
    assert not list(rule.violations(parse(NEW)))
    assert not rule.applies("unrelated." + extension)
    for a, b in [
        (OLD, NEW + "+1"),
        ("// " + OLD, "// " + NEW),
        ('"' + OLD + '"', '"' + NEW + '"'),
        (OLD + "\n" + OLD, NEW + "\n" + NEW),
    ]:
        assert repeated.replacement(file, a, b) is None


def test_python_call_migration_ignores_examples_and_resolves_aliases():
    for template in [
        '"""\n{}\n"""',
        "def broken(:\n    {}",
        "from client import unsafeSave as save\nsave(photo)\n{}",
    ]:
        assert repeated.replacement("photo.py", template.format(OLD), template.format(NEW)) is None
    rule = repeated.replacement("photo.py", OLD, NEW)
    sample = ast.parse(
        "from client import unsafeSave as save\n"
        'message = "client.unsafeSave(photo)"\n'
        "# client.unsafeSave(photo)\n"
        "otherclient.unsafeSave(photo)\n"
        "save(photo)\n"
        "client.unsafeSave (photo)\n"
    )
    assert list(rule.violations(sample)) == [5, 6]


@sandbox
@pytest.mark.parametrize("extension", ["js", "py"])
async def test_infer_and_review_after_two_accepted_builds(project, extension):  # noqa: F811
    root, db = project
    files = ["photo." + extension, "album." + extension]
    for name in files:
        (root / name).write_text(OLD)
    service = Factory(db, lambda _: Editor({name: NEW}, {}))
    history = []
    for name in files:
        command = f'''"{sys.executable}" -c "assert 'saveOnce' in open('{name}').read()"'''
        run = service.start(
            str(root),
            "Fix duplicate uploads",
            [dict(model="a", task="Fix " + name)],
            VERIFY,
            "auto",
            acceptance=command,
        )
        await service.wait(run["id"])
        assert run["state"] == "review", run["error"]
        assert not checks.timeline(db, run["scope"])
        await service.apply(run["id"], "auto")
        history.append(run["id"])
        assert run["state"] == "applied" and not run["error"]
        assert not list(checks.entries(service.bank, run["scope"]))
    (result,) = checks.timeline(db, run["scope"])
    assert result["status"] == "pending" and result["observations"] == history
    assert service.bank.set_status(run["scope"], result["entry_id"], "active").accepted
    ((rule, _),) = checks.entries(service.bank, run["scope"])
    assert list(rule.violations(ast.parse(OLD) if extension == "py" else OLD)) == [1]


def test_false_alarm_keeps_evidence_separate(project):  # noqa: F811
    from tests.test_check_credit import session, add_check, evaluate
    from kaos.harness.workspace import scope_key

    root, db = project
    scope = scope_key(root)
    service = Factory(db, None)
    entry = add_check(service.bank, scope)
    sid = session(db, scope)
    assert evaluate(service.bank, scope, entry, sid, before=False, after=True).accepted
    event = db.events.log(
        sid,
        "project_check",
        dict(recurrences=[dict(entry_id=entry, path="main.txt", line=7, fixed=True)]),
    )
    db.conn.commit()
    with pytest.raises(ValueError):
        checks.false_alarm(db, scope, entry, event - 1)
    checks.false_alarm(db, scope, entry, event)
    (result,) = checks.timeline(db, scope)
    assert result["status"] == "pending" and result["false_alarms"] == 1
    assert result["pairs"] == result["improved"] == 1
    assert service.bank.set_status(scope, entry, "active").accepted
    with pytest.raises(ValueError, match="already"):
        checks.false_alarm(db, scope, entry, event)


@pytest.mark.parametrize("suffix", sorted(repeated.call_sites.SUFFIXES))
def test_qualified_calls_are_code_not_substrings(suffix):
    from kaos.harness.shared import _check_text

    path = "imports/source" + suffix
    rule = repeated.replacement(path, OLD, NEW)
    assert rule.kind == "qualified"
    assert checks.decode(_check_text(checks.canonical(rule))) == rule
    comment = "#" if suffix == ".rb" else "//"
    clean = [
        comment + " " + OLD,
        '"client.unsafeSave(photo)"',
        "otherclient.unsafeSave(photo)",
        "account.client.unsafeSave(photo)",
        NEW,
    ]
    sample = "\n".join(clean + ["client.unsafeSave (photo)", OLD])
    assert rule.violations(sample) == [6, 7]
    assert not rule.violations(comment + " " + OLD)
    assert not rule.violations("account.\n  client.unsafeSave(photo)")
    assert rule.violations("\nclient.\n  unsafeSave(photo)") == [2]
    if suffix != ".rb":
        assert not rule.violations("/*\n" + OLD + "\n*/")
        assert repeated.replacement(path, "/*\n" + OLD + "\n*/", "/*\n" + NEW + "\n*/") is None


def test_qualified_matcher_keeps_literal_rules_and_conflicts():
    call = repeated.replacement("api/file.ts", OLD, NEW)
    literal = checks.Literal("literal", ".", ".ts", call.replacement, call.target)
    assert literal.violations("// " + NEW) == [1]
    assert checks.ConflictIndex([(literal, {"entry_id": "other"})]).find(call) == ["other"]
    for invalid in [(".txt", call.target), (".ts", "client."), (".ts", "return client.old(")]:
        with pytest.raises(ValueError):
            checks.Literal("qualified", ".", *invalid, call.replacement)


def test_scan_tokenizes_only_once_per_file(project, monkeypatch):  # noqa: F811
    from types import SimpleNamespace
    from kaos.harness.workspace import Workspace

    root, _ = project
    (root / "view.ts").write_text("// client.save(x)\nclient.save (x)\nclient.send(x)")
    active = [
        (
            checks.Literal("qualified", ".", ".ts", f"client.{name}(", f"client.{name}Once("),
            {"entry_id": name},
        )
        for name in ("save", "send")
    ]
    attempts = []
    sites = repeated.call_sites.sites

    def recording(text, suffix):
        attempts.append(suffix)
        return sites(text, suffix)

    monkeypatch.setattr(repeated.call_sites, "sites", recording)
    monkeypatch.setattr(checks, "entries", lambda *_: active)
    with Workspace(str(root)) as ws:
        session = SimpleNamespace(bank=None, workspace=ws, scope=ws.scope)
        report = checks.scan(session, ["view.ts", "view.ts", "resume.py"])
    assert attempts == [".ts"]
    assert report["checked"] == 2
    assert [h["line"] for h in report["hits"]] == [2, 3]


def test_single_worker_acceptance_must_cover_applied_patch():
    passed = dict(passed=True, acceptance=dict(passed=True))
    worker = dict(number=1, files=["item.py"], acceptance="test", attempts=[passed])
    run = dict(workers=[worker], gates=[dict(worker=1, passed=True)], files=["item.py"])
    assert repeated._accepted(run)
    assert not repeated._accepted(dict(run, gates=[]))
    assert not repeated._accepted(dict(run, gates=[dict(worker=1, passed=False)]))
    assert not repeated._accepted(dict(run, workers=[worker, dict(worker, number=2)]))
    assert not repeated._accepted(dict(run, files=["item.py", "other.py"]))
    assert not repeated._accepted(dict(run, acceptance="separate check"))
    worker["attempts"].append(dict(passed=False))
    assert not repeated._accepted(run)
