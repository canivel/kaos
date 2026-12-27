"""Inbox, real stdio resources and a real sandboxed Factory with recorded model edits."""

import asyncio
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import AsyncMock

import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.factory import factory
from kaos.harness import checks, connectors, slack_service
from kaos.harness.factory import Factory
from kaos.harness.slack_factory import Engine
from kaos.harness.slack_host import Hub, DENIED
from kaos.harness.workspace import Workspace, detect_sandbox
from tests.test_component_agents import ACCEPT, VERIFY, JOB, proposal
from tests.test_harness_session import ScriptedRouter, reply

T = 1840000000


def event(i=1, user="UMIA", text="projects", **extra):
    return dict(
        api_app_id="A123",
        team_id="T123",
        type="event_callback",
        event_id=f"Ev{i}",
        event={
            **dict(
                type="message",
                channel_type="im",
                channel="D" + user[1:],
                user=user,
                text=text,
                ts=f"{T}.01",
            ),
            **extra,
        },
    )


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "local"))
    for name in ("board", "personal"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "core.py").write_text("def value():return -1\n")
    board = dict(
        members=["UMIA", "ULEO", "UREV"],
        reviewers=["UMIA", "ULEO"],
        root=str((tmp_path / "board").resolve()),
        verify=VERIFY,
        acceptance=ACCEPT,
        resources=dict(note=dict(connector="echo", uri="notes://today")),
    )
    policy = dict(
        team="T123",
        app="A123",
        model="local",
        members=["UMIA", "ULEO", "UREV", "UOUT"],
        channels={"UMIA": "DMIA"},
        projects=dict(board=board),
        personal=dict(
            UMIA=dict(root=str((tmp_path / "personal").resolve()), verify=VERIFY, acceptance=ACCEPT)
        ),
    )
    fake = AsyncMock()
    fake.prepare.return_value = {"base": "A"}
    fake.run.return_value = ("review", "run123")
    return Hub(tmp_path / "host", policy, fake, clock=lambda: T)


def test_access(hub):
    for bad in [
        None,
        {},
        event(user="UOUT", channel="DMIA"),
        event(user="UGUY"),
        event(subtype="changed"),
        event(ts=f"{T - 121}.01"),
        event(team="T987"),
        event(user_team="T987"),
        event(channel="DOTHER"),
        event(thread_ts="123"),
        event(channel_type="channel"),
        event(bot_id="B123"),
        dict(event(), team_id="T222"),
        dict(event(), api_app_id="A222"),
        dict(event(), is_ext_shared_channel=True),
    ]:
        assert not hub.accept(bad)
    assert hub.accept(event())
    assert not hub.accept(event())
    assert hub.accept(event(2))
    assert hub.accept(event(3, "ULEO"))
    assert [hub.claim()["uid"] for _ in range(2)] == ["UMIA", "ULEO"]
    assert not hub.claim()
    hub.recover()
    assert hub.claim()["event"] == "Ev2"
    with slack_service.owner(hub.home), pytest.raises(RuntimeError), slack_service.owner(hub.home):
        pass


def test_config(hub):
    with pytest.raises(ValueError):
        Hub(hub.home, dict(hub.cfg, team="T999"), None)
    for change in [
        dict(sync=True),
        dict(root=hub.cfg["projects"]["board"]["root"]),
        dict(limit=0),
        dict(verify=ACCEPT),
    ]:
        cfg = deepcopy(hub.cfg)
        cfg["personal"]["UMIA"].update(change)
        with pytest.raises(ValueError):
            Hub(hub.home, cfg, None)


