"""Factory integration tests with controlled edits and a real offline verifier."""

import asyncio
import subprocess
import sys

import pytest

from kaos import Kaos
from kaos.harness import checks, regression
from kaos.harness.factory import Factory
from kaos.harness.session import Backend
from kaos.harness.workspace import Workspace, detect_sandbox

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(detect_sandbox() == "none", reason="requires offline sandbox"),
]
VERIFY = f'"{sys.executable}" -m unittest discover'
FIX = {
    "resume.py": "def advance(a,b): return max(a,b)\n",
    "test_resume.py": """import unittest
from resume import advance
class Replay(unittest.TestCase):
    def test_duplicate(self):
        self.assertEqual(advance(3,3),3,"KAOS_EXPECT:duplicate_ack")
""",
}


class Editor(Backend):
    def __init__(self, *edits):
        self.edits = iter(edits)
        self.prompts = []

    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        self.prompts.append(text)
        for path, data in next(self.edits).items():
            self.session.workspace.write_text(path, data)
        return "end_turn"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "src"
    root.mkdir()
    (root / "view.py").write_text("import sqlite3\n")
    (root / "resume.py").write_text("def advance(a,b): return a+b\n")
    (root / "test_import.py").write_text(
        "import view, resume, unittest\nclass TestImport(unittest.TestCase):\n    def test_import(self): pass\n"
    )
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    db = Kaos(str(tmp_path / "k.db"))
    agents = {"a": Editor(FIX), "b": Editor({"view.py": "import json\n"})}
    yield root, Factory(db, agents.__getitem__), agents
    db.close()


async def build(root, factory, models="ab", mode="auto", cmd=VERIFY):
    tasks = [
        dict(
            model=m,
            task="Never import sqlite3 here."
            if m == "b"
            else "Fix duplicate acknowledgements."
            if m == "a"
            else "Add support for the new client.",
        )
        for m in models
    ]
    run = factory.start(str(root), "Improve uploads", tasks, cmd, mode)
    await factory.wait(run["id"])
    return run


async def test_apply_after_restart_replays_next_time(setup):
    root, factory, agents = setup
    run = await build(root, factory)
    assert run["state"] == "review", run
    assert len(run["candidates"]) == 2
    assert not list(checks.entries(factory.bank, run["scope"]))
    assert (root / "view.py").read_text() == "import sqlite3\n"
    reopened = Factory(factory.afs, agents.__getitem__)
    rid = reopened.history()[0]["id"]
    saved = await reopened.apply(rid, "auto")
    assert saved["state"] == "applied", saved
    assert len(saved["learned"]) == 2, saved
    with pytest.raises(ValueError):
        await reopened.apply(rid, "auto")
    with Workspace(root) as ws:
        for rule, item in checks.entries(factory.bank, ws.scope):
            if isinstance(rule, regression.Regression):
                event = factory.bank.trace(item["entry_id"])["events"][0]["payload"]
                assert ws.has_snapshot(event["corrected"])
                assert event["before_failures"] == event["after_passes"] == 2
    agents["c"] = Editor({"client.py": "import sqlite3"}, {"client.py": "import json"})
    rerun = await build(root, reopened, "c")
    assert rerun["state"] == "review", rerun
    assert rerun["workers"][0]["hits"] == 1
    assert "sqlite3" in agents["c"].prompts[1]
    assert rerun["report"]["checked"] == 2
    assert not (root / "client.py").exists()


@pytest.mark.parametrize("mode", ["review", "off"])
async def test_respects_learning_mode(setup, mode):
    root, factory, _ = setup
    run = await build(root, factory, "b", mode)
    assert run["state"] == "review", run
    await factory.apply(run["id"], mode)
    assert run["state"] == "applied"
    assert not list(checks.entries(factory.bank, run["scope"]))
    assert len(list(checks.entries(factory.bank, run["scope"], "pending"))) == int(mode == "review")


async def test_stale_baseline(setup):
    root, factory, _ = setup
    run = await build(root, factory, "b")
    (root / "other.py").write_text("pending")
    await factory.apply(run["id"], "auto")
    assert run["state"] == "failed"
    assert "changed" in run["error"]
    assert (root / "view.py").read_text() == "import sqlite3\n"


@pytest.mark.parametrize(
    "edit,reason",
    [
        ({"view.py": "import sys"}, "same file"),
        ({"test_import.py": "pass"}, "existing tests"),
        ({"worker.py": "import sqlite3"}, "new check failed"),
        ({"resume.py": "syntax error"}, "failed verification"),
    ],
)
async def test_blocked_delivery(setup, edit, reason):
    root, factory, agents = setup
    agents["c"] = Editor(edit)
    run = await build(root, factory, "bc")
    assert run["state"] == "failed" and reason in run["error"], run
    assert not list(checks.entries(factory.bank, run["scope"]))
    with pytest.raises(ValueError):
        await factory.apply(run["id"], "auto")
    assert (root / "view.py").read_text() == "import sqlite3\n"


