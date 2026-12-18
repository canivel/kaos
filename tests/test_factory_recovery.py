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


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [False, True])
async def test_missing_export_recovers_only_approved_owner(project, retry):
    from kaos.harness.mcp_tools import dispatch

    root, db = project
    (root / "acceptance.py").write_text(
        "from core import requested_entry\nassert requested_entry() == 2\n"
    )
    agents = {
        "a": Editor(
            {"core.py": "def other():return 2\n"}, {"core.py": "def requested_entry():return 2\n"}
        ),
        "b": Editor({"unchanged.py": "pass\n"}),
    }
    run = await build(
        project,
        agents.__getitem__,
        retry,
        jobs=[
            dict(task="Edit only core.py. Implement the public function.", model="a"),
            dict(task="Edit only unchanged.py. Add an empty module.", model="b"),
        ],
    )
    assert run["state"] == ("review" if retry else "failed"), run["error"]
    assert len(agents["a"].prompts) == 1 + retry and len(agents["b"].prompts) == 1
    data = json.loads(dispatch(db, "harness_factory_show", dict(cwd=str(root), run_id=run["id"])))
    from click.testing import CliRunner
    from kaos.cli.factory import factory

    field = "recovery" if retry else "diagnosis"
    info = data[field]
    cli = CliRunner().invoke(
        factory, ["--db", str(root.parent / "db"), "show", run["id"], "--summary"]
    )
    assert cli.exit_code == 0, cli.output
    summary = json.loads(cli.output)
    assert summary[field] == info
    assert "gates" not in summary and "requested_entry" not in cli.output
    assert info["worker"] == 1 and info["reason"] == "missing_export"
    assert info["category"] == "dependency" and info["exit"] == 1
    if retry:
        assert info["rerun"] == [1] and info["status"] == "passed"
        assert "public name" in agents["a"].prompts[-1]
    for hidden in ("requested_entry", "acceptance.py", "ImportError"):
        assert hidden not in str(agents["a"].prompts) and hidden not in json.dumps(data)


def _source(command, output, files):
    run = dict(
        acceptance=command, workers=[dict(number=i, files=[p]) for i, p in enumerate(files, 1)]
    )
    return diagnose(run, 0, dict(exit=1, output=output))


def test_direct_import_matches_the_whole_module_not_its_basename():
    evidence = """Traceback (most recent call last):
  File "C:/Sample project/owner.py", line 2, in <module>
    from src.core import lookup
ImportError: cannot import name 'lookup' from 'src.core' (C:/Sample project/src/core.py)
"""
    files = ["core.py", "src/core.py"]
    result = _source("python -B owner.py", evidence.replace("/", "\\"), files)
    assert result == dict(worker=2, category="dependency", reason="missing_export", exit=1)
    for command, output, paths in [
        ("python other.py", evidence, files),
        ("python -c 'pass' owner.py", evidence, files),
        ("python owner.py", evidence.replace("project/src", "other/src"), files),
        ("python owner.py", evidence.replace("import lookup", "import another"), files),
        ("python owner.py", evidence, files + ["src/core.py"]),
        ("python owner.py", evidence + evidence, files),
        ("python owner.py", evidence + "more output", files),
    ]:
        assert _source(command, output, paths)["worker"] is None


