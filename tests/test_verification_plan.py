import json
import pytest
from click.testing import CliRunner
from kaos.cli.factory import factory
from kaos.harness.verification_plan import discover, revise
from kaos.harness.mcp_tools import dispatch


def project(root):
    scripts = dict(test="touch should-never-run", lint="lint")
    scripts["test:integration"] = "integration"
    (root / "package.json").write_text(json.dumps(dict(scripts=scripts)))
    return discover(root)


@pytest.mark.parametrize(
    ("marker", "command"),
    [
        ("Cargo.toml", "cargo test"),
        ("go.mod", "go test ./..."),
        ("pom.xml", "mvn test"),
        ("Package.swift", "swift test"),
        ("conftest.py", "python -m pytest -q"),
    ],
)
def test_targets(tmp_path, marker, command):
    (tmp_path / marker).touch()
    assert discover(tmp_path)["verify"] == command
    assert discover(tmp_path, declined=True)["verify"] == ""
    assert discover(tmp_path, known="project")["verify"] == "project"


def test_changes(tmp_path):
    p = project(tmp_path)
    assert p["verify"] == "npm test" and p["acceptance"] == "npm run test:integration"
    assert revise(p, "Use lint as final") == {"acceptance": "npm run lint"}
    assert revise(p, "Remove the acceptance test") == {"acceptance": ""}
    assert revise(p, "Use integration as final") == {"acceptance": p["acceptance"]}
    assert revise(p, "Run it in 30 minutes")["schedule"]["delay"] == 30
    assert revise(p, "Run every 2 hours for 3 runs")["schedule"] == dict(
        delay=120, interval=120, count=3
    )
    assert revise(p, "reset")["verify"] == p["verify"]
    assert revise(p, 'On index.html click #Save then expect #result to say "Saved!"')["scenario"][
        "steps"
    ] == [{"click": "#Save"}, {"expect": "#result", "text": "Saved!"}]
    assert "should-never-run" not in json.dumps(p)
    assert not (tmp_path / "should-never-run").exists()
    (tmp_path / "pnpm-lock.yaml").touch()
    assert discover(tmp_path)["verify"] == "pnpm test"
    with pytest.raises(ValueError):
        revise(p, "use lint as main", locked=True)


@pytest.mark.parametrize(
    "message",
    [
        "run in 0 minutes",
        "every 10 minutes",
        "every 1 min for 10 runs",
        "every 10 minutes for 32 runs",
        "run in 50 days",
        "use lint; echo hello",
        "skip tests",
        "run now and approve",
        "skip final test and start now",
        'on ../x.html expect .ok to show "YES"',
    ],
)
def test_rejects_unknown_or_ambiguous(tmp_path, message):
    with pytest.raises(ValueError):
        revise(project(tmp_path), message)


def test_cli_and_mcp_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    project(tmp_path)
    r = CliRunner().invoke(
        factory,
        [
            "--db",
            str(tmp_path / "db"),
            "checks",
            "--cwd",
            str(tmp_path),
            "--change",
            "run in 20 minutes",
            "--change",
            "use lint as final",
        ],
    )
    assert r.exit_code == 0, r.output
    result = json.loads(r.output)
    assert result["acceptance"] == "npm run lint" and result["schedule"]["delay"] == 20
    preview = json.loads(
        dispatch(
            None,
            "harness_factory_workflow",
            dict(goal="build a cart", cwd=str(tmp_path), change="use lint as final"),
        )
    )
    assert preview["checks"]["acceptance"] == result["acceptance"]
    assert not (tmp_path / "should-never-run").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("correct", [False, True])
async def test_proposed_commands_catch_cart_regression(tmp_path, monkeypatch, correct):
    from pathlib import Path
    import shutil
    from kaos import Kaos
    from kaos.harness.factory import Factory
    from kaos.harness.workspace import detect_sandbox
    from tests.test_factory import Editor

    if not shutil.which("npm") or detect_sandbox() == "none":
        pytest.skip("requires npm and offline sandbox")
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "data"))
    root = tmp_path / "cart"
    shutil.copytree(Path(__file__).resolve().parents[1] / "examples/cart-checks", root)
    db = Kaos(str(tmp_path / "cart.db"))
    text = (
        "exports.signIn = (guest, saved) => "
        + ("saved.concat(guest)" if correct else "saved.slice()")
        + ";\n"
    )
    editor = Editor({"cart.cjs": text}, {})
    try:
        factory = Factory(db, lambda _: editor)
        proposal = factory.inspect(str(root), "off")["proposal"]
        run = factory.start(
            str(root),
            "Preserve guest cart on sign in",
            [dict(task="Update cart.cjs", model="local")],
            proposal["verify"],
            "off",
            acceptance=proposal["acceptance"],
        )
        await factory.wait(run["id"])
        assert run.get("exit") == 0, (run.get("error"), run.get("output"))
        assert run["gates"][0]["passed"] == correct
        assert run["state"] == ("review" if correct else "failed")
        assert all(proposal["acceptance"] not in p for p in editor.prompts)
    finally:
        db.close()
