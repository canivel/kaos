"""No network, accounts, commands or personal projects required."""

from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3

import pytest

from kaos.harness.runner_store import Coordinator

PLAN = dict(plan="a" * 64, base="b" * 64, checks="c" * 64)
FILES = {k: PLAN[k] for k in ("base", "checks")}
RESULT = dict(evidence="e" * 64, calls=3, passed=True)


@pytest.fixture
def group(tmp_path):
    now = [100]
    store = Coordinator(tmp_path / "jobs.db", clock=lambda: now[0])
    scope = ("red", "sky")
    store.provision(*scope, "owner", 20, PLAN["checks"])
    host = store.bind(*scope, "owner")
    users = dict(owner=host)
    for actor, roles in dict(
        alice=["submit", "review"], sam=["observe"], joe=["review"], east=["run"], west=["run"]
    ).items():
        host.grant(actor, roles)
        users[actor] = store.bind(*scope, actor)
    return store, now, users


def approved(users, ref="one"):
    j = users["alice"].submit(ref, limit=10, **PLAN)
    users["joe"].approve(j["id"], **PLAN)
    return j["id"]


def test_roles_separate_and_scoped(group):
    store, _, u = group
    for who in ("east", "west", "alice", "joe"):
        with pytest.raises(PermissionError):
            u[who].status()
    with pytest.raises(PermissionError):
        u["sam"].grant("sam", ["run"])
    with pytest.raises(ValueError):
        u["owner"].grant("owner", [])
    j = u["alice"].submit("R1", limit=4, **PLAN)
    with pytest.raises(PermissionError):
        u["alice"].approve(j["id"], **PLAN)
    with pytest.raises(ValueError):
        u["joe"].approve(j["id"], **{**PLAN, "plan": "e" * 64})
    assert u["east"].claim(**FILES) is None
    for tenant, project in [("blue", "sky"), ("red", "rain")]:
        store.provision(tenant, project, "ann", 15, PLAN["checks"])
        with pytest.raises(PermissionError):
            store.bind(tenant, project, "owner").status()
        other = store.bind(tenant, project, "ann")
        assert not other.status()["jobs"]
        other.grant("joe", ["review"])
        with pytest.raises(ValueError):
            store.bind(tenant, project, "joe").approve(j["id"], **PLAN)
    with pytest.raises(sqlite3.IntegrityError):
        store.provision("red", "sky", "mallory", 100, PLAN["checks"])


def test_duplicate_delivery_and_budget(group):
    _, _, u = group
    key = approved(u)
    assert u["alice"].submit("one", limit=10, **PLAN)["id"] == key
    with pytest.raises(ValueError):
        u["alice"].submit("one", limit=1, **PLAN)
    for invalid in (True, 0, 11, 123.4):
        with pytest.raises(ValueError):
            u["alice"].submit("new", limit=invalid, **PLAN)
    with pytest.raises(ValueError):
        u["owner"].set_budget(9)
    assert u["sam"].status()["reserved"] == 10
    assert u["east"].claim(base="f" * 64, checks=PLAN["checks"]) is None
    with pytest.raises(ValueError):
        u["east"].claim(base=PLAN["base"], checks="d" * 64)
    u["alice"].cancel(key)
    assert u["sam"].status()["available"] == 20


def test_concurrent_claim_and_start_once(group):
    store, _, u = group
    key = approved(u)
    with ThreadPoolExecutor(8) as pool:
        claims = list(pool.map(lambda i: u["east" if i % 2 else "west"].claim(**FILES), range(20)))
    (claim,) = [c for c in claims if c]
    worker = u[claim["runner"]]
    with pytest.raises(PermissionError):
        worker.start(key, "wrong", **PLAN)
    with pytest.raises(ValueError):
        worker.start(key, claim["token"], **{**PLAN, "base": "9" * 64})
    worker.start(key, claim["token"], **PLAN)
    restarted = Coordinator(store.path, clock=store.clock).bind("red", "sky", claim["runner"])
    with pytest.raises(ValueError):
        restarted.start(key, claim["token"], **PLAN)
    with pytest.raises(ValueError):
        restarted.finish(key, claim["token"], **{**RESULT, "calls": 11})
    result = restarted.finish(key, claim["token"], **RESULT)
    assert worker.finish(key, claim["token"], **RESULT) == result
    with pytest.raises(ValueError):
        worker.finish(key, claim["token"], **{**RESULT, "passed": False})
    assert u["sam"].status()["available"] == 17
    events = u["sam"].audit()
    assert [e["action"] for e in events].count("started") == 1
    assert [e["action"] for e in events].count("finished") == 1
    assert claim["token"] not in json.dumps([events, result, u["sam"].status()])
    assert claim["token"].encode() not in store.path.read_bytes()


