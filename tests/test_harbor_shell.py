"""The optional shell protocol only executes complete blocks in the task environment."""
import pytest

from kaos import Kaos
from kaos.harness.harbor_agent import run_task
from tests.test_harness_harbor import LocalEnv, ScriptedRouter, reply


async def trial(tmp_path, monkeypatch, responses):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    router = ScriptedRouter(responses)
    with Kaos(str(tmp_path / "db")) as db:
        out = await run_task(db, router, LocalEnv(tmp_path), "create result", cwd=str(tmp_path),
                             scratch=str(tmp_path), profile="shell", time_budget_sec=120)
    assert not any(router.tools_seen)
    return out, router


GOOD = "```bash\necho ok > result\ntest -s result\n```\nDONE"


@pytest.mark.asyncio
async def test_success_needs_no_summary_call(tmp_path, monkeypatch):
    out, router = await trial(tmp_path, monkeypatch, [reply(GOOD)])
    assert out["tool_calls"] == len(router.seen) == 1
    assert out["stop_reason"] == "end_turn"
    assert (tmp_path / "result").read_text().strip() == "ok"


@pytest.mark.asyncio
async def test_execution_status_overrides_text(tmp_path, monkeypatch):
    first = "```bash\necho DONE; false; touch wrong\n```\nDONE"
    out, router = await trial(tmp_path, monkeypatch, [reply(first), reply(GOOD)])
    assert out["tool_calls"] == 2 and not (tmp_path / "wrong").exists()
    assert router.seen[-1][-2] == {"role": "assistant", "content": first}
    assert "exit code 1" in router.seen[-1][-1]["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["```bash\ntouch wrong", "try this\n```bash\ntouch wrong\n```",
                                  "```bash\ntouch wrong\n```\n```bash\ntrue\n```", "length", "native"])
async def test_invalid_response_never_executed(tmp_path, monkeypatch, bad):
    invalid = reply(bad)
    if bad == "length":
        invalid = reply("```bash\ntouch wrong\n```\nDONE")
        invalid.stop_reason = "max_tokens"
    if bad == "native":
        invalid = reply(calls=[("bash", {"command": "touch wrong"})])
    out, router = await trial(tmp_path, monkeypatch, [invalid, reply(GOOD)])
    assert not (tmp_path / "wrong").exists()
    assert out["continues"] == 1 and out["tool_calls"] == 1 and len(router.seen) == 2


@pytest.mark.asyncio
async def test_bound_format_recovery(tmp_path, monkeypatch):
    out, router = await trial(tmp_path, monkeypatch, [reply("done")] * 5)
    assert len(router.seen) == 2 and out["tool_calls"] == 0
    assert out["stop_reason"] == "invalid_command"
