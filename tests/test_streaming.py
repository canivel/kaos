"""Reply text as it is generated: the partial-JSON reader, the CLI stream,
SSE from the HTTP providers, the router's discard on a failed attempt, and
the native backend showing each piece once."""
import asyncio
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import httpx
import pytest

from kaos import Kaos
from kaos.harness.session import NativeBackend, Permissions, Session, stream_enabled
from kaos.harness.workspace import Workspace
from kaos.router.gepa import GEPARouter, ModelConfig
from kaos.router.providers import (AnthropicProvider, ClaudeCodeProvider, CLIStreamText,
                                   OpenAIProvider, PartialTextField)
from kaos.router.vllm_client import VLLMClient

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "claude_stream_structured.jsonl")


# ── the text field of a JSON reply that is still being written ───────


def _read(doc: str, cuts=()) -> str:
    field, out, last = PartialTextField("text"), [], 0
    for cut in list(cuts) + [len(doc)]:
        out.append(field.feed(doc[last:cut]))
        last = cut
    return "".join(out)


TEXTS = [
    "plain words",
    'a "quoted" word, a back\\slash and a /slash',
    "two\nlines\tand a tab\r\n",
    "café, 日本語, emoji \U0001F600 and   separators",
    "",
    'looks like json: {"text": "no", "tool_calls": [1]} ]}',
    "ends with a backslash \\",
]


@pytest.mark.parametrize("text", TEXTS)
@pytest.mark.parametrize("ascii_only", [True, False])
def test_text_field_split_at_every_position(text, ascii_only):
    doc = json.dumps({"text": text, "tool_calls": [
        {"name": "bash", "arguments": {"command": 'echo "text": "x"', "text": "inner"}}]},
        ensure_ascii=ascii_only)
    assert _read(doc) == text
    for i in range(len(doc) + 1):
        assert _read(doc, [i]) == text, i
    assert _read(doc, range(1, len(doc))) == text          # one character at a time


def test_text_field_after_tool_calls_and_other_keys():
    doc = json.dumps({"tool_calls": [{"name": "t", "arguments": {"text": "not this"}}],
                      "note": "nor this", "n": 3, "ok": True, "text": "this one"})
    for i in range(len(doc) + 1):
        assert _read(doc, [i]) == "this one"
    # a key that merely ends in the name, and a value equal to the name
    assert _read('{"subtext": "a", "x": "text", "text": "b"}') == "b"
    # pretty-printed, and a non-string value for the field
    assert _read('{\n  "text" :\n "hi"\n}') == "hi"
    assert _read('{"text": null, "tool_calls": []}') == ""


def test_text_field_never_shows_tool_call_json():
    doc = json.dumps({"text": "", "tool_calls": [
        {"name": "write_file", "arguments": {"path": "a.py", "content": "print('x')"}}]})
    assert _read(doc, range(1, len(doc))) == ""


def test_text_field_is_incremental_and_tolerates_bad_escapes():
    field = PartialTextField()
    assert field.feed('{"text": "Hel') == "Hel"
    assert field.feed("lo \\") == "lo "                    # half an escape: wait for it
    assert field.feed('n\\u00') == "\n"
    assert field.feed('e9!", "tool_calls": [') == "é!"
    assert field.feed('{"name": "x"}]}') == ""
    assert _read('{"text": "a\\ud83dz"}') == "a�z"     # a lone surrogate
    assert _read('{"text": "a\\uZZZZb"}') == "a�b"


# ── the claude CLI's stream, as recorded from a real run ─────────────


def _recorded() -> bytes:
    with open(FIXTURE, "rb") as f:
        return f.read()


