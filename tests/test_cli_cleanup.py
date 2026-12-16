"""Exercise local model cancellation with unread stdin and no provider login."""

import asyncio
import sys

import pytest

from kaos.router.cli_models import CodexCLIProvider


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", [False, True], ids=["timeout", "cancel"])
async def test_cli_abort_drains_pipes_before_return(tmp_path, monkeypatch, cancel):
    started = asyncio.Event()
    launch = asyncio.create_subprocess_exec
    processes = []

    async def tracked(*args, **kwargs):
        child = await launch(*args, **kwargs)
        processes.append(child)
        started.set()
        return child

    monkeypatch.setattr(asyncio, "create_subprocess_exec", tracked)
    provider = CodexCLIProvider(timeout=20 if cancel else 0.25)
    cmd = [sys.executable, "-c", "import time; time.sleep(30)"]
    work = asyncio.create_task(provider._run(cmd, "x" * 1_000_000, str(tmp_path)))
    await asyncio.wait_for(started.wait(), timeout=10)
    if cancel:
        await asyncio.sleep(0.05)
        work.cancel()
    with pytest.raises(asyncio.CancelledError if cancel else TimeoutError):
        await work
    (process,) = processes
    assert process.returncode is not None
    assert process.stdin.is_closing()
    assert process.stdout.at_eof() and process.stderr.at_eof()
