from unittest.mock import AsyncMock, Mock
import pytest
from kaos.ui import provider_setup as setup


@pytest.mark.parametrize("key,argv", [("claude", ("auth", "login")), ("codex", ("login",))])
async def test_approved_sign_in(monkeypatch, key, argv, tmp_path):
    program = str(tmp_path / "tool")
    monkeypatch.setattr(setup.shutil, "which", lambda _: program)
    proc = Mock(wait=AsyncMock(return_value=0), returncode=0)
    spawn = AsyncMock(return_value=proc)
    monkeypatch.setattr(setup.asyncio, "create_subprocess_exec", spawn)
    assert (await setup.login(key))["completed"]
    assert spawn.await_args.args == (program, *argv)
    assert spawn.await_args.kwargs["stdout"] == setup.subprocess.DEVNULL
    with pytest.raises(ValueError):
        await setup.login("gh other")
    assert spawn.await_count == 1


async def test_absent_provider(monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda _: None)
    assert await setup.login("gemini") == {"install": True}