def test_recorded_cli_stream_gives_the_text_and_only_the_text():
    raw = _recorded()
    final = ClaudeCodeProvider.__new__(ClaudeCodeProvider)._parse_stream(raw.decode(), True)
    want = final.choices[0].message.content
    assert "café" in want and '"friendly"' in want and "\n\n" in want
    assert final.choices[0].message.tool_calls[0]["function"]["name"] == "read_file"
    assert final.usage.output_tokens == 225

    got: list = []
    CLIStreamText(got.append, structured=True).feed(raw)
    assert None not in got and len(got) > 3                # in pieces, nothing discarded
    assert "".join(got) == want
    assert "read_file" not in "".join(got) and "tool_calls" not in "".join(got)


def test_recorded_cli_stream_split_at_every_byte():
    raw = _recorded()
    want = "".join(_collect(raw, len(raw)))
    assert want
    for size in (1, 2, 3, 7, 64, 1000):
        assert "".join(_collect(raw, size)) == want
    for cut in range(0, len(raw), 37):                     # incl. inside the é
        got: list = []
        w = CLIStreamText(got.append, structured=True)
        w.feed(raw[:cut])
        w.feed(raw[cut:])
        assert "".join(got) == want


def _collect(raw: bytes, size: int) -> list:
    got: list = []
    w = CLIStreamText(got.append, structured=True)
    for i in range(0, len(raw), size):
        w.feed(raw[i:i + size])
    return got


def _se(event: dict, **extra) -> bytes:
    return json.dumps({"type": "stream_event", "event": event, **extra}).encode() + b"\n"


def test_cli_stream_second_attempt_discards_the_first_and_stray_text_is_hidden():
    def call(index, text):
        return (_se({"type": "content_block_start", "index": index, "content_block": {
                    "type": "tool_use", "name": "StructuredOutput", "input": {}}})
                + _se({"type": "content_block_delta", "index": index, "delta": {
                    "type": "input_json_delta",
                    "partial_json": json.dumps({"text": text, "tool_calls": []})}})
                + _se({"type": "content_block_stop", "index": index}))
    raw = (
        b"not json\n"
        # text outside the call (and a native tool attempt) is not the reply
        + _se({"type": "content_block_start", "index": 0,
               "content_block": {"type": "text", "text": ""}})
        + _se({"type": "content_block_delta", "index": 0,
               "delta": {"type": "text_delta", "text": "Let me call bash."}})
        + _se({"type": "content_block_start", "index": 1, "content_block": {
            "type": "tool_use", "name": "bash", "input": {}}})
        + _se({"type": "content_block_delta", "index": 1, "delta": {
            "type": "input_json_delta", "partial_json": '{"text": "secret"}'}})
        + call(2, "first try")
        # a sub-agent's stream is not ours
        + _se({"type": "content_block_delta", "index": 2, "delta": {
            "type": "text_delta", "text": "x"}}, parent_tool_use_id="toolu_1")
        + call(0, "second try"))
    got: list = []
    CLIStreamText(got.append, structured=True).feed(raw)
    assert got == ["first try", None, "second try"]


def test_cli_stream_without_a_schema_passes_text_blocks():
    raw = (_se({"type": "content_block_start", "index": 0,
                "content_block": {"type": "thinking", "thinking": ""}})
           + _se({"type": "content_block_delta", "index": 0,
                  "delta": {"type": "thinking_delta", "thinking": "hm"}})
           + _se({"type": "content_block_start", "index": 1,
                  "content_block": {"type": "text", "text": ""}})
           + _se({"type": "content_block_delta", "index": 1,
                  "delta": {"type": "text_delta", "text": "Hel"}})
           + _se({"type": "content_block_delta", "index": 1,
                  "delta": {"type": "text_delta", "text": "lo"}}))
    got: list = []
    CLIStreamText(got.append, structured=False).feed(raw)
    assert got == ["Hel", "lo"]


FAKE_CLI = r"""
import sys
from pathlib import Path
if "--help" in sys.argv:
    print("--system-prompt-file --json-schema stream-json --tools "
          "--strict-mcp-config --setting-sources --include-partial-messages")
else:
    Path(__file__).with_name("args.txt").write_text("\n".join(sys.argv[2:]))
    sys.stdin.buffer.read()
    sys.stdout.buffer.write(Path(sys.argv[1]).read_bytes())
"""