async def test_isolation(hub):
    router = ScriptedRouter(
        [
            reply("private-answer"),
            reply("project-answer"),
            reply("leo-answer"),
            reply("again"),
            reply("empty"),
        ]
    )
    hub.engine = Engine(hub.home, {}, "local", router)
    for user, msg in [
        ("UMIA", "ask confidential"),
        ("UMIA", "project board"),
        ("UMIA", "ask proposal"),
        ("ULEO", "project board"),
        ("ULEO", "ask second"),
        ("UMIA", "private"),
        ("UMIA", "ask recall"),
        ("UMIA", "new"),
        ("UMIA", "ask reset"),
    ]:
        await hub.handle(user, msg)
    assert [len(x) for x in router.seen] == [1, 1, 1, 3, 1]
    assert router.seen[3][0]["content"] == "confidential"
    assert b"confidential" not in hub.path.read_bytes()
    assert "board" not in await hub.handle("UOUT", "projects")
    assert DENIED in await hub.handle("UOUT", "project board")
    assert await hub.handle("UOUT", "read note") == DENIED
    assert await hub.handle("ULEO", "read notes://today") == DENIED
    connectors.add(
        connectors.Connector(
            name="echo",
            command=sys.executable,
            args=[str(Path(__file__).parent / "fixtures" / "echo_mcp_server.py")],
        )
    )
    assert "ship the connectors" in await hub.handle("ULEO", "read note")
    connectors.set_enabled("echo", False)
    with pytest.raises(PermissionError):
        await hub.handle("ULEO", "read note")


async def request(hub, brief="shared brief"):
    for user in ("UMIA", "ULEO", "UREV"):
        await hub.handle(user, "project board")
    return (await hub.handle("UMIA", "build " + brief)).split()[2]


async def test_authorization(hub):
    job = await request(hub)
    for user in ("UREV", "UOUT"):
        assert job not in await hub.handle(user, "requests")
        assert "shared brief" not in await hub.handle(user, "review " + job)
    assert "shared brief" in await hub.handle("UMIA", "review " + job)
    assert DENIED in await hub.handle("UMIA", "approve " + job)
    assert "Read the brief" in await hub.handle("ULEO", "approve " + job)
    await hub.handle("ULEO", "review " + job)
    a, b = await asyncio.gather(*(hub.handle("ULEO", "approve " + job) for _ in range(2)))
    assert "run123" in a and "run123" in b
    hub.engine.run.assert_awaited_once()
    assert "run123" in await hub.handle("UMIA", "status " + job)
    assert "run123" not in await hub.handle("UREV", "status " + job)


async def test_revalidation(hub):
    job = await request(hub)
    await hub.handle("ULEO", "review " + job)
    hub.engine.prepare.return_value = {"base": "B"}
    assert "changed" in await hub.handle("ULEO", "approve " + job)
    hub.clock = lambda: T + 901
    assert "Expired" in await hub.handle("ULEO", "approve " + job)
    hub.prune()
    hub.engine.run.assert_not_awaited()


async def test_restart(hub):
    assert hub.accept(event())
    hub2 = Hub(hub.home, dict(hub.cfg, daily=1), hub.engine, clock=hub.clock)
    assert not hub2.claim()
    send = AsyncMock(return_value=True)
    hub.engine.ask.return_value = "once"
    for i in range(2, 4):
        assert hub2.accept(event(i, text="ask private"))
        assert await hub2.once(send)
    hub.engine.ask.assert_awaited_once()
    assert "Daily" in send.await_args.args[1]
    assert send.await_args.args[0] == "DMIA"


@pytest.mark.skipif(detect_sandbox() == "none", reason="offline sandbox required")
@pytest.mark.parametrize("good", [False, True])
async def test_factory(hub, good):
    router = ScriptedRouter([proposal() if good else proposal("def value():return 1\n")])
    hub.engine = Engine(hub.home, {}, "local", router)
    job = await request(hub, JOB["task"])
    await hub.handle("ULEO", "review " + job)
    answer = await hub.handle("ULEO", "approve " + job)
    assert ("· review ·" if good else "· failed ·") in answer
    assert len(router.seen) == 1
    root = Path(hub.cfg["projects"]["board"]["root"])
    assert "-1" in (root / "core.py").read_text()
    with Kaos(str(hub.engine.path("project:board"))) as db, Workspace(root) as ws:
        bank = Factory(db, None).bank
        bank.add(
            ws.scope, "record", checks.canonical(checks.Rule(".", "call", "obsolete")), kind="check"
        )
    assert "1 active" in await hub.handle("ULEO", "checks")
    await hub.handle("UMIA", "private")
    assert "0 active" in await hub.handle("UMIA", "checks")