async def test_stop_and_concurrent_build(setup):
    root, factory, agents = setup
    ready, done = asyncio.Event(), asyncio.Event()

    class Slow(Editor):
        async def prompt(self, text):
            ready.set()
            await done.wait()
            return await super().prompt(text)

        async def cancel(self):
            done.set()

    agents["a"] = Slow(FIX)
    plan = [dict(task="Improve uploads", model="a")]
    run = factory.start(str(root), "Uploads", plan, VERIFY, "auto")
    await asyncio.wait_for(ready.wait(), 10)
    with pytest.raises(ValueError):
        factory.start(str(root), "Uploads", plan, VERIFY, "auto")
    await factory.stop(run["id"])
    await factory.wait(run["id"])
    assert run["state"] == "stopped"
    assert not (root / "test_resume.py").exists()


async def test_missing_test_is_replayed_without_rewriting_project(setup):
    root, factory, agents = setup
    run = await build(root, factory, "a")
    await factory.apply(run["id"], "auto")
    assert run["state"] == "applied" and not run["error"]
    (root / "test_resume.py").unlink()
    agents["c"] = Editor(
        {"resume.py": "def advance(a,b): return a+b\n"},
        {"resume.py": "def advance(a,b): return max(a,b)  # duplicate\n"},
    )
    later = await build(root, factory, "c")
    assert later["state"] == "review", later
    assert later["workers"][0]["hits"] == later["workers"][0]["repaired"] == 1
    assert later["report"]["recovered"] == ["test_resume.py"]
    assert not (root / "test_resume.py").exists()


async def test_persists_repair_measurement_once_per_run(setup, monkeypatch):
    from kaos.harness import autopilot, check_credit

    root, factory, agents = setup
    run = await build(root, factory, "b")
    await factory.apply(run["id"], "auto")
    monkeypatch.setattr(check_credit, "compare", lambda *args: (False, True))
    agents["c"] = Editor({"client.py": "import sqlite3"}, {"client.py": "import json"})
    later = await build(root, factory, "c")
    assert later["state"] == "review", later
    assert later["workers"][0]["impact"] == 1
    assert autopilot._credit_runs_today(factory.afs) == 1
    assert next(checks.entries(factory.bank, run["scope"]))[1]["credit"] == 1


async def test_modified_check_set_invalidates_review(setup):
    root, factory, agents = setup
    run = await build(root, factory, "b")
    await factory.apply(run["id"], "auto")
    agents["c"] = Editor({"client.py": "import json"})
    later = await build(root, factory, "c")
    factory.bank.set_status(run["scope"], run["learned"][0]["entry_id"], "rejected")
    await factory.apply(later["id"], "auto")
    assert later["state"] == "failed" and "checks changed" in later["error"]
    assert not (root / "client.py").exists()


async def test_guarded_api(setup, monkeypatch):
    httpx = pytest.importorskip("httpx")
    pytest.importorskip("starlette")
    from kaos.ui.desk import Desk, create_app

    root, factory, agents = setup
    desk = Desk(factory.afs, config={"models": {"b": {}}}, token="test")
    desk.backend_factory = lambda _: agents["b"]
    transport = httpx.ASGITransport(app=create_app(desk))
    path = "/api/desk/factory"
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        assert (await client.post(path, json={"action": "history"})).status_code == 403
        client.headers["X-Kaos-Token"] = "test"
        data = dict(
            action="start",
            cwd=str(root),
            goal="Improve uploads",
            verify=VERIFY,
            assignments=[dict(model="b", task="Never import sqlite3 here.")],
        )
        assert (await client.post(path, json=data)).status_code == 400
        data["approved"] = True
        monkeypatch.setattr(desk, "prefs", lambda: dict(mode="plan", learning="auto", budget=""))
        assert (await client.post(path, json=data)).status_code == 400
        monkeypatch.setattr(desk, "prefs", lambda: dict(mode="ask", learning="auto", budget=""))
        rid = (await client.post(path, json=data)).json()["id"]
        await desk.factory.wait(rid)
        assert (await client.post(path, json=dict(action="get", id=rid))).json()[
            "state"
        ] == "review"
        assert (await client.post(path, json=dict(action="apply", id=rid))).status_code == 400
        assert (await client.post(path, json=dict(action="apply", id=rid, approved=True))).json()[
            "state"
        ] == "applied"


