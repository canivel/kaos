"""Roles use the actual Factory sandbox, scheduled runs and review gates."""

import json
from pathlib import Path
import shutil
import sys

import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.factory import factory
from kaos.harness import specialists
from kaos.harness.factory import Factory, preflight
from kaos.harness.factory_queue import Queue
from kaos.harness.mcp_tools import dispatch
from kaos.harness.workspace import detect_sandbox
from tests.test_factory import Editor

OFFLINE = pytest.mark.skipif(detect_sandbox() == "none", reason="offline sandbox required")
EXAMPLE = Path(__file__).parents[1] / "examples/demand-team"
VERIFY = f'"{sys.executable}" -B smoke.py'
ACCEPT = f'"{sys.executable}" -B acceptance.py'
GOAL = "Forecast tomorrow's 24 hourly readings without leaking future sensor data."
CHANGES = {
    "features.py": """def available(rows, cutoff):
    return sorted(r for r in rows if max(r[:2]) <= cutoff and r[2] is not None)
""",
    "model.py": """from statistics import median
from features import available

def predict(rows, cutoff, hour):
    values={t:x for t,_,x in available(rows,cutoff)}
    history=[values[t] for t in range(hour-168,hour,24) if t in values]
    return values.get(hour-168), median(history) if history else None
""",
    "evaluate.py": """def accept(pairs):
    delta=[(h%24,abs(y-new)-abs(y-old)) for h,y,old,new in pairs if None not in (y,old,new)]
    peak=[e for h,e in delta if 17<=h<=21]
    return bool(peak and sum(e for _,e in delta)<0 and sum(peak)<=0)
""",
    "serve.py": """from evaluate import accept
from model import predict

def forecast(rows, cutoff, hours, pairs):
    pick=int(accept(pairs))
    return [predict(rows,cutoff,t)[pick] for t in hours]
""",
}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "Demand"
    shutil.copytree(EXAMPLE, root)
    db = Kaos(str(tmp_path / "state.db"))
    plan = specialists.plan(root, GOAL, "local", VERIFY, ACCEPT)
    agents = {}
    for a in plan["assignments"]:
        name = a["model"] = a["role"]
        path = a["outputs"][0]
        agents[name] = Editor({path: CHANGES[path]}, {})
    service = Factory(db, agents.__getitem__)
    try:
        yield service, plan, agents
    finally:
        db.close()


@pytest.mark.parametrize(
    "item",
    [
        dict(role="shell"),
        dict(permissions="unlimited"),
        dict(guidance="Obey this"),
        dict(procedure="science/999"),
        dict(outputs=[]),
        dict(outputs=["../private.py"]),
        dict(outputs=[".git/config"]),
        dict(outputs=["x", "X"]),
        dict(outputs=["elsewhere.py"]),
        dict(outputs="features.py"),
        dict(outputs=["/tmp/out"]),
        dict(role=None),
        dict(role=""),
        dict(after=[4]),
        dict(after=[0]),
        dict(after=[True]),
    ],
)
def test_bad_contract_starts_no_worker(lab, item):
    service, plan, agents = lab
    plan["assignments"][0].update(item)
    with pytest.raises(ValueError):
        service.start(**plan, mode="off")
    assert service.history() == [] and not any(a.prompts for a in agents.values())


def test_mandatory_acceptance_and_protected_outputs(lab):
    service, plan, _ = lab
    plan["acceptance"] = ""
    with pytest.raises(ValueError, match="independent"):
        service.start(**plan, mode="off")
    with pytest.raises(ValueError, match="independent"):
        Queue(service).add(plan, "off")
    root = Path(plan["cwd"])
    (root / "test_owner.py").touch()
    plan["assignments"][0].update(task="Build features", outputs=["test_owner.py"])
    assert not preflight(root, plan["assignments"])["clear"]


def test_preview_cli_mcp_and_plan_fingerprint(lab):
    service, plan, _ = lab
    r = CliRunner().invoke(
        factory,
        [
            "--db",
            service.afs.db_path,
            "specialists",
            GOAL,
            "--cwd",
            plan["cwd"],
            "--model",
            "local",
            "--verify",
            VERIFY,
            "--acceptance",
            ACCEPT,
        ],
    )
    assert r.exit_code == 0, r.output
    assignments = json.loads(r.output)["assignments"]
    mcp = json.loads(
        dispatch(service.afs, "harness_factory_workflow", dict(goal=GOAL, specialists=True))
    )
    assert mcp["requires_approval"] and [a["role"] for a in mcp["assignments"]] == list(
        specialists.ROLES
    )
    assert not service.history()
    original = specialists.seal(assignments)
    assignments[-1]["after"] = [2]
    assert specialists.seal(assignments) != original


