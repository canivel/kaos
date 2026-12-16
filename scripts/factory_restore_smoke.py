"""Exercise Mac/Linux checkpoint exchange with disposable test identities only.

Run from a development checkout with PYTHONPATH=. and an empty private directory.
Move only the returned checkpoint and test fixture between stages. This script
keeps an ephemeral test key with the fixture. Never use it for a live project.
"""

import json
import os
from pathlib import Path
import sys

from kaos.harness.runner_archive import Checkpoints
from kaos.harness.runner_store import Coordinator

SCOPE = ("fixtures", "project")
P = dict(plan="1" * 64, base="2" * 64, checks="3" * 64)


def denied(action):
    try:
        action()
    except (PermissionError, ValueError):
        return
    raise AssertionError("Stale authority was accepted")


def run(stage, root):
    if stage not in ("create", "restore", "return") or not root.is_dir():
        raise ValueError("Choose create, restore or return and a temporary directory.")
    fixture = root / "qa-fixture.json"
    archive = root / "checkpoint.db"
    if stage == "create" and any(root.iterdir()):
        raise ValueError("Choose a new empty directory.")
    if stage != "create" and not (fixture.is_file() and archive.is_file()):
        raise ValueError("Transfer the QA files first.")
    host = Coordinator(root / f"{stage}.db")
    vault = Checkpoints(archive)
    if stage == "create":
        key = os.urandom(32)
        host.provision(*SCOPE, "first", 25, P["checks"])
        p = host.bind(*SCOPE, "first")
        for actor, role in (("author", "submit"), ("checker", "review"), ("runner", "run")):
            p.grant(actor, [role])
        job = host.bind(*SCOPE, "author").submit("qa", limit=12, **P)["id"]
        host.bind(*SCOPE, "checker").approve(job, **P)
        runner = host.bind(*SCOPE, "runner")
        lease = runner.claim(base=P["base"], checks=P["checks"])["token"]
        runner.start(job, lease, **P)
        runner.authorize_call(job, lease)
        digest = vault.save(p, key, previous=None)
        fixture.write_text(json.dumps(dict(key=key.hex(), digest=digest, lease=lease, job=job)))
        print("Saved a running job with 12 calls reserved.")
        return
    data = json.loads(fixture.read_text())
    key = bytes.fromhex(data["key"])
    previous = data["digest"]
    events = vault.audit(*SCOPE, key, expected=previous)
    vault.restore(host, *SCOPE, stage, key, expected=previous)
    p = host.bind(*SCOPE, stage)
    assert p.audit()[: len(events)] == events
    denied(host.bind(*SCOPE, "first").status)
    if stage == "restore":
        assert p.status()["available"] == 13
        assert p.status()["jobs"][0]["state"] == "uncertain"
        p.grant("runner", ["run"])
        denied(lambda: host.bind(*SCOPE, "runner").authorize_call(data["job"], data["lease"]))
        p.reconcile(data["job"], evidence="4" * 64, calls=1)
        saved = vault.save(p, key, previous=previous)
        replacement = os.urandom(32)
        data["digest"] = vault.rotate(p, key, replacement, expected=saved)
        data["key"] = replacement.hex()
        denied(lambda: vault.audit(*SCOPE, key, expected=data["digest"]))
        assert vault.audit(*SCOPE, replacement, expected=data["digest"]) == p.audit()
        print("Rotated the checkpoint and rejected the previous test key.")
        denied(lambda: vault.audit(*SCOPE, key, expected=previous))
        fixture.write_text(json.dumps(data))
        print("Restored, rejected the former lease and reconciled one attempted call.")
    else:
        assert events[-1]["action"] == "checkpoint_rotated"
        denied(host.bind(*SCOPE, "restore").status)
        assert p.status()["available"] == 24
        assert p.status()["jobs"][0]["state"] == "reconciled"
        digest = vault.save(p, key, previous=previous)
        vault.retire(p, key, expected=digest)
        denied(p.status)
        denied(lambda: vault.audit(*SCOPE, key, expected=digest))
        print("Preserved 24 available calls and retired both local records.")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
