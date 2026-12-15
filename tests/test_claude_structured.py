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


# ── one CLI conversation per conversation (reuse_session) ────────────


SESSION_HELP = HELP + "--resume [value]\n--session-id <uuid>\n"


def _session_cli(tmp_path, fail_resume: bool = False) -> str:
    """A stand-in `claude` with conversations: it appends every call to a log
    and, like the real one, reports a continued conversation's cost so far."""
    exe = tmp_path / "claude"
    log = tmp_path / "calls.jsonl"
    exe.write_text(f"""#!/usr/bin/env python3
import json, os, sys
if "--help" in sys.argv:
    sys.stdout.write({SESSION_HELP!r}); sys.exit(0)
args = sys.argv[1:]
n = sum(1 for _ in open({str(log)!r})) if os.path.exists({str(log)!r}) else 0
with open({str(log)!r}, "a") as f:
    f.write(json.dumps({{"argv": args, "cwd": os.getcwd(), "stdin": sys.stdin.read()}}) + "\\n")
if {fail_resume!r} and "--resume" in args:
    print(json.dumps({{"type": "result", "is_error": True, "result": "No conversation found"}}))
    sys.exit(1)
sid = args[args.index("--resume") + 1] if "--resume" in args else ""
before = sum(1 for l in open({str(log)!r}) if sid and sid in l) - 1 if sid else 0
print(json.dumps({{"type": "system", "subtype": "init", "claude_code_version": "9.9.9"}}))
print(json.dumps({{"type": "result", "is_error": False, "result": "", "num_turns": 2,
    "duration_api_ms": 1000 * (before + 1), "total_cost_usd": 0.01 * (before + 1),
    "modelUsage": {{"claude-haiku-5-5": {{}}}},
    "usage": {{"input_tokens": 2, "cache_creation_input_tokens": 50,
              "cache_read_input_tokens": 900, "output_tokens": 7}},
    "structured_output": {{"text": "step %d" % n, "tool_calls": [
        {{"name": "bash", "arguments": {{"command": "echo %d" % n}}}}]}}}}))
""")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


def _calls(tmp_path) -> list[dict]:
    return [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]


