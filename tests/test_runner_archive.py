"""Run the offline checkpoint protocol in temporary host and archive databases."""

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from kaos.harness.runner_archive import Checkpoints
from kaos.harness.runner_store import Coordinator

SCOPE = ("sample-org", "example-private-project")
PLAN = dict(base="b" * 64, plan="a" * 64, checks="c" * 64)


@pytest.fixture
def scenario(tmp_path):
    host = Coordinator(tmp_path / "host.db")
    host.provision(*SCOPE, "owner", 10, PLAN["checks"])
    admin = host.bind(*SCOPE, "owner")
    admin.grant("submitter", ["submit"])
    return host, admin, Checkpoints(tmp_path / "vault.db"), os.urandom(32)


def test_archive_scope_pin_key_and_ciphertext(scenario):
    host, p, v, k = scenario
    with pytest.raises(PermissionError):
        v.save(host.bind(*SCOPE, "submitter"), k, previous=None)
    with pytest.raises(ValueError):
        v.save(p, b"short", previous=None)
    with pytest.raises(ValueError):
        Checkpoints(host.path).save(p, k, previous=None)
    d = v.save(p, k, previous=None)
    assert v.audit(*SCOPE, k, expected=d) == p.audit()
    assert not any(word in v.path.read_bytes() for word in (k, b"submitter", SCOPE[1].encode()))
    for scope, key, pin in [
        ((*SCOPE[:1], "other"), k, d),
        (SCOPE, k, "0" * 64),
        (SCOPE, os.urandom(32), d),
    ]:
        with pytest.raises(ValueError):
            v.audit(*scope, key, expected=pin)
        if scope == SCOPE:
            with pytest.raises(ValueError):
                v.retire(p, key, expected=pin)
    with v._db() as db:
        data = db.execute("select body from checkpoints").fetchone()[0]
        db.execute("update checkpoints set body=?", (data[:-1] + bytes([data[-1] ^ 1]),))
    with pytest.raises(ValueError):
        v.audit(*SCOPE, k, expected=d)
    with pytest.raises(ValueError):
        v.save(p, k, previous=d)


def test_replacement_is_serialized_and_rejects_divergent_history(scenario, tmp_path):
    _, p, v, k = scenario
    old = v.save(p, k, previous=None)
    p.set_budget(11)

    def save(_):
        try:
            return Checkpoints(v.path).save(p, k, previous=old)
        except ValueError:
            return None

    with ThreadPoolExecutor(6) as pool:
        writes = list(pool.map(save, range(6)))
    assert writes.count(None) == 5
    d = next(x for x in writes if x)
    with pytest.raises(ValueError):
        v.audit(*SCOPE, k, expected=old)
    wrong = Coordinator(tmp_path / "different.db")
    wrong.provision(*SCOPE, "other", 5, PLAN["checks"])
    with pytest.raises(ValueError, match="diverged"):
        v.save(wrong.bind(*SCOPE, "other"), k, previous=d)
    assert v.audit(*SCOPE, k, expected=d) == p.audit()


def test_restart_interrupt_and_deletion(scenario, tmp_path):
    host, p, v, k = scenario
    p.grant("reviewer", ["review"])
    p.grant("runner", ["run"])
    job = host.bind(*SCOPE, "submitter").submit("job", limit=5, **PLAN)["id"]
    host.bind(*SCOPE, "reviewer").approve(job, **PLAN)
    runner = host.bind(*SCOPE, "runner")
    token = runner.claim(base=PLAN["base"], checks=PLAN["checks"])["token"]
    runner.start(job, token, **PLAN)
    runner.authorize_call(job, token)
    d = v.save(p, k, previous=None)
    vault = Checkpoints(v.path)
    new = Coordinator(tmp_path / "new.db")
    vault.restore(new, *SCOPE, "newadmin", k, expected=d)
    with pytest.raises(PermissionError):
        new.bind(*SCOPE, "owner").status()
    fresh = new.bind(*SCOPE, "newadmin")
    assert fresh.status()["jobs"][0]["state"] == "uncertain"
    assert fresh.status()["available"] == 5
    fresh.grant("runner", ["run"])
    with pytest.raises(PermissionError):
        new.bind(*SCOPE, "runner").authorize_call(job, token)
    fresh.reconcile(job, evidence="e" * 64, calls=1)
    pin = vault.save(fresh, k, previous=d)
    vault.retire(fresh, k, expected=pin)
    for digest in (d, pin):
        with pytest.raises(ValueError):
            Checkpoints(v.path).restore(
                Coordinator(tmp_path / "other.db"), *SCOPE, "admin", k, expected=digest
            )
    with pytest.raises(ValueError):
        v.save(p, k, previous=None)
    with sqlite3.connect(v.path) as db:
        assert db.execute("SELECT digest,body FROM checkpoints").fetchall() == [(None, None)]
    db.close()