def test_direct_module_import_restricts_the_failed_file(tmp_path):
    import shutil
    import subprocess

    root = tmp_path / "space in path"
    root.mkdir()
    (root / "api.mjs").write_text("export const wrong = 5;")
    (root / "owner.mjs").write_text("import {required} from './api.mjs';")
    files = ["api.mjs", "src/api.mjs"]
    sample = """file:///tmp/sample/owner.mjs:1
import {required} from './api.mjs';
        ^^^^^^^^
SyntaxError: The requested module './api.mjs' does not provide an export named 'required'
    at ModuleJob._instantiate (node:internal/modules/esm/module_job:226:21)
"""
    expected = dict(worker=1, category="dependency", reason="missing_export", exit=1)
    assert _source("node owner.mjs", sample, files) == expected
    for frame in [
        "    at async node:internal/modules/esm/loader:647:26",
        "    at TracingChannel.traceSync (node:diagnostics_channel:557:14)",
    ]:
        assert _source("node owner.mjs", sample + frame, files) == expected
    assert _source("node owner.mjs", sample + "    at /user/code.js:12:2", files)["worker"] is None
    if node := shutil.which("node"):
        result = subprocess.run(
            [node, "owner.mjs"], cwd=root, timeout=8, capture_output=True, text=True
        )
        assert result.returncode == 1
        assert _source("node owner.mjs", result.stderr, files) == expected
    nested = sample.replace("sample/owner", "sample/src/owner")
    assert _source("node src/owner.mjs", nested, files)["worker"] == 2
    for value in [
        sample.replace("./api", "../api"),
        sample.replace("./api", "./src/../api"),
        sample.replace("required", "other", 1),
        sample.replace("owner.mjs", "other.mjs"),
        sample.replace("required", "redacted text"),
        sample.replace("./api", "./other", 1),
        sample + sample,
    ]:
        assert _source("node owner.mjs", value, files)["worker"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("additional,expected", [("", 1), (", helpers.py", 2)])
async def test_model_file_list_can_finish_only_a_verified_single_file(project, additional, expected):
    router = ScriptedRouter([
        reply(calls=[("write_file", dict(path="core.py", content="n=2\n"))]),
        reply("finished"),
    ])
    jobs = [
        dict(task="Set the value to two.\nFiles: core.py" + additional, model="a"),
        dict(task="Document the value.\nFiles: guide.md", after=[1], model="b"),
    ]
    result = await build(
        project, lambda m: NativeBackend(router) if m == "a" else Editor({"guide.md": "Two"}),
        jobs=jobs,
    )
    assert result["state"] == "review", result["error"]
    assert len(router.seen) == expected
    assert set(result["files"]) == {"core.py", "guide.md"}


@pytest.mark.asyncio
async def test_empty_handoff_does_not_spend_a_retry(project, monkeypatch):
    from tests._test_command import python_command

    monkeypatch.setattr(sys.modules[__name__], "VERIFY",
                        f'{python_command()} -c "print(\'1 skipped in 0.01s\')"')
    router = ScriptedRouter([reply(calls=[("write_file", dict(path="core.py", content="n=2\n"))])])
    jobs = [dict(task="Edit only core.py. Set the value to two.", model="a", fallback="b")]
    run = await build(project, lambda _: NativeBackend(router), jobs=jobs)
    assert run["state"] == "failed" and "no tests" in run["error"].lower()
    assert len(run["workers"][0]["attempts"]) == len(router.seen) == 1
    assert not run.get("recovery")


@pytest.mark.asyncio
@pytest.mark.parametrize("inline", [False, True])
async def test_unbound_module_returns_to_same_worker_before_acceptance(project, inline):
    root, _ = project
    (root / "feature.py").touch()
    (root / "acceptance.py").write_text("from feature import value\nassert value()==2\n")
    jobs = [
        dict(task="Edit only core.py. Update n.", model="a"),
        dict(task="Edit only feature.py. Read n from core.", model="b", after=[1]),
    ]
    routers = {
        "a": ScriptedRouter([reply(calls=[("write_file", dict(path="core.py", content="n=2\n"))])]),
        "b": ScriptedRouter([
            reply(calls=[("write_file", dict(path="feature.py", content="def value(): return core.n\n"))]),
            reply(calls=[("edit_file", dict(path="feature.py", old_string="def value",
                                           new_string="import core\ndef value"))]) if inline else
            reply(calls=[("write_file", dict(path="feature.py", content="import core\ndef value(): return core.n\n"))]),
        ]),
    }
    run = await build(project, lambda name: NativeBackend(routers[name]), retry=False,
                      jobs=jobs, ceiling="3 calls")
    assert run["state"] == "review", run["error"]
    assert len(routers["a"].seen) == 1 and len(routers["b"].seen) == 2
    assert "references core without a binding" in str(routers["b"].seen[1])
    assert "recovery" not in run and run["usage"]["calls"] == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("batch,full_turns", [(True, False), (False, False), (False, True)])
async def test_group_submission_checks_all_files_and_preserves_full_turns(project, batch, full_turns):
    writes = [
        ("write_file", dict(path="core.py", content="n=2\n")),
        ("write_file", dict(path="helpers.py", content="x=1\n")),
    ]
    steps = [reply(calls=writes)] if batch else [reply(calls=[c]) for c in writes]
    expected = len(steps) + int(full_turns)
    router = ScriptedRouter([*steps, reply("finished")])
    jobs = [dict(task="Set both values.\nFiles: core.py, helpers.py", model="a")]
    run = await build(project, lambda _: NativeBackend(router), jobs=jobs, full_turns=full_turns)
    assert run["state"] == "review", run["error"]
    assert set(run["files"]) == {"core.py", "helpers.py"}
    assert len(router.seen) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["missing", "extra", "draft", "invalid", "owner"])
async def test_group_submission_does_not_bypass_checks(project, case):
    writes = [("write_file", dict(path="core.py", content="n=2\n"))]
    if case == "invalid":
        writes[0][1]["content"] = "invalid syntax\n"
    if case == "owner":
        writes[0][1]["content"] = "n=1\n"
    if case == "extra":
        writes.insert(0, ("write_file", dict(path="extra.py", content="pass\n")))
    if case == "draft":
        writes[0] = ("edit_file", dict(path="core.py", old_string="n=0", new_string="n=2"))
    if case != "missing":
        writes.append(("write_file", dict(path="helpers.py", content="x=1\n")))
    router = ScriptedRouter([*[reply(calls=[c]) for c in writes], reply("finished")])
    jobs = [dict(task="Set both values.\nFiles: core.py, helpers.py", model="a")]
    run = await build(project, lambda _: NativeBackend(router), retry=False, jobs=jobs)
    assert len(router.seen) == len(writes) + int(case != "owner")
    if case in ("invalid", "owner"):
        assert run["state"] == "failed", run["error"]
    else:
        assert run["state"] == "review", run["error"]
