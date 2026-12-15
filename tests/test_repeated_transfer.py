"""A learnable migration needs real before and after behavior and a clean recipient."""

import subprocess
import sys
from types import SimpleNamespace

import pytest

from kaos import Kaos
from kaos.harness import autopilot, checks, shared
from kaos.harness.bank import MemoryBank
from kaos.harness.factory import Factory
from kaos.harness.workspace import Workspace
from tests.test_check_credit import session, evaluate
from tests.test_factory import Editor, VERIFY
from tests.test_factory38 import project, sandbox  # noqa: F401


def git(root, *args):
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
    )


@sandbox
@pytest.mark.parametrize("retry", [False, True])
async def test_approved_migration_replays_in_fresh_clone(project, tmp_path, retry):  # noqa: F811
    root, db = project
    old = "def deliver(client, event):\n    return client.submit(event)\n"
    fixed = old.replace("client.submit(", "client.submit_once(")
    (root / "recorder.py").write_text("""class Recorder:
    def __init__(self):
        self.records = []

    def submit(self, event):
        self.records.append(event)

    def submit_once(self, event):
        if event not in self.records:
            self.submit(event)
""")
    modules = ["cart", "billing"]
    for name in modules:
        (root / (name + ".py")).write_text(old)
    for name in modules:

        def backend(model, path=name + ".py"):
            edit = old.replace("def deliver(", "def renamed(") if model == "wrong" else fixed
            return Editor({path: edit}, {})

        service = Factory(db, backend)
        code = (
            f"from {name} import deliver; from recorder import Recorder; c=Recorder(); "
            "deliver(c,1); deliver(c,1); deliver(c,2); assert c.records == [1,2]"
        )
        command = f'"{sys.executable}" -c "{code}"'
        with Workspace(root, strict=True, network=False) as ws:
            assert ws.run(command).returncode == 1
        assignment = dict(model="scripted", task="Update " + name + ".py")
        if retry:
            assignment.update(model="wrong", fallback="scripted", acceptance=command)
        job = service.start(
            str(root),
            "Record each delivery once",
            [assignment],
            VERIFY,
            "auto",
            acceptance="" if retry else command,
        )
        await service.wait(job["id"])
        assert job["state"] == "review", job["error"]
        if retry:
            first, second = job["workers"][0]["attempts"]
            assert not first["acceptance"]["passed"] and second["acceptance"]["passed"]
            assert job["gates"][0]["worker"] == 1 and job["gates"][0]["passed"]
        await service.apply(job["id"], "auto")
        assert job["state"] == "applied"
    scope = job["scope"]
    (pending,) = checks.timeline(db, scope)
    assert pending["status"] == "pending"
    assert not list(checks.entries(service.bank, scope))
    eid = pending["entry_id"]
    assert service.bank.set_status(scope, eid, "active").accepted
    shared.init(root)
    sent = shared.share(service.bank, scope, root)
    assert len(sent["shared"]) == 1 and not sent["refused"]
    git(root, "add", "-f", ".kaos/team")
    git(root, "add", "*.py")
    git(root, "commit", "-qm", "approved migration")
    clone = tmp_path / "new-checkout"
    git(tmp_path, "clone", "-q", str(root), str(clone))
    recipient = Kaos(str(tmp_path / "recipient.db"))
    try:
        bank = MemoryBank(recipient._get_conn)
        with Workspace(clone, strict=True, network=False) as ws:
            path = "orders.py"
            f = clone / path
            client = SimpleNamespace(scope=ws.scope, bank=bank, workspace=ws)
            f.write_text(old)
            assert not checks.scan(client, [path])["hits"]
            assert shared.sync(bank, ws.scope, clone)["imported"] == 1
            assert shared.sync(bank, ws.scope, clone)["imported"] == 0
            assert len(checks.scan(client, [path])["hits"]) == 1
            f.write_text(fixed + "# client.submit(event)\n")
            assert not checks.scan(client, [path])["hits"]
    finally:
        recipient.close()
    for _ in range(3):
        assert evaluate(service.bank, scope, eid, session(db, scope)).accepted
    assert autopilot.cycle(db, scope)["retired"]
    assert not list(checks.entries(service.bank, scope))
    assert service.bank.set_status(scope, eid, "active").accepted
    assert not autopilot.cycle(db, scope)["retired"]
    assert len(list(checks.entries(service.bank, scope))) == 1
