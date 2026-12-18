"""Local transports for outgoing status replies. Never contact a provider."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from cryptography.exceptions import InvalidTag
import pytest

from kaos.harness.message_host import Conversation
from kaos.harness.message_inbox import Inbox
from kaos.harness.message_replies import Refused, deliver
from tests.test_message_inbox import PROVIDERS, SCOPE, packet, setup

PUBLIC = dict(state="review", finished=1, assignments=1, passed=0, checks=1)
PRIVATE = dict(
    state="review",
    goal="sensitive project",
    workers=[dict(state="finished")],
    gates=[dict(log="sensitive output")],
)


def paired(tmp_path, name="telegram", *, replies=True, text="status"):
    now, box, link = setup(tmp_path, name)
    sender = "team:23" if name == "slack" else "23"
    route = (link, PROVIDERS[name], "app", sender, "23")
    host = Conversation(box, link, **SCOPE, current=lambda: PRIVATE, replies=replies)
    box.ingest(link, *packet(name, text, now[0]))
    host.poll()
    return now, box, route, host


@pytest.mark.parametrize("name", PROVIDERS)
def test_one_private_status_even_after_lost_receipt_and_restart(tmp_path, name):
    now, box, route, host = paired(tmp_path, name)
    seen = []

    def send(*args):
        seen.append(args)
        raise TimeoutError("provider secret")

    assert b"sensitive" not in box.path.read_bytes()
    assert b"finished" not in box.path.read_bytes()
    with pytest.raises(PermissionError):
        deliver(box, *route[:-1], "another", send)
    resumed = Inbox(box.path, clock=box.clock)
    assert deliver(resumed, *route, send) == "uncertain"
    assert seen == [(*route[2:], PUBLIC)]
    assert box.ingest(route[0], *packet(name, "status", now[0]))[0]["duplicate"]
    now[0] += 2
    assert host.poll() is None
    assert deliver(box, *route, send) is None
    assert len(seen) == 1


@pytest.mark.parametrize("replies,text", [(False, "status"), ("true", "result"), (True, "stop")])
def test_replies_require_explicit_opt_in_and_read_only_requests(tmp_path, replies, text):
    _, box, route, _ = paired(tmp_path, replies=replies, text=text)
    send = Mock()
    assert deliver(box, *route, send) is None
    send.assert_not_called()


def test_bounded_refusals_preserve_order_and_cooldown(tmp_path):
    now, box, route, host = paired(tmp_path)
    send = Mock(side_effect=[Refused(5), Refused(3), True])
    assert deliver(box, *route, send, attempts=2) == "waiting"
    now[0] += 2
    box.ingest(route[0], *packet("telegram", "result", now[0], 2))
    assert host.poll() == PUBLIC
    assert deliver(box, *route, send) is None
    now[0] += 3
    assert deliver(box, *route, send, attempts=2) == "refused"
    assert deliver(box, *route, send) is None
    now[0] += 1
    assert deliver(box, *route, send) == "accepted"
    assert send.call_count == 3


def test_revoke_during_delivery_cannot_requeue(tmp_path):
    _, box, route, host = paired(tmp_path)

    def send(*args):
        host.unlink()
        return Refused(5)

    assert deliver(box, *route, send) == "expired"
    with box._db() as db:
        assert not db.execute("SELECT 1 FROM outbox").fetchall()
    with pytest.raises(PermissionError):
        deliver(box, *route, send)


def test_expiry_and_corruption_prevent_sending(tmp_path):
    now, box, route, host = paired(tmp_path)
    with box._db() as db:
        db.execute("UPDATE outbox SET body=zeroblob(128)")
    send = Mock()
    with pytest.raises(InvalidTag):
        deliver(box, *route, send)
    now[0] += 120
    assert deliver(box, *route, send) is None
    send.assert_not_called()


def test_concurrent_attempts_claim_once_and_interrupted_attempt_is_not_replayed(tmp_path):
    now, box, route, _ = paired(tmp_path)
    send = Mock(side_effect=KeyboardInterrupt)

    def attempt(_):
        try:
            return deliver(box, *route, send)
        except KeyboardInterrupt:
            return "interrupted"

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(16)))
    assert results.count("interrupted") == 1
    now[0] += 5
    assert deliver(Inbox(box.path, clock=box.clock), *route, send) is None
    send.assert_called_once()


@pytest.mark.parametrize("name", PROVIDERS)
def test_only_visible_counters_in_cli_mcp_and_desk(tmp_path, monkeypatch, name):
    import json
    from click.testing import CliRunner
    from kaos import Kaos
    from kaos.cli.factory import factory
    from kaos.harness import message_report
    from kaos.harness.mcp_tools import dispatch

    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    now = [2000]
    monkeypatch.setattr(
        message_report, "time", type("Clock", (), {"time": staticmethod(lambda: now[0])})
    )
    root = tmp_path / "project"
    root.mkdir()
    box = Inbox(message_report.mailbox(), clock=lambda: now[0])
    sender = "team:23" if name == "slack" else "23"
    route = (PROVIDERS[name], "app", sender, "23")
    link = box.pair(*route, **SCOPE, approved=True, display_folder=root)
    now[0] += 1
    box.ingest(link, *packet(name, "result", now[0]))
    host = Conversation(box, link, **SCOPE, current=lambda: PRIVATE, replies=True)
    assert host.poll() == PUBLIC
    assert message_report.report(root)[0]["replies"] == {"waiting": 1}
    assert deliver(box, link, *route, lambda *args: None) == "uncertain"
    assert message_report.report(tmp_path) == []
    expected = {
        "messaging": [
            dict(
                provider=name,
                links=1,
                waiting=0,
                expires=5600,
                earliest=None,
                replies={"uncertain": 1},
            )
        ]
    }
    db = Kaos(str(tmp_path / "kaos.db"))
    try:
        result = dispatch(db, "harness_factory_runs", {"messaging": True, "cwd": str(root)})
        assert json.loads(result) == expected
    finally:
        db.close()
    cli = CliRunner().invoke(
        factory, ["--db", str(tmp_path / "cli.db"), "message-status", "--cwd", str(root)]
    )
    assert cli.exit_code == 0 and json.loads(cli.output) == expected, cli.output
    now[0] += 120
    assert "replies" not in message_report.report(root)[0]
    host.unlink()
    assert not message_report.report(root)


@pytest.mark.parametrize("name", PROVIDERS)
def test_expiring_a_receipt_preserves_the_minimum_send_interval(tmp_path, name):
    now, box, route, host = paired(tmp_path, name)
    send = Mock(return_value=True)
    now[0] += 119
    assert deliver(box, *route, send, interval=10) == "accepted"
    now[0] += 1
    box.ingest(route[0], *packet(name, "result", now[0], 2))
    host.poll()
    restarted = Inbox(box.path, clock=box.clock)
    assert deliver(restarted, *route, send, interval=10) is None
    send.assert_called_once()
    now[0] += 9
    assert deliver(restarted, *route, send, interval=10) == "accepted"
    assert send.call_count == 2