async def test_native_plan_and_build_limits(setup):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    root, factory, _ = setup
    requested = []
    queue = [
        [reply('{"units":[{"name":"UI","brief":"Use json","files":["view.py"]}]}')],
        [
            reply(calls=[("write_file", {"path": "view.py", "content": "import json\n"})]),
            reply("done"),
        ],
    ]

    def native(model):
        backend = NativeBackend(ScriptedRouter(queue.pop(0)), model=model)
        requested.append(backend)
        return backend

    factory.backend = native
    plan = await factory.plan(str(root), "Improve uploads", "one", "auto")
    assert plan["usage"]["calls"] == 1
    assert not requested[0].tools.get("bash")
    assert not requested[0].tools.get("write_file")
    assert "file_agents" not in plan
    assert plan["assignments"][0]["label"] == "UI"
    assert "view.py" in plan["assignments"][0]["task"]
    run = factory.start(str(root), "Improve uploads", plan["assignments"], VERIFY, "auto")
    await factory.wait(run["id"])
    assert run["state"] == "review", run
    assert run["usage"]["calls"] == 2
    assert not requested[1].tools.get("web_fetch")
    assert not requested[1].tools.get("git_commit")
    assert (root / "view.py").read_text() == "import sqlite3\n"


@pytest.mark.parametrize("decision", ["pending", "rejected"])
async def test_dormant_rules_never_reactivate_in_worker_copies(setup, decision):
    root, factory, agents = setup
    original = await build(root, factory, "b")
    await factory.apply(original["id"], "auto")
    eid = original["learned"][0]["entry_id"]
    assert factory.bank.set_status(original["scope"], eid, decision).accepted
    (root / "view.py").write_text("import sqlite3\n")
    agents["b"] = Editor({"view.py": "import json\n"})
    agents["c"] = Editor({"client.py": "import sqlite3\n"})
    again = await build(root, factory, "bc")
    assert again["state"] == "review", again
    assert again["checks"] == again["candidates"] == []
    assert factory.bank.get(eid)["status"] == decision


async def test_worker_writes_and_test_processes_stay_in_copies(setup):
    import shlex

    root, factory, agents = setup
    outside = root / "outside.txt"
    command = f"echo outside > {shlex.quote(str(outside))}"
    observed = []

    class Writer(Editor):
        async def prompt(self, text):
            observed.append(self.session.workspace.run(command).returncode)
            return await super().prompt(text)

    agents["c"] = Writer({"file.txt": "example"})
    run = await build(root, factory, "c", cmd=command)
    assert observed[0] != 0
    assert run["state"] == "failed" and run["exit"] != 0
    assert not outside.exists()


async def test_policy_denial_precedes_model_call(setup):
    from kaos.harness.permissions import RuleStore

    root, factory, agents = setup
    with Workspace(root) as ws:
        RuleStore().add(ws.scope, "deny", "bash:*")
    with pytest.raises(ValueError, match="permissions"):
        await build(root, factory, "a", cmd="make test")
    assert not agents["a"].prompts


async def test_dependency_gate_and_fresh_reassignment(setup):
    root, factory, agents = setup
    agents["first"] = Editor({"resume.py": "def advance(a,b): return 0\n", "discard.py": "bad"})
    agents["last"] = Editor({"client.py": "from resume import advance\n"})
    gate = f'"{sys.executable}" -c "import resume; assert resume.advance(3,3)==3"'
    final = f'"{sys.executable}" -c "import client; assert client.advance(2,4)==4"'
    specs = [
        dict(task="Fix duplicate acknowledgements.", model="first", fallback="a", acceptance=gate),
        dict(task="Update the client.", model="last", after=[1], acceptance=final),
    ]
    run = factory.start(str(root), "Improve uploads", specs, VERIFY, "auto", acceptance=final)
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    first, second = run["workers"]
    assert [a["passed"] for a in first["attempts"]] == [False, True]
    assert second["attempts"][0]["started"] >= first["attempts"][-1]["finished"]
    assert [g["worker"] for g in run["gates"]] == [1, 2, 0]
    assert all(gate not in p and final not in p for a in agents.values() for p in a.prompts)
    assert "discard.py" not in run["patch"]
    assert len(run["candidates"]) == 1
    assert not (root / "client.py").exists()


async def test_failed_gate_blocks_dependents_and_promotion(setup):
    root, factory, agents = setup
    reject = f'"{sys.executable}" -c "raise SystemExit(1)"'
    specs = [
        dict(task="Fix delivery", model="a", acceptance=reject),
        dict(task="Build client", model="b", after=[1]),
    ]
    run = factory.start(str(root), "Uploads", specs, VERIFY, "auto")
    await factory.wait(run["id"])
    assert run["state"] == "failed" and run["workers"][1]["state"] == "blocked"
    assert not agents["b"].prompts
    agents["a"] = Editor(FIX)
    run = factory.start(
        str(root),
        "Uploads",
        [dict(task="Fix duplicate acknowledgements.", model="a")],
        VERIFY,
        "auto",
        acceptance=reject,
    )
    await factory.wait(run["id"])
    assert run["state"] == "failed" and run["exit"] == 0 and not run["gates"][0]["passed"]
    assert not run["candidates"] and not list(checks.entries(factory.bank, run["scope"]))
    with pytest.raises(ValueError):
        await factory.apply(run["id"], "auto")