def _fake_cli(tmp_path) -> ClaudeCodeProvider:
    exe = tmp_path / "claude.py"
    exe.write_text(FAKE_CLI)
    p = ClaudeCodeProvider(model_id="haiku", timeout=30, idle_timeout=30)
    p._resolve_cmd = lambda: [sys.executable, str(exe), FIXTURE]
    return p


TOOLS = [{"type": "function", "function": {
    "name": "read_file", "description": "Read a file",
    "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}}]


async def test_claude_code_provider_streams_and_keeps_its_safety_flags(tmp_path):
    p = _fake_cli(tmp_path)
    got: list = []
    r = await p.chat("haiku", [{"role": "user", "content": "hi"}], tools=TOOLS,
                     on_delta=got.append)
    assert "".join(got) == r.choices[0].message.content and len(got) > 3
    args = (tmp_path / "args.txt").read_text().split("\n")
    assert "--include-partial-messages" in args
    for flag in ("--strict-mcp-config", "--system-prompt-file", "--json-schema"):
        assert flag in args
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--setting-sources") + 1] == ""

    # without a listener the command is the one it always was
    r2 = await p.chat("haiku", [{"role": "user", "content": "hi"}], tools=TOOLS)
    assert r2.choices[0].message.content == r.choices[0].message.content
    assert "--include-partial-messages" not in (tmp_path / "args.txt").read_text()


def test_system_text_keeps_the_mechanics_out_of_what_the_person_reads():
    text = ClaudeCodeProvider._system_text([{"role": "system", "content": "S"}], TOOLS)
    assert "never mention StructuredOutput" in text
    assert "first and only function call" in text
    assert "StructuredOutput" not in ClaudeCodeProvider._system_text(
        [{"role": "system", "content": "S"}], None)


# ── SSE from the HTTP providers ──────────────────────────────────────


def _sse(*events) -> bytes:
    return "".join(f"data: {e if isinstance(e, str) else json.dumps(e)}\n\n"
                   for e in events).encode()


OPENAI_STREAM = _sse(
    {"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]},
    {"choices": [{"index": 0, "delta": {"content": "Hel"}}]},
    {"choices": [{"index": 0, "delta": {"content": "lo é"}}]},
    {"choices": [{"index": 0, "delta": {"tool_calls": [
        {"index": 0, "id": "call_1", "type": "function",
         "function": {"name": "read_file", "arguments": ""}}]}}]},
    {"choices": [{"index": 0, "delta": {"tool_calls": [
        {"index": 0, "function": {"arguments": '{"path": '}}]}}]},
    {"choices": [{"index": 0, "delta": {"tool_calls": [
        {"index": 0, "function": {"arguments": '"a.txt"}'}},
        {"index": 1, "id": "call_2", "function": {"name": "ls", "arguments": "{}"}}]}}]},
    {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}},
    "[DONE]")


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("make", [
    lambda: OpenAIProvider(base_url="http://x/v1", api_key="k"),
    lambda: VLLMClient("http://x/v1"),
])
async def test_openai_compatible_stream(make):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, content=OPENAI_STREAM,
                              headers={"content-type": "text/event-stream"})
    p = make()
    p._client = _client(handler)
    got: list = []
    r = await p.chat("m", [{"role": "user", "content": "hi"}], tools=TOOLS, on_delta=got.append)
    assert sent[0]["stream"] is True and sent[0]["stream_options"] == {"include_usage": True}
    assert got == ["Hel", "lo é"]
    msg = r.choices[0].message
    assert msg.content == "Hello é" and r.choices[0].finish_reason == "tool_calls"
    assert [(t["id"], t["function"]["name"], t["function"]["arguments"])
            for t in msg.tool_calls] == [("call_1", "read_file", '{"path": "a.txt"}'),
                                         ("call_2", "ls", "{}")]
    usage = r.usage
    assert getattr(usage, "total_tokens") == 18

    # no listener: the plain request, unchanged
    def plain(request):
        assert "stream" not in json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {
            "role": "assistant", "content": "ok"}, "finish_reason": "stop"}]})
    p._client = _client(plain)
    assert (await p.chat("m", [{"role": "user", "content": "hi"}])).choices[0].message.content \
        == "ok"


