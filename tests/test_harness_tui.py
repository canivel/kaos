"""The full-screen chat client, driven headlessly against a scripted agent."""
import asyncio
import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("textual")
from textual.widgets import Markdown, OptionList, Static  # noqa: E402

from kaos import Kaos  # noqa: E402
from kaos.cli.tui import ChatApp, LessonsScreen, PromptInput, ToolLine  # noqa: E402
from kaos.harness.acp import AgentSpec  # noqa: E402
from kaos.harness.bank import MemoryBank  # noqa: E402
from kaos.harness.session import ACPBackend  # noqa: E402
from kaos.harness.workspace import Workspace  # noqa: E402

FAKE = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")
FIXED = "def mean(xs):\n    return sum(xs) / len(xs) if xs else 0\n"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def mean(xs):\n    return sum(xs) / len(xs)\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    afs = Kaos(str(tmp_path / "k.db"))
    yield afs, Workspace(repo, sandbox="none"), repo
    afs.close()


def backend(**env):
    return ACPBackend(AgentSpec("fake", [sys.executable, FAKE],
                                env={k: json.dumps(v) for k, v in env.items()}))


async def type_text(pilot, text):
    for ch in text:
        await pilot.press("space" if ch == " " else ch)


async def settle(pilot, app, seconds=5.0):
    for _ in range(int(seconds / 0.1)):
        await pilot.pause(0.1)
        if not app._busy and app._perm is None:
            return
    raise AssertionError("the turn did not finish")


def texts(app):
    out = []
    for w in app.query_one("#log").children:
        if isinstance(w, Markdown):
            out.append(("md", w.source))
        elif isinstance(w, ToolLine):
            out.append(("tool", f"{w.state}:{w.kind}:{w.title}"))
        elif isinstance(w, Static):
            out.append((" ".join(w.classes) or "static", str(w.render())))
    return out


async def test_turn_with_permission_streaming_and_review(env):
    afs, ws, repo = env
    MemoryBank(afs._get_conn).add(ws.scope, "record", "Run make gen first", kind="lesson")
    app = ChatApp(afs, ws, backend(
        FAKE_ACTIONS=[{"say": "Looking at it.\n\n"}, {"write": ["calc.py", FIXED]},
                      {"fail_tool": "pytest -q"}, {"say": "Fixed **mean**. "}],
        FAKE_REFLECTION={"lessons": [{"text": "Guard empty input in calc.py"}],
                         "state": [], "history": []}), mode="ask")
    async with app.run_test(size=(120, 40)) as pilot:
        await settle(pilot, app)
        assert any("1 memory entries" in str(c.render())
                   for c in app.query_one("#log").children[:3])
        assert "Run make gen first" in str(app.query_one("#side", Static).render())

        await pilot.click("#prompt")
        await type_text(pilot, "fix calc.py")
        await pilot.press("enter")
        for _ in range(50):                       # the agent asks before editing
            await pilot.pause(0.1)
            if app._perm is not None:
                break
        assert app._perm is not None and (repo / "calc.py").read_text() != FIXED
        assert "waiting for your answer" in str(app.query_one("#status", Static).render())
        await pilot.press("y")
        await settle(pilot, app)

        assert (repo / "calc.py").read_text() == FIXED
        seen = texts(app)
        kinds = [k for k, _ in seen]
        # text streamed before the first tool call is not lost, and order holds
        assert any(k == "md" and "Looking at it." in t for k, t in seen)
        assert kinds.index("user") < kinds.index("md") < kinds.index("tool")
        assert ("tool", "ok:edit:Write calc.py") in seen
        assert ("tool", "fail:execute:pytest -q") in seen
        assert any(k == "md" and "Fixed **mean**. done" in t for k, t in seen)
        assert any(k == "perm" and "allowed" in t for k, t in seen)
        assert "calc.py" in str(app.query_one("#side", Static).render())

        await pilot.press("shift+tab")
        assert app.session.permissions.mode == "auto"

        await app.action_finish()
        for _ in range(60):
            await pilot.pause(0.1)
            if isinstance(app.screen, LessonsScreen):
                break
        assert isinstance(app.screen, LessonsScreen)
        await pilot.press("enter")                # accept what is ticked
        await pilot.pause(0.5)
    assert app.return_value["turns"] == 1 and app.return_value["proposals"] == 1
    lessons = {e["text"] for e in MemoryBank(afs._get_conn).lessons(ws.scope)}
    assert lessons == {"Run make gen first", "Guard empty input in calc.py"}