@pytest.mark.parametrize("after", [[1], [2], [True], "1", [-1]])
async def test_reject_dependencies_before_work(setup, after):
    root, factory, agents = setup
    with pytest.raises(ValueError):
        factory.start(
            str(root),
            "Uploads",
            [dict(task="Fix delivery", model="a", after=after)],
            VERIFY,
            "auto",
        )
    assert not agents["a"].prompts


async def test_explicit_assignment_uses_single_verified_proposal(setup):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    root, factory, _ = setup
    answer = "```python\n" + FIX["test_resume.py"] + "```\n```python\n" + FIX["resume.py"] + "```"
    factory.backend = lambda model: NativeBackend(ScriptedRouter([reply(answer)]), model=model)
    spec = dict(
        model="one",
        task="Fix resume.py. Duplicate acknowledgements must count once. Add a unittest in test_resume.py.",
    )
    run = factory.start(str(root), "Improve uploads", [spec], VERIFY, "auto")
    await factory.wait(run["id"])
    assert run["state"] == "review", run["workers"]
    assert run["usage"]["calls"] == 1 and len(run["candidates"]) == 1


async def test_readonly_factory_tools_are_scoped(setup):
    import json
    from kaos.harness.mcp_tools import dispatch

    root, factory, agents = setup
    run = await build(root, factory, "a")
    args = dict(cwd=str(root), run_id=run["id"])
    rows = json.loads(dispatch(factory.afs, "harness_factory_runs", args))
    assert rows["runs"][0]["id"] == run["id"]
    data = json.loads(dispatch(factory.afs, "harness_factory_show", args))
    assert data["proposed"] == 1 and data["saved"] == 0
    assert data["result"] == {
        "files_changed": 2, "preview": "none", "skipped_checks": 0,
        "applied": False, "generated_test": False,
    }
    assert not {"patch", "verify", "output", "goal", "cwd"}.intersection(data)
    args["cwd"] = str(root.parent)
    assert json.loads(dispatch(factory.afs, "harness_factory_runs", args)) == {"runs": []}
    with pytest.raises(ValueError, match="Unknown build"):
        dispatch(factory.afs, "harness_factory_show", args)


async def test_reject_assertion_in_implementation(setup):
    root, factory, agents = setup
    agents["a"] = Editor(
        {
            **FIX,
            "resume.py": (
                "def advance(a,b):\n"
                "    if a < 0: raise ValueError('KAOS_EXPECT:duplicate_ack')\n"
                "    return max(a,b)\n"
            ),
        }
    )
    run = await build(root, factory, "a")
    assert run["state"] == "failed" and "labels in tests" in run["error"]
    assert not run["candidates"] and not (root / "test_resume.py").exists()


async def paused_setup(setup):
    root, factory, agents = setup

    class PauseAfterEdit(Editor):
        async def prompt(self, text):
            status = await super().prompt(text)
            Factory(factory.afs, None).pause(factory.current["id"])
            return status

    agents["a"] = PauseAfterEdit({"stage.py": "value = 42\n"})
    agents["b"] = Editor({"client.py": "from stage import value\n"})
    specs = [dict(model="a", task="Add stage."), dict(model="b", task="Use stage.", after=[1])]
    run = factory.start(str(root), "Add client", specs, VERIFY, "auto")
    await factory.wait(run["id"])
    assert run["state"] == "paused", run["error"]
    assert run["workers"][0]["checkpoint"] and not agents["b"].prompts
    assert not (root / "stage.py").exists()
    return run, Factory(factory.afs, agents.__getitem__)


async def test_resume_reuses_worker_and_rechecks_combined_result(setup):
    import json
    from kaos.harness.mcp_tools import dispatch

    root, factory, agents = setup
    run, restarted = await paused_setup(setup)
    rid = run["id"]
    with pytest.raises(ValueError, match="original learning"):
        restarted.resume(rid, "off")
    stale = factory.get(rid)
    restored = restarted.resume(rid, "auto")
    with pytest.raises(ValueError, match="changed"):
        factory._claim(stale, "preparing")
    await restarted.wait(rid)
    assert restored["state"] == "review", restored["error"]
    assert len(agents["a"].prompts) == len(agents["b"].prompts) == 1
    assert set(restored["files"]) == {"stage.py", "client.py"}
    data = json.loads(
        dispatch(factory.afs, "harness_factory_show", dict(cwd=str(root), run_id=rid))
    )
    assert data["resumes"] == 1 and all(w["checkpoint"] is True for w in data["workers"])
    assert "value = 42" not in json.dumps(data)
    assert not (root / "stage.py").exists()
    await restarted.apply(rid, "auto")
    assert (root / "stage.py").read_text().strip() == "value = 42"