async def test_openai_stream_falls_back_and_surfaces_errors():
    calls = []

    def refuses_stream(request):
        body = json.loads(request.content)
        calls.append("stream" in body)
        if "stream" in body:
            return httpx.Response(400, json={"error": "unknown field: stream_options"})
        return httpx.Response(200, json={"choices": [{"message": {
            "role": "assistant", "content": "whole"}, "finish_reason": "stop"}]})
    p = OpenAIProvider(base_url="http://x/v1", api_key="k")
    p._client = _client(refuses_stream)
    got: list = []
    r = await p.chat("m", [{"role": "user", "content": "hi"}], on_delta=got.append)
    assert r.choices[0].message.content == "whole" and got == [] and calls == [True, False]

    # a server that ignores `stream` and answers with one JSON body
    p._client = _client(lambda request: httpx.Response(200, json={"choices": [{"message": {
        "role": "assistant", "content": "body"}, "finish_reason": "stop"}]}))
    assert (await p.chat("m", [], on_delta=got.append)).choices[0].message.content == "body"

    p._client = _client(lambda request: httpx.Response(429, text="slow down"))
    with pytest.raises(httpx.HTTPStatusError) as e:
        await p.chat("m", [], on_delta=got.append)
    assert e.value.response.status_code == 429 and e.value.response.text == "slow down"

    p._client = _client(lambda request: httpx.Response(200, content=_sse(
        {"choices": [{"index": 0, "delta": {"content": "par"}}]},
        {"error": {"message": "overloaded"}})))
    with pytest.raises(RuntimeError, match="overloaded"):
        await p.chat("m", [], on_delta=got.append)


ANTHROPIC_STREAM = _sse(
    {"type": "message_start", "message": {"usage": {"input_tokens": 20, "output_tokens": 1}}},
    {"type": "ping"},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hel"}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "lo"}},
    {"type": "content_block_stop", "index": 0},
    {"type": "content_block_start", "index": 1, "content_block": {
        "type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {}}},
    {"type": "content_block_delta", "index": 1, "delta": {
        "type": "input_json_delta", "partial_json": '{"path": "a'}},
    {"type": "content_block_delta", "index": 1, "delta": {
        "type": "input_json_delta", "partial_json": '.txt"}'}},
    {"type": "content_block_stop", "index": 1},
    {"type": "message_delta", "delta": {"stop_reason": "tool_use"},
     "usage": {"output_tokens": 9}},
    {"type": "message_stop"})


async def test_anthropic_stream():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, content=ANTHROPIC_STREAM)
    p = AnthropicProvider(api_key="k")
    p._client = _client(handler)
    got: list = []
    r = await p.chat("m", [{"role": "user", "content": "hi"}], tools=TOOLS, on_delta=got.append)
    assert sent[0]["stream"] is True and got == ["Hel", "lo"]
    msg = r.choices[0].message
    assert msg.content == "Hello" and r.choices[0].finish_reason == "tool_calls"
    assert msg.tool_calls[0]["id"] == "toolu_1"
    assert json.loads(msg.tool_calls[0]["function"]["arguments"]) == {"path": "a.txt"}
    assert (r.usage.input_tokens, r.usage.output_tokens, r.usage.total_tokens) == (20, 9, 29)

    p._client = _client(lambda request: httpx.Response(200, content=_sse(
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "text_delta", "text": "par"}},
        {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})))
    with pytest.raises(RuntimeError, match="overloaded_error"):
        await p.chat("m", [{"role": "user", "content": "hi"}], on_delta=got.append)

    p._client = _client(lambda request: httpx.Response(401, text="bad key"))
    with pytest.raises(httpx.HTTPStatusError):
        await p.chat("m", [{"role": "user", "content": "hi"}], on_delta=got.append)


