# ruff: noqa: F811 -- pytest injects the imported fixtures by name.
import copy
from types import SimpleNamespace

import pytest

from kaos.harness.session import Session, NativeBackend, Permissions
from kaos.harness.tool_context import project
from tests.test_harness_session import ScriptedRouter, _kaos_home, afs, repo, reply, ws  # noqa: F401


def batch(*pairs):
    calls = [
        dict(id=str(i), function=dict(name=name, arguments="{}"))
        for i, (name, _) in enumerate(pairs)
    ]
    return [
        dict(role="assistant", tool_calls=calls),
        *[
            dict(role="tool", tool_call_id=str(i), content=text)
            for i, (_, text) in enumerate(pairs)
        ],
    ]


def test_reused_ids_parallel_siblings_and_errors():
    messages = [
        dict(role="user", content="requirement" * 2000),
        *batch(("edit_file", "x" * 8000)),
        *batch(("read_file", "y" * 30000), ("bash", "ok")),
        *batch(("bash", "start" + "z" * 99000 + "[exit code 2]"), ("grep", "short")),
    ]
    original = copy.deepcopy(messages)
    view = project(messages, 32768)
    assert messages == original
    assert view[:4] == original[:4]
    assert view[5:7] == original[5:7] and view[-1] == messages[-1]
    assert len(view[4]["content"]) < 2300
    body = view[-2]["content"]
    assert body.startswith("start") and body.endswith("[exit code 2]")
    assert len(body) < 6600
    assert [m.get("tool_call_id") for m in messages] == [m.get("tool_call_id") for m in view]


def test_preserve_non_builtin_results_and_permission_messages():
    original = batch(
        ("bash", "Error: not allowed: " + "p" * 9000),
        ("bash", "x" * 12000 + "\n[from the person's hook]\nstop"),
        ("connector", "r" * 40000),
        ("read_file", [{"text": "a" * 12000}]),
    )
    assert project(original, 32768) is original


@pytest.mark.parametrize(
    "mode,enabled,hints",
    [("auto", True, 1), ("readonly", True, 0), ("auto", False, 0), ("auto", None, 0)],
)
async def test_narrow_request_view_does_not_rewrite_history(afs, repo, mode, enabled, hints):
    for i in range(4):
        (repo / f"part{i}").write_text(str(i) * 15000)
    router = ScriptedRouter(
        [reply(calls=[("read_file", {"path": f"part{i}"})]) for i in range(4)] + [reply("done")]
    )
    router.models = {"m": SimpleNamespace(max_context=32768)}
    session = Session(
        afs,
        ws(repo),
        NativeBackend(router),
        permissions=Permissions(mode),
        config={"harness": {"tool_context": enabled}} if enabled is not None else {},
        learning=False,
    )
    async with session:
        await session.prompt("Inspect these files")
        sent = router.seen[-1]
        assert len(router.seen) == 5
        assert sum("No workspace files have changed" in str(m) for m in sent) == hints
        original = [m["content"] for m in session.backend.conversation if m["role"] == "tool"]
        assert len(original) == 4 and all(len(v) > 15000 for v in original)
        assert all("No workspace files have changed" not in v for v in original)
        assert (len(sent[-1]["content"]) < 7000) == bool(enabled)


async def test_massive_read_never_summarizes_away_request(afs, repo):
    (repo / "file").write_text("data" * 28500)
    router = ScriptedRouter([reply(calls=[("read_file", {"path": "file"})]), reply("done")])
    router.models = {"m": SimpleNamespace(max_context=32768)}
    session = Session(
        afs,
        ws(repo),
        NativeBackend(router),
        learning=False,
        permissions=Permissions("auto"),
        config={"harness": {"tool_context": True}},
    )
    async with session:
        await session.prompt("Keep this exact request.")
    assert router.seen[-1][1]["content"] == "Keep this exact request."
    assert "offset and limit" in router.seen[-1][-1]["content"]


async def test_shell_edit_is_never_reported_as_unchanged(afs, repo):
    (repo / "big").write_text("x" * 6000)
    router = ScriptedRouter(
        [reply(calls=[("bash", {"command": "echo changed > out.txt"})])]
        + [reply(calls=[("read_file", {"path": "big", "limit": i})]) for i in range(1, 5)]
        + [reply("done")]
    )
    session = Session(
        afs,
        ws(repo),
        NativeBackend(router),
        learning=False,
        permissions=Permissions("auto"),
        config={"harness": {"tool_context": True}},
    )
    async with session:
        await session.prompt("Create out.txt")
    assert (repo / "out.txt").is_file()
    assert all("No workspace files have changed" not in str(m) for m in router.seen)
    assert sum(m["role"] == "tool" for m in router.seen[-1]) == 5


