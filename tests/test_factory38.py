import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from kaos import Kaos
from kaos.harness import browser, checks, intake
from kaos.harness.bank import MemoryBank
from kaos.harness.factory import Factory
from kaos.harness.mcp_tools import dispatch
from kaos.harness.workspace import detect_sandbox
from tests.test_factory import Editor, VERIFY, FIX

EXAMPLE = Path(__file__).parents[1] / "examples" / "photo-retry"
SPEC = json.loads((EXAMPLE / "scenario.json").read_text())
sandbox = pytest.mark.skipif(detect_sandbox() == "none", reason="needs offline sandbox")


@pytest.fixture
def project(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("KAOS_HOME", str(home))
    root = tmp_path / "studio"
    shutil.copytree(EXAMPLE, root)
    (root / "scenario.json").unlink()
    (root / "resume.py").write_text("def advance(a,b): return a+b\n")
    git = ["git", "-C", str(root)]
    for args in [
        ["init", "-q"],
        ["remote", "add", "origin", "git@github.com:example/studio.git"],
        ["add", "."],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "base",
        ],
    ]:
        subprocess.run(git + args, check=True)
    db = Kaos(str(home / "desk.db"))
    yield root, db
    db.close()


def test_conflicts_and_project_boundary(project):
    root, db = project
    bank = MemoryBank(db._get_conn)
    scope = str(root)

    def add(value):
        text = json.dumps(dict(kind="setting", path="prefs.json", key="dark", expected=value))
        return bank.add(scope, "record", text, kind="check")

    a = add(True)
    assert not bank.add(
        scope,
        "record",
        json.dumps(json.loads(bank.get(a.entry_id)["text"]), sort_keys=True, indent=2),
        kind="check",
    ).accepted
    b = add(1)
    assert bank.get(b.entry_id)["status"] == "pending"
    assert not bank.set_status(scope, b.entry_id, "active").accepted
    assert any(c["conflicts"] == [a.entry_id] for c in checks.timeline(db, scope))
    assert bank.set_status(scope, a.entry_id, "rejected").accepted
    assert bank.set_status(scope, b.entry_id, "active").accepted
    copy = checks.reuse(bank, scope, "second", b.entry_id)
    assert copy["status"] == "pending" and not list(checks.entries(bank, "second"))
    with pytest.raises(ValueError):
        checks.reuse(bank, "other", "second", b.entry_id)
    bank.add(scope, "state", "Verify login before upload", kind="fact")
    assert bank.search(scope, "authentication")[0]["text"].startswith("Verify")
    assert not bank.search("second", "signin")
    assert not bank.search(scope, "dark")
    result = json.loads(dispatch(db, "harness_factory_evidence", {"cwd": scope}))
    assert len(result["checks"]) == 2 and "prefs.json" not in json.dumps(result)


@pytest.mark.parametrize(
    "fields",
    [
        {"page": "../index.html"},
        {"page": "https://example.com"},
        {"steps": [{"click": "#go"}]},
        {"steps": [{"uploads": True}]},
        {"steps": [{"expect": "#a, #b", "text": "x"}]},
        {"js": "x"},
    ],
)
def test_scenario_schema(fields):
    with pytest.raises(ValueError):
        browser.validate({**SPEC, **fields})


@pytest.mark.asyncio
@sandbox
async def test_browser_replay(project, monkeypatch):
    root, db = project
    original = (root / "upload.js").read_text()
    fixed = original.replace("      const key = crypto.randomUUID();", "").replace(
        "  for (", "  const key = crypto.randomUUID();\n  for ("
    )
    if os.environ.get("KAOS_BROWSER_TEST"):
        monkeypatch.setattr(browser, "_package", lambda: Path(os.environ["KAOS_BROWSER_TEST"]))
    else:

        def replay(ws, commit, spec):
            ok = ws._shadow("show", commit + ":upload.js").stdout == fixed
            return dict(
                passed=ok,
                steps=[dict(action="uploads", requests=2, saved=1 if ok else 2, passed=ok)],
            )

        monkeypatch.setattr(browser, "run", replay)
    bad = Editor({"upload.js": original + "\n"}, {"upload.js": original})
    good = Editor({"upload.js": fixed})
    factory = Factory(db, {"a": bad, "b": good}.__getitem__)
    spec = dict(model="a", task="Make retries safe", fallback="b")
    run = factory.start(str(root), "Save one photo", [spec], VERIFY, "auto", scenario=SPEC)
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert run["browser"][0]["qualified"] and len(run["workers"][0]["attempts"]) == 2
    assert not browser.library(db, str(root))
    assert (root / "upload.js").read_text() == original
    await factory.apply(run["id"], "auto")
    assert run.get("savedScenario") == "active", run["error"]
    again = factory.start(
        str(root), "Redesign", [dict(model="a", task="Update upload")], VERIFY, "auto"
    )
    await factory.wait(again["id"])
    assert again["state"] == "failed" and again["browser"][0]["replay"], again["error"]
    assert (root / "upload.js").read_text() == fixed
    assert not any(SPEC["name"] in p for p in good.prompts)
    browser.status(db, str(root), run["id"], "retired")
    assert not browser.library(db, str(root))


