"""Regression for #77. A stale extended-context selection in Claude ACP."""

import pytest

from kaos.harness.acp import ACPClient, ACPError, AgentSpec


BASE = "claude-opus-4-8"
ERROR = ("Internal error: There's an issue with the selected model "
         f"({BASE}[1m]). It may not exist or you may not have access to it.")


def adapter(tmp_path, *, name="claude", offered=BASE, error=ERROR, activity=None,
            repeat=False):
    client = ACPClient(AgentSpec(name, ["unused"]), str(tmp_path))
    client.agent_capabilities = {"loadSession": True}
    requests = []

    async def rpc(method, params):
        if method in ("session/new", "session/load"):
            return {"sessionId": "one", "configOptions": [
                {"category": "model", "id": "choice", "type": "select",
                 "currentValue": BASE + "[1m]", "options": [{"value": offered}]}
            ]}
        requests.append((method, params))
        if method == "session/set_config_option":
            assert params == {"sessionId": "one", "configId": "choice", "value": BASE}
            return {}
        assert method == "session/prompt"
        if activity:
            await client._dispatch(activity, {"sessionId": "one",
                                             "update": {"sessionUpdate": "tool_call"}})
        if len(requests) == 1 or repeat:
            raise ACPError(error, -32603)
        return {"stopReason": "end_turn"}

    client.request = rpc
    return client, requests


@pytest.mark.parametrize("resume", [False, True])
async def test_same_model_without_extended_context(tmp_path, resume):
    client, calls = adapter(tmp_path)
    if resume:
        assert await client.load_session("one")
    else:
        await client.new_session()
    assert await client.prompt("one", "hello") == "end_turn"
    assert [m for m, _ in calls] == [
        "session/prompt", "session/set_config_option", "session/prompt"]
    assert calls[0] == calls[2]


@pytest.mark.parametrize("options", [
    {"name": "codex"}, {"offered": "other"}, {"error": "rate limited"},
    {"error": ERROR.replace("[1m]", "")}, {"activity": "session/update"},
    {"activity": "session/request_permission"},
])
async def test_never_guess_or_repeat_work(tmp_path, options):
    client, calls = adapter(tmp_path, **options)
    await client.new_session()
    with pytest.raises(ACPError):
        await client.prompt("one", "hello")
    assert len(calls) == 1


async def test_retry_is_bounded(tmp_path):
    client, calls = adapter(tmp_path, repeat=True)
    await client.new_session()
    with pytest.raises(ACPError):
        await client.prompt("one", "hello")
    assert len(calls) == 3


async def test_adapter_normalizes_current_selection(tmp_path):
    client, calls = adapter(tmp_path)
    await client.new_session()
    await client._dispatch("session/update", {"sessionId": "one", "update": {
        "sessionUpdate": "config_option_update", "configOptions": [
            {"id": "choice", "category": "model", "currentValue": BASE,
             "options": [{"group": "Claude", "options": [{"value": BASE}]}]}
        ]}})
    assert await client.prompt("one", "hello") == "end_turn"
    assert len(calls) == 3


@pytest.mark.parametrize("late", ["cancel", "tool", "mismatch", "refused"])
async def test_abort_if_selection_is_unsafe(tmp_path, late):
    client, calls = adapter(tmp_path)
    await client.new_session()
    original = client.request

    async def switch(method, params):
        result = await original(method, params)
        if method == "session/set_config_option":
            if late == "cancel":
                await client.cancel("one")
            elif late == "tool":
                client._note_activity("fs/write_text_file", {"sessionId": "one"})
            elif late == "mismatch":
                return {"configOptions": []}
            else:
                raise ACPError("refused")
        return result

    client.request = switch
    with pytest.raises(ACPError):
        await client.prompt("one", "hello")
    assert len(calls) == 2
    assert not client._prompting