@pytest.mark.parametrize("change", ["project", "policy", "patch", "provider", "budget"])
async def test_changed_resume_inputs(setup, change):
    from kaos.harness.permissions import RuleStore

    root, factory, agents = setup
    run, restarted = await paused_setup(setup)
    if change == "budget":
        run["limits"]["conversation"] = {"tokens": 100}
        factory._save(run)
        with pytest.raises(ValueError, match="budget"):
            restarted.resume(run["id"], "auto")
    elif change == "patch":
        run["workers"][0]["checkpoint"] += "tamper"
        factory._save(run)
        with pytest.raises(ValueError, match="Stored patch"):
            restarted.resume(run["id"], "auto")
    else:
        if change == "provider":
            restarted.config = {"models": {"b": {"endpoint": "https://example.org"}}}
        elif change == "policy":
            RuleStore().add(run["scope"], "deny", "bash:*")
        else:
            (root / "view.py").write_text("pass\n")
        restored = restarted.resume(run["id"], "auto")
        await restarted.wait(run["id"])
        assert restored["state"] == "failed" and "changed" in restored["error"]
    assert not agents["b"].prompts and not (root / "stage.py").exists()


async def test_extend_existing_regression_automatically(setup):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    root, factory, _ = setup
    run = await build(root, factory, "a")
    await factory.apply(run["id"], "auto")
    test = (
        FIX["test_resume.py"]
        .replace("3,3),3", "-3,-1),0")
        .replace("duplicate_ack", "nonnegative_offset")
    )
    answer = "```python\n" + test + "```\n```python\ndef advance(a,b): return max(0,a,b)\n```"
    factory.backend = lambda model: NativeBackend(ScriptedRouter([reply(answer)]), model=model)
    spec = dict(model="a", task="Fix resume.py. Negative offsets must start at zero.")
    second = factory.start(str(root), "Improve uploads", [spec], VERIFY, "auto")
    await factory.wait(second["id"])
    assert second["state"] == "review", second["workers"]
    assert second["usage"]["calls"] == 1
    assert "test_resume_regression.py" in second["files"]
    extension = second["candidates"][0]["proof"]["extension"]
    assert extension["test"] == "test_resume.py" and extension["revision"] == 2
    assert extension["baseline_passes"] == 2
    await factory.apply(second["id"], "auto")
    assert len(list(checks.entries(factory.bank, run["scope"]))) == 2
    assert (root / "test_resume.py").read_text() == FIX["test_resume.py"]


async def test_route_real_receipts_and_avoid_unreviewed_bias(setup):
    root, factory, agents = setup
    gate = f'"{sys.executable}" -c "import view; assert view.ok"'
    spec = dict(
        model="bad", fallback="good", task="Implement view.", acceptance=gate, auto_route=True
    )
    agents["bad"] = Editor(*[{"view.py": "ok = False\n"} for _ in range(2)])
    agents["good"] = Editor(*[{"view.py": f"ok = True\nversion = {n}\n"} for n in range(3)])
    for n in range(3):
        run = factory.start(str(root), "Improve view", [spec], VERIFY, "auto")
        await factory.wait(run["id"])
        assert run["state"] == "review", run["error"]
        worker = run["workers"][0]
        assert worker["model"] == ("good" if n == 2 else "bad")
        route = factory.route(run["scope"], "Implement view.", "bad", "good", gate)
        assert route["scores"]["good"]["passed"] == n
        await factory.apply(run["id"], "auto")
    assert len(agents["bad"].prompts) == 2
    for scope, task, command in [
        (run["scope"], "Write tests", gate),
        ("other", "Implement", gate),
        (run["scope"], "Implement", "other"),
    ]:
        assert factory.route(scope, task, "bad", "good", command)["selected"] == "bad"


async def test_live_plan_status_and_cancel_are_scoped_to_request(setup, monkeypatch):
    httpx = pytest.importorskip("httpx")
    pytest.importorskip("starlette")
    from kaos.harness.session import NativeBackend
    from kaos.ui.desk import Desk, create_app
    from tests.test_harness_session import ScriptedRouter, reply

    root, factory, _ = setup
    entered = asyncio.Event()

    class WaitingRouter(ScriptedRouter):
        async def route(self, *args, **kwargs):
            if not self.replies:
                entered.set()
                await asyncio.sleep(30)
            return await super().route(*args, **kwargs)

    desk = Desk(factory.afs, config={"models": {"b": {}}}, token="test")
    router = WaitingRouter([reply(calls=[("read_file", {"path": "view.py"})])])
    desk.backend_factory = lambda _: NativeBackend(router, model="b")
    path = "/api/desk/factory"
    transport = httpx.ASGITransport(app=create_app(desk))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1",
                                 headers={"X-Kaos-Token": "test"}) as client:
        async def action(name, rid="mine", **params):
            r = await client.post(path, json=dict(action=name, id=rid, **params))
            assert r.status_code == 200, r.text
            return r.json()

        plan = asyncio.create_task(action("plan", model="b", cwd=str(root), goal="Private goal"))
        try:
            await asyncio.wait_for(entered.wait(), 10)
            assert (await action("cancel_plan", "stale"))["phase"] == "idle"
            progress = await action("plan_status")
            assert progress["phase"] == "model"
            assert progress["inventory"] == 3
            assert progress["categories"] == ["Python · 3"]
            assert progress["lookups"] == ["read_file"]
            assert progress["usage"]["calls"] == 1
            assert "Private goal" not in str(progress) and "view.py" not in str(progress)
        finally:
            await action("cancel_plan")
        assert (await asyncio.wait_for(plan, 5))["cancelled"]
        assert not desk.factory.planning and not desk.factory.plan_progress
        assert (await action("plan_status"))["phase"] == "idle"
        assert not desk.factory.history()