def test_retire_failure_leaves_both_copies_and_other_tenants_intact(scenario):
    host, p, v, k = scenario
    other_scope = ("separate", SCOPE[1])
    host.provision(*other_scope, "owner", 77, PLAN["checks"])
    other = host.bind(*other_scope, "owner")
    pin = v.save(other, k, previous=None)
    old = v.save(p, k, previous=None)
    with pytest.raises(PermissionError):
        v.retire(host.bind(*SCOPE, "submitter"), k, expected=old)
    p.set_budget(12)
    with pytest.raises(ValueError):
        v.retire(p, k, expected=old)
    new = v.save(p, k, previous=old)
    with v._db() as db:
        db.execute("""CREATE TRIGGER fail_delete BEFORE UPDATE ON checkpoints
                      BEGIN SELECT RAISE(ABORT,'simulated write failure'); END;""")
    with pytest.raises(sqlite3.IntegrityError):
        v.retire(p, k, expected=new)
    assert p.status()["available"] == 12 and p.audit() == v.audit(*SCOPE, k, expected=new)
    with v._db() as db:
        db.execute("DROP TRIGGER fail_delete")
    v.retire(p, k, expected=new)
    assert other.status()["available"] == 77 and other.audit() == v.audit(
        *other_scope, k, expected=pin
    )
    with pytest.raises(PermissionError):
        p.status()
    with pytest.raises(ValueError):
        v.audit(*SCOPE, k, expected=new)


def test_delete_rejects_unfinished_work_and_wal(scenario):
    host, p, v, k = scenario
    job = host.bind(*SCOPE, "submitter").submit("pending", limit=1, **PLAN)
    d = v.save(p, k, previous=None)
    with pytest.raises(ValueError, match="outstanding"):
        v.retire(p, k, expected=d)
    p.cancel(job["id"])
    d = v.save(p, k, previous=d)
    db = sqlite3.connect(host.path)
    try:
        db.execute("PRAGMA journal_mode=WAL")
    finally:
        db.close()
    with pytest.raises(ValueError, match="rollback"):
        v.retire(p, k, expected=d)
    assert v.audit(*SCOPE, k, expected=d) == p.audit()


def test_crash_before_commit_rolls_back_both_files(scenario):
    import subprocess
    import sys
    from pathlib import Path

    host, p, v, k = scenario
    pin = v.save(p, k, previous=None)
    # Close neither file in the subprocess. Both must be recoverable on reopen.
    probe = """
import os,sys
from kaos.harness.runner_archive import Checkpoints
from kaos.harness.runner_store import Coordinator, _scope_hash
org,name,store,vault,pin=sys.argv[1:]
p=Coordinator(store).bind(org,name,"owner")
with Checkpoints(vault)._db(p.host.path) as db:
    p._retire(db,pin,attached=True)
    db.execute('UPDATE checkpoints SET digest=NULL,body=NULL WHERE scope=?',(_scope_hash(org,name),))
    os._exit(39)
"""
    r = subprocess.run(
        [sys.executable, "-c", probe, *SCOPE, str(host.path), str(v.path), pin],
        cwd=Path(__file__).parents[1],
        timeout=30,
    )
    assert r.returncode == 39
    fresh = Coordinator(host.path).bind(*SCOPE, "owner")
    assert fresh.status()["available"] == 10
    assert Checkpoints(v.path).audit(*SCOPE, k, expected=pin) == fresh.audit()