@pytest.mark.asyncio
@sandbox
async def test_issue_gate_and_draft(project, monkeypatch):
    import sys

    root, db = project
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    item = dict(id=1, title="Issue text must stay outside prompts", number=14, state="open")
    writes = []

    def fake(path, data=None):
        if data is not None:
            writes.append((path, data))
            if path == "graphql":
                return {"data": {"createCommitOnBranch": {"commit": {"oid": "reviewed"}}}}
            if path.endswith("/pulls"):
                return {"html_url": "https://github.com/example/studio/pull/15"}
            return {}
        if "/issues?" in path:
            return [item, dict(item, pull_request={})]
        if "/issues/" in path:
            return item
        if "/pulls?" in path:
            return []
        if "/branches/" in path:
            return {"commit": {"sha": head if path.endswith("/main") else "reviewed"}}
        return {"default_branch": "main"}

    monkeypatch.setattr(intake, "_gh", fake)
    (issue,) = intake.issues(root)
    agent = Editor(FIX)
    service = Factory(db, lambda _: agent)
    command = f'''"{sys.executable}" -c "from resume import advance; assert advance(3,3)==3"'''
    args = (str(root), "Correct retries", [dict(task="Fix resume", model="a")], VERIFY, "auto")
    run = service.start(*args, acceptance=command, issue=issue)
    await service.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert not writes and run["reproduced"] and item["title"] not in agent.prompts[0]
    with pytest.raises(ValueError, match="already"):
        service.start(*args, acceptance=command, issue=issue)
    item["state"] = "closed"
    with pytest.raises(ValueError):
        intake.draft(service, run["id"])
    assert not writes
    item["state"] = "open"
    assert intake.draft(service, run["id"]).endswith("/15")
    assert intake.draft(service, run["id"]).endswith("/15")
    assert len(writes) == 3 and writes[-1][1]["draft"] is True
    assert writes[1][1]["variables"]["input"]["expectedHeadOid"] == head
    assert _clean(root)


def _clean(root):
    return not subprocess.check_output(["git", "-C", str(root), "status", "--porcelain"])


@sandbox
@pytest.mark.skipif(not os.environ.get("KAOS_BROWSER_TEST"), reason="requires Chrome and Playwright Core")
@pytest.mark.parametrize("live", [False, True], ids=["simulated", "sqlite"])
def test_upload_scenario_distinguishes_retry_from_new_intent(project, monkeypatch, live):
    """Require evidence from stored rows as well as the page's success message."""
    from kaos.harness.workspace import Workspace

    monkeypatch.setattr(browser, "_package", lambda: Path(os.environ["KAOS_BROWSER_TEST"]))
    root, _ = project
    original = (root / "upload.js").read_text()
    key = "const key = crypto.randomUUID();"
    without_key = original.replace(key, "")
    per_click = without_key.replace("  for (", f"  {key}\n  for (")
    lazy = original.replace("  for (", "  let key;\n  for (").replace(key, "key ??= crypto.randomUUID();")
    per_page = key + "\n" + without_key
    scenario = {**SPEC, "services": []} if live else SPEC
    with Workspace(root) as ws:
        for code, expected, counts in [
            (original, False, [2]),
            (per_page, False, [1, 1]),
            (per_click, True, [1, 2]),
            (lazy, True, [1, 2]),
        ]:
            ws.write_text("upload.js", code)
            result = browser.run(ws, ws.snapshot("check upload behavior"), scenario)
            assert result["passed"] is expected
            assert [s["saved"] for s in result["steps"] if s["action"] == "uploads"] == counts
            if code == per_page:
                # The previous check would have accepted this implementation.
                assert all(s["passed"] for s in result["steps"][:3])
                assert result["steps"][-1]["action"] == "uploads"