# ── the router: a failed attempt's text is discarded ─────────────────


def _answer(text: str):
    from tests.test_v010_router_reliability import _ok_response
    return _ok_response(text)


class Streamer:
    """Streams ``pieces``, then fails with ``error`` or answers."""

    def __init__(self, pieces, error=None):
        self.pieces, self.error, self.calls = list(pieces), error, 0

    async def chat(self, *, on_delta=None, **kw):
        self.calls += 1
        for piece in self.pieces:
            if on_delta is not None:
                on_delta(piece)
        if self.error is not None:
            raise self.error
        return _answer("".join(self.pieces))


class Plain:
    """A provider that cannot stream: its ``chat`` has no ``on_delta``."""

    def __init__(self, text):
        self.text = text

    async def chat(self, model, messages, temperature=0.1, max_tokens=4096, tools=None,
                   tool_choice=None):
        return _answer(self.text)


def _chain(tmp_path, monkeypatch, names=("a", "b")):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    r = GEPARouter(models={n: ModelConfig(name=n, provider="local",
                                          vllm_endpoint="http://localhost:1/v1", timeout=5.0)
                           for n in names}, max_retries=1, heal_budget=60.0)
    r.order = list(names)
    r.retry_backoff = 0.0

    async def fake_sleep(s):
        pass
    monkeypatch.setattr("kaos.router.gepa.asyncio.sleep", fake_sleep)
    return r


def _route(r, on_delta):
    return asyncio.run(r.route("agent", [{"role": "user", "content": "hi"}], [], {},
                               on_delta=on_delta))


def test_router_passes_deltas_through(tmp_path, monkeypatch):
    r = _chain(tmp_path, monkeypatch)
    r.clients["a"], r.clients["b"] = Streamer(["Hel", "", "lo"]), Streamer(["no"])
    got: list = []
    res = _route(r, got.append)
    assert res.model == "a" and res.content == "Hello" and got == ["Hel", "lo"]


def test_router_discards_partial_text_before_the_next_model_answers(tmp_path, monkeypatch):
    r = _chain(tmp_path, monkeypatch)
    r.clients["a"] = Streamer(["half an ans"], RuntimeError("usage limit reached"))
    r.clients["b"] = Streamer(["the ", "answer"])
    got: list = []
    res = _route(r, got.append)
    assert res.model == "b" and res.content == "the answer"
    assert got == ["half an ans", None, "the ", "answer"]


def test_router_no_discard_when_nothing_was_streamed_and_plain_providers_work(
        tmp_path, monkeypatch):
    r = _chain(tmp_path, monkeypatch)
    r.clients["a"] = Streamer([], RuntimeError("usage limit reached"))
    r.clients["b"] = Plain("whole")
    got: list = []
    res = _route(r, got.append)
    assert res.model == "b" and res.content == "whole" and got == []


def test_router_discards_when_every_model_fails_and_survives_a_bad_listener(
        tmp_path, monkeypatch):
    from kaos.router.resilience import ModelCallError
    r = _chain(tmp_path, monkeypatch)
    r.clients["a"] = Streamer(["x"], RuntimeError("usage limit reached"))
    r.clients["b"] = Streamer(["y"], RuntimeError("boom"))
    got: list = []
    with pytest.raises(ModelCallError):
        _route(r, got.append)
    assert got == ["x", None, "y", None]

    r2 = _chain(tmp_path / "2", monkeypatch)
    r2.clients["a"], r2.clients["b"] = Streamer(["fine"]), Streamer(["no"])

    def bad(text):
        raise ValueError("ui bug")
    assert _route(r2, bad).content == "fine"