def test_lost_worker_is_not_replayed(group):
    _, now, u = group
    k = approved(u)
    first = u["east"].claim(**FILES, lease_seconds=10)
    now[0] += 10
    lease = u["west"].claim(**FILES, lease_seconds=10)
    with pytest.raises(PermissionError):
        u["east"].start(k, first["token"], **PLAN)
    u["west"].start(k, lease["token"], **PLAN)
    now[0] += 7
    assert u["west"].heartbeat(k, lease["token"]) == 127
    now[0] = 127
    assert u["east"].claim(**FILES) is None
    with pytest.raises(PermissionError):
        u["west"].finish(k, lease["token"], **RESULT)
    state = u["sam"].status()
    assert state["jobs"][0]["state"] == "uncertain"
    assert state["available"] == 10 and state["reserved"] == 0


@pytest.mark.parametrize("revoked", ["alice", "joe", "east"])
def test_revocation_cancels_lease(group, revoked):
    _, _, u = group
    k = approved(u)
    lease = u["east"].claim(**FILES)
    u["owner"].grant(revoked, [])
    with pytest.raises(PermissionError):
        u["east"].start(k, lease["token"], **PLAN)
    assert u["sam"].status()["available"] == 20
    assert u["west"].claim(**FILES) is None


def test_raced_submission_cannot_overbook(group):
    _, _, u = group

    def submit(i):
        try:
            return u["alice"].submit(str(i), limit=7, **PLAN)
        except ValueError:
            return None

    with ThreadPoolExecutor(10) as pool:
        assert len(list(filter(bool, pool.map(submit, range(15))))) == 2
    assert u["sam"].status()["available"] == 6


UPDATE = dict(revision=1, checks="d" * 64, evidence="f" * 64)


def test_review_conflicts_replay_and_rollback(group):
    _, _, u = group
    author, reviewer = u["alice"], u["joe"]
    key = approved(u)
    proposal = author.propose(**UPDATE)["id"]
    assert author.propose(**UPDATE)["id"] == proposal
    competing = author.propose(**{**UPDATE, "checks": "1" * 64})["id"]
    with pytest.raises(PermissionError):
        author.decide(proposal, accept=True, **UPDATE)
    with pytest.raises(ValueError):
        reviewer.decide(proposal, accept=True, **{**UPDATE, "evidence": "0" * 64})
    reviewer.decide(proposal, accept=True, **UPDATE)
    with pytest.raises(ValueError):
        reviewer.decide(competing, accept=True, **{**UPDATE, "checks": "1" * 64})
    with pytest.raises(ValueError):
        author.propose(**UPDATE)
    assert u["owner"].status()["available"] == 20
    assert u["owner"].status()["jobs"][0]["state"] == "cancelled"
    rollback = dict(revision=2, checks=FILES["checks"], evidence="a" * 64)
    with pytest.raises(ValueError):
        author.propose(**rollback, rollback=0)
    restore = author.propose(**rollback, rollback=1)
    reviewer.decide(restore["id"], accept=True, **rollback)
    assert u["east"].policy()["revision"] == 3
    assert u["east"].claim(**FILES) is None
    assert author.submit("one", limit=10, **PLAN)["id"] == key
    assert author.submit("two", limit=10, **PLAN)["revision"] == 3


def test_invalidated_work_stays_charged_until_independent_review(group):
    _, _, u = group
    job = approved(u)
    lease = u["east"].claim(**FILES)
    u["east"].start(job, lease["token"], **PLAN)
    draft = u["alice"].propose(**UPDATE)
    u["joe"].decide(draft["id"], accept=True, **UPDATE)
    with pytest.raises(PermissionError):
        u["east"].finish(job, lease["token"], **RESULT)
    assert u["sam"].status()["spent"] == 10
    u["owner"].grant("east", ["admin", "run"])
    receipt = dict(calls=3, evidence="0" * 64)
    with pytest.raises(PermissionError):
        u["east"].reconcile(job, **receipt)
    for _ in range(2):
        record = u["owner"].reconcile(job, **receipt)
        assert record["state"] == "reconciled" and "passed" not in record
    with pytest.raises(ValueError):
        u["owner"].reconcile(job, calls=2, evidence="0" * 64)
    assert u["sam"].status()["available"] == 17


def test_revoke_and_regrant_cannot_reopen_draft(group):
    _, _, u = group
    draft = u["alice"].propose(**UPDATE)
    u["owner"].grant("alice", [])
    u["owner"].grant("alice", ["submit"])
    with pytest.raises(ValueError):
        u["joe"].decide(draft["id"], accept=True, **UPDATE)
    next_draft = u["alice"].propose(**UPDATE)
    u["joe"].decide(next_draft["id"], accept=False, **UPDATE)
    assert u["sam"].status()["revision"] == 1


