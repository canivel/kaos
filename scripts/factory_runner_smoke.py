"""Exercise the local team view with temporary coordinator records."""

import os
from pathlib import Path
import subprocess
import tempfile

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.harness.runner_store import Coordinator
from kaos.harness.runner_report import expose, host_path
from kaos.ui.desk import Desk


def seed(root):
    from kaos.harness.message_gateway import PROVIDERS
    from kaos.harness.message_inbox import Inbox
    from kaos.harness.message_report import mailbox

    from kaos.harness.message_host import Conversation
    from kaos.harness.message_replies import deliver
    from tests.test_message_inbox import packet
    import time

    when = int(time.time()) - len(PROVIDERS) - 2
    box = Inbox(mailbox(), clock=lambda: when)
    for adapter in PROVIDERS.values():
        sender = "team:23" if adapter.name == "slack" else "23"
        link = box.pair(
            adapter,
            "app",
            sender,
            "23",
            org="studio",
            project="research",
            host="lab",
            approved=True,
            display_folder=root,
        )

        when += 1
        host = Conversation(
            box,
            link,
            org="studio",
            project="research",
            host="lab",
            current=lambda: {"state": "building", "goal": "private sample"},
            handlers={"update": lambda _: None},
            replies=True,
        )
        box.ingest(link, *packet(adapter.name, "status", when))
        host.poll()
        if adapter.name == "discord":
            when += 1
            box.ingest(link, *packet(adapter.name, "update private sample", when, 2))
            assert host.poll()["state"] == "awaiting_local_review"
        if adapter.name == "slack":
            assert deliver(box, link, adapter, "app", sender, "23", lambda *_: None) == "uncertain"

    store = Coordinator(host_path())
    store.provision("studio", "research", "owner", 120, "a" * 64)
    host, author, review, runner = (
        store.bind("studio", "research", u) for u in ("owner", "author", "review", "runner")
    )
    for u, role in [("author", "submit"), ("review", "review"), ("runner", "run")]:
        host.grant(u, [role])
    expose(host, root, enabled=True)
    pins = dict(base="e" * 64, plan="9" * 64, checks="a" * 64)
    for n in range(6):
        key = author.submit(f"example-{n}", limit=16, **pins)["id"]
        if n >= 4:
            continue
        review.approve(key, **pins)
        if n == 3:
            continue
        lease = key, runner.claim(**pins)["token"]
        runner.start(*lease, **pins)
        if n == 0:
            runner.finish(*lease, calls=8, passed=True, evidence="b" * 64)
        elif n == 1:
            runner.interrupt(*lease)
    author.propose(revision=1, checks="b" * 64, evidence="a" * 64)


def main():
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        root = base / "Wildlife surveys"
        root.mkdir()
        for file in ("smoke.py","acceptance.py"):
            (root / file).write_text("pass\n")
        os.environ.update(KAOS_HOME=str(base / "home"), OPENAI_API_KEY="local")
        db = Kaos(str(base / "demo.db"))
        config = dict(
            models={
                "Scripted worker": dict(
                    provider="openai", model_id="local", endpoint="http://127.0.0.1:1/v1"
                )
            },
            router=dict(fallback_model="Scripted worker"),
        )
        desk = Desk(db, config)
        desk.save_prefs(
            dict(
                onboarded=True,
                auto_update=False,
                agent="native",
                mode="ask",
                learning="auto",
                model="Scripted worker",
            )
        )
        desk._remember_folder(str(root))
        seed(root)
        server, thread, url = start_server(desk)
        try:
            subprocess.run(
                ["node", Path(__file__).with_suffix(".cjs"), url + "#tab=factory"],
                check=True,
                timeout=120,
            )
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
