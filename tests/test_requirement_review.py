"""Keep an explicit change intact while the user reviews conflicting checks."""
import json

import pytest

from kaos.harness import checks, mcp_tools
from kaos.harness.session import Permissions, Session
from tests.test_harness_checks import Edits, project as project


@pytest.mark.parametrize("path,old,new,first,reverse", [
    ("src/routes.js", "/api/v1/", "/api/v2/",
     "Use `/api/v2/` instead of `/api/v1/`.", "Replace `/api/v2/` with `/api/v1/`."),
    ("app.py", "old_path()", "new_path()",
     "Replace old_path() with new_path().", "Use old_path() instead of new_path()."),
    ("app.json", '{"compact":false}', '{"compact":true}',
     "compact must be true.", "compact must now be false."),
    ("view.toml", "sort = 1", "sort = true",
     "sort must be true.", "sort must now be 1."),
])
async def test_reversal_waits_for_review_instead_of_undoing_the_edit(project, path, old, new, first, reverse):
    db, ws = project
    ws.write_text(path, old)
    backend = Edits((path, new), (path, old), (path, new))
    events = []
    async with Session(db, ws, backend, permissions=Permissions("auto"), on_event=events.append) as s:
        assert (await s.prompt(first)).stop_reason == "end_turn"
        rule, = list(checks.entries(s.bank, s.scope))
        outcome = await s.prompt(reverse)
        assert ws.read_text(path) == old
        assert len(backend.prompts) == 2
        assert outcome.stop_reason == "check_failed" and "review" in outcome.text.lower()
        active, = list(checks.entries(s.bank, s.scope))
        assert active[1]["entry_id"] == rule[1]["entry_id"]
        candidate, = list(checks.entries(s.bank, s.scope, "pending"))
        report = [e.data for e in events if e.type == "project_check" and e.data.get("hits")][-1]
        assert not report["repair"] and report["problems"]
        assert report["review_required"] == [candidate[1]["entry_id"]]
        assert not s.bank.set_status(s.scope, candidate[1]["entry_id"], "active").accepted
        result = json.loads(mcp_tools.dispatch(db, "harness_factory_evidence", {"cwd": str(ws.root)}))
        held, = [item for item in result["checks"] if item["status"] == "pending"]
        assert held["conflicts"] == [active[1]["entry_id"]] and held["review_required"]
        assert not s.bank.replay(s.scope, without_entry=active[1]["entry_id"])
        assert s.bank.set_status(s.scope, active[1]["entry_id"], "rejected").accepted
        assert s.bank.set_status(s.scope, candidate[1]["entry_id"], "active").accepted
        assert not checks.scan(s, [path])["problems"]
        assert not any(item["review_required"] for item in checks.timeline(db, s.scope))


async def test_repeat_request_uses_pending_proof_but_unrelated_regression_is_repaired(project):
    db, ws = project
    path = "routes.ts"
    ws.write_text(path, "/legacy/")
    backend = Edits((path, "/stable/"), (path, "/legacy/"), (path, "/legacy/"),
                    (path, "/legacy/"), (path, "/stable/"))
    async with Session(db, ws, backend, permissions=Permissions("auto")) as s:
        await s.prompt("Use `/stable/` instead of `/legacy/`.")
        for _ in range(2):
            ws.write_text(path, "/stable/")
            result = await s.prompt("Replace `/stable/` with `/legacy/`.")
            assert result.stop_reason == "check_failed"
        assert len(backend.prompts) == 3
        ws.write_text(path, "/stable/")
        result = await s.prompt("Refactor the route.")
        assert result.stop_reason == "end_turn" and ws.read_text(path) == "/stable/"
        assert len(backend.prompts) == 5
        assert len(list(checks.entries(s.bank, s.scope, "pending"))) == 1


@pytest.mark.parametrize("request_text", ["Make a change.", "Use `brand` instead of `typo`.",
                                          "Example only.\n```\nUse `old` instead of `new`.\n```"])
async def test_normal_repairs_still_run_without_an_explicit_matching_change(project, request_text):
    db, ws = project
    ws.write_text("icon.svg", "old")
    backend = Edits(("icon.svg", "new"), ("icon.svg", "old"), ("icon.svg", "new"))
    async with Session(db, ws, backend, permissions=Permissions("auto")) as s:
        await s.prompt("Replace `old` with `new`.")
        result = await s.prompt(request_text)
        assert result.stop_reason == "end_turn" and ws.read_text("icon.svg") == "new"
        assert backend.prompts[-1].startswith("KAOS project checks failed.")


