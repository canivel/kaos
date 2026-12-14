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
    for operation in (["run", str(spec)], ["apply", "id"]):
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
