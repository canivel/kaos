"""Only simulated private messages, a disposable project and offline tools."""

# ruff: noqa: F811
import pytest

from kaos.harness.factory import Factory
from kaos.harness.message_host import Conversation
from kaos.harness.message_inbox import Inbox
from tests.test_factory import Editor, FIX
from tests.test_factory38 import project, sandbox  # noqa: F401
from tests.test_factory39 import plan
from tests.test_message_inbox import packet, setup, SCOPE, PROVIDERS


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize("channel", list(PROVIDERS))
async def test_authorized_message_reaches_factory_review_once(tmp_path, project, channel):
    root, db = project
    service = Factory(db, lambda _: Editor(FIX))
    now, box, link = setup(tmp_path, channel)
    tasks = []
    spec = plan(root)

    def run(request):
        assert request.text == spec["goal"]
        tasks.append(service.start(**spec, mode="auto"))

    def bridge(inbox):
        return Conversation(
            inbox,
            link,
            **SCOPE,
            current=lambda: tasks[-1] if tasks else None,
            handlers={"start": run},
        )

    host = bridge(box)
    start = packet(channel, "start " + spec["goal"], now[0])
    box.ingest(link, *start)
    assert host.poll()["state"] == "awaiting_local_review"
    assert not tasks
    ticket = host.pending.ticket
    host.decide(ticket, approved=True)
    assert len(tasks) == 1
    await service.wait(tasks[0]["id"])
    assert tasks[0]["state"] == "review", tasks[0].get("error")
    # Lose the sender's receipt and reconnect to the same mailbox.
    resumed = Inbox(box.path, clock=box.clock)
    host = bridge(resumed)
    assert resumed.ingest(link, *start)[0]["duplicate"]
    assert host.poll() is None and len(tasks) == 1
    now[0] += 1
    resumed.ingest(link, *packet(channel, "result", now[0], 2))
    result = host.poll()
    assert result == dict(state="review", finished=1, assignments=1, passed=0, checks=0)
    assert (root / "resume.py").read_text() != FIX["resume.py"]
    assert not (root / "test_resume.py").exists()
    host.unlink()
