import pytest

from kaos import Kaos
from kaos.harness import checks
from kaos.harness.bank import MemoryBank
from kaos.harness.runner_factory import manifest
from kaos.harness.runner_store import Coordinator
from kaos.harness.runner_sync import export_selection, install


@pytest.fixture
def pilot(tmp_path):
    with Kaos(str(tmp_path / "author")) as db, Kaos(str(tmp_path / "runner")) as copy:
        source = MemoryBank(db._get_conn)
        target = MemoryBank(copy._get_conn)
        empty, rows = export_selection(source, "source", [])
        store = Coordinator(tmp_path / "host.db")
        store.provision("org", "app", "owner", 80, empty)
        owner, a, b, c = (store.bind("org", "app", x) for x in ("owner", "a", "b", "c"))
        for name, role in [("a", "submit"), ("b", "review"), ("c", "run")]:
            owner.grant(name, [role])

        def publish(ids, rollback=None):
            key, data = export_selection(source, "source", ids)
            proposal = dict(checks=key, revision=a.policy()["revision"], evidence="b" * 64)
            draft = a.propose(**proposal, rollback=rollback)
            b.decide(draft["id"], **proposal, accept=True)
            return data

        def add(name):
            rule = checks.Rule(".", "call", name)
            return source.add(
                "source", "record", checks.canonical(rule), kind="check", subject="do not share"
            ).entry_id

        yield owner, c, target, publish, add, empty


def test_offline_replica_retirement_rollback_and_revocation(pilot):
    owner, runner, bank, publish, add, empty = pilot
    x, y = add("old"), add("legacy")
    one = publish([x])
    both = publish([x, y])
    assert "do not share" not in str(both)

    def sync(data, revision):
        return install(runner, bank, "local", data, revision=revision, enabled=True)

    with pytest.raises(ValueError):
        sync(one, 2)
    assert sync(both, 3)["added"] == 2
    assert sync(both, 3)["added"] == 0
    assert sync(publish([], rollback=1), 4)["retired"] == 2
    assert manifest(bank, "local") == empty
    assert sync(publish([x], rollback=2), 5)["added"] == 1
    assert len(list(checks.entries(bank, "local", None))) == 2
    owner.grant("c", [])
    with pytest.raises(PermissionError):
        sync(one, 5)


def test_disabled_tampered_and_local_decisions_are_preserved(pilot):
    _, runner, bank, publish, add, _ = pilot
    both = publish([add("old"), add("legacy")])

    def sync(rows, enabled=True):
        install(runner, bank, "local", rows, revision=2, enabled=enabled)

    with pytest.raises(PermissionError):
        sync(both, False)
    for bad in [both[:1], both + both, ['{"command":"example"}'], [None], ["x" * 9000]]:
        with pytest.raises(ValueError):
            sync(bad)
    assert not list(checks.entries(bank, "local", None))
    entry = bank.add("local", "record", both[1], kind="check", status="pending")
    assert entry.accepted and bank.set_status("local", entry.entry_id, "rejected").accepted
    with pytest.raises(ValueError):
        sync(both)
    assert len(list(checks.entries(bank, "local", None))) == 1
    assert not list(checks.entries(bank, "local"))


def test_shared_local_rule_is_never_retired_by_team(pilot):
    _, runner, bank, publish, add, _ = pilot
    data = publish([add("legacy")])
    key = bank.add("local", "record", data[0], kind="check").entry_id
    assert install(runner, bank, "local", data, revision=2, enabled=True)["added"] == 0
    with pytest.raises(ValueError, match="differing local"):
        install(runner, bank, "local", publish([]), revision=3, enabled=True)
    assert bank.get(key)["status"] == "active"


def test_local_retirement_is_not_undone_on_reconnect(pilot):
    _, runner, bank, publish, add, _ = pilot
    rows = publish([add("deprecated")])
    install(runner, bank, "local", rows, revision=2, enabled=True)
    key = next(checks.entries(bank, "local"))[1]["entry_id"]
    assert bank.set_status("local", key, "superseded").accepted
    with pytest.raises(ValueError, match="local rule changes"):
        install(runner, bank, "local", rows, revision=2, enabled=True)
    assert bank.get(key)["status"] == "superseded"


def test_refresh_skips_missed_versions_and_keeps_fresh_replica_offline(pilot):
    from kaos.harness.runner_sync import refresh

    owner, runner, bank, publish, add, empty = pilot
    x, y = add("retired"), add("current")
    publish([x])
    rows = publish([y])
    fetched = []

    def resolve(*args):
        fetched.append(args)
        return rows

    def pull(enabled=True):
        return refresh(runner, bank, "local", enabled=enabled, fetch=resolve)

    with pytest.raises(PermissionError):
        pull(False)
    assert not fetched
    first = pull()
    assert first["added"] == 1 and first["revision"] == 3
    assert pull()["added"] == 0
    assert fetched == [("org", "app", 3, first["checks"])]
    rows = publish([], rollback=1)
    assert pull()["retired"] == 1
    assert manifest(bank, "local") == empty
    owner.grant("c", [])
    with pytest.raises(PermissionError):
        pull()
    assert len(fetched) == 2


@pytest.mark.parametrize("change", ["offline", "revoke", "newer", "wrong-set"])
def test_refresh_rechecks_grant_and_version_after_fetch(pilot, change):
    from kaos.harness.runner_sync import refresh

    owner, runner, bank, publish, add, empty = pilot
    rows = publish([add("old")])

    def resolve(*args):
        if change == "offline":
            raise ConnectionError("offline")
        if change == "revoke":
            owner.grant("c", [])
        if change == "newer":
            publish([], rollback=1)
        return [] if change == "wrong-set" else rows

    expected = {"revoke": PermissionError, "offline": ConnectionError}.get(change, ValueError)
    with pytest.raises(expected):
        refresh(runner, bank, "local", enabled=True, fetch=resolve)
    assert manifest(bank, "local") == empty
    assert not list(checks.entries(bank, "local", None))


@pytest.mark.parametrize("path,broken,valid", [
    ("api.py", "new()", ["newer()", "other()"]),
    ("api.py", "legacy()", ["new()", "legacy()"]),
    ("api.py", "legacy()", ["new()", "new()"]),
    ("api.js", "legacy()", ["new()", "other()"]),
    ("../api.py", "legacy()", ["new()", "other()"]),
    ("api.py", "legacy()", ["new()", "("]),
])
def test_local_controls_required_atomically(pilot, path, broken, valid):
    from kaos.harness.runner_sync import for_review
    _, runner, bank, publish, add, _ = pilot
    rows = publish([add("legacy"), add("deprecated")])

    def local(rule):
        if rule.target == "legacy":
            return dict(path=path, broken=broken, valid=valid)
        return dict(path="api.py", broken="deprecated()", valid=["new()", "other()"])

    with pytest.raises(ValueError):
        for_review(runner, "local", enabled=True, fetch=lambda *args: rows,
                   local_cases=local)(bank, "local")
    assert not list(checks.entries(bank, "local", None))