async def test_native_worker_focus_does_not_discard_the_failure(setup):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    root, factory, _ = setup

    def command(text):
        return reply(calls=[("bash", {"command": text})])

    router = ScriptedRouter([
        reply(calls=[("write_file", {"path": "view.py", "content": "import json\n"})]),
        command("echo 'expected progress' && exit 1"),
        command("echo " + "x" * 1000),
        command("echo second"),
        command("echo third"),
        reply("done"),
    ])
    backend = NativeBackend(router, model="b")
    factory.backend = lambda _: backend
    run = await build(root, factory, "b")
    assert run["state"] == "review", run
    sent = [m["content"] for m in router.seen[-1] if m["role"] == "tool"]
    assert "expected progress" in sent[-4] and "[exit code 1]" in sent[-4]
    assert "earlier diagnostic shortened" in sent[-3]
    assert "first failed assertion" in sent[-1]
    assert any("x" * 1000 in m["content"] for m in backend.conversation if m["role"] == "tool")


async def test_explicit_single_file_assignment_blocks_extra_tests(setup):
    root, factory, agents = setup
    task = "Edit only resume.py. Fix duplicate acknowledgements. Do not add files."
    run = factory.start(str(root), "Improve uploads", [dict(model="a", task=task)], VERIFY, "auto")
    await factory.wait(run["id"])
    assert run["state"] == "failed" and "resume.py alone" in run["error"]
    assert "new file" not in agents["a"].prompts[0].lower()
    assert not (root / "test_resume.py").exists()
    agents["a"] = Editor({"resume.py": FIX["resume.py"]})
    run = factory.start(str(root), "Improve uploads", [dict(model="a", task=task)], VERIFY, "auto")
    await factory.wait(run["id"])
    assert run["state"] == "review" and run["files"] == ["resume.py"]


