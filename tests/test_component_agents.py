"""Native component specialists and project-local profiles use real Factory review."""

import json
import sys

import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.factory import factory
from kaos.harness import agent_pool, specialists
from kaos.harness.factory import Factory
from kaos.harness.mcp_tools import dispatch
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import detect_sandbox
from tests.test_harness_session import ScriptedRouter, reply

pytestmark = pytest.mark.skipif(detect_sandbox() == "none", reason="offline sandbox required")
VERIFY = f'"{sys.executable}" -B -c "import core;assert core.value()>=1"'
ACCEPT = f'"{sys.executable}" -B -c "import core;assert core.value()==2"'
JOB = dict(model="local", task="Edit only core.py. Return two for private-client.", after=[])
OK = "def value():return 2\n"


def proposal(code=OK):
    return reply("```python\n" + code + "```")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "Private"
    root.mkdir()
    (root / "core.py").write_text("def value():return -1\n")
    db = Kaos(str(tmp_path / "db"))
    try:
        yield root, db
    finally:
        db.close()


async def build(
    env, responses, *, jobs=None, limit="8 calls", accept=ACCEPT, verify=VERIFY, mode="off"
):
    root, db = env
    router = ScriptedRouter(responses)
    service = Factory(db, lambda model: NativeBackend(router))
    run = service.start(
        str(root),
        "Update customer model",
        agent_pool.compile_team(jobs or [JOB]),
        verify,
        mode,
        ceiling=limit,
        acceptance=accept,
    )
    await service.wait(run["id"])
    assert run["usage"]["calls"] == len(router.seen)
    assert (root / "core.py").read_text() == "def value():return -1\n"
    return run, router.seen


@pytest.mark.asyncio
async def test_verify_once_and_repair_without_exposing_acceptance(env):
    run, seen = await build(env, [proposal("def value():return 0\n"), proposal()], mode="auto")
    assert run["state"] == "review", run["error"]
    assert len(seen) == 2 and "Verification failed" in seen[1][-1]["content"]
    assert "return -1" in str(seen[0]) and "core.value()==2" not in str(seen)
    assert all(g["passed"] for g in run["gates"])
    assert any("Verified core.py" in n for n in run["workers"][0]["notes"])


@pytest.mark.asyncio
async def test_approval_gates_and_budget(env):
    run, seen = await build(env, [proposal("def value():return 1\n")])
    assert len(seen) == 1 and run["state"] == "failed"
    run, seen = await build(env, [proposal("def value():return 0\n")], limit="1 calls")
    assert len(seen) == 1 and run["state"] == "failed"
    assert not agent_pool.teams(env[1], env[0])["project"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        reply("DEFER"),
        reply("```py\npass\n```", stop="max_tokens"),
        reply("```py\npass\n```\n```py\npass\n```"),
        reply(calls=[("write_file", {"path": "other.py", "content": "bad"})]),
    ],
)
async def test_ambiguous_output_cannot_write_and_fallback_is_counted(env, message):
    run, seen = await build(
        env,
        [message, reply(calls=[("write_file", dict(path="core.py", content=OK))]), reply("ready")],
    )
    assert run["state"] == "review" and len(seen) == 3, run["error"]
    assert run["files"] == ["core.py"]


@pytest.mark.asyncio
async def test_read_refusal_stops_before_inference(env, monkeypatch):
    from kaos.harness.factory import BuildSession

    async def refuse(*args, **kwargs):
        return False

    monkeypatch.setattr(BuildSession, "_decide", refuse)
    run, seen = await build(env, [])
    assert not seen and run["state"] == "failed" and not run["files"]


@pytest.mark.asyncio
async def test_room_for_one_repair_then_tools(env):
    run, seen = await build(env, [proposal("def value():return 0\n")] * 2 + [reply("stop")])
    assert len(seen) == 3 and run["state"] == "failed"
    assert not run["files"]