# ── the native backend: each piece shown once ────────────────────────


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))
    monkeypatch.delenv("KAOS_STREAM", raising=False)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.txt").write_text("one\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run("git add -A && git -c user.name=t -c user.email=t@t commit -qm init",
                   shell=True, cwd=root, check=True)
    return root


@pytest.fixture
def afs(tmp_path):
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    k.close()


def reply(content="", calls=(), stop="end_turn"):
    return SimpleNamespace(
        content=content, stop_reason="tool_use" if calls else stop,
        usage={"prompt_tokens": 6, "completion_tokens": 4, "total_tokens": 10},
        tool_calls=[SimpleNamespace(id=f"c{i}", name=n, input=a)
                    for i, (n, a) in enumerate(calls)])


class StreamingRouter:
    """Each step: the pieces to stream (``None`` = discard), then the reply."""

    def __init__(self, steps):
        self.steps = list(steps)
        self.clients = {"m": object()}
        self.streamed = 0

    async def route(self, agent_id, messages, tools, config, on_delta=None):
        pieces, answer = self.steps.pop(0)
        if on_delta is not None:
            self.streamed += 1
            for piece in pieces:
                on_delta(piece)
                await asyncio.sleep(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _steps():
    return [
        (["I will ", "look."], reply("I will look.", calls=[("read_file", {"path": "a.txt"})])),
        (["It says ", "one."], reply("It says one.")),
    ]


async def _run(afs, repo, router, text="what is in a.txt?", **kw):
    events = []
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router),
                permissions=Permissions("auto"), on_event=events.append, **kw)
    async with s:
        r = await s.prompt(text)
        transcript = [dict(m) for m in s.transcript]
        conversation = [m for m in s.backend.conversation if m["role"] == "assistant"]
        usage = dict(s.usage_total)
    return r, events, transcript, conversation, usage


def _texts(events):
    return [e.data["text"] for e in events if e.type == "text"]


async def test_native_backend_streams_without_saying_anything_twice(afs, repo, tmp_path):
    router = StreamingRouter(_steps())
    r, events, transcript, conversation, usage = await _run(afs, repo, router)
    assert router.streamed == 2
    assert _texts(events) == ["I will ", "look.", "\n\n", "It says ", "one."]
    assert not [e for e in events if e.type == "text_discard"]
    # the first piece is on screen before the tool runs
    kinds = [e.type for e in events]
    assert kinds.index("text") < kinds.index("tool_call")

    # and everything that is kept is what it was without streaming
    os.environ["KAOS_STREAM"] = "0"
    try:
        assert not stream_enabled()
        off = StreamingRouter(_steps())
        afs2 = Kaos(str(tmp_path / "k2.db"))
        r2, events2, transcript2, conversation2, usage2 = await _run(afs2, repo, off)
        afs2.close()
    finally:
        del os.environ["KAOS_STREAM"]
    assert off.streamed == 0
    assert _texts(events2) == ["I will look.\n\n", "It says one."]
    assert "".join(_texts(events)) == "".join(_texts(events2))
    assert r.text == r2.text == "I will look.\n\nIt says one."
    assert [m["text"] for m in transcript] == [m["text"] for m in transcript2]
    assert conversation == conversation2
    assert usage == usage2 and usage["calls"] == 2


async def test_native_backend_discards_on_request_and_on_a_different_final_reply(afs, repo):
    router = StreamingRouter([
        (["half an ans", None, "The ", "answer."], reply("The answer.")),
    ])
    r, events, *_ = await _run(afs, repo, router)
    kinds = [(e.type, e.data.get("text")) for e in events if e.type.startswith("text")]
    assert kinds == [("text", "half an ans"), ("text_discard", None),
                     ("text", "The "), ("text", "answer.")]
    assert r.text == "The answer."

    # the finished reply is the authority when it is not what was streamed
    router = StreamingRouter([
        (["only streamed"], reply("", calls=[("read_file", {"path": "a.txt"})])),
        (["Draft tex"], reply("Final text."))])
    r, events, *_ = await _run(afs, repo, router)
    kinds = [(e.type, e.data.get("text")) for e in events if e.type.startswith("text")]
    assert kinds == [("text", "only streamed"), ("text_discard", None),
                     ("text", "Draft tex"), ("text_discard", None), ("text", "Final text.")]
    assert r.text == "Final text."


