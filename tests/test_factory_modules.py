"""Module contracts, trusted selection and public interfaces."""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.factory import factory
from kaos.harness import factory_modules as library
from kaos.harness import factory_patterns, factory_simple, specialists
from kaos.harness.mcp_tools import dispatch


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "project"
    folder.mkdir()
    db = Kaos(str(tmp_path / "db"))
    try:
        yield db, folder
    finally:
        db.close()


def test_version_changes_invalidate_previous_approval(project, monkeypatch):
    db, folder = project
    key = "saas"
    spec = library.MODULES[key]
    library.pin(db, str(folder), key, library.digest(spec), approved=True)
    monkeypatch.setitem(library.MODULES, key, dict(spec, revision=2))
    assert not factory_patterns.discover(db, "SaaS", folder)["suggested"]
    with pytest.raises(ValueError):
        library.pin(db, str(folder), key, library.digest(spec), approved=True)


def test_pin_is_scoped_and_inert(project, monkeypatch):
    db, root = project
    digest = library.describe("saas")["digest"]
    with pytest.raises(ValueError):
        library.pin(db, str(root), "saas", digest, approved=1)
    monkeypatch.setattr("subprocess.run", Mock(side_effect=AssertionError))
    library.pin(db, str(root), "saas", digest, approved=True)
    assert factory_patterns.discover(db, "Update pricing", root)["suggested"] == "saas"
    assert not factory_patterns.discover(db, "Update pricing", root.parent)["suggested"]
    assert not library.pin(db, str(root), "auto", None, approved=True)
    assert not factory_patterns.discover(db, "Update pricing", root)["suggested"]


def test_project_conflict_and_manual_selection(project):
    db, root = project
    assert factory_patterns.discover(db, "Build a SaaS", root)["suggested"] == "saas"
    (root / "model.py").touch()
    assert factory_patterns.discover(db, "Build a SaaS", root)["suggested"] == "saas"
    assert not factory_patterns.discover(db, "Build a SaaS and a mobile app", root)["suggested"]
    item = factory_patterns.preview(db, "saas")
    assert item["requires_approval"] and len(item["assignments"]) == 3
    for job in item["assignments"]:
        assert not {"model", "permissions", "verify", "acceptance", "hooks"} & job.keys()


def test_module_cli_and_mcp(project, monkeypatch):
    db, root = project
    monkeypatch.setenv("KAOS_HOME", str(root.parent / "kaos"))
    runner = CliRunner()

    def cli(*args):
        res = runner.invoke(
            factory, ["--db", str(root.parent / "db"), "modules", "--cwd", str(root), *args]
        )
        assert res.exit_code == 0, res.output
        return json.loads(res.output)

    for mod in cli()["modules"]:
        meta = json.loads(
            dispatch(db, "harness_factory_workflow", dict(goal="Inspect", module=mod["id"]))
        )
        assert meta["requires_approval"] and meta["digest"] == mod["digest"]
        assert cli(mod["id"], "--pin", mod["digest"], "--approve")["id"] == mod["id"]
        assert cli()["pinned"]["valid"]
        assert cli("--unpin", "--approve") == {}


@pytest.mark.asyncio
async def test_simple_uses_current_plan_even_when_example_files_exist(project):
    db, root = project
    for path in [
        "README.md",
        "acceptance.py",
        "smoke.py",
        "ledger.py",
        "metrics.py",
        "kaos_web.py",
    ]:
        (root / path).touch()
    plan = [dict(task="Build the customer portal.\nFiles: src/portal.ts", label="Portal", after=[])]
    service = Mock(
        afs=db, config={}, plan=AsyncMock(return_value=dict(assignments=plan, file_agents=True))
    )
    await factory_simple.start(
        service, str(root), "Build a multi-tenant SaaS", "local", "auto", approved=True
    )
    assert service.plan.await_args.args[1] == "Build a multi-tenant SaaS"
    prompt = service.plan.await_args.kwargs["_guidance"]
    assert "Data boundaries" in prompt and "ledger.py" not in prompt
    jobs = service.start.call_args.args[2]
    assert len(jobs) == 1 and jobs[0]["outputs"] == ["src/portal.ts"]
    assert jobs[0]["label"] == "Portal" and jobs[0]["role"] == "component"
    assert service.start.call_args.kwargs["acceptance"] == "python acceptance.py"


