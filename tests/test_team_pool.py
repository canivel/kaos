from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from kaos.harness.factory import Factory
from kaos.harness.team_pool import Pool, prepare, dispatch
from tests.test_factory import Editor, FIX
from tests.test_factory38 import project, sandbox  # noqa: F401
from tests.test_factory39 import plan


def enroll(pool, project_id="default", calls=12):
    pool.create(project_id, calls)
    return {
        role: pool.register(project_id, role, role)
        for role in ("submitter", "reviewer", "runner", "observer")
    }


def test_concurrent_claims_scope_and_lease(project):  # noqa: F811
    now = [2]
    pool = Pool(lambda: now[0])
    keys = enroll(pool)
    other = enroll(pool, "other")

    def call(role, action, **details):
        return pool.request(keys[role], dict(action=action, **details))

    spec = dict(manifest="a" * 64, calls=12)
    job = call("submitter", "submit", **spec)["job"]
    with pytest.raises(ValueError):
        call("submitter", "approve", job=job, **spec)
    with pytest.raises(ValueError):
        pool.request(other["reviewer"], dict(action="approve", job=job, **spec))
    assert pool.request(other["observer"], dict(action="status"))["jobs"] == []
    assert call("runner", "claim", **spec) is None
    with pytest.raises(ValueError):
        call("reviewer", "approve", job=job, manifest="b" * 64, calls=12)
    call("reviewer", "approve", job=job, **spec)
    with ThreadPoolExecutor(max_workers=4) as workers:
        results = list(workers.map(lambda _: call("runner", "claim", **spec), range(8)))
    (lease,) = [r for r in results if r]
    assert lease["job"] == job
    assert lease["ticket"] not in str(call("observer", "status"))
    now[0] += 91
    with pytest.raises(ValueError):
        call("runner", "finish", **lease, state="review", run="abc")
    assert call("observer", "status")["jobs"][0]["state"] == "interrupted"
    second = call("submitter", "submit", **spec)["job"]
    call("reviewer", "approve", job=second, **spec)
    with pytest.raises(ValueError, match="budget"):
        call("runner", "claim", **spec)
    pool.revoke("default", "reviewer")
    assert call("observer", "status")["jobs"][0]["state"] == "revoked"
    with pytest.raises(ValueError):
        call("reviewer", "status")


@sandbox
async def test_team_worker_uses_only_the_approved_local_recipe(project):  # noqa: F811
    root, db = project
    pool = Pool()
    keys = enroll(pool)
    data = plan(root)
    import sys

    data["acceptance"] = (
        f'"{sys.executable}" -c "from resume import advance;assert advance(3,3)==3"'
    )
    service = Factory(db, lambda name: Editor(FIX))
    approved = prepare(service, data, "auto", 12)
    spec = dict(manifest=approved[0], calls=12)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=pool.app()), base_url="http://127.0.0.1"
    ) as c:

        async def request(role="runner", **kw):
            result = await c.post(
                "/v1/pool", headers={"Authorization": "Bearer " + keys[role]}, json=kw
            )
            result.raise_for_status()
            return result.json()

        job = await request("submitter", action="submit", **spec)
        await request("reviewer", action="approve", **job, **spec)
        with pytest.raises(ValueError, match="changed"):
            await dispatch(
                service, request, dict(data, goal="Wrong plan"), "auto", 12, approved=approved
            )
        result = await dispatch(service, request, data, "auto", 12, approved=approved)
        assert result["state"] == "review", service.get(result["run"])["error"]
        assert not (root / "test_resume.py").exists()
        status = await request("observer", action="status")
        assert status["budget"]["spent"] == 12 and status["jobs"][0]["state"] == "review"
        assert str(root) not in str(status) and data["goal"] not in str(status)


def test_check_policy_blocks_old_clients_and_expires_open_jobs(project):  # noqa: F811
    pool = Pool()
    keys = enroll(pool)
    outsider = enroll(pool, "guest")

    def call(role, action, **data):
        return pool.request(keys[role], dict(action=action, **data))

    first = dict(checks="1" * 64, version=0)
    with pytest.raises(ValueError):
        call("runner", "pin", **first)
    assert call("reviewer", "pin", **first)["version"] == 1
    spec = dict(manifest="a" * 64, calls=4)
    with pytest.raises(ValueError):
        call("submitter", "submit", **spec)
    spec.update(checks=first["checks"], version=1)
    job = call("submitter", "submit", **spec)
    call("reviewer", "approve", **job, **spec)
    ticket = call("runner", "claim", **spec)
    call("reviewer", "pin", checks="2" * 64, version=1)
    with pytest.raises(ValueError):
        call("runner", "finish", **ticket, run="after", state="review")
    with pytest.raises(ValueError):
        call("reviewer", "pin", **first)
    with pytest.raises(ValueError):
        call("submitter", "submit", **spec)
    assert call("observer", "status")["jobs"][0]["state"] == "checks_changed"
    assert [v["version"] for v in call("observer", "policies")] == [2, 1]
    assert pool.request(outsider["observer"], dict(action="policies")) == []
    # Restoring a prior check set still requires fresh approval.
    call("reviewer", "pin", checks=first["checks"], version=2)
    with pytest.raises(ValueError):
        call("submitter", "submit", **spec)
    spec.update(version=3)
    assert call("submitter", "submit", **spec)["job"] != job["job"]


def test_portable_plan_includes_active_check_content(project):  # noqa: F811
    from tests.test_check_credit import add_check
    from kaos.harness.workspace import scope_key

    root, db = project
    scope = scope_key(root)
    service = Factory(db, None)
    data = dict(plan(root), acceptance="python -m unittest")
    initial = prepare(service, data, "auto", 4)
    eid = add_check(service.bank, scope)
    changed = prepare(service, data, "auto", 4)
    assert initial[0] != changed[0] and initial[2] != changed[2]
    assert service.bank.set_status(scope, eid, "pending").accepted
    pending = prepare(service, data, "auto", 4)
    assert pending[0] == initial[0] and pending[2] == initial[2]
    assert pending[1] != initial[1]