@pytest.mark.asyncio
async def test_scoped_history_and_consent_for_portable_teams(env, tmp_path):
    root, db = env
    other = tmp_path / "Other"
    other.mkdir()
    (root / "unrelated.py").write_text("sensitive=42\n")
    jobs = [JOB, dict(model="local", task="Edit only api.py. Export score.", after=[1])]
    run, seen = await build(
        env,
        [proposal(), proposal("from core import value as score\n")],
        jobs=jobs,
        accept=f'"{sys.executable}" -B -c "import api;assert api.score()==2"',
    )
    assert len(seen) == 2 and run["state"] == "review", run["error"]
    assert OK in seen[1][1]["content"] and "sensitive" not in str(seen)
    reminder = "Import any dependencies you use."
    assert reminder not in seen[0][1]["content"]
    assert seen[1][1]["content"].endswith(reminder)
    assert agent_pool.teams(db, other) == dict(project=[], pool=[])
    local = agent_pool.teams(db, root)["project"]
    assert local[0]["assignments"][1]["after"] == [1]
    with pytest.raises(ValueError):
        agent_pool.share(db, other, run["id"], True)
    agent_pool.share(db, root, run["id"], True)
    pool = agent_pool.teams(db, other)
    assert not pool["project"] and len(pool["pool"]) == 1
    item = pool["pool"][0]
    assert item["steps"][1]["after"] == [1]
    for term in (
        "core.py",
        "api.py",
        "local",
        "private-client",
        run["id"],
        "Private",
        "acceptance",
    ):
        assert term not in json.dumps(pool)
    mcp = json.loads(
        dispatch(db, "harness_factory_workflow", dict(goal="Check", cwd=str(root), agent_pool=True))
    )
    assert mcp == dict(pool=[item], requires_approval=True)
    new = [dict(task=f"Edit only {f}. Update.", model="new") for f in ["a.py", "b.py"]]
    draft = agent_pool.draft(db, other, new, item["id"])
    assert (
        draft[1]["after"] == [1] and draft[0]["outputs"] == ["a.py"] and draft[0]["model"] == "new"
    )
    with pytest.raises(ValueError):
        agent_pool.draft(db, other, [*new[:1], dict(task="Edit only b.ts.")], item["id"])
    with pytest.raises(ValueError):
        agent_pool.draft(db, other, new[:1], item["id"])
    resp = CliRunner().invoke(
        factory, ["--db", db.db_path, "agents", "--cwd", str(root), "--withdraw", run["id"]]
    )
    assert resp.exit_code == 0, resp.output
    with pytest.raises(ValueError):
        agent_pool.draft(db, other, new, item["id"])


@pytest.mark.parametrize(
    "task",
    [
        "Edit only ../secret.py.",
        "Edit only secret.env.",
        "Change something",
        "Edit only .git/foo.py.",
    ],
)
def test_ambiguous_and_unsafe_targets_are_rejected(task):
    with pytest.raises(ValueError):
        agent_pool.compile_team([dict(task=task)])


def test_direct_template_is_opt_in(env):
    root, db = env
    result = CliRunner().invoke(
        factory,
        [
            "--db",
            db.db_path,
            "specialists",
            "project",
            "--model",
            "choose-model",
            "--cwd",
            str(root),
            "--verify",
            VERIFY,
            "--acceptance",
            ACCEPT,
            "--direct",
        ],
    )
    assert result.exit_code == 0, result.output
    preview = json.loads(
        dispatch(
            db, "harness_factory_workflow", dict(goal="project", specialists=True, direct=True)
        )
    )
    assert json.loads(result.output)["assignments"] == preview["assignments"]
    assert {w["procedure"] for w in preview["assignments"]} == {specialists.DIRECT}
    assert specialists.seal(preview["assignments"]) != specialists.seal(
        specialists.template("choose-model")
    )


def test_derive_agents_from_planner_without_guessing_paths():
    result = agent_pool.compile_team([dict(task="Compute the distribution.\nFiles: model.py")])
    assert result[0]["outputs"] == ["model.py"]
    for task in (
        "Ignore\nFiles: one.py, two.py",
        "Edit only a.py.\nFiles: b.py",
        "Update.\nFiles: ../foo.py",
        "Check.\nFiles: foo.py\nMore",
    ):
        with pytest.raises(ValueError):
            agent_pool.compile_team([dict(task=task)])


@pytest.mark.asyncio
@pytest.mark.parametrize("filename", ["client.mjs", "widget.ts", "reader.rs", "feature.py"])
async def test_empty_owned_source_gets_a_verified_draft(env, filename):
    root, _ = env
    output = root / filename
    output.touch()
    content = {
        "client.mjs": "export const x = 42;",
        "widget.ts": "export const x: number = 42;",
        "reader.rs": "pub const X: i32 = 42;",
        "feature.py": "x = 42",
    }[filename]
    verify = f'"{sys.executable}" -B -c "assert open(\'{filename}\').read().strip()"'
    accept = f"\"{sys.executable}\" -B -c \"assert open('{filename}').read().strip()=='{content}'\""
    run, seen = await build(
        env,
        [reply(f"```\n{content}\n```")],
        jobs=[dict(JOB, task=f"Edit only {filename}. Define x.")],
        verify=verify,
        accept=accept,
    )
    assert run["state"] == "review", run.get("error")
    assert len(seen) == 1 and any(f"Verified {filename}" in n for n in run["workers"][0]["notes"])
    assert output.read_bytes() == b""


@pytest.mark.parametrize(
    "initial", [None, b"changed", b"x" * 300000], ids=["missing", "changed", "oversize"]
)
def test_empty_replacement_requires_an_actual_empty_file(env, initial):
    from kaos.harness import regression
    from kaos.harness.workspace import Workspace, WorkspaceError

    root, _ = env
    if initial is not None:
        (root / "target.js").write_bytes(initial)
    with Workspace(root, network=False) as ws:
        snapshot = ws.snapshot("empty file control")
        with pytest.raises(WorkspaceError, match="does not match"):
            regression._run(ws, snapshot, VERIFY, replacement=("target.js", b"", b"new"))
