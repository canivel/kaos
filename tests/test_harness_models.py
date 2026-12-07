"""Zero-config models for the KAOS agent."""
import pytest

pytest.importorskip("httpx")
from kaos.cli.harness import get_router, pick_agent  # noqa: E402
from kaos.harness import models  # noqa: E402
from kaos.harness.session import NativeBackend, make_backend  # noqa: E402


@pytest.fixture
def bare(monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: None)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_nothing_available(bare, monkeypatch):
    assert models.describe({}) == [] and models.router_for({}) is None
    monkeypatch.setattr("kaos.harness.acp.detect_agents",
                        lambda c=None: [{"name": "codex", "available": True}])
    assert pick_agent({}, None) == "codex"            # falls back to an installed agent


def test_claude_login_makes_the_kaos_agent_the_default(bare, monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    assert [m["name"] for m in models.describe({})] == ["claude-sonnet", "claude-opus"]
    router = get_router({})
    assert router.fallback_model == "claude-sonnet"
    cfg = router.models["claude-opus"]
    assert cfg.provider == "claude_code" and cfg.model_id == "opus"
    assert pick_agent({}, None) == "native"
    assert pick_agent({}, "codex") == "codex"         # an explicit choice still wins
    assert pick_agent({"harness": {"default_agent": "claude"}}, None) == "claude"
    b = make_backend("native:claude-opus", router=router)
    assert isinstance(b, NativeBackend) and b.model == "claude-opus"


def test_api_key_and_kaos_yaml(bare, monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert [m["name"] for m in models.describe({})] == ["claude-api"]
    assert models.router_for({}).models["claude-api"].provider == "anthropic"
    y = tmp_path / "kaos.yaml"
    y.write_text("models:\n  mine:\n    provider: local\n    vllm_endpoint: http://x/v1\n")
    cfg = {"_path": str(y), "models": {"mine": {}}}
    assert models.describe(cfg) == [{"name": "mine", "label": "mine", "source": "kaos.yaml"}]
    assert list(models.router_for(cfg).models) == ["mine"]     # config wins, nothing added


def _fake_cli(tmp_path, help_text):
    exe = tmp_path / "claude"
    exe.write_text(f"#!/bin/sh\ncat <<'X'\n{help_text}\nX\n")
    exe.chmod(0o755)
    return str(exe)


@pytest.mark.parametrize("help_text,expected", [
    ("  --tools <tools...>\n  --strict-mcp-config\n  --disallowedTools",
     ["--tools", "", "--strict-mcp-config"]),
    ("  --disallowedTools, --disallowed-tools <tools...>", ["--disallowedTools"]),
    ("nothing useful", []),
])
def test_the_nested_claude_gets_no_tools_of_its_own(tmp_path, monkeypatch, help_text, expected):
    """As a model for the KAOS agent the CLI must not act by itself: its edits
    and commands would skip KAOS's permissions, journal and sandbox."""
    from kaos.router.providers import ClaudeCodeProvider
    exe = _fake_cli(tmp_path, help_text)
    monkeypatch.setattr(ClaudeCodeProvider, "_find_claude", lambda self: exe)
    args = ClaudeCodeProvider()._isolation_args()
    assert args[:len(expected)] == expected
    if expected == ["--disallowedTools"]:
        assert "Bash" in args[1] and "Edit" in args[1] and "Write" in args[1]