async def test_native_backend_a_failed_call_leaves_no_text_behind(afs, repo):
    class Failing(StreamingRouter):
        async def route(self, agent_id, messages, tools, config, on_delta=None):
            on_delta("partial")
            on_delta(None)                    # what the router does when a call fails
            raise RuntimeError("model down")
    events = []
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(Failing([])),
                permissions=Permissions("auto"), on_event=events.append, learning=False)
    async with s:
        with pytest.raises(RuntimeError, match="model down"):
            await s.prompt("go")
        assert not s._turn_text
    kinds = [e.type for e in events if e.type.startswith("text") or e.type == "error"]
    assert kinds == ["text", "text_discard", "error"]


async def test_benchmark_arms_internal_turns_and_old_routers_do_not_stream(afs, repo):
    # no skills: a benchmark arm
    router = StreamingRouter(_steps())
    r, events, *_ = await _run(afs, repo, router, skills=False)
    assert router.streamed == 0 and _texts(events) == ["I will look.\n\n", "It says one."]

    # its own system prompt
    router = StreamingRouter(_steps())
    events = []
    s = Session(afs, Workspace(repo, sandbox="none"),
                NativeBackend(router, system_prompt="You are a benchmark arm."),
                permissions=Permissions("auto"), on_event=events.append)
    async with s:
        await s.prompt("go")
    assert router.streamed == 0

    # an internal turn streams to nobody, and its text is still kept
    router = StreamingRouter([(["quiet ", "words"], reply("quiet words"))])
    events = []
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(router),
                permissions=Permissions("auto"), on_event=events.append, learning=False)
    async with s:
        res = await s.prompt("reflect", internal=True)
    assert res.text == "quiet words" and _texts(events) == []

    # a router whose route() has no on_delta is called as before
    class Old:
        clients = {"m": object()}

        async def route(self, agent_id, messages, tools, config):
            return reply("old way")
    r, events, *_ = await _run(afs, repo, Old())
    assert r.text == "old way" and _texts(events) == ["old way"]


async def test_stopping_mid_stream_ends_the_turn(afs, repo):
    started = asyncio.Event()

    class Slow:
        clients = {"m": object()}

        async def route(self, agent_id, messages, tools, config, on_delta=None):
            on_delta("thinking out loud")
            started.set()
            await asyncio.sleep(30)
            on_delta(" never shown")
            return reply("never")
    events = []
    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(Slow()),
                permissions=Permissions("auto"), on_event=events.append, learning=False)
    async with s:
        turn = asyncio.ensure_future(s.prompt("go"))
        await asyncio.wait_for(started.wait(), 5)
        await s.cancel()
        r = await asyncio.wait_for(turn, 5)
    assert r.stop_reason == "cancelled" and _texts(events) == ["thinking out loud"]
    assert "never" not in r.text


def test_the_switch(monkeypatch, tmp_path):
    from kaos.cli.harness import load_config
    assert stream_enabled()
    for off in ("0", "false", "off", "no"):
        monkeypatch.setenv("KAOS_STREAM", off)
        assert not stream_enabled()
    monkeypatch.setenv("KAOS_STREAM", "1")
    assert stream_enabled()
    monkeypatch.delenv("KAOS_STREAM")
    cfg = tmp_path / "kaos.yaml"
    cfg.write_text("harness:\n  stream: false\n")
    load_config(str(cfg))
    assert not stream_enabled()
    monkeypatch.delenv("KAOS_STREAM")