async def test_apply_in_subfolder_of_another_repository(setup, monkeypatch):
    root, factory, agents = setup
    project = root / "nested"
    project.mkdir()
    (project / "notes.txt").write_text("Keep this")
    (project / "test_page.py").write_text("import unittest, pathlib\nclass Page(unittest.TestCase):\n    def test_page(self): self.assertTrue(pathlib.Path('index.html').exists())\n")
    agents["web"] = Editor({"index.html": "<title>Game</title>"})
    run = await build(project, factory, ["web"], "off")
    assert run["state"] == "review", run["error"]
    monkeypatch.setenv("GIT_DIR", str(root / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(root))
    with Workspace(project) as ws:
        ws.apply_patch(run["patch"])
    assert (project / "index.html").read_text() == "<title>Game</title>"
    assert (project / "notes.txt").read_text() == "Keep this"
    assert not (root / "index.html").exists()


async def test_apply_silent_skip_never_claims_success(setup, monkeypatch):
    root, factory, _ = setup
    run = await build(root, factory)
    monkeypatch.setattr(Workspace, "apply_patch", lambda self, patch: None)
    result = await factory.apply(run["id"], "auto")
    assert result["state"] == "failed" and result["write_attempted"]
    assert "Could not confirm" in result["error"]
    assert "applied" not in result
    assert not list(checks.entries(factory.bank, run["scope"]))


async def test_legacy_unconfirmed_build_can_recheck_without_workers(setup):
    root, factory, agents = setup
    agents["web"] = Editor({"index.html": "<title>Garden</title>\n"})
    run = await build(root, factory, ["web"], "off")
    run.pop("result")
    factory._save(run, state="applied", error="Patch applied. Could not finish saving checks: "
                  "The resulting tree changed. Inspect the files before continuing.")
    old = factory.get(run["id"])
    assert old["unconfirmed"] and old["state"] == "failed"
    assert old["result"]["title"] == "Garden"
    retry = factory.recheck(run["id"], "off")
    await factory.wait(retry["id"])
    result = await factory.apply(retry["id"], "off")
    assert result["state"] == "applied" and len(agents["web"].prompts) == 1
    assert "Garden" in (root / "index.html").read_text()


async def test_preview_only_serves_verified_changed_assets(setup):
    from http.client import HTTPConnection
    from urllib.parse import urlparse

    from kaos.harness.factory_preview import Preview

    root, factory, agents = setup
    (root / "unrelated.js").write_text("unrelated")
    agents["page"] = Editor({"index.html": "<title>Garden</title>", "main.js": "42"})
    run = await build(root, factory, ["page"], "off")
    assert run["state"] == "review"
    viewer = Preview()
    for bad in (dict(run, tree="modified"), dict(run, state="failed"), dict(run, exit=1)):
        with pytest.raises(ValueError):
            await viewer.launch(bad, "static")
    with pytest.raises(ValueError):
        await viewer.launch(run, "node")
    try:
        url = urlparse((await viewer.launch(run, "static"))["url"])
        assert url.hostname == "127.0.0.1" and url.path == "/index.html"
        assert viewer.status("wrong")["url"] is None

        def fetch(path, **headers):
            conn = HTTPConnection(url.hostname, url.port, timeout=3)
            try:
                conn.request("GET", path, headers=headers)
                res = conn.getresponse()
                return res.status, res.read()
            finally:
                conn.close()

        assert await asyncio.to_thread(fetch, url.path) == (200, b"<title>Garden</title>")
        assert await asyncio.to_thread(fetch, "/main.js") == (200, b"42")
        for path in ("/unrelated.js", "/%2e%2e/index.html", "/view.py"):
            assert (await asyncio.to_thread(fetch, path))[0] == 404
        assert (await asyncio.to_thread(fetch, url.path, Host="other.example"))[0] == 404
        assert not (root / "index.html").exists()
    finally:
        await viewer.close()
    assert viewer.status(run["id"])["url"] is None


@pytest.mark.parametrize("pattern", ["custom", "general", "fallback"])
async def test_long_request_reaches_planner_and_worker(setup, monkeypatch, pattern):
    from kaos.harness import factory_patterns, factory_simple
    from kaos.harness.team import Team, Unit

    root, factory, agents = setup
    goal = "Build a browser game for wetlands. ".ljust(3996, "x") + " end"
    factory_patterns.save(
        factory.afs, "Marsh", [dict(task=("water" * 600)) for _ in range(4)],
        ["wetlands"], approved=True,
    )
    seen = []

    async def split(self, task, *args, **kwargs):
        seen.append(task)
        if pattern == "fallback":
            return []
        return [Unit(name="map", brief="t" * 3000, files=[])]

    monkeypatch.setattr(Team, "split", split)
    monkeypatch.setattr(
        factory_simple, "_smoke",
        lambda _: ("test_kaos_smoke.py", f'"{sys.executable}" -B test_kaos_smoke.py'),
    )
    monkeypatch.setattr(factory_simple.verification_plan, "suggestion",
                        lambda *args: dict(verify="", acceptance="", reason="", choices={}))
    agents["a"] = Editor({"test_kaos_smoke.py": "assert 1 + 1 == 2\n"})
    run = await factory_simple.start(
        factory, str(root), goal, "a", "off", approved=True, general=pattern == "general"
    )
    await factory.wait(run["id"])
    assert seen[0].startswith(goal) and len(seen[0]) > len(goal)
    if pattern == "custom":
        assert seen[0].count("water" * 600) == 4
    elif pattern == "general":
        assert "water" * 600 not in seen[0]
    assert run["goal"] == goal
    prompt = agents["a"].prompts[0]
    assert goal in prompt and "Also create test_kaos_smoke.py" in prompt
    if pattern != "fallback":
        assert "t" * 3000 in prompt
    assert run["state"] == "review", run.get("error")


async def test_request_size_checked_even_with_explicit_delivery(setup):
    root, factory, _ = setup
    with pytest.raises(ValueError, match="4000"):
        await factory.plan(str(root), "g" * 4001, "a", "off", delivery={"ready": True})


@pytest.mark.parametrize("size", [1, 3, 6])
async def test_planner_decides_workers_and_order(setup, size):
    import json

    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    root, factory, _ = setup
    units = [
        dict(name=f"Part {i}", brief="Implement", files=[f"p{i}.py"],
             after=list(range(1, i)) if i == size else [],
             model="untrusted", procedure="science/3", role="component", verify="ignored")
        for i in range(1, size + 1)
    ]
    router = ScriptedRouter([reply(json.dumps(dict(units=units)))])
    factory.backend = lambda _: NativeBackend(router, model="local")
    result = await factory.plan(str(root), "Make the requested change", "local", "off")
    assert "Choose 1 to 6 workers" in str(router.seen)
    assert result["assignments"] == [
        dict(label=u["name"], task="Implement\nFiles: " + u["files"][0],
             after=u["after"], model="local") for u in units
    ]


@pytest.mark.parametrize("bad", ["cycle", "overlap", "length", "count"])
async def test_unusable_model_plan_starts_no_workers(setup, bad):
    import json

    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    root, factory, _ = setup
    jobs = [dict(brief="Change", files=[f"p{i}.py"]) for i in range(7 if bad == "count" else 2)]
    if bad == "cycle":
        jobs[0]["after"] = [2]
    if bad == "overlap":
        jobs[1]["files"] = ["p0.py"]
    if bad == "length":
        jobs[1]["brief"] = "x" * 3000
    router = ScriptedRouter([reply(json.dumps(dict(units=jobs)))])
    factory.backend = lambda _: NativeBackend(router, model="local")
    with pytest.raises(ValueError, match="planner could not"):
        await factory.plan(str(root), "Make the change", "local", "off")
    assert not factory.history()


async def test_native_planner_reserves_last_response(setup):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    class Planner(ScriptedRouter):
        async def route(self, *args, **kwargs):
            assert bool(kwargs["tools"]) == (len(self.replies) > 1)
            return await super().route(*args, **kwargs)

    root, factory, _ = setup
    router = Planner([reply(calls=[("read_file", {"path": f"view{i}.py"})]) for i in range(5)]
                     + [reply('{"units":[{"brief":"Keep it together"}]}')])
    factory.backend = lambda _: NativeBackend(router, model="local")
    result = await factory.plan(str(root), "One change", "local", "off")
    assert result["usage"]["calls"] == 6
    assert len(result["assignments"]) == 1
    assert "JSON plan now" in router.seen[-1][-1]["content"]


async def test_six_long_pattern_steps_fit_beside_the_project_request(setup):
    from unittest.mock import AsyncMock
    from kaos.harness import factory_patterns, factory_simple

    root, factory, _ = setup
    jobs = [dict(task="x" * 3000, label="y" * 60, criteria="z" * 500,
                 deliverable="d" * 300) for _ in range(6)]
    pattern = factory_patterns.save(factory.afs, "A long pattern", jobs, [], approved=True)
    guidance, _ = factory_simple._guidance(factory.afs, pattern["id"])
    factory._plan = AsyncMock(return_value={"assignments": []})
    await factory.plan(str(root), "g" * 4000, "local", "off", _guidance=guidance)
    assert guidance in factory._plan.await_args.args[1]


@pytest.mark.parametrize("stage", ["worker", "combined", "acceptance"])
async def test_empty_factory_evidence_stops_without_retry_or_credit(setup, stage):
    from tests._test_command import python_command

    root, factory, agents = setup
    # A runner can return success with no executable cases.
    skipped = f'{python_command()} -c "print(\'1 skipped in 0.05s\')"'
    agents["primary"] = Editor({"view.py": "ok = True\n"})
    agents["backup"] = Editor({"view.py": "ok = False\n"})
    task = dict(model="primary", task="Implement view.")
    if stage == "worker":
        task.update(acceptance=skipped, fallback="backup", auto_route=True)
    run = factory.start(str(root), "Improve view", [task],
                        skipped if stage == "combined" else VERIFY, "auto",
                        acceptance=skipped if stage == "acceptance" else "")
    await factory.wait(run["id"])
    assert run["state"] == "failed" and "no tests" in run["error"].lower()
    assert not agents["backup"].prompts
    assert not run.get("learned") and not run.get("recovery")
    assert not list(checks.entries(factory.bank, run["scope"]))
    assert (root / "view.py").read_text() == "import sqlite3\n"
    route = factory.route(run["scope"], task["task"], "primary", "backup", skipped)
    assert all(not score["trials"] for score in route["scores"].values())


async def test_combined_edits_explain_recovered_secondary_assertion(setup):
    root, factory, agents = setup
    (root / "offset.py").write_text("value = 0\n")
    test = FIX["test_resume.py"] + """    def test_resume_position(self):
        import offset
        self.assertLessEqual(advance(2, 4) + offset.value, 5, "KAOS_EXPECT:resume_limit")
"""
    agents["a"] = Editor({**FIX, "test_resume.py": test})
    seed = await build(root, factory, "a")
    await factory.apply(seed["id"], "auto")
    assert seed["state"] == "applied"
    (root / "test_resume.py").unlink()
    # Either edit on its own advances to 5. Together they advance to 6.
    agents["c"] = Editor({"offset.py": "value = 1\n"})
    agents["d"] = Editor({"resume.py": "def advance(a,b): return max(a,b) + int(a != b)\n"})
    run = await build(root, factory, "cd")
    assert run["state"] == "failed" and "Combined changes failed" in run["error"], run
    assert run["report"]["recovered"] == ["test_resume.py"]
    hit, = run["report"]["hits"]
    assert (hit["path"], hit["line"]) == ("test_resume.py", 8)
    message, = run["report"]["problems"]
    assert "Resume limit" in message and "absent on this branch" in message
    assert not (root / "test_resume.py").exists()
    assert (root / "offset.py").read_text() == "value = 0\n"