def test_only_successful_read_batches_age_out():
    from kaos.harness.tool_context import Progress

    tracker = Progress()
    messages = []
    for i in range(7):
        group = batch(("read_file", str(i) * 1800), ("bash", "[exit code 2]" if i == 1 else "ok"))
        messages.extend(group)
        calls = [
            SimpleNamespace(name="read_file", input={}),
            SimpleNamespace(name="bash", input={"command": "ls"}),
        ]
        if tracker.observe(calls, group[1:], group[0]):
            assert tracker.checkpoint([])
    view = tracker.working_set(messages)
    assert len(view) == 12 and len(messages) == 21
    assert view[:3] == messages[3:6] and view[3:] == messages[-9:]
    tracker.observe(
        [SimpleNamespace(name="edit_file", input={})],
        [{"content": "Error: not allowed: denied"}],
        {},
    )
    assert tracker.working_set(messages) == messages


def test_adaptive_window_preserves_latest_batch_and_history():
    from kaos.harness.tool_context import AdaptiveContext

    adaptive = AdaptiveContext()
    messages = [
        dict(role="user", content="Do not change the API."),
        *batch(("read_file", "a" * 75000)),
        *batch(("edit_file", "exact" * 100)),
        *batch(("read_file", "latest" * 1000), ("bash", "ok")),
    ]
    original = copy.deepcopy(messages)
    narrow = adaptive.fit(messages, [], 32768)
    assert narrow[0] == original[0] and narrow[3:] == original[3:]
    assert "omitted" in narrow[2]["content"]
    for limit in (131072, 1048576):
        assert adaptive.fit(messages, [], limit) is messages
    assert messages == original


def test_adaptive_uses_prompt_counts_schemas_and_resets_on_window_change():
    from kaos.harness.tool_context import AdaptiveContext

    adaptive = AdaptiveContext()
    messages = batch(("read_file", "x" * 42000))
    assert adaptive.fit(messages, [], 32768) is messages
    assert adaptive.fit(messages, [{"description": "a" * 28000}], 32768) is not messages
    adaptive.observe(messages, [], 28000, 32768)
    assert adaptive.fit(messages, [], 32768) is not messages
    assert adaptive.fit(messages, [], 131072) is messages


def test_adaptive_keeps_diagnostics_and_protected_content():
    from kaos.harness.tool_context import AdaptiveContext

    output = "header\n" + "ok\n" * 20000 + "FAILED test_name\n" + "ok\n" * 20000 + "[exit code 1]"
    messages = batch(("bash", output), ("connector", "secret" * 1000),
                     ("bash", "Error: not allowed: " + "x" * 5000),
                     ("bash", "x" * 5000 + "\n[from the person's hook]\nstop"))
    view = AdaptiveContext().fit(messages, [], 32768)
    assert view[2:] == messages[2:]
    assert len(view[1]["content"]) < len(output)
    assert "FAILED test_name" in view[1]["content"]
    assert view[1]["content"].endswith("[exit code 1]")


async def test_rejected_request_retries_without_repeating_tool_or_summary(afs, repo):
    class Overflow(Exception):
        kind = "context"

    class RejectOnce(ScriptedRouter):
        async def route(self, agent_id, messages, tools, config):
            if len(self.seen) == 1:
                self.seen.append(copy.deepcopy(messages))
                raise Overflow()
            return await super().route(agent_id, messages, tools, config)

    (repo / "large").write_text("abc" * 1000)
    router = RejectOnce([reply(calls=[("read_file", {"path": "large"})]), reply("done")])
    async with Session(afs, ws(repo), NativeBackend(router, max_iterations=2),
                       permissions=Permissions("auto"), learning=False) as session:
        turn = await session.prompt("Inspect only.")
        assert turn.text == "done" and turn.tool_calls == 1
        assert len(router.seen) == 3
        assert router.seen[1][:-1] == router.seen[2][:-1]
        assert len(router.seen[2][-1]["content"]) == 160
        stored = next(m for m in session.backend.conversation if m["role"] == "tool")
        assert stored == router.seen[1][-1]


