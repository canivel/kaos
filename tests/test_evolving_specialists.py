import json
import sys
import pytest
from kaos import Kaos
from kaos.harness import agent_pool, checks, evolution, specialists
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox, scope_key
from tests.test_factory import Editor

pytestmark = pytest.mark.skipif(detect_sandbox() == "none", reason="offline sandbox required")
VERIFY = f'"{sys.executable}" -B -c "import ast,pathlib;[ast.parse(p.read_text()) for p in pathlib.Path().glob(\'*.py\')]"'


def check(path):
    return f'"{sys.executable}" -B -c "import {path};assert {path}.price()==3"'


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    db = Kaos(str(tmp_path / "db"))
    (root / "calc.py").write_text("def old():return 0\ndef new():return 3\n")
    for path in ("one", "two", "three"):
        (root / f"{path}.py").write_text("import calc\ndef price():\n    return calc.old()\n")
    try:
        yield Factory(db, None), str(root)
    finally:
        db.close()


def job(path):
    return dict(task=f"Edit only {path}.py. Update price.", model="local")


async def deliver(project, path, choice="auto", mode="auto", command=None, code="new"):
    service, cwd = project
    service.backend = lambda _: Editor(
        {path + ".py": f"import calc\ndef price():\n    return calc.{code}()\n"}, {}
    )
    final = command or check(path)
    plan = evolution.select(service, cwd, [job(path)], VERIFY, final, choice)
    run = service.start(cwd, "Correct a price", plan["assignments"], VERIFY, mode, acceptance=final)
    await service.wait(run["id"])
    return run


@pytest.mark.asyncio
async def test_qualified_apply_freeze_and_project_boundaries(project, tmp_path):
    service, cwd = project
    run = await deliver(project, "one")
    assert run["state"] == "review", run["error"]
    ev = run["workers"][0]["evaluation"]
    assert ev["verdict"] == "verified" and ev["without"] == [1, 1] and ev["with_output"] == [0, 0]
    assert not evolution.overview(service, cwd)
    await service.apply(run["id"], "auto")
    assert not run["error"]
    status = evolution.overview(service, cwd)
    assert status[0]["verified"] == 1 and not status[0]["failed"]

    def source():
        return evolution.select(service, cwd, [job("one")], VERIFY, check("one"), "auto")[
            "selection"
        ][0]["source"]

    assert source() == "project"
    assert not evolution.overview(service, tmp_path)
    with pytest.raises(ValueError):
        evolution.freeze(service, tmp_path, ev["key"], True)
    evolution.freeze(service, cwd, ev["key"], True)
    assert source() == "frozen"
    evolution.freeze(service, cwd, ev["key"], False)
    assert source() == "project"
    service.config = {"models": {"local": {"model_id": "changed"}}}
    assert source() == "new"
    assert "calc" not in json.dumps(status)
    agent_pool.share(service.afs, cwd, run["id"], True)
    decision = evolution.select(
        service, tmp_path, [job("elsewhere")], VERIFY, check("elsewhere"), "review"
    )
    assert decision["selection"][0]["source"] == "pool" and "one.py" not in json.dumps(decision)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "choice,mode,active",
    [
        ("auto", "auto", True),
        ("review", "auto", False),
        ("auto", "review", False),
        ("evaluate", "auto", None),
    ],
)
async def test_learn_only_repeated_and_independently_verified(project, choice, mode, active):
    service, cwd = project
    for path in ("one", "two"):
        run = await deliver(project, path, choice, mode)
        assert run["state"] == "review", run["error"]
        await service.apply(run["id"], mode)
        assert not run["error"], run["error"]
        if path == "one":
            assert not run["learned"]
    entries = list(checks.entries(service.bank, scope_key(cwd), None))
    if active is None:
        assert not entries
        return
    assert len(entries) == 1
    assert entries[0][1]["status"] == ("active" if active else "pending")
    assert entries[0][0].target == "calc.old"


@pytest.mark.asyncio
async def test_constant_or_failed_gate_cannot_earn_credit(project):
    service, cwd = project
    run = await deliver(project, "one", command=f'"{sys.executable}" -B -c "pass"')
    assert run["workers"][0]["evaluation"]["verdict"] == "inconclusive"
    await service.apply(run["id"], "auto")
    assert not evolution.overview(service, cwd)
    bad = await deliver(project, "two", command=f'"{sys.executable}" -B -c "assert False"')
    assert bad["state"] == "failed" and evolution.overview(service, cwd)[0]["failed"] == 1
    draft = evolution.select(service, cwd, [job("two")], VERIFY, bad["acceptance"], "auto")
    assert draft["selection"][0]["source"] == "rollback"
    assert draft["assignments"][0]["procedure"] == specialists.DIRECT


