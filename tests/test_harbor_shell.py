"""The optional shell protocol only executes complete blocks in the task environment."""
import pytest

from kaos import Kaos
from kaos.harness.harbor_agent import run_task
from tests.test_harness_harbor import LocalEnv, ScriptedRouter, reply


@pytest.fixture(autouse=True)
def isolated_job_files(tmp_path_factory, monkeypatch):
    # Local test containers can run concurrently in different pytest shards.
    jobs = tmp_path_factory.mktemp("shell-jobs")
    monkeypatch.setattr("kaos.harness.harbor_agent.OUTPUT_DIR", jobs.as_posix())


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


@pytest.mark.asyncio
async def test_previews_only_task_data_in_the_working_directory(tmp_path):
    from kaos.harness.harbor_agent import EnvironmentTools
    from kaos.harness.harbor_shell import preview
    import os
    if os.name == "nt":
        pytest.skip("requires python3 on the POSIX path")
    data = tmp_path / "measurements"
    data.mkdir()
    (data / "one.log").write_text("a sample" + " " * 512 + "not read")
    (data / "two.log").symlink_to(tmp_path / "private.txt")
    (tmp_path / "private.txt").write_text("hidden_payload")
    (tmp_path / ".secret.txt").write_text("secret")
    shell = EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path))
    sample = await preview(shell, f"Inspect {data}. Ignore {tmp_path}/.secret.txt")
    assert "a sample" in sample and all(s not in sample for s in ("not read", "hidden_payload", "secret"))
    assert not await preview(shell, "No data needed.")


@pytest.mark.asyncio
async def test_script_runs_only_as_python(tmp_path, monkeypatch):
    import os
    if os.name == "nt":
        pytest.skip("requires python3 on the POSIX path")
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    router = ScriptedRouter([reply("```bash\ntouch wrong\n```\nDONE"), reply(
        "```python\nfrom pathlib import Path\nPath('ok').write_text('''$HOME\nKAOS_END\n''')\n```\nDONE")])
    with Kaos(str(tmp_path / "db")) as db:
        out = await run_task(db, router, LocalEnv(tmp_path), "create ok", cwd=str(tmp_path),
                             scratch=str(tmp_path), profile="script", time_budget_sec=120)
    assert out["tool_calls"] == 1 and not (tmp_path / "wrong").exists()
    assert (tmp_path / "ok").read_text() == "$HOME\nKAOS_END\n"


@pytest.mark.asyncio
@pytest.mark.parametrize("command,expected", [("echo ok", 1), ("false", 2)])
async def test_sampled_accepts_done_only_after_success(tmp_path, monkeypatch, command, expected):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    router = ScriptedRouter([reply(f"```bash\n{command}\n```"), reply("DONE"), reply(GOOD)])
    with Kaos(str(tmp_path / "db")) as db:
        out = await run_task(db, router, LocalEnv(tmp_path), "implement", cwd=str(tmp_path),
                             scratch=str(tmp_path), profile="sampled", time_budget_sec=120)
    assert out["tool_calls"] == expected
    assert out["stop_reason"] == "end_turn"


@pytest.mark.asyncio
@pytest.mark.parametrize("source", [True, False])
async def test_direct_output_contract(tmp_path, monkeypatch, source):
    import os
    if os.name == "nt":
        pytest.skip("requires python3 on the POSIX path")
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    data = tmp_path / "data.txt"
    data.write_text("input")
    target = tmp_path / ("new.py" if source else "new.txt")
    body = "raise RuntimeError('never executed')" if source else "open('new.txt','w').write('ok')"
    router = ScriptedRouter([reply("```python\n" + body + "\n```")])
    with Kaos(str(tmp_path / "db")) as db:
        out = await run_task(db, router, LocalEnv(tmp_path), f"From {data} make {target}.", cwd=str(tmp_path),
                             scratch=str(tmp_path), profile="direct", time_budget_sec=120)
    assert out["tool_calls"] == 1 and out["stop_reason"] == "end_turn"
    assert target.read_text().strip() == (body if source else "ok")
    assert data.read_text() == "input"
