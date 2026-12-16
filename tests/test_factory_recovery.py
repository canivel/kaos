"""Exercise worker recovery using real isolated checks and deterministic test doubles."""

import json
import sys
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.harness.factory import Factory
from kaos.harness.factory_recovery import diagnose, prepare
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import detect_sandbox
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply

VERIFY = f'"{sys.executable}" -B -c "import core"'
ACCEPT = f'"{sys.executable}" -B acceptance.py'


@pytest.fixture
def project(tmp_path, monkeypatch):
    if detect_sandbox() == "none":
        pytest.skip("Requires offline sandbox")
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "studio"
    root.mkdir()
    (root / "core.py").write_text("n=0\n")
    (root / "acceptance.py").write_text("import core\nassert core.n==2, 'HIDDEN_EVIDENCE'\n")
    db = Kaos(str(tmp_path / "db"))
    yield root, db
    db.close()


async def build(project, backend, retry=True, jobs=None, **options):
    root, db = project
    factory = Factory(db, backend)
    run = factory.start(
        str(root),
        "Work on the independent parts",
        jobs or [dict(task="Edit only core.py. Set the value to two.", model="a")],
        VERIFY,
        "off",
        acceptance=ACCEPT,
        retry_acceptance=retry,
        **options,
    )
    await factory.wait(run["id"])
    assert (root / "core.py").read_text() == "n=0\n"
    return run


@pytest.mark.asyncio
@pytest.mark.parametrize("retry,last", [(True, 2), (False, 2), (True, 3)])
async def test_retry_only_by_consent_without_disclosing_answers(project, retry, last):
    agent = Editor({"core.py": "n=1\n"}, {"core.py": f"n={last}\n"})
    result = await build(project, lambda _: agent, retry)
    assert result["state"] == ("review" if retry and last == 2 else "failed"), result["error"]
    assert len(agent.prompts) == 1 + retry
    assert "HIDDEN_EVIDENCE" not in str(agent.prompts) and "acceptance.py" not in str(agent.prompts)
    if retry:
        assert result["recovery"]["rerun"] == [1]
        assert result["recovery"]["status"] == ("passed" if last == 2 else "failed")
        assert len(result["gates"]) == 1
        assert "n=1" not in result["patch"]
    else:
        assert "recovery" not in result and result["diagnosis"]["category"] == "behavior"


@pytest.mark.asyncio
async def test_rebuild_dependent_chain_only(project):
    (project[0] / "acceptance.py").write_text("import core\nassert core.read()==2\n")
    agents = {
        "a": Editor(
            {"core.py": "def read(): return unknown()\n"}, {"core.py": "def read(): return 2\n"}
        ),
        "b": Editor({"ui.py": "import core\n"}, {"ui.py": "import core\n"}),
        "c": Editor({"other.py": "n=5\n"}),
    }
    result = await build(
        project,
        agents.__getitem__,
        jobs=[
            dict(task="Edit only core.py. Provide read.", model="a"),
            dict(task="Edit only ui.py. Integrate read.", model="b", after=[1]),
            dict(task="Edit only other.py. Update marker.", model="c"),
        ],
    )
    assert result["state"] == "review", result["error"]
    assert [len(a.prompts) for a in agents.values()] == [2, 2, 1]
    assert result["recovery"]["category"] == "dependency"
    assert result["recovery"]["rerun"] == [1, 2]
    assert "missing names" in agents["a"].prompts[-1]
    assert result["files"] == ["core.py", "other.py", "ui.py"]


@pytest.mark.asyncio
@pytest.mark.parametrize("full_turns", [True, False])
async def test_general_verified_handoff_and_scope(project, full_turns):
    router = ScriptedRouter(
        [
            reply(calls=[("write_file", dict(path="other.py", content="n=2\n"))]),
            reply(calls=[("write_file", dict(path="core.py", content="n=2\n"))]),
            reply("finished"),
        ]
    )
    result = await build(project, lambda _: NativeBackend(router), full_turns=full_turns)
    assert result["state"] == "review", result["error"]
    assert len(router.seen) == 2 + full_turns
    assert result["files"] == ["core.py"]
    assert "allows changes to core.py alone" in str(router.seen[1])


@pytest.mark.asyncio
async def test_failed_submission_continues_and_does_not_reset_budget(project):
    router = ScriptedRouter(
        [
            reply(calls=[("write_file", dict(path="core.py", content="bad syntax\n"))]),
            reply(calls=[("write_file", dict(path="core.py", content="n=1\n"))]),
        ]
    )
    result = await build(project, lambda _: NativeBackend(router), ceiling="2 calls")
    assert result["state"] == "failed"
    assert result["usage"]["calls"] == 2 and len(router.seen) == 2
    assert "recovery" not in result


def test_ambiguous_or_untrusted_failure_never_leaks_or_retries():
    run = dict(
        retry_acceptance=True,
        workers=[dict(files=["a.js"], number=1), dict(files=["b.js"], number=2)],
    )
    for output in ["User request with secrets", "file:///p/a.js:4:1\nfile:///p/b.js:3:4"]:
        info = diagnose(run, 0, dict(exit=1, output=output))
        assert info["worker"] is None and output not in json.dumps(info)
        assert not prepare(dict(run, diagnosis=info), SimpleNamespace(gate=lambda: None))
    for item in ["issue", "recheck_of", "approved_tree", "reconciled", "recovery"]:
        assert not prepare(dict(run, diagnosis=dict(worker=1, exit=1), **{item: True}), None)


@pytest.mark.asyncio
async def test_diagnostics_stay_redacted_for_mcp(project):
    from kaos.harness.mcp_tools import dispatch

    root, db = project
    edits = Editor({"core.py": "n=1\n"}, {"core.py": "n=2\n"})
    result = await build(project, lambda _: edits)
    args = dict(cwd=str(root), run_id=result["id"])
    data = json.loads(dispatch(db, "harness_factory_show", args))
    assert data["recovery"] == dict(
        worker=1, rerun=[1], category="behavior", status="passed", exit=1
    )
    assert "HIDDEN_EVIDENCE" not in json.dumps(data)
    assert "acceptance.py" not in json.dumps(data)
