"""Connect a locally authorized Factory plan to one approved runner lease.

Only the trusted host accepts plans. Peers share opaque digests and receipts.
Never run a plan supplied by a message, restore it from a receipt or apply it.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy

from kaos.harness import budget, checks, hostos, shared
from kaos.harness.factory import Factory, LIVE, _fingerprint
from kaos.harness.factory_queue import FIELDS, seal
from kaos.harness.runner_store import _calls
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import Workspace


def manifest(bank, scope):
    """Equivalent active deterministic rules match across independent imports."""
    rows = {}
    for rule, item in checks.entries(bank, scope):
        shared._check_text(item["text"])
        rows.setdefault(checks.canonical(rule), (rule, item))
    index = checks.ConflictIndex(rows.values())
    if any(index.find(rule, item["entry_id"]) for rule, item in rows.values()):
        raise ValueError("Review conflicting active checks before submitting.")
    return _fingerprint(["team-checks-v1", sorted(rows)])


def _limits(config, limit):
    current = budget.from_config(config)
    cap = dict(current["conversation"] or {})
    cap["calls"] = min(_calls(limit), cap.get("calls", limit))
    # Preserve the host's token, cost and day limits, including amounts that
    # would lose precision if rendered with a rounded UI label.
    ceiling = " ".join(f"{v} {k}" for k, v in cap.items())
    actual = budget.from_config(config, ceiling)
    if actual["conversation"] != cap:
        raise ValueError("Cannot represent this host budget exactly.")
    return ceiling, actual


def prepare(service, plan, mode, limit, *, sync_checks=None):
    """Capture the same project, active checks and tool policy Factory verifies."""
    if not isinstance(plan, dict) or set(plan) - set(FIELDS) or mode not in ("auto", "review"):
        raise ValueError("Choose an explicit team plan and active check policy.")
    if not plan.get("acceptance") or plan["acceptance"] == plan.get("verify"):
        raise ValueError("Require a separate final acceptance command.")
    ceiling, limits = _limits(service.config, limit)
    with Workspace(plan["cwd"], strict=not hostos.is_windows(), network=False) as ws:
        Factory._validate_root(ws)
        if ws.check_sandbox == "none":
            raise ValueError("An offline sandbox is required.")
        if sync_checks is not None:
            sync_checks(service.bank, ws.scope)
        base = seal(service, ws, ws.snapshot("team runner approval"), mode, plan["assignments"])
        active = manifest(service.bank, ws.scope)
    return dict(plan=_fingerprint([plan, mode, limits, ceiling, limit]), base=base, checks=active)


class _Meter:
    def __init__(self, router, authorize):
        self.inner = router
        self.authorize = authorize

    def __getattr__(self, name):
        return getattr(self.inner, name)

    async def route(self, *args, **kwargs):
        self.authorize()
        return await self.inner.route(*args, **kwargs)


async def execute(project, db, router, config, plan, mode, limit):
    """Attempt exactly one approved plan. Return a local run ID and a receipt."""
    plan, config = deepcopy(plan), deepcopy(config)
    count = 0

    def authorize():
        nonlocal count
        count = project.authorize_call(*lease)

    def backend(model):
        return NativeBackend(_Meter(router, authorize), model=model)

    service = Factory(db, backend, config)
    inputs = prepare(service, plan, mode, limit)
    claim = project.claim(**inputs)
    if not claim:
        return None
    lease = claim["id"], claim["token"]
    project.start(*lease, **inputs)
    run = None
    try:
        run = service.start(
            **plan, mode=mode, ceiling=_limits(config, limit)[0], approved_tree=inputs["base"]
        )
        while True:
            try:
                result = await asyncio.wait_for(service.wait(run["id"]), timeout=10)
                break
            except asyncio.TimeoutError:
                if service.task.done():
                    raise
                project.heartbeat(*lease)
        proof = _fingerprint(
            [
                inputs,
                claim["id"],
                result["id"],
                result["state"],
                result.get("patch"),
                result.get("gates"),
                result.get("usage"),
                count,
            ]
        )
        receipt = project.finish(
            *lease, evidence=proof, calls=count, passed=result["state"] == "review"
        )
        return dict(run=result["id"], receipt=receipt)
    except (Exception, asyncio.CancelledError):
        try:
            if run and run["state"] in LIVE - {"applying"}:
                await service.stop(run["id"])
                await service.wait(run["id"])
        finally:
            try:
                project.interrupt(*lease)
            except PermissionError:
                # Revocation or expiry already invalidated the lease.
                pass
        raise
