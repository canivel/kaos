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


def verify_local(rule, sample):
    """Grade host-owned text fixtures. Never run code received from a peer."""
    import ast
    from pathlib import PurePosixPath

    from kaos.harness import settings_checks

    if not isinstance(sample, dict) or set(sample) != {"path", "broken", "valid"}:
        raise ValueError("Supply local evidence before activating this shared check.")
    path, valid = sample["path"], sample["valid"]
    if (not isinstance(path, str) or not path or "\\" in path or PurePosixPath(path).is_absolute()
            or ".." in PurePosixPath(path).parts or not isinstance(valid, list)
            or not 2 <= len(valid) <= 8):
        raise ValueError("Choose a project file and two different local alternatives.")
    if not isinstance(rule, (checks.Rule, checks.Literal, settings_checks.Setting)):
        raise ValueError("Executable regression tests require a local proof.")
    if not rule.applies(path) or (isinstance(rule, checks.Rule) and not path.endswith(".py")):
        raise ValueError("Local evidence must exercise the same scope.")
    texts = [sample["broken"], *valid]
    if (not all(isinstance(v, str) and 0 < len(v) <= 32768 and "\x00" not in v for v in texts)
            or len({v.strip() for v in texts}) != len(texts)):
        raise ValueError("Use distinct local examples.")
    try:
        results = []
        for text in texts:
            value = text
            if isinstance(rule, checks.Rule):
                value = ast.parse(text)
            elif isinstance(rule, settings_checks.Setting):
                value = settings_checks.parse(path, text)
            results.append(any(rule.violations(value)))
    except (ValueError, SyntaxError, RecursionError, OverflowError) as exc:
        raise ValueError("Unable to evaluate local examples.") from exc
    if not results[0] or any(results[1:]):
        raise ValueError("The shared check missed the fault or rejected a valid alternative.")


def for_review(project, scope, *, enabled, fetch, local_cases=None):
    """Bind a trusted host's opt-in to one local workspace before plan approval."""

    def sync(bank, current_scope):
        if current_scope != scope:
            raise PermissionError("The selected workspace differs from this runner's link.")
        def verified_fetch(*args):
            rows = _normalize(fetch(*args))
            if _fingerprint(["team-checks-v1", rows]) != args[-1]:
                raise ValueError("Refresh the approved revision.")
            existing = {checks.canonical(rule) for rule, _ in checks.entries(bank, scope)}
            for row in rows:
                if row not in existing:
                    rule = checks.decode(row)
                    verify_local(rule, local_cases(rule) if local_cases else None)
            return rows

        return refresh(project, bank, scope, enabled=enabled, fetch=verified_fetch)

    return sync