def test_plan_is_inert_and_sealed(project):
    service, cwd = project
    jobs = [job("features"), dict(job("model"), after=[1])]
    auto = evolution.select(service, cwd, jobs, VERIFY, check("features"), "auto")
    review = evolution.select(service, cwd, jobs, VERIFY, check("features"), "review")
    assert [w["role"] for w in auto["assignments"]] == ["data", "model"]
    assert specialists.seal(auto["assignments"]) != specialists.seal(review["assignments"])
    assert not service.history()
    for invalid in ("off", None, "yes"):
        with pytest.raises(ValueError):
            evolution.select(service, cwd, jobs, VERIFY, check("features"), invalid)
    with pytest.raises(ValueError):
        service.start(cwd, "Goal", auto["assignments"], VERIFY, "off", acceptance=check("features"))


@pytest.mark.asyncio
async def test_independent_team_credit_and_new_file(project):
    service, cwd = project
    agents = {
        "local": Editor({"one.py": "def price():return 3\n"}),
        "other": Editor({"two.py": "def price():return 3\n"}),
        "extra": Editor({"bonus.py": "value=2\n"}),
    }
    service.backend = agents.__getitem__
    jobs = [
        job("one"),
        dict(job("two"), model="other"),
        dict(job("bonus"), model="extra", after=[1]),
    ]
    final = f'"{sys.executable}" -B -c "import one,bonus;assert one.price()==3 and bonus.value==2"'
    draft = evolution.select(service, cwd, jobs, VERIFY, final, "review")
    run = service.start(cwd, "Trial", draft["assignments"], VERIFY, "review", acceptance=final)
    await service.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert [w["evaluation"]["verdict"] for w in run["workers"]] == [
        "verified",
        "inconclusive",
        "verified",
    ]
    assert all("bonus.value" not in msg for agent in agents.values() for msg in agent.prompts)
    await service.apply(run["id"], "review")
    assert len(evolution.overview(service, cwd)) == 2


@pytest.mark.asyncio
async def test_frozen_draft_cannot_run_or_leak_to_mcp(project):
    from kaos.harness.mcp_tools import dispatch

    service, cwd = project
    run = await deliver(project, "one")
    await service.apply(run["id"], "auto")
    plan = evolution.select(service, cwd, [job("one")], VERIFY, check("one"), "auto")
    item = evolution.overview(service, cwd)[0]
    evolution.freeze(service, cwd, item["id"], True)
    with pytest.raises(ValueError, match="selection changed"):
        service.start(cwd, "Stale", plan["assignments"], VERIFY, "auto", acceptance=check("one"))
    data = dispatch(
        service.afs, "harness_factory_workflow", {"goal": "review", "cwd": cwd, "evolution": True}
    )
    assert json.loads(data)["specialists"][0]["frozen"]
    assert cwd not in data and "calc" not in data and "one.py" not in data
    with pytest.raises(ValueError, match="independent final acceptance"):
        service.start(cwd, "Invalid", plan["assignments"], VERIFY, "auto")


@pytest.mark.asyncio
async def test_new_draft_respects_active_rule(project):
    from types import SimpleNamespace

    service, cwd = project
    for file in ("one", "two"):
        run = await deliver(project, file)
        await service.apply(run["id"], "auto")
    session = SimpleNamespace(
        bank=service.bank, scope=scope_key(cwd), learning=True, check_mode="auto"
    )
    assert evolution.conflicts(session, "three.py", "import calc\ncalc.old()")
    assert not evolution.conflicts(session, "three.py", "import calc\ncalc.new()")
    session.check_mode = "off"
    assert not evolution.conflicts(session, "three.py", "import calc\ncalc.old()")


@pytest.mark.asyncio
async def test_two_verified_fixes_repair_third_agent_before_execution(project):
    from tests.test_component_agents import proposal
    from tests.test_harness_session import ScriptedRouter
    from kaos.harness.session import NativeBackend

    service, cwd = project
    for path in ("one", "two"):
        run = await deliver(project, path)
        await service.apply(run["id"], "auto")
    router = ScriptedRouter(
        [
            proposal("import calc\ndef price():return calc.old()\n"),
            proposal("import calc\ndef price():return calc.new()\n"),
        ]
    )
    service.backend = lambda model: NativeBackend(router)
    plan = evolution.select(service, cwd, [job("three")], VERIFY, check("three"), "auto")
    run = service.start(
        cwd, "Implement third price", plan["assignments"], VERIFY, "auto", acceptance=check("three")
    )
    await service.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert len(router.seen) == run["usage"]["calls"] == 2
    assert "Project check failed" in router.seen[1][-1]["content"]
    assert "calc.new" in router.seen[1][-1]["content"]
    assert "three.price()==3" not in str(router.seen)


