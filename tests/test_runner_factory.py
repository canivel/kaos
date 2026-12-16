"""A real offline Factory with scripted responses and disposable project files."""

# ruff: noqa: F811
import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest

from kaos.harness import agent_pool, checks
from kaos.harness.factory import Factory
from kaos.harness.runner_store import Coordinator
from kaos.harness.runner_factory import execute, prepare, manifest, _limits
from kaos.harness.workspace import Workspace, detect_sandbox
from tests.test_component_agents import env, proposal, ACCEPT, VERIFY, JOB  # noqa: F401
from tests.test_harness_session import ScriptedRouter


def test_keep_conversation_and_daily_budget():
    cfg = {"harness": {"budget": {"conversation": "999999 tokens 2 calls $2.3711", "day": "$3"}}}
    _, values = _limits(cfg, 3)
    assert values["conversation"] == dict(tokens=999999, usd=2.3711, calls=2)
    assert values["day"] == dict(usd=3)
    assert _limits(cfg, 1)[1]["conversation"]["calls"] == 1


def test_concurrent_slots_are_consumed_before_dispatch(tmp_path):
    db = Coordinator(tmp_path / "db")
    db.provision("blue", "app", "owner", 4, "e" * 64)
    for user, role in [("a", "submit"), ("b", "review"), ("c", "run")]:
        db.bind("blue", "app", "owner").grant(user, [role])
    a, b, c = (db.bind("blue", "app", u) for u in "abc")
    pins = dict(plan="a" * 64, base="b" * 64, checks="e" * 64)
    key = a.submit("x", limit=4, **pins)["id"]
    b.approve(key, **pins)
    lease = key, c.claim(**pins)["token"]
    c.start(*lease, **pins)

    def attempt(i):
        try:
            return c.authorize_call(*lease)
        except ValueError:
            return 0

    with ThreadPoolExecutor(5) as pool:
        assert sorted(filter(bool, pool.map(attempt, range(16)))) == [1, 2, 3, 4]
    with pytest.raises(ValueError):
        c.finish(*lease, calls=3, evidence="f" * 64, passed=True)


def test_active_only_manifest_and_conflict(env):
    root, db = env
    bank = Factory(db, None).bank
    with Workspace(root) as ws:
        empty = manifest(bank, ws.scope)
        rule = checks.Rule(".", "call", "old", replacement="current")
        bank.add(ws.scope, "record", checks.canonical(rule), kind="check", status="pending")
        assert manifest(bank, ws.scope) == empty
        other = checks.Rule(".", "call", "past", replacement="current")
        bank.add(ws.scope, "record", checks.canonical(other), kind="check")
        active = manifest(bank, ws.scope)
        assert active != empty
        conflict = checks.Rule(".", "call", "past", replacement="different")
        op = bank.add(ws.scope, "record", checks.canonical(conflict), kind="check")
        assert bank.get(op.entry_id)["status"] == "pending"
        assert manifest(bank, ws.scope) == active
        # Simulate an inconsistent legacy import bypassing normal conflict checks.
        bank.conn.execute("UPDATE memory_bank SET status='active' WHERE entry_id=?", (op.entry_id,))
        with pytest.raises(ValueError, match="conflicting"):
            manifest(bank, ws.scope)


@pytest.fixture
def bound(env, tmp_path):
    if detect_sandbox() == "none":
        pytest.skip("Requires an offline sandbox.")
    root, db = env
    plan = dict(
        cwd=str(root),
        goal="Return two",
        verify=VERIFY,
        acceptance=ACCEPT,
        assignments=agent_pool.compile_team([JOB]),
    )
    inputs = prepare(Factory(db, None), plan, "auto", 4)
    store = Coordinator(tmp_path / "control.db")
    store.provision("red", "sky", "owner", 5, inputs["checks"])
    owner, a, b, c = (store.bind("red", "sky", u) for u in ("owner", "a", "b", "c"))
    for user, role in [("a", "submit"), ("b", "review"), ("c", "run")]:
        owner.grant(user, [role])
    key = a.submit("one", limit=4, **inputs)["id"]
    b.approve(key, **inputs)
    return owner, c, plan


