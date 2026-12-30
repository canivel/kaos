"""Zero-config models for the KAOS agent."""
import json
import pytest

pytest.importorskip("httpx")
from kaos.cli.harness import get_router, pick_agent  # noqa: E402
from kaos.harness import models  # noqa: E402
from kaos.harness.session import NativeBackend, make_backend  # noqa: E402


@pytest.fixture
def bare(monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: None)
    monkeypatch.setattr(models, "_codex_ready", lambda: False)
    monkeypatch.setattr(models, "_gemini_ready", lambda: False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_nothing_available(bare, monkeypatch):
    assert models.describe({}) == [] and models.router_for({}) is None
    monkeypatch.setattr("kaos.harness.acp.detect_agents",
                        lambda c=None: [{"name": "codex", "available": True}])
    assert pick_agent({}, None) == "codex"            # falls back to an installed agent


def test_claude_login_makes_the_kaos_agent_the_default(bare, monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    assert [m["name"] for m in models.describe({})] \
        == ["claude:claude-sonnet-5-6", "claude:claude-opus-5-6", "claude:claude-fable-5-2",
            "claude:claude-haiku-5-5", "claude:claude-sonnet-5-5", "claude:claude-opus-5-5"]
    assert [m["label"] for m in models.describe({})][:2] == ["Sonnet 5.6", "Opus 5.6"]
    router = get_router({})
    assert router.fallback_model == "claude:claude-sonnet-5-6"
    cfg = router.models["claude:claude-opus-5-6"]
    assert cfg.provider == "claude_code" and cfg.model_id == "claude-opus-5-6"
    assert pick_agent({}, None) == "native"
    assert pick_agent({}, "codex") == "codex"         # an explicit choice still wins
    assert pick_agent({"harness": {"default_agent": "claude"}}, None) == "claude"
    b = make_backend("native:claude:opus", router=router)
    assert isinstance(b, NativeBackend) and b.model == "claude:opus"


def test_the_person_chooses_among_claude_codex_and_gemini(bare, monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    monkeypatch.setattr(models, "_codex_ready", lambda: True)
    monkeypatch.setattr(models, "_gemini_ready", lambda: True)
    monkeypatch.setattr(models, "_codex_default", lambda: "gpt-x")
    monkeypatch.setattr(models, "_codex_models", lambda: [])
    monkeypatch.setattr(models, "_gemini_models", lambda: ["auto", "gemini-2.5-pro"])
    cat = models.describe({})
    assert [m["name"] for m in cat if m["family"] != "claude"] \
        == ["codex:default", "gemini:auto", "gemini:gemini-2.5-pro"]
    assert next(m for m in cat if m["family"] == "codex")["label"] == "Codex default (gpt-x)"
    assert [f["family"] for f in models.custom_families({})] == ["claude", "codex", "gemini"]
    router = get_router({}, "native:codex:gpt-other")          # a typed model id
    assert router.models["codex:gpt-other"].provider == "codex_cli"
    assert router.models["codex:gpt-other"].model_id == "gpt-other"
    assert router.models["gemini:auto"].provider == "gemini_cli"
    from kaos.router.cli_models import CodexCLIProvider, GeminiCLIProvider
    assert isinstance(router.clients["codex:default"], CodexCLIProvider)
    assert isinstance(router.clients["gemini:auto"], GeminiCLIProvider)
    # names are not shell: odd ids and unknown families are refused
    assert models.model_config("codex:rm -rf /") is None
    assert models.model_config("mystery:x") is None
    monkeypatch.setattr(models, "_codex_ready", lambda: False)
    assert models.model_config("codex:default") is None


def test_codex_models_come_from_what_its_cli_listed(bare, monkeypatch, tmp_path):
    import json
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(models, "_codex_ready", lambda: True)
    (tmp_path / "config.toml").write_text('model = "gpt-b"\n')
    (tmp_path / "models_cache.json").write_text(json.dumps({"models": [
        {"slug": "gpt-b", "display_name": "GPT B", "description": "Older.", "visibility": "list",
         "priority": 2},
        {"slug": "gpt-a", "display_name": "GPT A", "description": "Newest.", "visibility": "list",
         "priority": 1},
        {"slug": "internal", "display_name": "x", "visibility": "hide", "priority": 0},
        {"slug": "bad id; rm", "display_name": "y", "visibility": "list", "priority": 0}]}))
    cat = models.describe({})
    assert [(m["name"], m["label"]) for m in cat] == [("codex:gpt-a", "GPT A"),
                                                      ("codex:gpt-b", "GPT B")]
    assert cat[1]["note"].startswith("your Codex default")
    assert models.missing_families() == [{"family": "claude", "label": "Claude"},
                                         {"family": "gemini", "label": "Gemini"}]
    (tmp_path / "models_cache.json").write_text("not json")
    assert [m["name"] for m in models.describe({})] == ["codex:default"]


def test_cli_models_cannot_change_anything_by_themselves(tmp_path):
    from kaos.router.cli_models import CodexCLIProvider, GeminiCLIProvider
    c = CodexCLIProvider(model_id="default")._command("", "/w", "/w/out")
    assert c[1] == "exec" and c[c.index("--sandbox") + 1] == "read-only"
    assert "mcp_servers={}" in c and "--ignore-rules" in c and c[-1] == "-"
    assert "--model" not in c
    assert "--dangerously-bypass-approvals-and-sandbox" not in c
    assert CodexCLIProvider()._command("gpt-x", "/w", "/w/o")[-3:-1] == ["--model", "gpt-x"]
    g = GeminiCLIProvider()._command("gemini-2.5-pro", "/w", "")
    assert g[g.index("--approval-mode") + 1] == "plan" and "--yolo" not in g and "-y" not in g
    assert g[g.index("--model") + 1] == "gemini-2.5-pro"


async def test_cli_model_reply_becomes_tool_calls(tmp_path, monkeypatch):
    from kaos.router.cli_models import GeminiCLIProvider
    exe = tmp_path / "gemini"
    exe.write_text("#!/bin/sh\ncat >/dev/null\n"
                   "printf 'Reading.\\n<tool_call id=\"c1\" name=\"read_file\">"
                   "{\"path\": \"a.py\"}</tool_call>'\n")
    exe.chmod(0o755)
    p = GeminiCLIProvider()
    p.exe = str(exe)
    r = await p.chat("auto", [{"role": "user", "content": "hi"}],
                     tools=[{"type": "function", "function": {"name": "read_file",
                                                              "parameters": {}}}])
    msg = r.choices[0].message
    assert msg.content == "Reading." and msg.tool_calls[0]["function"]["name"] == "read_file"
    exe.write_text("#!/bin/sh\ncat >/dev/null\necho boom >&2\nexit 3\n")
    with pytest.raises(RuntimeError, match="exited 3"):
        await p.chat("auto", [{"role": "user", "content": "hi"}])


def test_api_key_and_kaos_yaml(bare, monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert [m["name"] for m in models.describe({})] == ["claude-api"]
    assert models.router_for({}).models["claude-api"].provider == "anthropic"
    y = tmp_path / "kaos.yaml"
    y.write_text("models:\n  mine:\n    provider: local\n    vllm_endpoint: http://x/v1\n")
    cfg = {"_path": str(y), "models": {"mine": {}}}
    assert [m["name"] for m in models.describe(cfg)] == ["mine"]
    assert list(models.router_for(cfg).models) == ["mine"]     # config wins, nothing added
    assert models.custom_families(cfg) == []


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


# ── the person's order ───────────────────────────────────────────────


@pytest.fixture
def three(bare, monkeypatch, tmp_path):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    monkeypatch.setattr(models, "_codex_ready", lambda: True)
    monkeypatch.setattr(models, "_codex_models", lambda: [
        {"id": "gpt-x", "label": "GPT X", "note": ""}])
    monkeypatch.setattr(models, "_codex_default", lambda: "gpt-x")
    return tmp_path


def test_default_order_is_one_model_per_sign_in(three):
    assert models.order({}) == ["claude:claude-sonnet-5-6", "codex:gpt-x"]
    assert models.needs_choice({}) is True
    assert models.router_for({}).order == ["claude:claude-sonnet-5-6", "codex:gpt-x"]


def test_saved_order_is_used_and_validated(three):
    assert models.set_order(["codex:gpt-x", "claude:haiku", "codex:gpt-x"]) \
        == ["codex:gpt-x", "claude:claude-haiku-5-5"]
    assert models.needs_choice({}) is False
    assert models.order({}) == ["codex:gpt-x", "claude:claude-haiku-5-5"]
    router = models.router_for({})
    assert router.order[0] == "codex:gpt-x"
    picked = models.choices({})
    assert picked["chosen"] and picked["order"] == router.order
    assert {m["name"]: m["position"] for m in picked["models"]}["claude:claude-haiku-5-5"] == 2
    with pytest.raises(ValueError, match="not a model available"):
        models.set_order(["gemini:pro"])
    with pytest.raises(ValueError, match="at least one"):
        models.set_order([])
    assert (three / "models.json").read_text().count("codex:gpt-x") == 1


def test_a_model_that_went_away_drops_out_of_the_order(three, monkeypatch):
    models.set_order(["codex:gpt-x", "claude:claude-opus-5-6"])
    monkeypatch.setattr(models, "_codex_ready", lambda: False)
    assert models.order({}) == ["claude:claude-opus-5-6"]
    assert models.label("claude:claude-opus-5-6") == "Opus 5.6"


def test_a_saved_5_5_choice_stays_on_5_5_with_5_6_listed(bare, monkeypatch):
    monkeypatch.setattr(models, "_claude_cli", lambda: "/usr/bin/claude")
    chosen = ["claude:claude-sonnet-5-5", "claude:claude-opus-5-5"]
    path = models._order_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"order": chosen}))   # as an earlier version wrote it
    listed = [m["name"] for m in models.catalog()]
    assert "claude:claude-sonnet-5-6" in listed and set(chosen) <= set(listed)
    assert models.saved_order() == chosen
    assert models.order({}) == chosen