async def test_proposal_in_another_file_does_not_pause_a_valid_repair(project):
    from tests.test_regression_checks import Editor

    db, ws = project
    ws.write_text("web/foo.js", "red")
    ws.write_text("web/bar.js", "blue")
    backend = Editor({"web/foo.js": "blue"},
                     {"web/foo.js": "red", "web/bar.js": "green"},
                     {"web/foo.js": "blue"})
    async with Session(db, ws, backend, permissions=Permissions("auto")) as session:
        await session.prompt("Replace `red` with `blue`.")
        result = await session.prompt("Replace `blue` with `green` in web/bar.js.")
        assert result.stop_reason == "end_turn" and len(backend.prompts) == 3
        assert ws.read_text("web/foo.js") == "blue" and ws.read_text("web/bar.js") == "green"


async def test_review_does_not_count_as_a_repair_or_change_an_independent_check(project):
    from tests.test_regression_checks import Editor

    db, ws = project
    path = "config.json"
    ws.write_text(path, '{"size":1,"retry":1}')
    backend = Editor({path: '{"size":2,"retry":2}'}, {path: '{"size":1,"retry":1}'})
    events = []
    async with Session(db, ws, backend, permissions=Permissions("auto"), on_event=events.append) as session:
        await session.prompt("size and retry must be 2.")
        result = await session.prompt("size must be 1.")
        assert result.stop_reason == "check_failed" and len(backend.prompts) == 2
        report = [e.data for e in events if e.type == "project_check" and e.data.get("hits")][-1]
        assert len(report["hits"]) == 2 and len(report["review_required"]) == 1
        assert not report["repair"] and not report.get("recurrences")
        assert all(not r["pairs"] for r in checks.timeline(db, session.scope))
        assert len(list(checks.entries(session.bank, session.scope))) == 2


async def test_revisiting_a_disabled_check_needs_an_explicit_decision(project):
    db, ws = project
    path = "theme.css"
    ws.write_text(path, "mint")
    backend = Edits((path, "plum"), (path, "mint"), (path, "plum"), (path, "mint"))
    events = []
    async with Session(db, ws, backend, permissions=Permissions("auto"), on_event=events.append) as s:
        await s.prompt("Use `plum` instead of `mint`.")
        await s.prompt("Use `mint` instead of `plum`.")
        _, prior = next(checks.entries(s.bank, s.scope))
        _, newer = next(checks.entries(s.bank, s.scope, "pending"))
        assert s.bank.set_status(s.scope, prior["entry_id"], "rejected").accepted
        assert s.bank.set_status(s.scope, newer["entry_id"], "active").accepted
        result = await s.prompt("Use `plum` instead of `mint`.")
        assert result.stop_reason == "check_failed"
        assert ws.read_text(path) == "plum" and len(backend.prompts) == 3
        assert s.bank.get(prior["entry_id"])["status"] == "rejected"
        assert s.bank.get(newer["entry_id"])["status"] == "active"
        assert not list(checks.entries(s.bank, s.scope, "pending"))
        report = [e.data for e in events if e.type == "project_check" and e.data.get("hits")][-1]
        assert report["review_required"] == [prior["entry_id"]]
        row = next(r for r in checks.timeline(db, s.scope) if r["entry_id"] == prior["entry_id"])
        assert row["conflicts"] == [newer["entry_id"]]


@pytest.mark.parametrize("path,good,bad,request_text", [
    ("config.yaml", "count: 30", "count: 3", "count must be 30."),
    ("view.json", '{"grid":true}', '{"grid":1}', "The `grid` flag must equal `true`."),
    ("export.toml", "limit = 0.5", "limit = 0", "Limit must now be 0.5."),
])
async def test_wrong_edit_for_an_unchanged_setting_still_gets_repaired(project, path, good, bad, request_text):
    db, ws = project
    ws.write_text(path, bad)
    backend = Edits((path, good), (path, bad), (path, good))
    async with Session(db, ws, backend, permissions=Permissions("auto")) as session:
        await session.prompt(request_text)
        assert len(list(checks.entries(session.bank, session.scope))) == 1
        result = await session.prompt(request_text)
        assert ws.read_text(path) == good
        assert result.stop_reason == "end_turn" and len(backend.prompts) == 3
        assert not list(checks.entries(session.bank, session.scope, "pending"))
