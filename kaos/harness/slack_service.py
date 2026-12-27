"""One socket owner, bounded workers and direct replies to authenticated DMs."""

import asyncio
from contextlib import contextmanager
import os
import logging

from kaos.harness.slack_admin import denied
from kaos.ui.direct_messages import _post, _slack


@contextmanager
def owner(home):
    with (home / "socket.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Stop the existing Slack host first.") from None
        yield


def send_reply(bot, channel, text):
    if not channel.startswith("D"):
        raise PermissionError
    item = _post(
        "slack.com",
        "/api/chat.postMessage",
        dict(
            channel=channel,
            text=text,
            mrkdwn=False,
            parse="none",
            link_names=False,
            unfurl_links=False,
            unfurl_media=False,
            blocks=[dict(type="section", text=dict(type="plain_text", text=text, emoji=False))],
        ),
        bot,
    )
    return item.get("channel") == channel


async def serve(hub, app, bot, ready=None):
    if not app.startswith("xapp-") or not bot.startswith("xoxb-"):
        raise ValueError("Use the dedicated Slack app and bot tokens.")
    ready = ready or asyncio.Event()
    loop = asyncio.get_running_loop()

    next_post = {}

    async def send(channel, text):
        try:
            # The inbox processes one event per sender at a time.
            await asyncio.sleep(max(0, next_post.get(channel, 0) - loop.time()))
            with hub.db() as db:
                row = db.execute(
                    "SELECT uid FROM events WHERE channel=? AND state='running'", (channel,)
                ).fetchone()
                if not row or denied(db, row[0]):
                    return False
            next_post[channel] = loop.time() + 1.05
            return await asyncio.to_thread(send_reply, bot, channel, text)
        except Exception:
            return False  # Slack may already have received this message.

    async def worker():
        while True:
            hub.wake.clear()
            if not await hub.once(send):
                await hub.wake.wait()

    async def cleanup():
        while True:
            hub.prune()
            await asyncio.sleep(60)

    def enqueue(event):
        if hub.accept(event, notify=False):
            loop.call_soon_threadsafe(hub.wake.set)

    with owner(hub.home):
        identity = await asyncio.to_thread(_post, "slack.com", "/api/auth.test", {}, bot)
        if identity.get("team_id") != hub.team or not identity.get("bot_id"):
            raise ValueError("The Slack bot belongs to another workspace.")
        hub.recover()
        async with asyncio.TaskGroup() as tasks:
            for _ in range(hub.cfg.get("workers", 4)):
                tasks.create_task(worker())
            tasks.create_task(cleanup())
            delay = 1
            while True:
                try:
                    await _slack(hub, app, ready, on_event=enqueue)
                except Exception:
                    logging.getLogger(__name__).warning("Slack socket unavailable. Reconnecting.")
                if ready.is_set():
                    delay = 1
                ready.clear()
                await asyncio.sleep(delay)
                delay = min(60, 2 * delay)