def test_unfamiliar_domain_composed_steps_and_revision(project):
    db, root = project
    job = dict(
        task="Collect a sample",
        label="Fieldwork",
        deliverable="Observation form",
        criteria="Check a missing coordinate",
        model="secret",
        tools=["shell"],
        verify="secret",
    )
    other = factory_patterns.preview(db, "mobile")["assignments"][1]
    saved = factory_patterns.save(db, "Survey", [job, other], ["wetlands"], approved=True)
    key = saved["id"]
    library.pin(db, str(root), key, saved["module"]["digest"], approved=True)

    def survey_guidance():
        match = factory_patterns.discover(db, "Survey the coast", root)["suggested"]
        return factory_simple._guidance(db, match)

    prompt, name = survey_guidance()
    assert name == "Survey" and "Fieldwork" in prompt and "missing coordinate" in prompt
    assert "secret" not in prompt and "shell" not in prompt
    assert "Application state" in prompt
    report = library.receipt(saved["assignments"])
    assert report[0]["title"] == "Fieldwork" and not report[0]["delivered"]
    mcp = dispatch(
        db, "harness_factory_workflow", dict(goal="Survey", patterns=True, cwd=str(root))
    )
    assert all(word not in mcp for word in ("Fieldwork", "coordinate", "Observation form"))
    replacement = factory_patterns.save(
        db, "Survey", [dict(job, criteria="Recheck dates")], [], approved=True, replace=key
    )
    assert not library.preference(db, root)["valid"]
    assert survey_guidance() == ("", None)
    with pytest.raises(ValueError):
        library.pin(db, str(root), replacement["id"], saved["module"]["digest"], approved=True)
    library.pin(db, str(root), replacement["id"], replacement["module"]["digest"], approved=True)
    assert "Recheck dates" in survey_guidance()[0]


def test_optional_specialization_and_review_changes():
    jobs = [dict(task="Edit only src/index.js.", criteria="Check focus")]
    assert library.auto_team(jobs, "verify", "verify") == jobs
    multi = [dict(task="Update docs.\nFiles: a.txt, b.txt")]
    assert library.auto_team(multi, "verify", "accept") == multi
    direct = library.auto_team(jobs, "verify", "accept")
    assert specialists.seal(direct) != specialists.seal([dict(direct[0], criteria="Check touch")])


@pytest.mark.parametrize("key", library.MODULES)
def test_edit_any_stage_with_no_implicit_execution(project, key):
    db, root = project
    item = factory_patterns.preview(db, key)
    jobs = item["assignments"]
    assert factory_patterns.extract(jobs) == jobs
    assert all(set(j) == {"label", "after", "task", "criteria", "deliverable"} for j in jobs)
    assert all(not j["after"] or max(j["after"]) <= i for i, j in enumerate(jobs))
    jobs[0]["task"] = "Custom experiment"
    assert factory_patterns.preview(db, key)["assignments"][0]["task"] != "Custom experiment"
    assert not list(root.iterdir())


@pytest.mark.parametrize("manifest", ["Cargo.toml", "mix.exs", "widgets.custom", "go.mod"])
def test_auto_preserves_unfamiliar_stack(tmp_path, manifest):
    from kaos.harness import factory_environment as env

    (tmp_path / manifest).touch()
    goal = "Extend a SaaS"
    delivery = env.plan(tmp_path, goal, probe=False)
    assert delivery["targets"][0]["kind"] == "manual"
    assert "kaos_web.py" not in env.planning_goal(goal, delivery)
    override = env.plan(tmp_path, goal, "python-web", probe=False)
    assert "kaos_web.py" in env.planning_goal(goal, override)