def _flag(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv else None


def _next(messages: list[dict], response, result: str) -> list[dict]:
    """The history a caller sends next: the reply, then each tool's result."""
    m = response.choices[0].message
    return messages + [{"role": "assistant", "content": m.content or "",
                        "tool_calls": m.tool_calls}] + [
        {"role": "tool", "tool_call_id": tc["id"], "content": result} for tc in m.tool_calls]


def _reusing(monkeypatch, exe):
    monkeypatch.setattr(ClaudeCodeProvider, "_find_claude", lambda self: exe)
    return ClaudeCodeProvider(model_id="claude-haiku-5-5", timeout=20, idle_timeout=10,
                              reuse_session=True)


def test_reuse_is_off_unless_asked_for(tmp_path, monkeypatch):
    p = _provider(monkeypatch, _session_cli(tmp_path))
    r = asyncio.run(p.chat("claude-haiku-5-5", MESSAGES, tools=TOOLS))
    asyncio.run(p.chat("claude-haiku-5-5", _next(MESSAGES, r, "ok"), tools=TOOLS))
    first, second = _calls(tmp_path)
    assert "--resume" not in first["argv"] + second["argv"]
    assert "--session-id" not in first["argv"] + second["argv"]
    assert "run the tests" in second["stdin"] and first["cwd"] != second["cwd"]


def test_a_conversation_is_continued_with_only_what_is_new(tmp_path, monkeypatch):
    p = _reusing(monkeypatch, _session_cli(tmp_path))
    r1 = asyncio.run(p.chat("claude-haiku-5-5", MESSAGES, tools=TOOLS))
    history = _next(MESSAGES, r1, "RESULT-ONE")
    r2 = asyncio.run(p.chat("claude-haiku-5-5", history, tools=TOOLS))
    r3 = asyncio.run(p.chat("claude-haiku-5-5", _next(history, r2, "RESULT-TWO"), tools=TOOLS))
    first, second, third = _calls(tmp_path)
    sid = _flag(first["argv"], "--session-id")
    assert sid and _flag(second["argv"], "--resume") == sid == _flag(third["argv"], "--resume")
    assert first["cwd"] == second["cwd"] == third["cwd"]
    assert "run the tests" in first["stdin"] and "1 passed" in first["stdin"]
    # the second call says the new result and nothing it said before
    assert "RESULT-ONE" in second["stdin"] and "name=bash" in second["stdin"]
    assert "run the tests" not in second["stdin"] and "echo 0" not in second["stdin"]
    assert "RESULT-TWO" in third["stdin"] and "RESULT-ONE" not in third["stdin"]
    # the CLI reports cost and time so far; each call is given its own share
    assert [round(r.usage.cost_usd, 4) for r in (r1, r2, r3)] == [0.01, 0.01, 0.01]
    assert [r.usage.detail["api_ms"] for r in (r1, r2, r3)] == [1000, 1000, 1000]
    assert [r.usage.detail["continued"] for r in (r1, r2, r3)] == [False, True, True]
    asyncio.run(p.close())
    assert not os.path.exists(first["cwd"])


def test_what_the_cli_said_about_a_call_is_kept_for_the_record(tmp_path, monkeypatch):
    p = _provider(monkeypatch, _session_cli(tmp_path))
    r = asyncio.run(p.chat("claude-haiku-5-5", MESSAGES, tools=TOOLS))
    d = r.usage.detail
    assert (d["fresh_input"], d["cache_write"], d["cache_read"]) == (2, 50, 900)
    assert r.usage.input_tokens == 952
    assert d["served"] == ["claude-haiku-5-5"] and d["requests"] == 2
    assert d["cli"] == "9.9.9" and d["wall_ms"] >= 0 and d["continued"] is False


def test_a_history_the_cli_does_not_hold_starts_a_new_conversation(tmp_path, monkeypatch):
    p = _reusing(monkeypatch, _session_cli(tmp_path))
    r1 = asyncio.run(p.chat("claude-haiku-5-5", MESSAGES, tools=TOOLS))
    # compaction: the earlier turns were replaced by a summary
    compacted = [MESSAGES[0], {"role": "user", "content": "SUMMARY of the work so far"}]
    asyncio.run(p.chat("claude-haiku-5-5", compacted, tools=TOOLS))
    # a reply the caller threw away: the result arrives without the reply before it
    dropped = MESSAGES + [{"role": "user", "content": "try again"}]
    asyncio.run(p.chat("claude-haiku-5-5", dropped, tools=TOOLS))
    first, second, third = _calls(tmp_path)
    ids = [_flag(c["argv"], "--session-id") for c in (first, second, third)]
    assert all(ids) and len(set(ids)) == 3
    assert "SUMMARY" in second["stdin"] and "run the tests" in third["stdin"]
    assert r1.usage.detail["continued"] is False


def test_another_system_prompt_or_model_never_shares_a_conversation(tmp_path, monkeypatch):
    p = _reusing(monkeypatch, _session_cli(tmp_path))
    r1 = asyncio.run(p.chat("claude-haiku-5-5", MESSAGES, tools=TOOLS))
    history = _next(MESSAGES, r1, "ok")
    other = [{"role": "system", "content": "Another prompt."}] + history[1:]
    asyncio.run(p.chat("claude-haiku-5-5", other, tools=TOOLS))
    asyncio.run(p.chat("claude-sonnet-5-5", history, tools=TOOLS))
    calls = _calls(tmp_path)
    assert all("--resume" not in c["argv"] for c in calls)


def test_a_conversation_the_cli_lost_is_said_again_in_full(tmp_path, monkeypatch):
    p = _reusing(monkeypatch, _session_cli(tmp_path, fail_resume=True))
    r1 = asyncio.run(p.chat("claude-haiku-5-5", MESSAGES, tools=TOOLS))
    r2 = asyncio.run(p.chat("claude-haiku-5-5", _next(MESSAGES, r1, "RESULT-ONE"), tools=TOOLS))
    first, failed, again = _calls(tmp_path)
    assert "--resume" in failed["argv"]
    assert "--resume" not in again["argv"] and "--session-id" not in again["argv"]
    assert "run the tests" in again["stdin"] and "RESULT-ONE" in again["stdin"]
    assert r2.choices[0].message.tool_calls and r2.usage.detail["continued"] is False
    assert p._sessions == []


def test_only_so_many_conversations_are_kept(tmp_path, monkeypatch):
    p = _reusing(monkeypatch, _session_cli(tmp_path))
    p.MAX_SESSIONS = 2
    for i in range(4):
        asyncio.run(p.chat("claude-haiku-5-5", [
            {"role": "user", "content": f"task {i}"}], tools=TOOLS))
    assert len(p._sessions) == 2
    kept = {s.workdir for s in p._sessions}
    assert sum(os.path.exists(c["cwd"]) for c in _calls(tmp_path)) == 2
    assert all(os.path.exists(w) for w in kept)
    asyncio.run(p.close())


def test_image_sent_in_claude_stream_input(tmp_path, monkeypatch):
    exe = _fake_cli(tmp_path, [{"type":"result","is_error":False,"result":"Confirmed"}])
    p = _provider(monkeypatch, exe)
    monkeypatch.setattr(p, "_help", lambda: HELP + "\n--input-format\n")
    msg = {"role":"user","content":[{"type":"text","text":"Check screen"},
           {"type":"image_url","image_url":{"url":"data:image/png;base64,iVBORw0KGgo="}}]}
    asyncio.run(p.chat("m", [msg]))
    seen = json.loads((tmp_path/"seen.json").read_text())
    assert "--input-format" in seen["argv"]
    parts = json.loads(seen["stdin"])["message"]["content"]
    assert "Check screen" in parts[0]["text"] and parts[1]["source"]["media_type"] == "image/png"