def test_rotation_preserves_reviewed_state_and_records_no_keys(scenario, tmp_path):
    host, admin, vault, old = scenario
    replacement = os.urandom(32)
    other = ("separate", SCOPE[1])
    host.provision(*other, "admin", 4, PLAN["checks"])
    other_key = os.urandom(32)
    other_pin = vault.save(host.bind(*other, "admin"), other_key, previous=None)
    pin = vault.save(admin, old, previous=None)
    before = admin.status()
    new_pin = vault.rotate(admin, old, replacement, expected=pin)
    assert new_pin != pin and admin.status() == before
    assert admin.backup()[1] == new_pin
    assert vault.audit(*SCOPE, replacement, expected=new_pin) == admin.audit()
    assert admin.audit()[-1]["action"] == "checkpoint_rotated"
    assert admin.audit()[-1]["actor"] == "owner"
    for key, digest in [(old, pin), (old, new_pin), (replacement, pin)]:
        with pytest.raises(ValueError):
            vault.audit(*SCOPE, key, expected=digest)
    for path in (host.path, vault.path):
        for secret in (old, replacement):
            assert secret not in path.read_bytes()
            assert secret.hex().encode() not in path.read_bytes()
    assert vault.audit(*other, other_key, expected=other_pin) == host.bind(*other, "admin").audit()
    dest = Coordinator(tmp_path / "restored.db")
    vault.restore(dest, *SCOPE, "new-owner", replacement, expected=new_pin)
    assert dest.bind(*SCOPE, "new-owner").status() == before
    vault.retire(admin, replacement, expected=new_pin)


def test_rotation_needs_live_approval_and_rolls_back_both_databases(scenario):
    host, admin, vault, old = scenario
    pin = vault.save(admin, old, previous=None)
    replacement = os.urandom(32)
    for current, new, digest in [
        (old, old, pin),
        (old, b"short", pin),
        (replacement, old, pin),
        (old, replacement, "0" * 64),
    ]:
        with pytest.raises(ValueError):
            vault.rotate(admin, current, new, expected=digest)
    with pytest.raises(PermissionError):
        vault.rotate(host.bind(*SCOPE, "submitter"), old, replacement, expected=pin)
    admin.set_budget(14)
    with pytest.raises(ValueError, match="changed"):
        vault.rotate(admin, old, replacement, expected=pin)
    pin = vault.save(admin, old, previous=pin)
    with vault._db() as db:
        db.execute("""CREATE TRIGGER fail_rotate BEFORE UPDATE ON checkpoints
                      BEGIN SELECT RAISE(ABORT,'simulated write failure'); END;""")
    with pytest.raises(sqlite3.IntegrityError):
        vault.rotate(admin, old, replacement, expected=pin)
    assert admin.backup()[1] == pin
    assert admin.audit() == vault.audit(*SCOPE, old, expected=pin)


def test_only_one_concurrent_rotation_commits(scenario):
    _, admin, vault, old = scenario
    pin = vault.save(admin, old, previous=None)

    def rotate(_):
        new = os.urandom(32)
        try:
            return new, Checkpoints(vault.path).rotate(admin, old, new, expected=pin)
        except ValueError:
            return None

    with ThreadPoolExecutor(6) as pool:
        results = [r for r in pool.map(rotate, range(6)) if r]
    [(new, current)] = results
    assert vault.audit(*SCOPE, new, expected=current) == admin.audit()
    assert sum(e["action"] == "checkpoint_rotated" for e in admin.audit()) == 1


@pytest.mark.parametrize("side", ["live", "vault"])
def test_rotation_checks_both_writes(scenario, side):
    host, admin, vault, old = scenario
    pin = vault.save(admin, old, previous=None)
    target, table = (host, "runner_projects") if side == "live" else (vault, "checkpoints")
    with target._db() as db:
        db.execute(f"""CREATE TRIGGER skip_write BEFORE UPDATE ON {table}
                       BEGIN SELECT RAISE(IGNORE); END;""")
    with pytest.raises(ValueError, match="could not"):
        vault.rotate(admin, old, os.urandom(32), expected=pin)
    assert vault.audit(*SCOPE, old, expected=pin) == admin.audit()
    assert admin.backup()[1] == pin