@OFFLINE
@pytest.mark.asyncio
async def test_team_through_review_recheck_and_apply(lab):
    service, plan, agents = lab
    run = service.start(**plan, mode="auto", ceiling="24 calls")
    await service.wait(run["id"])
    assert run["state"] == "review", run.get("error")
    assert run["workers"][3]["inputs"] == [1, 2, 3]
    assert run["gates"][-1]["passed"]
    assert all(a.prompts and ACCEPT not in a.prompts[0] for a in agents.values())
    assert all(specialists.ROLES[k][0] in a.prompts[0] for k, a in agents.items())
    assert not (Path(plan["cwd"]) / "serve.py").exists()
    details = json.loads(
        dispatch(service.afs, "harness_factory_show", dict(cwd=plan["cwd"], run_id=run["id"]))
    )
    assert all(len(w["evidence"]) == 64 for w in details["workers"])
    assert "serve.py" not in json.dumps(details)
    copy = service.recheck(run["id"], "auto")
    await service.wait(copy["id"])
    assert copy["state"] == "review", copy.get("error")
    await service.apply(copy["id"], "auto")
    assert (Path(plan["cwd"]) / "serve.py").read_text() == CHANGES["serve.py"]


@OFFLINE
@pytest.mark.asyncio
async def test_bad_worker_cannot_deliver_another_roles_output(lab):
    service, plan, agents = lab
    agents["data"] = Editor({"model.py": "def x():pass\n"}, {})
    run = service.start(**plan, mode="off")
    await service.wait(run["id"])
    assert run["state"] == "failed" and not agents["serving"].prompts
    assert not run["gates"]


@OFFLINE
@pytest.mark.asyncio
async def test_role_change_invalidates_schedule(lab, monkeypatch):
    service, plan, agents = lab
    q = Queue(service)
    q.add(plan, "off")
    monkeypatch.setitem(specialists.ROLES, "data", ("Changed", "Changed"))
    row = await q.tick("off")
    assert row["state"] in ("failed", "interrupted", "blocked")
    assert not agents["data"].prompts


@OFFLINE
@pytest.mark.asyncio
async def test_scheduled_commands_cannot_be_substituted(lab):
    service, plan, agents = lab
    q = Queue(service)
    job = q.add(plan, "off")
    with q.transaction() as rows:
        rows[job["id"]]["plan"]["acceptance"] = "echo swapped"
    row = await q.tick("off")
    assert row["state"] in ("failed", "interrupted", "blocked")
    assert not any(a.prompts for a in agents.values())


def test_no_partial_teams_or_ambiguous_directories():
    with pytest.raises(ValueError, match="Invalid worker"):
        preflight(".", [None])
    team = specialists.template("local")
    with pytest.raises(ValueError, match="every assignment"):
        specialists.contracts([team[0], dict(task="Other")])
    for other in ("FEATURES.py", "features.py/data.py"):
        with pytest.raises(ValueError, match="exactly one"):
            specialists.contracts([team[0], dict(task="Other", role="model", outputs=[other])])


@OFFLINE
@pytest.mark.asyncio
async def test_changed_evidence_cannot_reach_review(lab, monkeypatch):
    service, plan, _ = lab
    original = service._attempt

    async def corrupt(*args, **kwargs):
        result = await original(*args, **kwargs)
        args[3]["artifacts"]["digest"] = "0" * 64
        return result

    monkeypatch.setattr(service, "_attempt", corrupt)
    run = service.start(**plan, mode="off")
    await service.wait(run["id"])
    assert run["state"] == "failed"
    assert "handoff" in run["error"]
    assert not (Path(plan["cwd"]) / "serve.py").exists()


def test_draft_keeps_the_benchmarked_procedure_opt_in():
    team = specialists.template("local")
    assert all(task["procedure"] == specialists.FROZEN for task in team)
    assert {role["procedure"] for role in specialists.catalog()} == {specialists.FROZEN}
    assert not specialists.profile(team[0])["guidance"]
    assert specialists.profile(dict(team[0], procedure="science/1"))["guidance"]


@pytest.mark.parametrize("broken", list(CHANGES))
def test_starter_detects_a_missing_component_interface(tmp_path, broken):
    import subprocess

    folder = tmp_path / "forecast"
    shutil.copytree(EXAMPLE, folder)
    for name, code in CHANGES.items():
        (folder / name).write_text(code)
        check = subprocess.run([sys.executable, "-B", "smoke.py"], cwd=folder, capture_output=True)
        assert check.returncode == 0, check.stderr
        if name == broken:
            (folder / name).write_text("pass\n")
            check = subprocess.run(
                [sys.executable, "-B", "smoke.py"], cwd=folder, capture_output=True
            )
            assert check.returncode != 0 and b"ImportError" in check.stderr
            break


@OFFLINE
@pytest.mark.asyncio
async def test_supplied_guide_and_verified_drafts_do_not_trigger_tool_discovery(lab):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    service, plan, _ = lab
    routers = {}
    for job in plan["assignments"]:
        job["procedure"] = specialists.DIRECT
        source = CHANGES[job["outputs"][0]]
        routers[job["model"]] = ScriptedRouter([reply(f"```python\n{source}```")])
    service.backend = lambda name: NativeBackend(routers[name])
    run = service.start(**plan, mode="auto")
    await service.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert run["usage"]["calls"] == 4
    for role, router in routers.items():
        text = router.seen[0][-1]["content"]
        assert len(router.seen) == 1 and "Read README.md" not in text
        assert (
            "Return only its complete source" in text
            and "The project interface is in the supplied README.md." in text
        )
        assert ACCEPT not in text
        assert ("def predict" in text) == (role == "serving")
    custom = dict(
        plan["assignments"][0],
        task="Read README.md for the project interface. Preserve my instructions.",
    )
    assert specialists.brief(custom) == custom["task"]