def test_cli_selection_and_history(project, tmp_path):
    from kaos.cli.factory import factory
    from click.testing import CliRunner

    service, cwd = project
    draft = tmp_path / "plan.json"
    draft.write_text(
        json.dumps(
            dict(
                cwd=cwd,
                goal="Build",
                assignments=[job("model")],
                verify=VERIFY,
                acceptance=check("model"),
            )
        )
    )
    runner = CliRunner()
    args = ["--db", str(tmp_path / "cli.db"), "evolve"]
    result = runner.invoke(factory, args + ["--draft", str(draft)])
    assert result.exit_code == 0, result.output
    selected = json.loads(result.output)
    assert selected["selection"][0]["role"] == "model" and selected["requires_approval"]
    assert selected["assignments"][0]["evolution"] == "evaluate"
    assert json.loads(runner.invoke(factory, args + ["--cwd", cwd]).output) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "replies",
    [
        ("AssertionError: owner data", "ModuleNotFoundError: hidden-test-module"),
        ("OSError: [Errno 28] No space left on device",) * 2,
        ("Error: ENOSPC: no space left on device, open 'sensitive-path'",) * 2,
    ],
)
async def test_unreliable_negative_controls_do_not_award_levels(project, monkeypatch, replies):
    from types import SimpleNamespace
    from kaos.harness import regression

    run_check = regression._run
    launches = []

    def alternate(*args, **kwargs):
        result = run_check(*args, **kwargs)
        if result.returncode == 1 and len(launches) < 2:
            replacement = replies[len(launches)]
            launches.append(replacement)
            return SimpleNamespace(output=replacement, returncode=1)
        return result

    monkeypatch.setattr(regression, "_run", alternate)
    service, cwd = project
    run = await deliver(project, "one")
    assert run["state"] == "review" and launches == list(replies)
    evidence = run["workers"][0]["evaluation"]
    assert evidence["verdict"] == "inconclusive"
    assert evidence["reason"] == (
        "different_failures" if replies[0] != replies[1] else "runner_capacity"
    )
    assert evidence["without"] == [1, 1] and evidence["with_output"] == [0, 0]
    assert all(reply not in json.dumps(evidence) for reply in replies)
    await service.apply(run["id"], "auto")
    assert not evolution.overview(service, cwd)


@pytest.mark.asyncio
async def test_unavailable_runner_blocks_acceptance_without_blaming_agent(project):
    service, cwd = project
    command = f'"{sys.executable}" -B -c "raise OSError(28, \'No space left on device\')"'
    run = await deliver(project, "one", command=command)
    from pathlib import Path

    from kaos.harness.mcp_tools import dispatch
    from kaos.cli.factory import factory
    from click.testing import CliRunner

    data = json.loads(
        dispatch(service.afs, "harness_factory_show", {"cwd": cwd, "run_id": run["id"]})
    )
    assert data["workers"][0]["evaluation_reason"] == "runner_capacity"
    assert "No space left on device" not in json.dumps(data)
    cli = CliRunner().invoke(
        factory, ["--db", str(Path(cwd).parent / "db"), "show", run["id"], "--summary"]
    )
    assert cli.exit_code == 0, cli.output
    assert json.loads(cli.output)["evaluations"] == [
        {"worker": 1, "verdict": "inconclusive", "reason": "runner_capacity"}
    ]
    assert run["state"] == "failed" and "calc.old" in (Path(cwd) / "one.py").read_text()
    assert run["workers"][0]["evaluation"]["verdict"] == "inconclusive"
    assert not evolution.overview(service, cwd)


@pytest.mark.parametrize(
    "result",
    [
        "AssertionError: ENOSPC was not handled",
        "FileNotFoundError: [Errno 2] No such file or directory",
        "OSError: [Errno 280] domain failure",
        "assert a memory error when the input is invalid",
    ],
)
def test_owner_assertions_are_not_machine_failures(result):
    assert evolution._failure_class(result) != "capacity"


def test_summary_ignores_unknown_record_fields():
    assert specialists.evaluation_summary({"role": "custom"}) == {}
    assert specialists.evaluation_summary({"evaluation": {"verdict": "custom owner text"}}) == {}
    data = {"evaluation": dict(verdict="inconclusive", reason="private message", output="raw data")}
    assert specialists.evaluation_summary(data) == {"verdict": "inconclusive"}
