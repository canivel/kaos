"""`kaos models`, and finding a conversation to resume, from the command line."""
import json

import pytest
from click.testing import CliRunner

from kaos.cli.main import cli
from kaos.harness import models


@pytest.fixture
def two(monkeypatch, tmp_path):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("KAOS_DB", str(tmp_path / "home" / "k.db"))
    (tmp_path / "home").mkdir()
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    monkeypatch.setattr(models, "_codex_ready", lambda: True)
    monkeypatch.setattr(models, "_codex_models", lambda: [
        {"id": "gpt-x", "label": "GPT X", "note": "fast"}])
    monkeypatch.setattr(models, "_codex_default", lambda: "gpt-x")
    monkeypatch.setattr(models, "_gemini_ready", lambda: False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return CliRunner()


def test_models_lists_what_is_here_and_the_default_order(two):
    out = json.loads(two.invoke(cli, ["--json", "models"]).output)
    assert out["order"] == ["claude:claude-sonnet-5-5", "codex:gpt-x"] and not out["chosen"]
    assert [m["position"] for m in out["models"]][:2] == [1, 2]
    assert out["signed_out"] == [{"family": "gemini", "label": "Gemini"}]


def test_choose_takes_numbers_and_explains_a_bad_answer(two):
    r = two.invoke(cli, ["models", "choose"], input="9 9\n2 1\n")
    assert r.exit_code == 0, r.output
    assert "Use numbers from 1 to 5" in r.output and "Order saved" in r.output
    assert models.saved_order() == ["codex:gpt-x", "claude:claude-sonnet-5-5"]
    # Enter keeps what is in use
    r = two.invoke(cli, ["models", "choose"], input="\n")
    assert models.saved_order() == ["codex:gpt-x", "claude:claude-sonnet-5-5"]


def test_use_sets_the_order_and_refuses_a_typo(two):
    r = two.invoke(cli, ["--json", "models", "use", "claude:haiku", "codex:gpt-x"])
    assert json.loads(r.output)["order"] == ["claude:claude-haiku-5-5", "codex:gpt-x"]
    bad = two.invoke(cli, ["models", "use", "claude:haiku", "gemini:nope"])
    assert bad.exit_code != 0 and "not a model available on this machine" in bad.output
    assert models.saved_order()[0] == "claude:claude-haiku-5-5"      # unchanged by the typo
    two.invoke(cli, ["models", "reset"])
    assert models.saved_order() == []


def test_nothing_signed_in_says_what_to_do(two, monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: None)
    monkeypatch.setattr(models, "_codex_ready", lambda: False)
    r = two.invoke(cli, ["models", "choose"])
    assert r.exit_code != 0 and "No model is available yet" in r.output


def test_continue_and_resume_explain_when_nothing_matches(two, tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    r = two.invoke(cli, ["chat", "--continue", "--cwd", str(project), "-p", "hi"])
    assert r.exit_code != 0 and "No earlier conversation in this folder yet" in r.output
    r = two.invoke(cli, ["chat", "--resume", "zzzz9999", "--cwd", str(project), "-p", "hi"])
    assert r.exit_code != 0 and "kaos sessions" in r.output
