"""KAOS-as-benchmark-agent: container-backed tools and the frozen memory arm.
Runs without Harbor: the 'environment' is a local directory."""
import asyncio
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.harness.bank import MemoryBank
from kaos.harness.harbor_agent import EnvironmentTools, frozen_preface, run_task


class LocalEnv:
    """Duck-types harbor's BaseEnvironment over a local directory."""

    def __init__(self, root):
        self.root = str(root)

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        p = await asyncio.create_subprocess_shell(
            command, cwd=cwd or self.root, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
        out, err = await asyncio.wait_for(p.communicate(), timeout_sec)
        return SimpleNamespace(stdout=out.decode(), stderr=err.decode(),
                               return_code=p.returncode)

    async def upload_file(self, source_path, target_path):
        shutil.copy(source_path, target_path)


class ScriptedRouter:
    def __init__(self, replies):
        self.replies, self.seen, self.models = list(replies), [], {}

    async def route(self, agent_id, messages, tools, config):
        self.seen.append(json.loads(json.dumps(messages)))
        return self.replies.pop(0)


def reply(content="", calls=()):
    return SimpleNamespace(
        content=content, stop_reason="tool_use" if calls else "end_turn",
        usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
        tool_calls=[SimpleNamespace(id=f"c{i}", name=n, input=a)
                    for i, (n, a) in enumerate(calls)])


@pytest.fixture(autouse=True)
def _kaos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))


async def test_environment_tools_roundtrip(tmp_path):
    t = EnvironmentTools(LocalEnv(tmp_path), cwd=str(tmp_path))
    await t.write_file("src/app.py", "x = 1\ny = 2\n")
    assert "     2\ty = 2" in await t.read_file("src/app.py")
    await t.edit_file("src/app.py", "x = 1", "x = 41")
    assert (tmp_path / "src/app.py").read_text() == "x = 41\ny = 2\n"
    with pytest.raises(ValueError):
        await t.edit_file("src/app.py", "nope", "z")
    assert "src/app.py" in await t.glob("*.py")
    assert "app.py:1:x = 41" in await t.grep("x = 4")
    assert "[exit code 3]" in await t.bash("echo hi; exit 3")
    with pytest.raises(FileNotFoundError):
        await t.read_file("missing.txt")
    names = {x["function"]["name"] for x in t.registry(None).list_tools()}
    assert names == {"bash", "read_file", "write_file", "edit_file", "glob", "grep"}


async def test_run_task_executes_in_the_environment_and_journals(tmp_path):
    work = tmp_path / "container"
    work.mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([
        reply(calls=[("write_file", {"path": "hello.txt", "content": "Hello, world!\n"})]),
        reply(calls=[("bash", {"command": "cat hello.txt"})]),
        reply("Created hello.txt and verified its content."),
    ])
    out = await run_task(afs, router, LocalEnv(work), "Create hello.txt", cwd=str(work),
                         scratch=str(tmp_path / "scratch-a") if (tmp_path / "scratch-a").mkdir() is None else None)
    assert (work / "hello.txt").read_text() == "Hello, world!\n"
    assert out["tool_calls"] == 2 and out["arm"] == "off" and out["applied"] == 0
    assert out["usage"]["total_tokens"] == 10
    assert "Hello, world!" in [m for m in router.seen[-1] if m["role"] == "tool"][1]["content"]
    assert "<kaos_memory>" not in json.dumps(router.seen[0])
    row = afs.conn.execute("SELECT learning, metadata FROM harness_sessions").fetchone()
    assert row[0] == 0 and json.loads(row[1])["arm"] == "off"
    afs.close()


async def test_frozen_arm_injects_a_readonly_snapshot_and_learns_nothing(tmp_path):
    lib = str(tmp_path / "library.db")
    k = Kaos(lib)
    MemoryBank(k._get_conn).add("terminal-bench", "record",
                                "Check which package manager exists before installing",
                                kind="lesson")
    k.close()
    before = open(lib, "rb").read()
    text, ids, sha = frozen_preface(lib, "terminal-bench")
    assert "package manager" in text and len(ids) == 1 and len(sha) == 64

    work = tmp_path / "container"
    work.mkdir()
    (tmp_path / "scratch-b").mkdir()
    afs = Kaos(str(tmp_path / "trial.db"))
    router = ScriptedRouter([reply("done")])
    out = await run_task(afs, router, LocalEnv(work), "do the task", memory="frozen",
                         bank_db=lib, cwd=str(work), scratch=str(tmp_path / "scratch-b"))
    sent = json.dumps(router.seen[0])
    assert "package manager" in sent and "do the task" in sent
    assert out["library_sha256"] == sha and out["applied"] == 1
    # a scored run never writes to the library and proposes nothing
    assert open(lib, "rb").read() == before
    assert afs.conn.execute("SELECT COUNT(*) FROM memory_bank").fetchone()[0] == 0
    afs.close()
    with pytest.raises(ValueError):
        await run_task(None, router, LocalEnv(work), "x", memory="frozen")
    with pytest.raises(ValueError):
        await run_task(None, router, LocalEnv(work), "x", memory="learn-live")


def test_module_imports_without_harbor():
    import kaos.harness.harbor_agent as m
    assert hasattr(m, "run_task")
    subprocess.run(["true"], check=True)
