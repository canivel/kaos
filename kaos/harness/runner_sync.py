"""Install a reviewed, data-only check set in an opted-in runner's local bank.

No configuration, commands, source, feedback, project paths or model prompts
are part of the transport. This module has no network or admission endpoint.
"""

from __future__ import annotations

import json

from kaos.harness import checks, shared
from kaos.harness.factory import _fingerprint
from kaos.harness.runner_factory import manifest


def _normalize(rows):
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError("Expected a bounded check list.")
    rules = []
    for text in rows:
        if not isinstance(text, str) or len(text) > 8192:
            raise ValueError("Invalid check format.")
        try:
            rule = checks.decode(shared._check_text(text))
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as exc:
            raise ValueError("Invalid project check.") from exc
        if checks.canonical(rule) != text:
            raise ValueError("Use canonical check data.")
        rules.append((rule, dict(entry_id=len(rules))))
    index = checks.ConflictIndex(rules)
    if len(rows) != len(set(rows)) or any(index.find(r, m["entry_id"]) for r, m in rules):
        raise ValueError("Remove duplicates and resolve conflicts before review.")
    return sorted(rows)


def export_selection(bank, scope, ids):
    """Only explicit selections from active local checks. Empty retires the managed set."""
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise ValueError("Select active checks.")
    available = {
        item["entry_id"]: checks.canonical(rule) for rule, item in checks.entries(bank, scope)
    }
    if any(i not in available for i in ids):
        raise ValueError("Unknown or inactive project check.")
    rows = _normalize([available[i] for i in ids])
    return _fingerprint(["team-checks-v1", rows]), rows


def install(project, bank, scope, rows, *, revision, enabled):
    """The trusted host supplies the local scope and a bound worker, never a peer."""
    if enabled is not True:
        raise PermissionError("Runner synchronization is off.")
    if type(revision) is not int or not isinstance(scope, str) or not scope:
        raise ValueError("Invalid revision or scope.")
    rows = _normalize(rows)
    pin = _fingerprint(["team-checks-v1", rows])
    team = _fingerprint(project.scope)
    db = bank.conn
    if db.in_transaction:
        raise RuntimeError("Finish pending local changes first.")
    with project._transaction("run") as (p, _):
        if revision != p["revision"] or p["checks"] != pin:
            raise ValueError("Refresh the approved revision.")
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS runner_sync_v1(
                scope TEXT PRIMARY KEY, team TEXT NOT NULL, revision INTEGER NOT NULL,
                digest TEXT NOT NULL, owned TEXT NOT NULL)""")
            old = db.execute(
                "SELECT team,revision,digest,owned FROM runner_sync_v1 WHERE scope=?", (scope,)
            ).fetchone()
            if old and (
                team != old[0] or revision < old[1] or (revision == old[1] and pin != old[2])
            ):
                raise ValueError("Conflicting project or revision.")
            if old and manifest(bank, scope) != old[2]:
                raise ValueError("Review local rule changes before updating.")
            owned = json.loads(old[3]) if old else {}
            active = {
                checks.canonical(rule): i["entry_id"] for rule, i in checks.entries(bank, scope)
            }
            added = retired = 0

            def apply(**data):
                result = bank.apply(scope, data, _commit=False)
                if not result.accepted:
                    raise ValueError("Check conflicts with a local decision.")
                return result.entry_id

            for text, key in owned.items():
                previous = bank.get(key)
                if (
                    not previous
                    or previous["scope"] != scope
                    or previous["kind"] != "check"
                    or checks.canonical(checks.decode(previous["text"])) != text
                    or previous["status"] not in ("superseded", "active")
                ):
                    raise ValueError("Review local changes to a managed check.")
                if text not in rows and previous["status"] == "active":
                    apply(operation="STATUS", target=key, status="superseded")
                    retired += 1
            for text in rows:
                if text in active:
                    continue
                if text in owned:
                    apply(operation="STATUS", target=owned[text], status="active")
                else:
                    owned[text] = apply(operation="ADD", layer="record", kind="check", text=text)
                added += 1
            if manifest(bank, scope) != pin:
                raise ValueError("Review differing local checks. No changes installed.")
            db.execute(
                "INSERT OR REPLACE INTO runner_sync_v1 VALUES(?,?,?,?,?)",
                (scope, team, revision, pin, json.dumps(owned)),
            )
    return dict(added=added, retired=retired, revision=revision, checks=pin)


def refresh(project, bank, scope, *, enabled, fetch):
    """Resolve the current approved set before sealing a *local* runner plan.

    A host-owned resolver accepts only the bound team, revision and digest.
    Never hold the coordinator lock across a fetch. install checks both the
    grant and the pin again, including when all rules are already local.
    """
    if enabled is not True:
        raise PermissionError("Runner synchronization is off.")
    if not isinstance(scope, str) or not scope or not callable(fetch):
        raise ValueError("Supply a local scope and a trusted check resolver.")
    with project._transaction("run") as (policy, _):
        revision, pin = policy["revision"], policy["checks"]
    local = sorted({checks.canonical(rule) for rule, _ in checks.entries(bank, scope)})
    if _fingerprint(["team-checks-v1", local]) == pin:
        rows = local
    else:
        rows = fetch(*project.scope, revision, pin)
    return install(project, bank, scope, rows, revision=revision, enabled=True)


def for_review(project, scope, *, enabled, fetch):
    """Bind a trusted host's opt-in to one local workspace before plan approval."""

    def sync(bank, current_scope):
        if current_scope != scope:
            raise PermissionError("The selected workspace differs from this runner's link.")
        return refresh(project, bank, scope, enabled=enabled, fetch=fetch)

    return sync