async def test_denied_permission_and_slash_commands(env):
    afs, ws, repo = env
    app = ChatApp(afs, ws, backend(FAKE_ACTIONS=[{"write": ["calc.py", FIXED]}]),
                  mode="ask", learning=False)
    async with app.run_test(size=(120, 40)) as pilot:
        await settle(pilot, app)
        await pilot.click("#prompt")

        # the slash menu filters as you type and enter completes a prefix
        await type_text(pilot, "/ve")
        await pilot.pause(0.1)
        menu = app.query_one("#slash", OptionList)
        assert menu.has_class("open") and menu.option_count == 1
        await pilot.press("enter")
        prompt = app.query_one("#prompt", PromptInput)
        assert prompt.value == "/verify "
        await type_text(pilot, "true")
        await pilot.press("enter")
        await settle(pilot, app)
        assert app.session.outcome == "pass"

        await type_text(pilot, "change it")
        await pilot.press("enter")
        for _ in range(50):
            await pilot.pause(0.1)
            if app._perm is not None:
                break
        await pilot.press("n")
        await settle(pilot, app)
        assert (repo / "calc.py").read_text() != FIXED
        assert any(k == "perm" and "denied" in t for k, t in texts(app))

        await type_text(pilot, "/mode auto")
        await pilot.press("enter")
        await type_text(pilot, "change it")
        await pilot.press("enter")
        await settle(pilot, app)
        assert (repo / "calc.py").read_text() == FIXED

        await type_text(pilot, "/undo")
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert (repo / "calc.py").read_text() != FIXED

        await pilot.press("up")                   # history
        assert prompt.value == "/undo"
        await pilot.press("ctrl+b")
        assert not app.query_one("#side").has_class("open")
        await app.action_finish()
        await pilot.pause(0.5)
    assert app.return_value["proposals"] == 0     # learning off: nothing proposed


async def test_agent_that_cannot_start_shows_a_usable_error(env):
    afs, ws, _ = env
    app = ChatApp(afs, ws, ACPBackend(AgentSpec("ghost", ["definitely-not-installed-xyz"])))
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause(0.6)
        assert any("Could not start the agent" in t for _, t in texts(app))
        await pilot.press("ctrl+c")
        await pilot.pause(0.5)


async def test_shared_commands_queueing_and_file_completion(env):
    afs, ws, repo = env
    # Keep the first turn in flight until we observe the queued message.
    # A fixed agent delay races slow event loops on shared runners.
    release = asyncio.Event()
    agent = backend(FAKE_ACTIONS=[{"say": "ok "}])
    send = agent.prompt

    async def gated(text):
        await asyncio.wait_for(release.wait(), timeout=10)
        return await send(text)

    agent.prompt = gated
    app = ChatApp(afs, ws, agent, mode="auto", learning=False)
    async with app.run_test(size=(140, 44)) as pilot:
        await settle(pilot, app)
        await pilot.click("#prompt")
        prompt = app.query_one("#prompt", PromptInput)

        # a shared command that only this conversation's commands layer knows
        await type_text(pilot, "/usage")
        await pilot.press("enter")
        await pilot.pause(0.2)
        await pilot.press("enter")
        await pilot.pause(0.3)
        assert any("0 turns" in t for _, t in texts(app))
        prompt.value = "/mode plan"
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert app.session.permissions.mode == "plan"
        assert "plan" in str(app.query_one("#status", Static).render())
        prompt.value = "/permissions allow bash:pytest*"
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert any("Saved for this project: allow bash:pytest*" in t for _, t in texts(app))

        # @ completes a project file
        await type_text(pilot, "look at @cal")
        await pilot.pause(0.2)
        menu = app.query_one("#slash", OptionList)
        assert menu.has_class("open")
        await pilot.press("enter")
        assert prompt.value == "look at @calc.py "

        # a message typed while the agent works is queued and sent afterwards
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert app._busy
        prompt.value = "and then this"
        await pilot.press("enter")
        await pilot.pause(0.1)
        assert app._queue == ["and then this"]
        assert any("queued: and then this" in t for _, t in texts(app))
        release.set()
        for _ in range(80):
            await pilot.pause(0.1)
            if app.session.turns == 2 and not app._busy:
                break
        assert app.session.turns == 2 and app._queue == []
        users = [t for k, t in texts(app) if k == "user"]
        assert users[-1].endswith("and then this")
        proc = app.session.backend.client.proc
        assert proc.returncode is None
    assert proc.returncode is not None and proc.stdin.is_closing()


async def test_a_list_is_picked_with_arrows_and_enter_or_a_number(env):
    afs, ws, repo = env
    app = ChatApp(afs, ws, backend(FAKE_ACTIONS=[{"say": "ok"}]), mode="ask")
    async with app.run_test(size=(120, 40)) as pilot:
        await settle(pilot, app)
        await pilot.click("#prompt")
        await type_text(pilot, "/mode")
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert app._choice is not None
        shown = str(app._choice["widget"].render())
        assert "› " in shown and "enter chooses" in shown and "← now" in shown
        await pilot.press("down")
        await pilot.press("down")
        await pilot.press("up")                    # on the second row: auto
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert app.session.permissions.mode == "auto" and app._choice is None
        # typing the number works as well, and escape closes a list
        await type_text(pilot, "/mode")
        await pilot.press("enter")
        await pilot.pause(0.2)
        await type_text(pilot, "3")
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert app.session.permissions.mode == "readonly"
        await type_text(pilot, "/mode")
        await pilot.press("enter")
        await pilot.pause(0.2)
        await pilot.press("escape")
        assert app._choice is None and app.session.permissions.mode == "readonly"
    assert app.session.backend.client.proc.returncode is not None
