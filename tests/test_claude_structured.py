"""The Claude CLI as a model: schema-checked replies instead of parsed text."""
import asyncio
import json
import os
import stat

import pytest

from kaos.router.providers import ClaudeCodeProvider

TOOLS = [{"type": "function", "function": {
    "name": "bash", "description": "Run a command",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}}}}}]

HELP = ("--tools <tools...>\n--strict-mcp-config\n--system-prompt <prompt>\n"
        "--system-prompt[-file]\n--json-schema <schema>\n--setting-sources <s>\n"
        "--output-format: stream-json\n")


def _fake_cli(tmp_path, events: list[dict], rc: int = 0) -> str:
    """A stand-in `claude` that records its argv, cwd and stdin, then replays events."""
    exe = tmp_path / "claude"
    log = tmp_path / "seen.json"
    exe.write_text(f"""#!/usr/bin/env python3
import json, os, sys
if "--help" in sys.argv:
    sys.stdout.write({HELP!r}); sys.exit(0)
args = sys.argv[1:]
sp = args[args.index("--system-prompt-file") + 1] if "--system-prompt-file" in args else ""
json.dump({{"argv": args, "cwd": os.getcwd(), "stdin": sys.stdin.read(),
           "system": open(sp).read() if sp else ""}}, open({str(log)!r}, "w"))
for ev in {events!r}:
    print(json.dumps(ev))
sys.exit({rc})
""")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


def _provider(monkeypatch, exe):
    monkeypatch.setattr(ClaudeCodeProvider, "_find_claude", lambda self: exe)
    return ClaudeCodeProvider(model_id="claude-haiku-5-5", timeout=20, idle_timeout=10)


MESSAGES = [
    {"role": "system", "content": "You are a coding agent in /work/project."},
    {"role": "user", "content": "run the tests"},
    {"role": "assistant", "content": "", "tool_calls": [
        {"id": "call_1", "type": "function",
         "function": {"name": "bash", "arguments": '{"command": "pytest -q"}'}}]},
    {"role": "tool", "tool_call_id": "call_1", "content": "1 passed"},
]


def test_tool_calls_come_back_structured_with_usage_and_cost(tmp_path, monkeypatch):
    exe = _fake_cli(tmp_path, [
        {"type": "system", "subtype": "init"},
        {"type": "result", "is_error": False, "result": "ignored",
         "structured_output": {"text": "Running them.", "tool_calls": [
             {"name": "bash", "arguments": {"command": "pytest -q"}},
             {"name": "bash", "arguments": {"command": "git status"}}]},
         "usage": {"input_tokens": 3, "cache_creation_input_tokens": 100,
                   "cache_read_input_tokens": 20, "output_tokens": 7},
         "total_cost_usd": 0.0125}])
    p = _provider(monkeypatch, exe)
    r = asyncio.run(p.chat("claude-haiku-5-5", MESSAGES, tools=TOOLS))
    msg = r.choices[0].message
    assert msg.content == "Running them." and r.choices[0].finish_reason == "tool_calls"
    assert [json.loads(tc["function"]["arguments"])["command"] for tc in msg.tool_calls] \
        == ["pytest -q", "git status"]
    assert len({tc["id"] for tc in msg.tool_calls}) == 2
    assert (r.usage.input_tokens, r.usage.output_tokens, r.usage.cost_usd) == (123, 7, 0.0125)

    seen = json.loads((tmp_path / "seen.json").read_text())
    argv = seen["argv"]
    # A model and nothing more: no tools, settings, MCP servers or project directory.
    assert argv[argv.index("--tools") + 1] == "" and "--strict-mcp-config" in argv
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert "--json-schema" in argv and argv[argv.index("--model") + 1] == "claude-haiku-5-5"
    assert os.path.realpath(seen["cwd"]) != os.path.realpath(os.getcwd())
    # KAOS's prompt replaces the CLI's own; the tools are described in it.
    assert seen["system"].startswith("You are a coding agent in /work/project.")
    assert "- bash: Run a command" in seen["system"] and "StructuredOutput" in seen["system"]
    assert "[SYSTEM" not in seen["stdin"]
    assert "[TOOL RESULT id=call_1 name=bash]\n1 passed" in seen["stdin"]


def test_plain_reply_without_tools(tmp_path, monkeypatch):
    exe = _fake_cli(tmp_path, [{"type": "result", "is_error": False, "result": "Hello there"}])
    r = asyncio.run(_provider(monkeypatch, exe).chat("m", [{"role": "user", "content": "hi"}]))
    assert r.choices[0].message.content == "Hello there"
    assert r.choices[0].message.tool_calls is None
    assert "--json-schema" not in json.loads((tmp_path / "seen.json").read_text())["argv"]


def test_an_error_result_is_raised_with_what_the_cli_said(tmp_path, monkeypatch):
    exe = _fake_cli(tmp_path, [{"type": "result", "is_error": True,
                                "result": "Claude usage limit reached|1797242400"}])
    with pytest.raises(RuntimeError, match="usage limit reached"):
        asyncio.run(_provider(monkeypatch, exe).chat("m", MESSAGES, tools=TOOLS))


def test_reply_as_json_text_is_still_understood(tmp_path, monkeypatch):
    exe = _fake_cli(tmp_path, [{"type": "result", "is_error": False, "result": json.dumps(
        {"text": "", "tool_calls": [{"name": "bash", "arguments": {"command": "ls"}}]})}])
    r = asyncio.run(_provider(monkeypatch, exe).chat("m", MESSAGES, tools=TOOLS))
    assert r.choices[0].message.tool_calls[0]["function"]["name"] == "bash"


def test_an_older_cli_keeps_the_text_protocol(tmp_path, monkeypatch):
    exe = tmp_path / "claude"
    exe.write_text("#!/bin/sh\ncase \"$*\" in *--help*) echo '--tools <tools...>';; "
                   "*) cat >/dev/null; echo '<tool_call id=\"t1\" name=\"bash\">"
                   "{\"command\": \"ls\"}</tool_call>';; esac\n")
    exe.chmod(0o755)
    r = asyncio.run(_provider(monkeypatch, str(exe)).chat("m", MESSAGES, tools=TOOLS))
    assert r.choices[0].message.tool_calls[0]["id"] == "t1"