def test_cli(hub):
    root = hub.home
    (root / "config").write_text("models:\n  local: {}\nharness:\n  learning: review\n")
    (root / "policy").write_text(json.dumps(hub.cfg))
    result = CliRunner().invoke(
        factory,
        [
            "--db",
            str(root / "afs"),
            "--config",
            str(root / "config"),
            "slack-host",
            "--state",
            str(root),
            "--policy",
            str(root / "policy"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == dict(valid=True, members=4, projects=1)


async def test_live_transport_stub(hub, monkeypatch):
    replies = []

    def send(domain, path, body, token):
        assert domain == "slack.com" and token == "xoxb-demo"
        if path == "/api/auth.test":
            return dict(team_id="T123", bot_id="B123")
        assert path == "/api/chat.postMessage"
        assert body["blocks"][0]["text"]["type"] == "plain_text"
        assert not body["mrkdwn"] and not body["unfurl_links"]
        replies.append((body["channel"], body["text"]))
        return dict(channel=body["channel"])

    async def listen(channel, app, ready, *, on_event):
        ready.set()
        for msg in [
            event(),
            event(),
            event(2, user="UOUT"),
            event(3, user="UNO"),
            event(4, subtype="bot_message"),
        ]:
            await asyncio.to_thread(on_event, msg)
        await asyncio.Future()

    monkeypatch.setattr(slack_service, "_slack", listen)
    monkeypatch.setattr(slack_service, "_post", send)
    task = asyncio.create_task(slack_service.serve(hub, "xapp-demo", "xoxb-demo"))
    try:
        async with asyncio.timeout(5):
            while len(replies) < 2:
                await asyncio.sleep(0.02)
        assert sorted(replies) == [
            ("DMIA", "Current: private\nAvailable: private, board"),
            ("DOUT", "Current: private\nAvailable: private"),
        ]
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_personal_build_and_decline(hub):
    job = (await hub.handle("UMIA", "build solo")).split()[2]
    assert job not in await hub.handle("ULEO", "requests")
    assert "Read the brief" in await hub.handle("UMIA", "approve " + job)
    await hub.handle("UMIA", "review " + job)
    assert "review" in await hub.handle("UMIA", "approve " + job)
    assert hub.engine.run.await_args.args[0] == "personal:UMIA"
    job = await request(hub)
    await hub.handle("ULEO", "review " + job)
    await hub.handle("UMIA", "decline " + job)
    assert "declined" in await hub.handle("ULEO", "approve " + job)
    hub.engine.run.assert_awaited_once()


async def test_failed_review_delivery_disallows_approval(hub):
    job = await request(hub)
    assert hub.accept(event(25, "ULEO", "review " + job))
    await hub.once(AsyncMock(return_value=False))
    assert "Read the brief" in await hub.handle("ULEO", "approve " + job)
    assert "control" in await hub.handle("UMIA", "build typo\u202e.txt")
    await hub.handle("ULEO", "review " + job)
    hub.recover()
    assert "Read the brief" in await hub.handle("ULEO", "approve " + job)
    hub.engine.run.assert_not_awaited()


def test_checkout_cannot_move_to_a_new_owner(hub):
    other = deepcopy(hub.cfg)
    other["personal"]["ULEO"] = other["personal"].pop("UMIA")
    with pytest.raises(ValueError, match="another scope"):
        Hub(hub.home, other, None)


@pytest.mark.skipif(detect_sandbox() == "none", reason="offline sandbox required")
async def test_personal_reviewed_learning_stays_personal(hub):
    root = Path(hub.cfg["personal"]["UMIA"]["root"])
    (root / "core.py").write_text("import sqlite3\ndef value():return 1\n")
    router = ScriptedRouter([proposal("import json\ndef value():return 2\n")])
    hub.engine = Engine(hub.home, {}, "local", router)
    job = (
        await hub.handle("UMIA", "build Edit only core.py. Never import sqlite3 here. Return two.")
    ).split()[2]
    await hub.handle("UMIA", "review " + job)
    assert "· review ·" in await hub.handle("UMIA", "approve " + job)
    assert "0 active" in await hub.handle("UMIA", "checks")
    with Kaos(str(hub.engine.path("personal:UMIA"))) as db:
        factory = Factory(db, None, import_shared=False)
        run = await factory.apply(factory.history()[0]["id"], "review")
        assert run["state"] == "applied", run.get("error")
        pending = list(checks.entries(factory.bank, run["scope"], "pending"))
        assert len(pending) == 1
        assert factory.bank.set_status(run["scope"], pending[0][1]["entry_id"], "active").accepted
    assert "sqlite3" in await hub.handle("UMIA", "checks")
    await hub.handle("UMIA", "project board")
    assert "0 active" in await hub.handle("UMIA", "checks")
    await hub.handle("UMIA", "private")
    assert "sqlite3" in await hub.handle("UMIA", "checks")


async def test_revocation_drops_queue_and_approval_without_exposing_text(hub):
    from kaos.harness.slack_admin import administer

    job = await request(hub, "do not include this secret")
    await hub.handle("ULEO", "review " + job)
    assert hub.accept(event(60, text="ask confidential"))
    report = administer(hub.home, revoke="UMIA", clock=hub.clock)
    assert "secret" not in json.dumps(report)
    assert "confidential" not in json.dumps(report)
    assert report["revoked"] == ["UMIA"]
    assert not hub.claim()
    assert not hub.accept(event(61))
    assert "revoked" in await hub.handle("ULEO", "approve " + job)
    hub.engine.run.assert_not_called()
    restarted = Hub(hub.home, hub.cfg, hub.engine, clock=hub.clock)
    with pytest.raises(PermissionError):
        await restarted.handle("UMIA", "projects")
    assert "board" in await restarted.handle("ULEO", "projects")


async def test_retention(hub):
    router = ScriptedRouter([reply("temporary"), reply("new")])
    hub.engine = Engine(hub.home, {}, "local", router)
    await hub.handle("UMIA", "ask yesterday")
    hub.clock = lambda: T + 7 * 86400
    await hub.handle("UMIA", "ask today")
    assert len(router.seen[-1]) == 1
    hub.clock = lambda: T + 15 * 86400
    hub.prune()
    with hub.db() as db:
        assert not db.execute("select * from history").fetchall()


async def test_revoked_author_interrupts_approved_build(hub):
    from kaos.harness.slack_admin import administer

    running = asyncio.Event()
    stopped = asyncio.Event()

    async def run(*args):
        running.set()
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    hub.engine.run = run
    job = await request(hub)
    await hub.handle("ULEO", "review " + job)
    task = asyncio.create_task(hub.handle("ULEO", "approve " + job))
    await asyncio.wait_for(running.wait(), timeout=2)
    administer(hub.home, revoke="UMIA", clock=hub.clock)
    with pytest.raises(PermissionError):
        await asyncio.wait_for(task, timeout=2)
    assert stopped.is_set()
    assert "interrupted" in await hub.handle("ULEO", "status " + job)


def test_access_cli_needs_explicit_authority(hub):
    args = [
        "--db",
        str(hub.home / "cli.db"),
        "slack-access",
        "--state",
        str(hub.home),
        "--revoke",
        "UMIA",
    ]
    cli = CliRunner()
    assert cli.invoke(factory, args).exit_code == 2
    assert hub.accept(event(90))
    r = cli.invoke(factory, [*args, "--approve"])
    assert json.loads(r.output)["revoked"] == ["UMIA"]
    assert not hub.accept(event(91))
