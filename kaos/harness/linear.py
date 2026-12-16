"""Read one explicitly selected Linear ticket via the user's Kaos connector."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
from uuid import UUID

from kaos.harness import connectors

_FIELDS = (
    "id",
    "uuid",
    "title",
    "statusType",
    "teamId",
    "projectId",
    "assigneeId",
    "updatedAt",
    "archivedAt",
)
_ACTIVE = ("backlog", "unstarted", "started", "triage")
_LOGIN = "Enable Linear in Connectors and sign in to the official Linear MCP server."
_ERROR = "Could not verify the Linear issue. Check the issue key, sign-in and workspace access."


async def _fetch(key):
    connector = next(
        (
            c
            for c in connectors.load()
            if c.name == "linear"
            and c.scope == "user"
            and c.enabled
            and c.approved
            and c.transport == "http"
            and c.url.rstrip("/") == "https://mcp.linear.app/mcp"
        ),
        None,
    )
    if not connector or not connectors.signed_in(connector):
        raise ValueError(_LOGIN)
    hub = connectors.ConnectorHub([connector], timeout=15)
    try:
        status = await hub.connect()
        if not status[0]["ok"] or "get_issue" not in status[0]["tools"]:
            raise ValueError(_ERROR)
        return json.loads(
            await hub.call("linear", "get_issue", {"id": key, "fields": list(_FIELDS)})
        )
    finally:
        await hub.close()


async def _lookup(key):
    return await asyncio.wait_for(_fetch(key), timeout=30)


def issue_key(key):
    if not isinstance(key, str) or not re.fullmatch(
        r"[a-zA-Z][a-zA-Z0-9]{0,31}-[1-9][0-9]{0,12}", key
    ):
        raise ValueError("Enter one Linear issue key such as APP-123.")
    return key.upper()


def ticket(repo, key, *, preview=False, watch=False):
    key = issue_key(key)
    # Factory.start can run inside an active event loop. Keep MCP startup,
    # the request and cleanup together on a separate loop in that case.
    try:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            data = asyncio.run(_lookup(key))
        else:
            with ThreadPoolExecutor(max_workers=1) as pool:
                data = pool.submit(asyncio.run, _lookup(key)).result()
        fields = {k: data[k] for k in _FIELDS}
        if fields["id"] != key or not isinstance(fields["title"], str) or not fields["updatedAt"]:
            raise ValueError(_ERROR)
        for field in ("uuid", "teamId"):
            UUID(fields[field])
    except Exception as exc:
        if isinstance(exc, ValueError) and str(exc) == _LOGIN:
            raise
        raise ValueError(_ERROR) from None
    if fields["archivedAt"] is not None or fields["statusType"] not in _ACTIVE:
        if watch:
            return None
        raise ValueError("Choose an active Linear issue.")
    if watch and fields["assigneeId"] is not None:
        return None
    revision = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    result = dict(repo=repo, provider="linear", number=key, revision=revision)
    if preview:
        result["title"] = fields["title"][:180]
    return result