@pytest.mark.parametrize("enabled", [True, False])
async def test_adaptive_native_setting_without_delivery_plan(afs, repo, enabled):
    (repo / "large").write_text("x" * 60000)
    router = ScriptedRouter([reply(calls=[("read_file", {"path": "large"})]), reply("done")])
    router.models = {"m": SimpleNamespace(max_context=32768, max_output_tokens=16000)}
    async with Session(afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"),
                       config={"harness": {"adaptive_context": enabled}}, learning=False) as session:
        await session.prompt("Read the file.")
        stored = next(m for m in session.backend.conversation if m["role"] == "tool")
        assert ("omitted" in router.seen[-1][-1]["content"]) == enabled
        assert "omitted" not in stored["content"]


def test_adaptive_response_reservation_and_small_retry_diagnostic():
    from kaos.harness.tool_context import AdaptiveContext

    policy = AdaptiveContext()
    messages = batch(("diagnostics", "a\n" * 14000 + "fatal error\n" + "x\n" * 14000))
    assert policy.fit(messages, [], 32768) is messages
    assert policy.fit(messages, [], 32768, 18000) is not messages
    clipped = policy.fit(messages, [], 32768, rejected=True)
    assert "fatal error" in clipped[-1]["content"]
    assert len(clipped[-1]["content"]) <= 160


@pytest.mark.parametrize("reject_first", [False, True])
async def test_summary_uses_model_window_even_with_long_multilingual_history(afs, repo, reject_first):
    class Overflow(Exception):
        kind = "context"

    class Router(ScriptedRouter):
        async def route(self, agent_id, messages, tools, config):
            if reject_first and not self.seen:
                self.seen.append(copy.deepcopy(messages))
                raise Overflow()
            return await super().route(agent_id, messages, tools, config)

    router = Router([reply("the summary")])
    router.models = {"m": SimpleNamespace(max_context=32768, max_output_tokens=4096)}
    backend = NativeBackend(router)
    async with Session(afs, ws(repo), backend, learning=False):
        backend.conversation = [dict(role="system", content="system"),
                                dict(role="user", content="original goal")]
        for _ in range(90):
            backend.conversation.extend(batch(("read_file", "測試" * 1500)))
        backend.conversation.extend([dict(role="assistant", content="latest evidence"),
                                     dict(role="assistant", content="preserve")])
        assert (await backend.compact(auto=True))["compacted"]
        assert len(router.seen) == 1 + int(reject_first)
        sizes = []
        for request in router.seen:
            sizes.append(sum(len(m["content"].encode()) for m in request))
            assert sizes[-1] < 32768 - 4096
            assert "original goal" in request[-1]["content"]
            assert "latest evidence" in request[-1]["content"]
            assert "�" not in request[-1]["content"]
        if reject_first:
            assert sizes[1] < sizes[0]


def test_delivery_view_retains_distinct_evidence_and_references_duplicates():
    from kaos.harness.tool_context import delivery_view

    source = "start\n" + "x" * 4000 + "important middle" + "y" * 4000
    messages = [*batch(("read_file", source)), *batch(("grep", "file:42")),
                *batch(("read_file", source)), *batch(("read_file", "unrelated"))]
    original = copy.deepcopy(messages)
    view = delivery_view(messages)
    assert messages == original
    assert "Identical" in view[1]["content"]
    assert view[2:] == messages[2:]
    assert "important middle" in view[5]["content"]


async def test_delivery_survives_two_compactions_without_restoring_superseded_requests(afs, repo):
    from kaos.harness.delivery import Delivery

    router = ScriptedRouter([reply("summary")] * 3)
    backend = NativeBackend(router)
    async with Session(afs, ws(repo), backend, learning=False) as session:
        session._delivery = Delivery()
        task = backend._task_message = dict(role="user", content="Keep the original export.")
        backend.conversation = [dict(role="system", content="system"),task]
        for n in range(3):
            if n==2:
                backend.conversation.append(dict(role="user",content="Stop editing."))
            for i in range(18):
                backend.conversation.extend(batch(("read_file",str(i)*1500)))
            assert (await backend.compact(auto=True))["compacted"]
            assert sum(m is task for m in backend.conversation) == int(n<2)
            if n==2:
                assert any(m.get("content")=="Stop editing." for m in backend.conversation)
