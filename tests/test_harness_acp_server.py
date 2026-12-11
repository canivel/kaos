"""kaos acp: an ACP client (the 'editor') talks to KAOS, which drives a
scripted agent behind it. Editor ⇄ KAOS ⇄ agent, all over stdio."""
import json
import os
import subprocess
import sys

import pytest
import yaml

from kaos import Kaos
from kaos.harness.acp import ACPClient, AgentSpec, content_text

FAKE = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("one\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    cfg = tmp_path / "kaos.yaml"
    cfg.write_text(yaml.safe_dump({"harness": {"agents": {"fake": {
        "command": [sys.executable, FAKE],
        "env": {"FAKE_ACTIONS": json.dumps([{"write": ["a.txt", "two\n"]}, {"say": "ok "}]),
                "FAKE_REFLECTION": json.dumps({"lessons": [{"text": "Edit a.txt carefully"}],
                                               "state": [], "history": []})}}}}}))
    db = tmp_path / "k.db"
    kaos = AgentSpec("kaos", [sys.executable, "-m", "kaos.cli.main", "acp", "-a", "fake",
                              "--db", str(db), "--config-file", str(cfg)],
                     env={"KAOS_HOME": str(tmp_path / "kaos-home")})
    return repo, db, kaos


async def run_editor(repo, kaos, allow: bool):
    updates, asked = [], []

    async def permission(params):
        asked.append(params["toolCall"])
        return "allow" if allow else "reject"

    client = ACPClient(kaos, str(repo), permission_handler=permission, startup_timeout=60)
    init = await client.start()
    try:
        sid = await client.new_session(str(repo))
        stop = await client.prompt(sid, "change a.txt", updates.append)
    finally:
        await client.close()
    return init, stop, updates, asked


async def test_editor_drives_kaos_which_drives_the_agent(setup):
    repo, db, kaos = setup
    init, stop, updates, asked = await run_editor(repo, kaos, allow=True)
    assert init["agentInfo"]["name"] == "kaos" and stop == "end_turn"
    text = "".join(content_text(u.get("content")) for u in updates
                   if u["sessionUpdate"] == "agent_message_chunk")
    assert text == "ok done"
    kinds = [u["sessionUpdate"] for u in updates]
    assert "tool_call" in kinds and "tool_call_update" in kinds
    # the inner agent's permission request was relayed to the editor
    assert asked and asked[0]["kind"] == "edit"
    assert (repo / "a.txt").read_text() == "two\n"
    # closing the connection ends the session: journaled, reflected, pending
    afs = Kaos(str(db))
    row = afs.conn.execute("SELECT backend, turns, ended_at FROM harness_sessions").fetchone()
    assert row[0] == "acp:fake" and row[1] == 1 and row[2] is not None
    assert afs.conn.execute("SELECT text, status FROM memory_bank WHERE kind = 'lesson'"
                            ).fetchall() == [("Edit a.txt carefully", "active")]   # learning is automatic by default
    afs.close()


async def test_editor_rejection_blocks_the_edit(setup):
    repo, db, kaos = setup
    _, stop, updates, asked = await run_editor(repo, kaos, allow=False)
    assert stop == "end_turn" and asked
    assert (repo / "a.txt").read_text() == "one\n"
    text = "".join(content_text(u.get("content")) for u in updates
                   if u["sessionUpdate"] == "agent_message_chunk")
    assert "DENIED" in text


async def test_editor_sees_slash_commands_modes_and_can_reload_a_session(setup):
    repo, db, kaos = setup
    updates = []
    client = ACPClient(kaos, str(repo), permission_handler=lambda p: _allow(), startup_timeout=60)
    init = await client.start()
    try:
        assert init["agentCapabilities"]["loadSession"] is True
        res = await client.request("session/new", {"cwd": str(repo), "mcpServers": []})
        sid = res["sessionId"]
        assert [m["id"] for m in res["modes"]["availableModes"]] \
            == ["ask", "auto", "readonly", "plan"]
        # a slash command is answered by KAOS, without a turn of the inner agent
        stop = await client.prompt(sid, "/usage", updates.append)
        text = "".join(content_text(u.get("content")) for u in updates
                       if u["sessionUpdate"] == "agent_message_chunk")
        assert stop == "end_turn" and "0 turns" in text
        await client.request("session/set_mode", {"sessionId": sid, "modeId": "auto"})
        await client.prompt(sid, "change a.txt", updates.append)
        assert (repo / "a.txt").read_text() == "two\n"       # auto: nobody was asked
        loaded = await client.request("session/load", {"sessionId": sid[-8:], "cwd": str(repo),
                                                       "mcpServers": []})
        assert loaded["modes"]["currentModeId"] == "ask"
    finally:
        await client.close()


async def _allow():
    return "allow"
