"""Replay two reviewed whiteboard builds on a disposable single-host Factory.

Use synthetic Slack events and a submitter and a separate reviewer. No Slack credentials, remote
services or model subscription are used. Run this from a development checkout.
"""

import asyncio
import json
import os
from pathlib import Path
import tempfile

from kaos import Kaos
from kaos.harness.slack_host import Hub
from kaos.harness.slack_factory import Engine
import time
from kaos.harness.factory import Factory
from tests.test_harness_session import ScriptedRouter, reply

BOARD = Path(__file__).resolve().parents[1] / "team-board"


async def trial(folder):
    os.environ["KAOS_HOME"] = str(folder / "home")
    root = folder / "board"
    root.mkdir()
    for name in ("package.json", "board.test.js"):
        (root / name).write_bytes((BOARD / name).read_bytes())
    initial = "export function undo(cards, author) { return cards; }\n"
    (root / "board.js").write_text(initial)
    (root / "size.js").write_bytes(Path(__file__).with_name("size.js").read_bytes())
    scope = "project:board"
    model = "offline"
    spec = dict(
        root=str(root),
        members=["UMIA", "ULEO"],
        reviewers=["ULEO"],
        verify="node size.js",
        acceptance="node --test board.test.js",
    )
    policy = dict(
        team="TDEMO", app="ADEMO", model=model, members=spec["members"], projects=dict(board=spec)
    )
    router = ScriptedRouter([])
    engine = Engine(folder / "state", {}, model, router)
    hub = Hub(engine.home, policy, engine)
    transcript = []

    async def dm(user, text):
        answers = []
        channel = "D" + user[1:]

        async def send(to, answer):
            assert channel == to
            answers.append(answer)
            return True

        msg = dict(
            type="event_callback",
            team_id="TDEMO",
            api_app_id="ADEMO",
            event_id=f"Ev{len(transcript)}",
            event=dict(
                type="message",
                channel_type="im",
                channel=channel,
                user=user,
                text=text,
                ts=f"{int(time.time())}.001",
            ),
        )
        if not hub.accept(msg) or not await hub.once(send):
            raise RuntimeError("Failed to dispatch")
        transcript.append(dict(sender=user, command=text, answer=answers[0]))
        return answers[0]

    for who in spec["members"]:
        await dm(who, "project board")
    for name, expected in [("original", False), ("mia", True)]:
        code = (BOARD / (name + ".js")).read_text()
        router.replies.append(reply("```javascript\n" + code + "```"))
        job = (
            await dm("UMIA", "build Edit only board.js. Undo my last card and keep Leo’s cards.")
        ).split()[2]
        assert job in await dm("ULEO", "requests")
        await dm("ULEO", "review " + job)
        await dm("ULEO", "approve " + job)
        await dm("UMIA", "status " + job)
        with hub.db() as inbox:
            rid = inbox.execute("SELECT run FROM jobs WHERE id=?", (job,)).fetchone()[0]
        with Kaos(str(engine.path(scope))) as db:
            result = Factory(db, None).get(rid)
            assert (result["state"] == "review") is expected
            assert result["state"] in ("review", "failed")
            assert (root / "board.js").read_text() == initial
            print(
                json.dumps(
                    dict(
                        candidate=name,
                        state=result["state"],
                        passed=expected,
                        calls=result["usage"]["calls"],
                        gates=[g["passed"] for g in result["gates"]],
                        transcript=transcript[-5:],
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(trial(Path(tmp).resolve()))