@pytest.mark.asyncio
async def test_pin_changes_during_planning_stop_execution(project):
    db, root = project
    library.pin(db, str(root), "mobile", library.describe("mobile")["digest"], approved=True)

    async def change(*args, _guidance):
        assert "Application state" in _guidance
        library.pin(db, str(root), "auto", None, approved=True)
        return dict(assignments=[dict(task="Build")])

    service = Mock(afs=db, config={}, plan=change)
    with pytest.raises(ValueError, match="pattern changed"):
        await factory_simple.start(
            service, str(root), "Field survey", "local", "auto", approved=True
        )
    service.start.assert_not_called()


@pytest.mark.asyncio
async def test_general_bypasses_pin_and_auto_team_for_one_build(project):
    db, root = project
    library.pin(db, str(root), "game", library.describe("game")["digest"], approved=True)
    for name in ("smoke.py", "acceptance.py"):
        (root / name).touch()
    jobs = [
        dict(
            task="Edit only board.js.",
            label="Layout",
            criteria="Navigate with keyboard",
            deliverable="Board",
        )
    ]
    factory = Mock(
        afs=db, config={}, plan=AsyncMock(return_value=dict(file_agents=True, assignments=jobs))
    )
    await factory_simple.start(
        factory, str(root), "Improve navigation", "local", "auto", general=True, approved=True
    )
    assert factory.plan.await_args.args[1] == "Improve navigation"
    assert factory.start.call_args.args[2] == [dict(jobs[0], after=[], model="local")]
    assert library.preference(db, root) == dict(id="game", valid=True)


@pytest.mark.asyncio
async def test_stage_review_reaches_worker_and_result(project, monkeypatch):
    import subprocess
    from kaos.harness.factory import Factory
    from kaos.harness.workspace import detect_sandbox
    from tests.test_factory import Editor

    if detect_sandbox() == "none":
        pytest.skip("requires offline sandbox")
    db, root = project
    monkeypatch.setenv("KAOS_HOME", str(root.parent / "home"))
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / "check.py").write_text(
        "from pathlib import Path\nassert Path('guide.md').read_text()=='South'\n"
    )
    agent = Editor({"guide.md": "South"})
    service = Factory(db, lambda _: agent)
    job = dict(
        task="Record the direction",
        model="local",
        label="Cartography",
        criteria="Check orientation",
        deliverable="Trail guide",
    )
    run = service.start(str(root), "Write a field guide", [job], "python3 -B check.py", "off")
    await service.wait(run["id"])
    assert run["state"] == "review", run.get("error")
    assert "Check orientation" in agent.prompts[0] and "Trail guide" in agent.prompts[0]
    assert run["result"]["handoffs"][0]["title"] == "Cartography"
    assert not (root / "guide.md").exists()


def test_notes_and_local_database_do_not_choose_an_application_stack(tmp_path):
    from kaos.harness.factory_environment import plan

    for name in ("guide.pdf", "notes.md", "survey.csv", "local.db", "local.db-wal"):
        (tmp_path / name).touch()
    (tmp_path / "home").mkdir()
    assert [
        t["kind"] for t in plan(tmp_path, "Build for iOS and Android", probe=False)["targets"]
    ] == ["ios", "android"]


def test_named_stages_are_independent_of_a_legacy_filename():
    from kaos.harness import evolution

    job = dict(
        label="Cartographer", model="local", outputs=["model.py"], task="Draw the survey area."
    )
    other = dict(job, label="Print designer")
    assert evolution._role(job) == "component"
    assert evolution.identity({}, job, "test", "check") != evolution.identity(
        {}, other, "test", "check"
    )


@pytest.mark.parametrize("key", library.MODULES)
@pytest.mark.asyncio
async def test_pinned_pattern_never_reduces_the_request_limit(project, key):
    db, root = project
    library.pin(db, str(root), key, library.describe(key)["digest"], approved=True)
    (root / "smoke.py").touch()
    plan = AsyncMock(return_value=dict(assignments=[dict(task="Build it")]))
    service = Mock(afs=db, config={}, plan=plan)
    request = "Start ".ljust(3996, "x") + " end"
    await factory_simple.start(service, str(root), request, "local", "off", approved=True)
    assert plan.await_args.args[1] == service.start.call_args.args[1] == request
    assert library.MODULES[key]["assignments"][0]["label"] in plan.await_args.kwargs["_guidance"]
