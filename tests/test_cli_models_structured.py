"""Codex CLI and Gemini CLI as models: a JSON reply instead of parsed text,
no tools of their own, token counts, and failures the router can name."""
import asyncio
import json
import os
import stat
import subprocess
import sys

import pytest

from kaos.router.cli_models import REPLY_SCHEMA, CodexCLIProvider, GeminiCLIProvider
from kaos.router.resilience import classify

TOOLS = [{"type": "function", "function": {
    "name": "bash", "description": "Run a command",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}}}}}]

MESSAGES = [
    {"role": "system", "content": "You are a coding agent in /work/project."},
    {"role": "user", "content": "run the tests"},
    {"role": "assistant", "content": "", "tool_calls": [
        {"id": "call_1", "type": "function",
         "function": {"name": "bash", "arguments": '{"command": "pytest -q"}'}}]},
    {"role": "tool", "tool_call_id": "call_1", "content": "1 passed"},
]

CODEX_HELP = ("--sandbox <SANDBOX_MODE>\n--skip-git-repo-check\n--ephemeral\n"
              "--ignore-user-config\n--ignore-rules\n--output-schema <FILE>\n--color <COLOR>\n"
              "--json\n--disable <FEATURE>\n-o, --output-last-message <FILE>\n")
CODEX_FEATURES = ("shell_tool        stable             true\n"
                  "unified_exec      stable             true\n"
                  "code_mode_host    stable             true\n"
                  "hooks             stable             true\n"
                  "chronicle         under development  false\n")
CODEX_CATALOG = {"models": [{"slug": "gpt-x", "tool_mode": "code_mode_only",
                             "multi_agent_version": "v2", "apply_patch_tool_type": "freeform",
                             "experimental_supported_tools": ["clock"],
                             "supports_search_tool": True, "context_window": 1000}]}


@pytest.fixture(autouse=True)
def fake_interpreter(tmp_path, monkeypatch):
    """Windows does not interpret the shebang on these two test scripts."""
    if os.name != "nt":
        return
    start = subprocess.Popen
    start_async = asyncio.create_subprocess_exec
    scripts = (str(tmp_path / "codex"), str(tmp_path / "gemini"))

    async def launch_async(*args, **kwargs):
        if args[0] in scripts:
            args = (sys.executable, *args)
        return await start_async(*args, **kwargs)

    def launch(args, *other, **kwargs):
        if args[0] in scripts:
            args = [sys.executable, *args]
        return start(args, *other, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch_async)


def _fake(tmp_path, name: str, spec: dict) -> str:
    """A stand-in CLI. It answers the questions a provider asks about flags,
    records what it was run with, and replays ``spec``."""
    exe, log = tmp_path / name, tmp_path / "seen.json"
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    exe.write_text(f"""#!/usr/bin/env python3
import json, os, sys
spec = json.load(open({str(tmp_path / "spec.json")!r}))
args = sys.argv[1:]
for ask, key in ((["exec", "--help"], "help"), (["--help"], "help"),
                 (["features", "list"], "features"), (["debug", "models"], "catalog")):
    if args == ask:
        sys.stdout.write(spec.get(key, "")); sys.exit(0 if spec.get(key) else 2)
def after(flag):
    return args[args.index(flag) + 1] if flag in args else ""
def read(path):
    return open(path).read() if path and os.path.exists(path) else ""
conf = dict(a.split("=", 1) for a in args if "=" in a and not a.startswith("-"))
runs = json.load(open({str(log)!r})) if os.path.exists({str(log)!r}) else []
system = read(json.loads(conf.get("model_instructions_file", '""'))) \
    or read(os.environ.get("GEMINI_SYSTEM_MD", ""))
runs.append({{"argv": args, "cwd": os.getcwd(), "listing": os.listdir("."),
             "stdin": sys.stdin.read(), "system": system,
             "schema": read(after("--output-schema")), "policy": read(after("--policy")),
             "catalog": read(json.loads(conf.get("model_catalog_json", '""')))}})
json.dump(runs, open({str(log)!r}, "w"))
if spec.get("reject_catalog") and "model_catalog_json" in conf:
    sys.stderr.write("Error loading config.toml: invalid type\\n"); sys.exit(1)
if spec.get("last") is not None and after("--output-last-message"):
    open(after("--output-last-message"), "w").write(spec["last"])
sys.stdout.write(spec.get("stdout", ""))
sys.stderr.write(spec.get("stderr", ""))
sys.exit(spec.get("rc", 0))
""")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


