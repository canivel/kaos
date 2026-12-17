"""Preview planning must not spend calls, install software, or substitute another target."""

import json
from unittest.mock import Mock

import pytest

from kaos.harness import factory_environment as env
from kaos.harness.factory_result import describe
from kaos.harness.factory_targets import _data


@pytest.mark.parametrize(
    ("goal", "kind"),
    [
        ("Make a game", "static"),
        ("Make a multiplayer game", "node"),
        ("Build a SaaS", "python-web"),
        ("Train a regression model", "python"),
        ("Make an iPhone app", "ios"),
        ("Build an Android app", "android"),
        ("Make an app using Flutter", "manual"),
    ],
)
def test_goal_sets_delivery_before_work(tmp_path, goal, kind):
    result = env.plan(tmp_path, goal, probe=False)
    assert result["targets"][0]["kind"] == kind
    assert result["targets"][0]["check"]
    assert not list(tmp_path.iterdir())


def test_gated_mobile_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(env.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(env, "_ios_runtime", lambda: False)
    monkeypatch.setattr(env, "android_paths", lambda: (tmp_path, [], [], [], None))
    for goal in ("Build an iOS app", "Build an iOS and Android app"):
        plan = env.plan(tmp_path, goal)
        assert not plan["ready"] and plan["targets"][0]["kind"] == "ios"
        assert "Xcode" in plan["targets"][0]["missing"][0]
    assert len(plan["targets"]) == 2
    assert "SDK Manager" in " ".join(plan["targets"][1]["missing"])
    monkeypatch.setattr(
        env, "tools", lambda kind, probe: [] if kind == "android" else ["Xcode missing"]
    )
    assert env.plan(tmp_path, "Build a mobile app")["targets"][0]["kind"] == "android"
    assert not env.plan(tmp_path, "Build an iOS app")["ready"]


def test_project_metadata_and_user_choice(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    assert env.plan(tmp_path, "Fix the page")["targets"][0]["kind"] == "manual"
    assert env.plan(tmp_path, "Fix the page", "static")["targets"][0]["kind"] == "static"
    with pytest.raises(ValueError):
        env.plan(tmp_path, "Anything", "./run.sh")


def test_metadata_mode_never_calls_tools(tmp_path, monkeypatch):
    from kaos import Kaos
    from kaos.harness.mcp_tools import dispatch

    monkeypatch.setattr(env.subprocess, "check_output", Mock(side_effect=AssertionError))
    monkeypatch.setattr(env, "detect_sandbox", Mock(side_effect=AssertionError))
    db = Kaos(str(tmp_path / "runs.db"))
    try:
        for goal in ("Data science", "iOS app", "Multiplayer game"):
            response = json.loads(
                dispatch(
                    db,
                    "harness_factory_workflow",
                    dict(goal=goal, cwd=str(tmp_path), environment=True),
                )
            )
            assert response["targets"] and not response["probed"]
            assert str(tmp_path) not in str(response)
    finally:
        db.close()


def test_dual_native_preview_and_model_contract():
    data = {"MainActivity.java": "package io.demo;", "Main.swift": "@main struct Demo {}"}
    assert describe(data, dict(files=list(data)), "")["runtimes"] == ["ios", "android"]
    for invalid in ([1], dict(x=float("nan")), dict(x=[1]), dict(x="A" * 600)):
        with pytest.raises(ValueError):
            _data(invalid)


def test_server_preview_uses_certificate_store_in_packaged_app(monkeypatch):
    from kaos.harness import factory_preview

    certifi = pytest.importorskip("certifi")
    context = Mock()
    monkeypatch.setattr(factory_preview.sys, "frozen", True, raising=False)
    monkeypatch.setattr(factory_preview.ssl, "create_default_context", lambda: context)

    def offline(*args, **kwargs):
        assert kwargs["context"] is context
        raise OSError("offline")

    monkeypatch.setattr(factory_preview.urllib.request, "urlopen", offline)
    with pytest.raises(OSError, match="offline"):
        factory_preview._ws(None)
    context.load_verify_locations.assert_called_once_with(cafile=certifi.where())


def test_does_not_mistake_mac_stubs_for_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(env.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(env.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(env.Path, "is_file", lambda path: False)
    monkeypatch.setattr(env.Path, "glob", lambda path, pattern: iter(()))
    assert not env.runner_available("python3")
    assert not env.runner_available("javac")
    assert not env.plan(tmp_path, "Build a SaaS")["ready"]


def test_node_preflight_checks_actual_runner(tmp_path, monkeypatch):
    monkeypatch.setattr(env.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(env.os, "access", lambda *args: True)
    monkeypatch.setattr(env, "node_runtime", lambda: None)
    fake = Mock(return_value="v24.0.0")
    monkeypatch.setattr(env.subprocess, "check_output", fake)
    assert not env.plan(tmp_path, "Build a multiplayer game")["ready"]
    fake.assert_not_called()
    monkeypatch.setattr(env, "node_runtime", lambda: tmp_path / "node")
    assert not env.plan(tmp_path, "Build a multiplayer game")["ready"]
    fake.return_value = "v26.1.2"
    assert env.plan(tmp_path, "Build a multiplayer game")["ready"]


def test_keep_requested_runtime_instead_of_forcing_standard_library(tmp_path):
    for goal in ("Build a SaaS with Flask", "Use Express.js for a game"):
        assert env.plan(tmp_path, goal)["targets"][0]["kind"] == "manual"
    (tmp_path / "pubspec.yaml").touch()
    assert env.plan(tmp_path, "Improve the mobile app")["targets"][0]["kind"] == "manual"


@pytest.mark.parametrize("name", ["plan.json", "team-plan.json", "release_plan.JSON", "plan-v2.json"])
def test_plan_metadata_preserves_platform_checks(tmp_path, monkeypatch, name):
    (tmp_path / name).write_text('{"goal":"Build a game"}')
    (tmp_path / "research.pdf").touch()
    monkeypatch.setattr(env.platform, "system", lambda: "Linux")
    monkeypatch.setattr(env.Path, "open", Mock(side_effect=AssertionError("read file")))
    result = env.plan(tmp_path, "Make an iOS app for a tablet")
    assert not result["ready"]
    assert result["targets"][0]["kind"] == "ios"
    assert "Use a Mac" in result["targets"][0]["missing"][0]
    assert env.plan(tmp_path, "Build a dashboard", probe=False)["targets"][0]["kind"] == "static"


@pytest.mark.parametrize("name", ["package.json", "planet.json", "terraform.tf.json", "server.ts"])
def test_saved_plan_does_not_override_an_existing_project(tmp_path, name):
    (tmp_path / "plan.json").touch()
    (tmp_path / name).touch()
    assert env.plan(tmp_path, "Build an iOS app", probe=False)["targets"][0]["kind"] == "manual"
    explicit = env.plan(tmp_path, "Build an iOS app", "ios", probe=False)
    assert explicit["targets"][0]["kind"] == "ios"


def test_mcp_can_preview_an_explicit_target_without_a_runner(tmp_path, monkeypatch):
    from kaos import Kaos
    from kaos.harness.mcp_tools import dispatch

    (tmp_path / "package.json").touch()
    monkeypatch.setattr(env.subprocess, "check_output", Mock(side_effect=AssertionError))
    db = Kaos(str(tmp_path / "runs.db"))
    try:
        data = dict(goal="Build an app", cwd=str(tmp_path), environment=True, target="ios")
        result = json.loads(dispatch(db, "harness_factory_workflow", data))
        assert result["choice"] == "ios" and not result["probed"]
        assert result["targets"][0]["kind"] == "ios"
        assert str(tmp_path) not in str(result)
    finally:
        db.close()


def test_mcp_preview_choices_match_the_application():
    from kaos.harness.mcp_tools import TOOLS, dispatch

    tool = next(t for t in TOOLS if t["name"] == "harness_factory_workflow")
    assert set(tool["input_schema"]["properties"]["target"]["enum"]) == set(env.TARGETS)
    with pytest.raises(ValueError, match="environment preview"):
        dispatch(None, tool["name"], dict(goal="Launch", target="ios"))
    with pytest.raises(ValueError, match="Unknown preview"):
        dispatch(None, tool["name"], dict(goal="Launch", target="./run", environment=True))


@pytest.mark.parametrize("directive", [
    "Edit only src/tune.py, src/score.py.",
    "Only modify `src/state.ts`.",
    "Change only the file widgets/view.swift.",
    "Update only files: engine.js and draw.js.",
])
def test_scoped_requests_do_not_generate_preview_deliverables(tmp_path, directive):
    (tmp_path / "package.json").write_text("{}")
    goal = "Improve the game dashboard. " + directive
    plan = env.plan(tmp_path, goal, probe=False)
    assert [t["kind"] for t in plan["targets"]] == ["auto"]
    assert env.planning_goal(goal, plan) == goal
    selected = env.plan(tmp_path, goal, "static", probe=False)
    assert selected["targets"][0]["kind"] == "static"


def test_project_goal_with_only_in_description_still_gets_preview(tmp_path):
    goal = "Build a browser game. Only change the score on successful moves."
    assert env.plan(tmp_path, goal, probe=False)["targets"][0]["kind"] == "static"
