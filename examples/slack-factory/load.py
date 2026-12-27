"""Local Slack inbox load test. No network, models, connector reads or builds."""

import argparse
import asyncio
import json
from pathlib import Path
import tempfile
import time

from kaos.harness.slack_host import Hub


async def run(home, count):
    people = [f"U{i:06}" for i in range(count)]
    projects = {f"group{i}": dict(members=people[i::10]) for i in range(10)}
    policy = dict(team="T123", app="A123", members=people, projects=projects, model="disabled")
    hub = Hub(home, policy, None)
    start = time.monotonic()
    expected = {}
    for i, uid in enumerate(people):
        channel = "D" + uid[1:]
        data = dict(
            type="event_callback",
            api_app_id="A123",
            team_id="T123",
            event_id=f"Ev{i}",
            event=dict(
                type="message",
                channel_type="im",
                user=uid,
                channel=channel,
                ts=f"{int(time.time())}.01",
                text="projects",
            ),
        )
        if not hub.accept(data) or hub.accept(data):
            raise RuntimeError("Enqueue or duplicate detection failed")
        expected[channel] = f"Current: private\nAvailable: private, group{i % 10}"
    queued = time.monotonic()

    async def send(channel, text):
        await asyncio.sleep(0)
        if expected.pop(channel) != text:
            raise RuntimeError("Wrong project or recipient")
        return True

    async def worker():
        while await hub.once(send):
            pass

    await asyncio.gather(*(worker() for _ in range(4)))
    elapsed = time.monotonic() - start
    if expected:
        raise RuntimeError("Missing replies")
    print(
        json.dumps(
            dict(
                simulated_users=count,
                duplicate_events_rejected=count,
                verified_routes=count,
                enqueue_seconds=round(queued - start, 2),
                total_seconds=round(elapsed, 2),
                model_calls=0,
                slack_api_calls=0,
            )
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=3000)
    args = parser.parse_args()
    if args.users < 10:
        parser.error("use at least ten users")
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(Path(folder), args.users))