def _seen(tmp_path) -> dict:
    return json.loads((tmp_path / "seen.json").read_text())[-1]


def _events(*events: dict) -> str:
    return "".join(json.dumps(e) + "\n" for e in events)


def _codex(tmp_path, monkeypatch, model="gpt-x", **spec) -> CodexCLIProvider:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    spec = {"help": CODEX_HELP, "features": CODEX_FEATURES,
            "catalog": json.dumps(CODEX_CATALOG), **spec}
    p = CodexCLIProvider(model_id=model, timeout=20)
    p.exe = _fake(tmp_path, "codex", spec)
    return p


def _gemini(tmp_path, **spec) -> GeminiCLIProvider:
    spec = {"help": GEMINI_HELP, **spec}
    p = GeminiCLIProvider(model_id="gemini-x", timeout=20)
    p.exe = _fake(tmp_path, "gemini", spec)
    return p


# ── Codex ────────────────────────────────────────────────────────────


def test_codex_returns_tool_calls_and_usage_and_runs_with_no_tools_of_its_own(
        tmp_path, monkeypatch):
    reply = {"text": "Running them.", "tool_calls": [
        {"name": "bash", "arguments": '{"command": "pytest -q"}'},
        {"name": "bash", "arguments": '{"command": "git status"}'}]}
    p = _codex(tmp_path, monkeypatch, last=json.dumps(reply), stdout=_events(
        {"type": "thread.started", "thread_id": "t"}, {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(reply)}},
        {"type": "turn.completed", "usage": {"input_tokens": 120, "cached_input_tokens": 100,
                                             "output_tokens": 30,
                                             "reasoning_output_tokens": 8}}))
    r = asyncio.run(p.chat("gpt-x", MESSAGES, tools=TOOLS))
    msg = r.choices[0].message
    assert msg.content == "Running them." and r.choices[0].finish_reason == "tool_calls"
    assert [json.loads(tc["function"]["arguments"])["command"] for tc in msg.tool_calls] \
        == ["pytest -q", "git status"]
    assert len({tc["id"] for tc in msg.tool_calls}) == 2
    assert (r.usage.input_tokens, r.usage.output_tokens, r.usage.total_tokens) == (120, 30, 150)

    seen = _seen(tmp_path)
    argv = seen["argv"]
    # A model and nothing more: read-only, no user config, rules, MCP servers or web search.
    assert argv[:3] == ["exec", "--sandbox", "read-only"] and argv[-1] == "-"
    for flag in ("--json", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                 "--skip-git-repo-check"):
        assert flag in argv
    for pair in ('approval_policy="never"', "mcp_servers={}", 'web_search="disabled"',
                 "project_doc_max_bytes=0", "skills.include_instructions=false",
                 "tools.experimental_request_user_input.enabled=false"):
        assert pair in argv
    # Only the features this CLI lists are switched off (it rejects unknown names).
    off = [argv[i + 1] for i, a in enumerate(argv) if a == "--disable"]
    assert off == ["shell_tool", "unified_exec", "code_mode_host", "hooks"]
    # Its catalog is handed back with what a model's entry may force taken out.
    entry = json.loads(seen["catalog"])["models"][0]
    assert entry["slug"] == "gpt-x" and entry["context_window"] == 1000
    assert entry["tool_mode"] is None and entry["multi_agent_version"] is None
    assert entry["apply_patch_tool_type"] is None and entry["experimental_supported_tools"] == []
    assert argv[argv.index("--model") + 1] == "gpt-x"
    # An empty directory that is not the caller's, and a strict reply schema.
    assert seen["listing"] == [] and os.path.realpath(seen["cwd"]) != os.path.realpath(os.getcwd())
    assert os.path.realpath(argv[argv.index("-C") + 1]) == os.path.realpath(seen["cwd"])
    assert json.loads(seen["schema"]) == REPLY_SCHEMA
    assert REPLY_SCHEMA["additionalProperties"] is False
    # KAOS's prompt replaces the CLI's own; the tools are described in it.
    assert seen["system"].startswith("You are a coding agent in /work/project.")
    assert "- bash: Run a command" in seen["system"] and "encoded as a string" in seen["system"]
    assert "[SYSTEM" not in seen["stdin"] and "<tool_call" not in seen["system"]
    assert "[TOOL RESULT id=call_1 name=bash]\n1 passed" in seen["stdin"]


