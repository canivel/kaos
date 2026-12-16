"""Check the desktop controls against real Factory records using scripted edits.

Run with KAOS_SHOTS pointing to a folder to save the project walkthrough.
The examples are fixtures, never a model benchmark. No external model is used.
"""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.harness import evolution
from kaos.ui.desk import Desk
from tests.test_factory import Editor

VERIFY = f'"{sys.executable}" -B -c "import ast,pathlib;[ast.parse(p.read_text()) for p in pathlib.Path().glob(\'*.py\')]"'


async def deliver(factory, root, label, name, before, after, test, *, passes=True, learn=False):
    (root / name).write_text(before)
    owner = "test_" + name
    (root / owner).write_text(test)
    acceptance = f'"{sys.executable}" -B {owner}'
    assignment = dict(task=f"Edit only {name}. {label}.", label=label, model="Scripted worker")
    mode = "auto" if learn else "review"
    jobs = evolution.select(
        factory, str(root), [assignment], VERIFY, acceptance, "auto" if learn else "evaluate"
    )
    factory.backend = lambda _: Editor({name: after}, {})
    run = factory.start(str(root), label, jobs["assignments"], VERIFY, mode, acceptance=acceptance)
    await factory.wait(run["id"])
    if passes:
        assert run["state"] == "review", run.get("error")
        assert run["workers"][0]["evaluation"]["verdict"] == "verified"
        await factory.apply(run["id"], mode)
        assert run["state"] == "applied" and not run["error"]
    else:
        assert run["workers"][0].get("evaluation"), run.get("error")
        assert run["state"] == "failed" and run["workers"][0]["evaluation"]["verdict"] == "failed"


async def seed(factory, root):
    await deliver(
        factory,
        root,
        "Offline sync",
        "uploads.py",
        "def merge(ids): return []\n",
        "def merge(ids): return list(ids)\n",
        "from uploads import merge\nassert merge([3, 3, 1]) == [3, 1]\n",
        passes=False,
    )
    # Two earlier corrections qualify a shared rule. A new independent
    # correction exercises that rule on an unrelated input in a third build.
    (root / "names.py").write_text(
        "def display(value): return value.strip()\n"
        "def canonical(value): return value.strip().casefold()\n"
    )

    async def correction(label, module, parameter, example, expected):
        before = f"import names\ndef key({parameter}):\n    return names.display({parameter})\n"
        await deliver(
            factory,
            root,
            label,
            module + ".py",
            before,
            before.replace("names.display", "names.canonical"),
            f"from {module} import key\nassert key({example!r}) == {expected!r}\n",
            learn=True,
        )

    await correction("Photo import", "photos", "caption", " Heron ", "heron")
    await correction("Field notes", "notes", "label", " SWIFT", "swift")
    await correction("Species lookup", "species", "query", "Barn Owl ", "barn owl")
    # Each starting implementation contains a different defect. The owner
    # checks both repeated observations and distinct, out-of-order arrivals.
    for bug in [
        "[]",
        "ids",
        "sorted(set(ids))",
        "list(dict.fromkeys(ids[::-1]))",
        "ids[:1]",
        "ids[:-1]",
    ]:
        await deliver(
            factory,
            root,
            "Observation history",
            "observations.py",
            f"def unique(ids): return {bug}\n",
            "def unique(ids): return list(dict.fromkeys(ids))\n",
            "from observations import unique\nassert unique([2,2,1,5]) == [2,1,5]\n",
        )


def main():
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        root = base / "Wildlife surveys"
        root.mkdir()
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
        asyncio.run(seed(desk.factory, root))
        before = evolution.dashboard(desk.factory, str(root))
        assert len(before["specialists"]) == 5
        assert before["specialists"][0]["verified"] == 6
        assert before["specialists"][0]["level"] == 1
        assert not before["policy"]["configured"]
        print("Verified deliveries and a failed control ready", flush=True)
        server, thread, url = start_server(desk)
        try:
            subprocess.run(
                ["node", Path(__file__).with_suffix(".cjs"), url + "#tab=factory"],
                check=True,
                timeout=120,
            )
            after = evolution.dashboard(desk.factory, str(root))
            assert after["policy"]["configured"] and after["policy"]["mode"] == "off"
            assert after["specialists"][0]["feedback"] is None
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
