import os
import json
import sys

import pytest
from click.testing import CliRunner

from kaos.cli.factory import factory
from kaos.harness.workspace import detect_sandbox


def test_approval_required(tmp_path):
    args = ["--db", str(tmp_path / "app.db")]
    spec = tmp_path / "plan.json"
    spec.write_text("{}")
    for operation in (["run", str(spec)], ["apply", "id"], ["resume", "id"]):
        result = CliRunner().invoke(factory, args + operation)
        assert result.exit_code == 2 and "--approve" in result.output


@pytest.mark.skipif(os.name != "nt" and detect_sandbox() == "none", reason="requires sandbox")
def test_run_review_apply(tmp_path, monkeypatch):
    from tests.test_factory import Editor

    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("kaos.cli.harness.get_router", lambda *_: None)
    monkeypatch.setattr(
        "kaos.harness.session.make_backend", lambda *a, **k: Editor({"item.py": "ready=True\n"})
    )
    root = tmp_path / "project"
    root.mkdir()
    (root / "item.py").write_text("ready=False\n")
    (root / "verify.py").write_text("import item\nassert item.ready\n")
    python = os.getenv("KAOS_TEST_PYTHON", sys.executable)
    prefix = ("& " if os.name == "nt" else "") + f'"{python}"'
    spec = tmp_path / "plan.json"
    spec.write_text(
        json.dumps(
            dict(
                cwd=str(root),
                goal="Enable the module",
                verify=prefix + " verify.py",
                assignments=[dict(model="local", task="Set ready to True.")],
            )
        )
    )

    def call(*args):
        result = CliRunner().invoke(factory, ["--db", str(tmp_path / "app.db"), *args])
        assert result.exit_code == 0, (result.output, result.exception)
        return json.loads(result.output)

    run = call("run", str(spec), "--approve")
    assert run["state"] == "review"
    assert "False" in (root / "item.py").read_text()
    assert call("list")[0]["id"] == run["id"]
    assert "item.py" in call("show", run["id"])["patch"]
    assert call("apply", run["id"], "--approve")["state"] == "applied"
    assert "True" in (root / "item.py").read_text()


def test_transitive_inputs_and_cycle():
    from kaos.harness.factory import _dependencies

    assert _dependencies([dict(after=[2, 3]), dict(after=[4]), dict(after=[4]), {}]) == {
        1: [4, 2, 3],
        2: [4],
        3: [4],
        4: [],
    }
    with pytest.raises(ValueError, match="Circular"):
        _dependencies([dict(after=[2]), dict(after=[1])])


@pytest.mark.parametrize(
    "source,test",
    [
        ("lib/count.js", "lib/count.test.js"),
        ("clock.go", "clock_test.go"),
        ("model.rb", "test_model.rb"),
        ("packs.py", "test_packs.py"),
    ],
)
def test_named_assignment_requires_two_unambiguous_paths(tmp_path, source, test):
    from kaos.harness.focused import assigned_target
    from kaos.harness.workspace import Workspace

    (tmp_path / source).parent.mkdir(exist_ok=True)
    (tmp_path / source).write_text("old")
    with Workspace(str(tmp_path)) as ws:
        prompt = f"Fix {source}. Add tests in {test}."
        assert assigned_target(ws, prompt).test == test
        assert not assigned_target(ws, prompt + " Review first.")
        assert not assigned_target(ws, prompt + " Also change other.py.")
        (tmp_path / test).write_text("existing")
        assert not assigned_target(ws, prompt)


def test_routing_ignores_mixed_incomplete_and_unrelated_evidence(tmp_path, monkeypatch):
    from kaos.harness.factory_evidence import choose

    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    args = [
        "--db",
        str(tmp_path / "test.db"),
        "route",
        "Fix a bug",
        "--model",
        "a",
        "--fallback",
        "b",
        "--acceptance",
        "python gate.py",
        "--cwd",
        str(tmp_path),
    ]
    result = CliRunner().invoke(factory, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["selected"] == "a"
    attempts = [
        dict(model="a", acceptance=dict(passed=False, exit=1)),
        dict(model="b", acceptance=dict(passed=True, exit=0), passed=True),
    ]
    worker = dict(task="Fix panel", acceptance="test", attempts=attempts)
    run = dict(state="applied", mode="auto", workers=[worker, worker])

    def route(rows):
        return choose(rows, "Fix model", "a", "b", "test")

    assert route([run])["selected"] == "a"
    assert route([run, run])["selected"] == "b"
    for data in (dict(mixed=True), dict(interrupted=True), dict(served="c"), dict(acceptance=None)):
        extra = dict(run, workers=[dict(worker, attempts=[attempts[0], dict(attempts[1], **data)])])
        assert route([run, extra])["selected"] == "a"
    for data in (dict(state="review"), dict(mode="off"), dict(state="stopped")):
        assert route([run, dict(run, **data)])["selected"] == "a"
    with pytest.raises(ValueError):
        choose([], "Fix", "a", "a", "test")


def test_plan_keeps_selected_acceptance_without_running_it(tmp_path, monkeypatch):
    from kaos.harness.session import NativeBackend
    from tests.test_harness_session import ScriptedRouter, reply

    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    (root / "owner.py").write_text("raise RuntimeError()\nassert render(['!x']) == ['x']\n")
    unit = dict(brief="Update rendering", files=["renderer.py"])
    router = ScriptedRouter([reply(json.dumps(dict(units=[unit])))])
    monkeypatch.setattr("kaos.cli.harness.get_router", lambda *_: router)
    monkeypatch.setattr(
        "kaos.harness.session.make_backend", lambda *a, **k: NativeBackend(router, model="local")
    )
    command = "python3 -B owner.py"
    args = [
        "--db", str(tmp_path / "app.db"), "plan", "Update rendering", "--model", "local",
        "--cwd", str(root), "--verify", "python -m pytest", "--acceptance", command,
    ]
    result = CliRunner().invoke(factory, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["acceptance"] == command
    assert len(router.seen) == 1 and '["render",[["!x"]],["x"]]' in str(router.seen[0])
