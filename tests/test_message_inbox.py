"""Offline protocol fixtures. Never send a message or use account credentials."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import hmac
import json
import sqlite3

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from kaos.harness.message_gateway import PROVIDERS
from kaos.harness.message_inbox import Inbox, summary

SCOPE = dict(org="one", project="research", host="desktop")
SECRET = b"offline_test_credential"
KEY = Ed25519PrivateKey.generate()


def packet(name, text, when, number=1, user="23", edit=False):
    h = {}
    key = SECRET
    if name == "telegram":
        event = {
            "chat": {"type": "private", "id": int(user)},
            "from": {"id": int(user), "is_bot": False},
            "text": text,
            "date": when,
        }
        if edit:
            event["forward_origin"] = {}
        data = {"update_id": number, "message": event}
        h = {"X-Telegram-Bot-Api-Secret-Token": key.decode()}
    elif name == "slack":
        event = dict(
            type="message", channel_type="im", channel=user, user=user, text=text, ts=f"{when}.123"
        )
        if edit:
            event["subtype"] = "message_changed"
        data = dict(
            api_app_id="app",
            team_id="team",
            event_id=f"Ev{number}",
            event=event,
            type="event_callback",
        )
    elif name == "whatsapp":
        message = {
            "text": {"body": text},
            "type": "text",
            "from": user,
            "id": f"wamid.{number}=",
            "timestamp": str(when),
        }
        if edit:
            message["context"] = {"forwarded": True}
        value = dict(
            metadata=dict(phone_number_id="app"), messaging_product="whatsapp", messages=[message]
        )
        data = dict(
            object="whatsapp_business_account",
            entry=[dict(changes=[dict(field="messages", value=value)])],
        )
    else:
        data = dict(
            application_id="app",
            type=2,
            channel_id=user,
            id=str(number),
            channel=dict(type=1, id=user),
            user=dict(id=user),
            data=dict(name="kaos", options=[dict(type=3, name="command", value=text)]),
        )
        if edit:
            data["guild_id"] = "server"
    raw = json.dumps(data).encode()
    timestamp = str(when)
    if name == "slack":
        signature = hmac.new(key, b"v0:" + timestamp.encode() + b":" + raw, hashlib.sha256)
        h = {
            "X-Slack-Signature": "v0=" + signature.hexdigest(),
            "X-Slack-Request-Timestamp": timestamp,
        }
    elif name == "discord":
        key = KEY.public_key().public_bytes_raw()
        h = {
            "X-Signature-Ed25519": KEY.sign(timestamp.encode() + raw).hex(),
            "X-Signature-Timestamp": timestamp,
        }
    elif name == "whatsapp":
        h = {"X-Hub-Signature-256": "sha256=" + hmac.new(key, raw, hashlib.sha256).hexdigest()}
    return PROVIDERS[name], "app", key, h, raw


def setup(tmp_path, name):
    now = [1000]
    box = Inbox(tmp_path / "relay.db", clock=lambda: now[0])
    sender = "team:23" if name == "slack" else "23"
    link = box.pair(PROVIDERS[name], "app", sender, "23", **SCOPE, approved=True)
    now[0] += 1
    return now, box, link


@pytest.mark.parametrize("name", list(PROVIDERS))
def test_original_private_command_only(tmp_path, name):
    now, box, link = setup(tmp_path, name)
    for params in [dict(user="24"), dict(edit=True)]:
        with pytest.raises(PermissionError):
            box.ingest(link, *packet(name, "status", 1001, **params))
    for text in ("approve", "start", "result now", "stop everything", "/run command", "update "):
        with pytest.raises(PermissionError):
            box.ingest(link, *packet(name, text, 1001))
    provider, app, key, headers, raw = packet(name, "start research electricity demand", 1001)
    for bad in ({}, {**headers, next(iter(headers)): "wrong"}):
        with pytest.raises(PermissionError):
            box.ingest(link, provider, app, key, bad, raw)
    for number, text in enumerate(
        ("start research electricity demand", "status", "update add a holdout", "stop", "result"), 1
    ):
        raw = packet(name, text, now[0], number)
        (first,) = box.ingest(link, *raw)
        assert not first["duplicate"] and first["state"] == "pending"
        if " " in text:
            assert text.encode() not in box.path.read_bytes()
        with pytest.raises(PermissionError):
            box.take(link, **{**SCOPE, "project": "other"})
        got = box.take(link, **SCOPE)
        assert got.action == text.split()[0] and got.text == text.partition(" ")[2]
        assert got.identifier == first["id"]
        assert box.ingest(link, *raw)[0]["duplicate"] and box.take(link, **SCOPE) is None
        now[0] += 1
    assert "electricity" not in str(box.path.read_bytes())


@pytest.mark.parametrize("name", list(PROVIDERS))
def test_disconnect_stale_and_unlink(tmp_path, name):
    now, box, link = setup(tmp_path, name)
    box.ingest(link, *packet(name, "start draft", now[0]), ttl=5)
    now[0] += 5
    assert box.take(link, **SCOPE) is None
    with pytest.raises(ValueError):
        box.ingest(link, *packet(name, "stop", 1000, 2))
    with pytest.raises(PermissionError):
        box.ingest(link, *packet(name, "stop", 10, 2))
    box.ingest(link, *packet(name, "status", now[0], 2))
    box.unlink(link)
    for credential in [link, replace(link, key=b"0" * 32)]:
        with pytest.raises(PermissionError):
            box.take(credential, **SCOPE)
    with sqlite3.connect(box.path) as db:
        assert not db.execute("SELECT body FROM inbox WHERE body IS NOT NULL").fetchall()


def test_concurrent_duplicates_and_reconnect(tmp_path):
    now, box, link = setup(tmp_path, "slack")
    raw = packet("slack", "start new project", now[0])
    with ThreadPoolExecutor(8) as pool:
        attempts = list(pool.map(lambda _: box.ingest(link, *raw)[0], range(12)))
        assert sum(not a["duplicate"] for a in attempts) == 1
        restarted = Inbox(box.path, clock=box.clock)
        outcomes = list(pool.map(lambda _: restarted.take(link, **SCOPE), range(16)))
        assert len([o for o in outcomes if o]) == 1


def test_tampering_is_rejected(tmp_path):
    now, box, link = setup(tmp_path, "discord")
    box.ingest(link, *packet("discord", "status", now[0]))
    with sqlite3.connect(box.path) as db:
        db.execute("UPDATE inbox SET deadline=deadline+1")
    with pytest.raises(InvalidTag):
        box.take(link, **SCOPE)


def test_no_approval_or_detail_from_status():
    info = summary(
        dict(
            state="sensitive",
            goal="secret",
            gates=[{"passed": True, "output": "private"}],
            workers=[dict(state="finished", task="private")],
        )
    )
    assert info == dict(state="unavailable", finished=1, assignments=1, passed=1, checks=1)


@pytest.mark.parametrize("name", list(PROVIDERS))
def test_host_receipts_and_local_approval(tmp_path, name):
    from kaos.harness.message_host import Conversation

    now, box, link = setup(tmp_path, name)
    tasks = []
    host = Conversation(
        box,
        link,
        **SCOPE,
        current=lambda: dict(
            state="building", id="private", goal="never send this", workers=[dict(state="finished")]
        ),
        handlers={"start": tasks.append, "update": tasks.append, "stop": tasks.append},
    )
    for index, text in enumerate(
        ["start build a trail guide", "status", "update include maps", "stop", "result"]
    ):
        now[0] += 1
        packet_args = packet(name, text, now[0], index + 1)
        box.ingest(link, *packet_args)
        response = host.poll()
        assert "private" not in str(response) and text not in str(response)
        if text in ("status", "result"):
            assert response["finished"] == 1
        else:
            ticket = host.pending.ticket
            assert ticket not in str(response)
            with pytest.raises(PermissionError):
                host.decide("from-message", approved=True)
            host.decide(ticket, approved=text != "stop")
            with pytest.raises(PermissionError):
                host.decide(ticket, approved=True)
        assert box.ingest(link, *packet_args)[0]["duplicate"]
        assert not host.poll()
    assert [d.action for d in tasks] == ["start", "update"]


@pytest.mark.parametrize("reason", ["expired", "revoked", "replaced"])
def test_stale_approval_never_targets_another_run(tmp_path, reason):
    from kaos.harness.message_host import Conversation

    now, box, link = setup(tmp_path, "slack")
    run = dict(id="a", state="building")
    effects = []
    host = Conversation(box, link, **SCOPE, current=lambda: run, handlers={"stop": effects.append})
    box.ingest(link, *packet("slack", "stop", now[0]))
    host.poll()
    ticket = host.pending.ticket
    if reason == "expired":
        now[0] += 120
    elif reason == "revoked":
        box.unlink(link)
    else:
        run["id"] = "b"
    with pytest.raises(PermissionError):
        host.decide(ticket, approved=True)
    assert not effects


@pytest.mark.parametrize("provider", list(PROVIDERS))
def test_opt_in_counter_report_and_unlink(tmp_path, monkeypatch, provider):
    from click.testing import CliRunner
    from kaos.cli.factory import factory
    from kaos.harness import message_report
    from kaos.harness.mcp_tools import dispatch

    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    now = [2000]
    monkeypatch.setattr(
        message_report, "time", type("Clock", (), {"time": staticmethod(lambda: now[0])})
    )
    root = tmp_path / "app"
    root.mkdir()
    assert message_report.report(root) == [] and not message_report.mailbox().exists()
    box = Inbox(message_report.mailbox(), clock=lambda: now[0])
    sender = "team:23" if provider == "slack" else "23"
    link = box.pair(
        PROVIDERS[provider], "app", sender, "23", **SCOPE, approved=True, display_folder=root
    )
    box.pair(PROVIDERS[provider], "hidden", "not-visible", "23", **SCOPE, approved=True)
    now[0] += 1
    box.ingest(link, *packet(provider, "start Private notes", now[0]))
    expected = [dict(provider=provider, links=1, waiting=1, expires=5600, earliest=2121)]
    assert message_report.report(tmp_path) == []
    assert message_report.report(root) == expected
    assert not message_report.report(root, now=5600)
    result = json.loads(
        dispatch(None, "harness_factory_runs", {"messaging": True, "cwd": str(root)})
    )
    assert result == {"messaging": expected}
    cli = CliRunner().invoke(
        factory, ["--db", str(tmp_path / "cli.db"), "message-status", "--cwd", str(root)]
    )
    assert cli.exit_code == 0 and json.loads(cli.output) == result, cli.output
    assert box.take(link, **SCOPE).text == "Private notes"
    assert message_report.report(root)[0]["waiting"] == 0
    box.unlink(link)
    assert message_report.report(root) == []


@pytest.mark.parametrize("name", PROVIDERS)
def test_local_rate_limit_counts_received_commands_not_retries(tmp_path, name):
    now, box, link = setup(tmp_path, name)

    def open_inbox():
        return Inbox(box.path, clock=box.clock, per_minute=2, pending_limit=1)

    first = packet(name, "status", now[0], 1)
    assert not open_inbox().ingest(link, *first)[0]["duplicate"]
    assert open_inbox().ingest(link, *first)[0]["duplicate"]
    now[0] += 1
    second = packet(name, "result", now[0], 2)
    with pytest.raises(ValueError, match="reconnect"):
        open_inbox().ingest(link, *second)
    assert open_inbox().take(link, **SCOPE).action == "status"
    open_inbox().ingest(link, *second)
    assert open_inbox().take(link, **SCOPE).action == "result"
    now[0] += 1
    third = packet(name, "status", now[0], 3)
    with pytest.raises(ValueError, match="minute"):
        open_inbox().ingest(link, *third)
    assert open_inbox().ingest(link, *first)[0]["duplicate"]
    assert open_inbox().take(link, **SCOPE) is None
    now[0] += 58
    open_inbox().ingest(link, *third)
    assert open_inbox().take(link, **SCOPE).action == "status"
    open_inbox().unlink(link)
    with box._db() as db:
        assert not db.execute("SELECT 1 FROM traffic").fetchone()


def test_receipt_time_is_rechecked_after_verification(tmp_path):
    now, box, link = setup(tmp_path, "telegram")
    provider, *args = packet("telegram", "status", now[0], 1)
    clock = now

    class Delayed:
        name = provider.name

        def verify(self, *args, **kwargs):
            result = provider.verify(*args, **kwargs)
            clock[0] += 10
            return result

    with pytest.raises(ValueError, match="Expired"):
        box.ingest(link, Delayed(), *args, ttl=5)
    assert box.take(link, **SCOPE) is None


@pytest.mark.parametrize("field", ["per_minute", "pending_limit"])
@pytest.mark.parametrize("bad", [0, False, 2.5, None])
def test_limits_require_positive_integers(tmp_path, field, bad):
    with pytest.raises(ValueError, match="whole numbers"):
        Inbox(tmp_path / "rate.db", **{field: bad})


def test_parallel_arrivals_share_a_limit_and_other_links_are_independent(tmp_path):
    now, box, link = setup(tmp_path, "telegram")
    second = box.pair(PROVIDERS["discord"], "app", "23", "23", **SCOPE, approved=True)
    now[0] += 20
    limited = Inbox(box.path, clock=box.clock, per_minute=1)

    def submit(index):
        try:
            limited.ingest(link, *packet("telegram", "status", now[0] - index, index + 1))
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(submit, range(10))) == 1
    assert limited.take(link, **SCOPE).action == "status"
    assert limited.take(link, **SCOPE) is None
    limited.ingest(second, *packet("discord", "status", now[0], 1))
    assert limited.take(second, **SCOPE).action == "status"
    now[0] += 60
    limited.prune()
    with box._db() as db:
        assert db.execute("SELECT count(*) FROM traffic").fetchone()[0] == 0


@pytest.mark.parametrize("name", PROVIDERS)
def test_review_count_is_scoped_expiring_and_never_replays(tmp_path, monkeypatch, name):
    from kaos.harness.message_host import Conversation
    from kaos.harness import message_report
    from kaos.harness.mcp_tools import dispatch
    from kaos.cli.factory import factory
    from click.testing import CliRunner

    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    now = [2000]
    monkeypatch.setattr(
        message_report, "time", type("Clock", (), {"time": staticmethod(lambda: now[0])})
    )
    root = tmp_path / "project"
    root.mkdir()
    box = Inbox(message_report.mailbox(), clock=lambda: now[0])
    sender = "team:23" if name == "slack" else "23"
    link = box.pair(PROVIDERS[name], "app", sender, "23", **SCOPE, approved=True, display_folder=root)
    effects = []
    run = dict(id="first", state="building", generation=1)
    host = Conversation(box, link, **SCOPE, current=lambda: run, handlers={"update": effects.append})

    def receive(text, n):
        now[0] += 1
        box.ingest(link, *packet(name, text, now[0], n))
        return host.poll()

    receive("status", 1)
    assert "review" not in message_report.report(root)[0]
    assert receive("update Private notes", 2)["state"] == "awaiting_local_review"
    ticket = host.pending.ticket
    expected = message_report.report(root)
    assert expected[0]["review"] == {"count": 1, "earliest": 2122}
    assert expected[0]["waiting"] == 0
    assert message_report.report(tmp_path) == []
    assert not effects and "Private" not in str(expected) and ticket not in str(expected)
    args = {"messaging": True, "cwd": str(root)}
    assert json.loads(dispatch(None, "harness_factory_runs", args))["messaging"] == expected
    output = CliRunner().invoke(
        factory, ["--db", str(tmp_path / "cli.db"), "message-status", "--cwd", str(root)]
    )
    assert json.loads(output.output)["messaging"] == expected
    # A restart can show the receipt, but cannot reclaim or execute the request.
    reopened = Conversation(Inbox(box.path, clock=box.clock), link, **SCOPE, current=lambda: run)
    assert reopened.poll() is None
    run["generation"] += 1
    with pytest.raises(PermissionError):
        host.decide(ticket, approved=True)
    assert not effects and "review" not in message_report.report(root)[0]
    receive("update New task", 3)
    host.decide(host.pending.ticket, approved=True)
    assert len(effects) == 1 and "review" not in message_report.report(root)[0]
    receive("update Expiring", 4)
    now[0] += 120
    assert "review" not in message_report.report(root)[0]
    assert host.poll() is None
    receive("update Revoke", 5)
    box.unlink(link)
    assert message_report.report(root) == []
    with pytest.raises(PermissionError):
        host.poll()
    assert host.pending is None and len(effects) == 1