def test_restore_freezes_authority_and_open_work(group, tmp_path):
    store, now, u = group
    job = approved(u)
    approved(u, "two")
    lease = u["east"].claim(**FILES)
    u["east"].start(job, lease["token"], **PLAN)
    u["east"].authorize_call(job, lease["token"])
    u["alice"].propose(**UPDATE)
    with pytest.raises(PermissionError):
        u["sam"].backup()
    raw, key = u["owner"].backup()
    assert lease["token"].encode() not in raw and b'"lease":' not in raw
    with pytest.raises(ValueError):
        u["owner"].retire(key)
    new = Coordinator(tmp_path / "new.db", clock=lambda: now[0])
    with pytest.raises(ValueError):
        new.recover("other", "sky", "newowner", raw, expected=key)
    with pytest.raises(ValueError):
        new.recover(
            "red", "sky", "newowner", raw.replace(b'"budget":20', b'"budget":40'), expected=key
        )
    new.recover("red", "sky", "newowner", raw, expected=key)
    with pytest.raises(sqlite3.IntegrityError):
        new.recover("red", "sky", "newowner", raw, expected=key)
    with pytest.raises(PermissionError):
        new.bind("red", "sky", "owner").status()
    host = new.bind("red", "sky", "newowner")
    states = {r["id"]: r["state"] for r in host.status()["jobs"]}
    assert states.pop(job) == "uncertain" and list(states.values()) == ["cancelled"]
    assert host.status()["spent"] == 10 and host.policy()["proposals"][0]["state"] == "withdrawn"
    host.grant("east", ["run"])
    with pytest.raises(PermissionError):
        new.bind("red", "sky", "east").finish(job, lease["token"], **RESULT)
    assert [e["action"] for e in host.audit()][-2:] == ["restored", "roles"]


def test_delete_is_scoped_and_bound_to_fresh_checkpoint(group):
    store, _, u = group
    store.provision("other", "sky", "owner", 3, FILES["checks"])
    _, key = u["owner"].backup()
    with pytest.raises(PermissionError):
        u["joe"].retire(key)
    u["owner"].set_budget(100)
    with pytest.raises(ValueError):
        u["owner"].retire(key)
    raw, key = u["owner"].backup()
    u["owner"].retire(key)
    with pytest.raises(PermissionError):
        u["owner"].status()
    with pytest.raises(ValueError):
        store.recover("red", "sky", "owner", raw, expected=key)
    with pytest.raises(ValueError):
        store.provision("red", "sky", "owner", 50, FILES["checks"])
    assert store.bind("other", "sky", "owner").status()["available"] == 3


def test_folder_display_opt_in_redacted_and_revocable(group, tmp_path, monkeypatch):
    from kaos.harness import runner_report
    from kaos.harness.mcp_tools import dispatch
    from kaos.cli.factory import factory
    from click.testing import CliRunner

    store, now, u = group
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(runner_report, "host_path", lambda: store.path)
    folder = tmp_path / "app"
    folder.mkdir()
    approved(u)
    assert runner_report.report(folder) is None
    with pytest.raises(PermissionError):
        runner_report.expose(u["sam"], folder, enabled=True)
    runner_report.expose(u["owner"], folder, enabled=True)
    assert runner_report.report(tmp_path) is None
    assert runner_report.report(folder, now=now[0])["reserved"] == 10
    # Simulating expiry in a report must not mutate the coordinator.
    exposed = runner_report.report(folder)
    assert exposed["jobs"] == {"cancelled": 1} and u["owner"].status()["reserved"] == 10
    result = json.loads(dispatch(None, "harness_factory_runs", {"team": True, "cwd": str(folder)}))
    assert result == {"team": exposed} and "alice" not in str(result)
    args = ["--db", str(tmp_path / "cli.db"), "team-status", "--cwd", str(folder)]
    cli = CliRunner().invoke(factory, args)
    assert cli.exit_code == 0 and json.loads(cli.output) == result, cli.output
    runner_report.expose(u["owner"], folder, enabled=False)
    assert runner_report.report(folder) is None


def test_budget_report_separates_held_from_confirmed_usage(group, tmp_path, monkeypatch):
    from kaos.harness import runner_report

    store, now, u = group
    monkeypatch.setattr(runner_report, "host_path", lambda: store.path)
    folder = tmp_path / "demo"
    folder.mkdir()
    runner_report.expose(u["owner"], folder, enabled=True)
    job = approved(u)
    runner = u["east"]
    token = runner.claim(**FILES)["token"]
    runner.start(job, token, **PLAN)
    runner.authorize_call(job, token)

    def counts():
        report = runner_report.report(folder, now=now[0])
        values = [report[key] for key in ("spent", "held", "reserved", "available")]
        assert sum(values) == report["budget"] == 20
        return values

    assert counts() == [0, 0, 10, 10]
    runner.interrupt(job, token)
    assert counts() == [0, 10, 0, 10]
    u["owner"].reconcile(job, calls=1, evidence="d" * 64)
    assert counts() == [1, 0, 0, 19]