@pytest.mark.asyncio
@pytest.mark.parametrize("value,passed", [(2, True), (1, False)])
async def test_one_review_real_acceptance_no_apply(bound, env, value, passed):
    root, db = env
    owner, runner, plan = bound
    router = ScriptedRouter([proposal(f"def value():return {value}\n")])
    outcome = await execute(runner, db, router, {}, plan, "auto", 4)
    result = Factory(db, None).get(outcome["run"])
    assert outcome["receipt"]["passed"] == passed, result.get("error")
    assert owner.status()["spent"] == 1
    assert (root / "core.py").read_text() == "def value():return -1\n"
    assert await execute(runner, db, router, {}, plan, "auto", 4) is None
    assert "core.py" not in str(owner.audit()) and len(router.seen) == 1


@pytest.mark.asyncio
async def test_changed_local_inputs_do_not_consume_lease(bound, env):
    root, db = env
    owner, runner, plan = bound
    router = ScriptedRouter([])
    for config, update in [
        ({}, dict(goal="unrelated")),
        ({"harness": {"budget": "2 calls"}}, {}),
        ({}, dict(acceptance=ACCEPT + " ")),
    ]:
        assert await execute(runner, db, router, config, {**plan, **update}, "auto", 4) is None
    (root / "added").write_text("changed")
    assert await execute(runner, db, router, {}, plan, "auto", 4) is None
    assert not router.seen and owner.status()["jobs"][0]["state"] == "approved"


@pytest.mark.asyncio
async def test_worker_cancel_keeps_full_budget(bound, env):
    _, db = env
    owner, runner, plan = bound
    entered = asyncio.Event()

    class Hang(ScriptedRouter):
        async def route(self, *args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

    job = asyncio.create_task(execute(runner, db, Hang([]), {}, plan, "auto", 4))
    await asyncio.wait_for(entered.wait(), 10)
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(job, 10)
    assert owner.status()["jobs"][0]["state"] == "uncertain" and owner.status()["spent"] == 4


@pytest.mark.asyncio
async def test_sync_before_review_and_never_after_approval(env, tmp_path):
    from kaos.harness.runner_sync import for_review, export_selection
    from kaos.harness.workspace import scope_key

    if detect_sandbox() == "none":
        pytest.skip("Requires an offline sandbox.")
    root, db = env
    service = Factory(db, None)
    plan = dict(
        cwd=str(root), goal="Return two", verify=VERIFY, acceptance=ACCEPT,
        assignments=agent_pool.compile_team([JOB]),
    )
    rule = checks.Rule(".", "call", "obsolete")
    key = service.bank.add("author", "record", checks.canonical(rule), kind="check").entry_id
    pin, rows = export_selection(service.bank, "author", [key])
    store = Coordinator(tmp_path / "control.db")
    store.provision("one", "app", "owner", 5, pin)
    submitter, reviewer, worker = (store.bind("one", "app", x) for x in "abc")
    owner = store.bind("one", "app", "owner")
    for user, role in [("a", "submit"), ("b", "review"), ("c", "run")]:
        owner.grant(user, [role])
    seen = []

    def resolve(*args):
        seen.append(args)
        return rows

    with pytest.raises(PermissionError):
        prepare(service, plan, "auto", 4, sync_checks=for_review(
            worker, "another", enabled=True, fetch=resolve
        ))
    assert not seen
    with pytest.raises(ValueError, match="local evidence"):
        prepare(service, plan, "auto", 4, sync_checks=for_review(
            worker, scope_key(root), enabled=True, fetch=resolve
        ))
    assert not list(checks.entries(service.bank, scope_key(root)))
    seen.clear()
    link = for_review(worker, scope_key(root), enabled=True, fetch=resolve,
                      local_cases=lambda rule: dict(path="api.py", broken="obsolete()",
                                                   valid=["current()", "other()"]))
    inputs = prepare(service, plan, "auto", 4, sync_checks=link)
    assert inputs["checks"] == pin and seen == [("one", "app", 1, pin)]
    request = submitter.submit("work", limit=4, **inputs)
    reviewer.approve(request["id"], **inputs)
    router = ScriptedRouter([proposal("def value():return 2\n")])
    outcome = await execute(worker, db, router, {}, plan, "auto", 4)
    assert outcome["receipt"]["passed"] and owner.status()["spent"] == 1
    assert len(seen) == 1