def test_codex_plain_reply_and_the_persons_default_model(tmp_path, monkeypatch):
    home = tmp_path / "codex-home"
    home.mkdir()
    (home / "config.toml").write_text('model = "gpt-mine"\nmodel_reasoning_effort = "low"\n'
                                      'notify = ["/bin/something"]\n')
    p = _codex(tmp_path, monkeypatch, model="default", last="Hello there", stdout=_events(
        {"type": "item.completed", "item": {"type": "agent_message", "text": "Hello there"}}))
    r = asyncio.run(p.chat("default", [{"role": "user", "content": "hi"}]))
    assert r.choices[0].message.content == "Hello there"
    assert r.choices[0].message.tool_calls is None and r.usage is None
    argv = _seen(tmp_path)["argv"]
    assert "--output-schema" not in argv
    # The config file is not loaded, so its model and effort are passed by hand.
    assert argv[argv.index("--model") + 1] == "gpt-mine"
    assert 'model_reasoning_effort="low"' in argv and not any("notify" in a for a in argv)


def test_codex_reply_that_is_not_the_json_is_read_as_text(tmp_path, monkeypatch):
    p = _codex(tmp_path, monkeypatch, last="I cannot help with that.", stdout=_events(
        {"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 6}}))
    r = asyncio.run(p.chat("gpt-x", MESSAGES, tools=TOOLS))
    assert r.choices[0].message.content == "I cannot help with that."
    assert r.choices[0].message.tool_calls is None and r.usage.total_tokens == 11


def test_codex_arguments_that_are_not_json_reach_the_tool_as_raw(tmp_path, monkeypatch):
    reply = {"text": "", "tool_calls": [{"name": "bash", "arguments": "ls -la"},
                                        {"name": "bash", "arguments": ""}]}
    p = _codex(tmp_path, monkeypatch, last=json.dumps(reply))
    calls = asyncio.run(p.chat("gpt-x", MESSAGES, tools=TOOLS)).choices[0].message.tool_calls
    assert [json.loads(c["function"]["arguments"]) for c in calls] == [{"raw": "ls -la"}, {}]


@pytest.mark.parametrize("said, kind", [
    ('{"type":"error","status":400,"error":{"type":"invalid_request_error","message":'
     '"The \'gpt-x\' model is not supported when using Codex with a ChatGPT account.",'
     '"code":"model_not_found"}}', "bad_request"),
    ("You've hit your usage limit. Upgrade to Pro or try again in 3 hours.", "rate_limit"),
    ("unexpected status 401 Unauthorized: not logged in", "auth"),
    ("stream disconnected before completion: error sending request (connection reset)",
     "network"),
    ("unexpected status 503 Service Unavailable", "overloaded"),
    ("This request was blocked: it violates our usage policy.", "refused"),
])
def test_codex_failures_are_named_for_the_router(tmp_path, monkeypatch, said, kind):
    p = _codex(tmp_path, monkeypatch, rc=1, stdout=_events(
        {"type": "turn.started"}, {"type": "error", "message": said},
        {"type": "turn.failed", "error": {"message": said}}),
        stderr="2026-12-09T17:54:46.557546Z ERROR something unrelated\n")
    with pytest.raises(RuntimeError) as e:
        asyncio.run(p.chat("gpt-x", MESSAGES, tools=TOOLS))
    assert classify(e.value).kind == kind
    assert len(json.loads((tmp_path / "seen.json").read_text())) == 1     # no second run


def test_codex_exit_without_events_reports_stderr(tmp_path, monkeypatch):
    p = _codex(tmp_path, monkeypatch, rc=1, stderr="Not logged in. Run codex login\n")
    with pytest.raises(RuntimeError, match="Not logged in") as e:
        asyncio.run(p.chat("gpt-x", MESSAGES, tools=TOOLS))
    assert classify(e.value).kind == "auth"
    # Not a refused option: no second run, and the catalog override stays on.
    assert len(json.loads((tmp_path / "seen.json").read_text())) == 1 and not p._no_catalog


def test_codex_that_refuses_the_catalog_is_run_again_without_it(tmp_path, monkeypatch):
    p = _codex(tmp_path, monkeypatch, reject_catalog=True, last="ok")
    assert asyncio.run(p.chat("gpt-x", [{"role": "user", "content": "hi"}])) \
        .choices[0].message.content == "ok"
    runs = json.loads((tmp_path / "seen.json").read_text())
    assert len(runs) == 2 and runs[0]["catalog"] and not runs[1]["catalog"]
    assert "--disable" in runs[1]["argv"] and "read-only" in runs[1]["argv"]
    asyncio.run(p.chat("gpt-x", [{"role": "user", "content": "again"}]))
    assert len(json.loads((tmp_path / "seen.json").read_text())) == 3      # remembered


def test_codex_use_of_its_own_tool_is_noticed(tmp_path, monkeypatch, caplog):
    p = _codex(tmp_path, monkeypatch, last="done", stdout=_events(
        {"type": "item.completed", "item": {"type": "command_execution", "command": "ls"}}),
        stderr="ERROR codex_core::tools::router: error=code-mode host is disabled\n")
    with caplog.at_level("WARNING", logger="kaos.router.cli_models"):
        asyncio.run(p.chat("gpt-x", [{"role": "user", "content": "hi"}]))
    assert p.own_tool_attempts == 2 and "command_execution" in caplog.text


def test_an_older_codex_keeps_the_text_protocol(tmp_path, monkeypatch):
    p = _codex(tmp_path, monkeypatch, help="--sandbox <MODE>\n--skip-git-repo-check\n",
               features="", catalog="",
               last='<tool_call id="t1" name="bash">{"command": "ls"}</tool_call>')
    r = asyncio.run(p.chat("gpt-x", MESSAGES, tools=TOOLS))
    assert r.choices[0].message.tool_calls[0]["id"] == "t1"
    seen = _seen(tmp_path)
    assert "--json" not in seen["argv"] and "--ephemeral" not in seen["argv"]
    assert "read-only" in seen["argv"] and "[AVAILABLE TOOLS]" in seen["stdin"]


# ── Gemini ───────────────────────────────────────────────────────────

GEMINI_HELP = ('--approval-mode  [choices: "default", "auto_edit", "yolo", "plan"]\n'
               "--skip-trust\n--policy\n--admin-policy\n--allowed-mcp-server-names\n"
               "-e, --extensions\n-o, --output-format  [choices: \"text\", \"json\"]\n")


def _envelope(response: str, **tokens) -> str:
    return json.dumps({"session_id": "s", "response": response, "stats": {
        "models": {"gemini-x": {"tokens": {"input": 0, "prompt": 0, "candidates": 0,
                                           "thoughts": 0, "total": 0, **tokens}}},
        "tools": {"totalCalls": 0}}}, indent=2)


def test_gemini_returns_tool_calls_and_usage_and_is_given_no_tools(tmp_path):
    reply = '```json\n' + json.dumps({"text": "Looking.", "tool_calls": [
        {"name": "bash", "arguments": {"command": "ls"}}]}) + '\n```'
    p = _gemini(tmp_path, stdout="Ripgrep is not available.\n" + _envelope(
        reply, prompt=210, candidates=19, thoughts=11, total=240))
    r = asyncio.run(p.chat("gemini-x", MESSAGES, tools=TOOLS))
    msg = r.choices[0].message
    assert msg.content == "Looking." and r.choices[0].finish_reason == "tool_calls"
    assert json.loads(msg.tool_calls[0]["function"]["arguments"]) == {"command": "ls"}
    assert (r.usage.input_tokens, r.usage.output_tokens, r.usage.total_tokens) == (210, 30, 240)

    seen = _seen(tmp_path)
    argv = seen["argv"]
    assert argv[argv.index("--approval-mode") + 1] == "plan" and "--skip-trust" in argv
    assert argv[argv.index("--output-format") + 1] == "json"
    # Every tool is denied by policy; no extensions, no MCP servers.
    assert 'toolName = "*"' in seen["policy"] and 'decision = "deny"' in seen["policy"]
    assert argv[argv.index("--admin-policy") + 1] == argv[argv.index("--policy") + 1]
    assert argv[argv.index("--extensions") + 1] == "none"
    assert argv[argv.index("--allowed-mcp-server-names") + 1] == "kaos-none"
    assert argv[argv.index("--model") + 1] == "gemini-x"
    assert seen["listing"] == [] and os.path.realpath(seen["cwd"]) != os.path.realpath(os.getcwd())
    assert seen["system"].startswith("You are a coding agent in /work/project.")
    assert "- bash: Run a command" in seen["system"] and "exactly one JSON object" in seen["system"]
    assert "[TOOL RESULT id=call_1 name=bash]\n1 passed" in seen["stdin"]


def test_gemini_plain_text_reply(tmp_path):
    p = _gemini(tmp_path, stdout=_envelope("Hello there", prompt=4, candidates=2))
    r = asyncio.run(p.chat("auto", [{"role": "user", "content": "hi"}]))
    assert r.choices[0].message.content == "Hello there"
    assert r.choices[0].message.tool_calls is None and r.usage.total_tokens == 6
    assert "--model" not in _seen(tmp_path)["argv"]


def test_gemini_tool_calls_written_as_text_are_still_understood(tmp_path):
    p = _gemini(tmp_path, stdout=_envelope(
        'On it.\n<tool_call id="t9" name="bash">{"command": "ls"}</tool_call>'))
    msg = asyncio.run(p.chat("gemini-x", MESSAGES, tools=TOOLS)).choices[0].message
    assert msg.content == "On it." and msg.tool_calls[0]["id"] == "t9"


@pytest.mark.parametrize("error, kind", [
    ({"type": "Error", "message": "When using Gemini API, you must specify the "
                                  "GEMINI_API_KEY environment variable.", "code": 41}, "auth"),
    ({"type": "Error", "message": "You have exhausted your daily quota on this model.",
      "code": 1}, "rate_limit"),
    ({"type": "ApiError", "message": "got status: 503 UNAVAILABLE. The model is overloaded.",
      "code": 1}, "overloaded"),
    ({"type": "Error", "message": "[API Error: 400 Invalid model name]", "code": 1},
     "bad_request"),
    ({"type": "FetchError", "message": "request failed, reason: socket hang up", "code": 1},
     "network"),
])
def test_gemini_failures_are_named_for_the_router(tmp_path, error, kind):
    # The CLI reports a failure as JSON on stderr, after its log lines.
    p = _gemini(tmp_path, rc=int(error["code"]), stderr="Error when talking to Gemini API\n"
                + json.dumps({"session_id": "s", "error": error}, indent=2))
    with pytest.raises(RuntimeError) as e:
        asyncio.run(p.chat("gemini-x", MESSAGES, tools=TOOLS))
    assert classify(e.value).kind == kind


def test_an_older_gemini_keeps_the_text_protocol(tmp_path):
    p = _gemini(tmp_path, help='--approval-mode [choices: "default", "yolo"]\n-m, --model\n',
                stdout='<tool_call id="t1" name="bash">{"command": "ls"}</tool_call>\n')
    r = asyncio.run(p.chat("gemini-x", MESSAGES, tools=TOOLS))
    assert r.choices[0].message.tool_calls[0]["id"] == "t1"
    seen = _seen(tmp_path)
    assert "--policy" not in seen["argv"] and "plan" not in seen["argv"]
    assert "--output-format" not in seen["argv"] and "[AVAILABLE TOOLS]" in seen["stdin"]


def test_image_is_sent_to_codex_as_a_temporary_file(tmp_path, monkeypatch):
    p = _codex(tmp_path, monkeypatch, help=CODEX_HELP + "\n--image\n", last="Image received",
               stdout=_events({"type":"item.completed", "item":{
                   "type":"agent_message","text":"Image received"}}))
    msg = {"role":"user", "content":[{"type":"text","text":"Check screen"},
           {"type":"image_url","image_url":{"url":"data:image/png;base64,iVBORw0KGgo="}}]}
    asyncio.run(p.chat("m", [msg]))
    seen = _seen(tmp_path)
    args = seen["argv"]
    image = args[args.index("--image") + 1]
    assert image.endswith(".png") and not os.path.exists(image)
    assert "Check screen" in seen["stdin"] and "base64" not in seen["stdin"]
