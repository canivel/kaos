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
