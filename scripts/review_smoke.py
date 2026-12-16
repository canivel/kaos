"""Run the browser review trial on a disposable Desk. Requires Chrome and playwright-core."""

import asyncio
import os
import secrets
import socket
import tempfile
from pathlib import Path

import uvicorn

from kaos import Kaos
from kaos.ui.desk import Desk, create_app
from tests.test_factory import Editor, FIX
from tests.test_factory39 import plan


async def trial(base, manual=False):
    root = base / "acknowledgements"
    root.mkdir()
    (root / "resume.py").write_text("def advance(a,b): return a+b\n")
    os.environ["KAOS_HOME"] = str(base / "home")
    db = Kaos(str(base / "demo.db"))
    desk = Desk(db, {}, token=secrets.token_hex(32))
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
    desk.factory.backend = lambda _: Editor(FIX)
    try:
        run = desk.factory.start(**plan(root), mode="auto")
        await desk.factory.wait(run["id"])
        assert run["state"] == "review", run.get("error")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}/desk#tab=factory&run={run['id']}"
            server = uvicorn.Server(
                uvicorn.Config(
                    create_app(desk), log_level="warning", lifespan="off", proxy_headers=False
                )
            )
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(5):
                    while not server.started:
                        await asyncio.sleep(0.02)
                if manual:
                    import webbrowser

                    print("Disposable Factory review", url, flush=True)
                    print(
                        "Choose Pair a device, then Encrypted relay. Ctrl+C ends this trial.",
                        flush=True,
                    )
                    webbrowser.open(url)
                    await asyncio.wait({task}, timeout=3600)
                    return
                process = await asyncio.create_subprocess_exec(
                    "node", str(Path(__file__).with_suffix(".cjs")), url
                )
                if await process.wait():
                    raise RuntimeError("Browser review failed")
            finally:
                server.should_exit = True
                await task
    finally:
        await desk.shutdown()
        db.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manual", action="store_true", help="Open a disposable Factory review for up to an hour."
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        try:
            asyncio.run(trial(Path(folder).resolve(), args.manual))
        except KeyboardInterrupt:
            if not args.manual:
                raise
            print("Local Factory review ended.")
