"""Aggregate an exact project's recent Factory outcomes without exposing tasks or paths."""

import json
from kaos.harness.factory import KEY, LIVE


def summary(afs, scope):
    return _aggregate(afs, scope)


def overview(factory, scope, folder):
    """Desktop only. Find this folder's latest run during the existing scope scan."""
    recent = None

    def remember(run):
        nonlocal recent
        if recent is None and run.get("cwd") == folder:
            recent = run

    stats = _aggregate(factory.afs, scope, remember)
    latest = None
    if recent:
        # Only live and legacy runs need Factory's recovery checks. Avoid
        # decoding a finished build's patch and worker evidence twice.
        needs_check = recent.get("state") in LIVE or (
            recent.get("state") == "applied" and recent.get("error")
        )
        run = factory.get(recent["id"]) if needs_check else recent
        if run.get("cwd") == folder and run.get("scope") == scope:
            latest = {key: run[key] for key in ("id", "goal", "state", "updated")}
            latest["files"] = len(run.get("files") or [])
            if run.get("impact"):
                latest["impact"] = run["impact"]
            if run.get("state") == "failed" and not run.get("write_attempted"):
                # This is a diagnostic only. Independent changes in a shared file
                # may merge cleanly, so never use overlap as a failure condition.
                seen = set()
                shared = set()
                for worker in run.get("workers") or ():
                    files = set(worker.get("files") or ())
                    shared.update(files & seen)
                    seen.update(files)
                if shared:
                    latest["shared_file"] = sorted(shared)[0]
    return dict(stats=stats, latest=latest)


def _aggregate(afs, scope, visit=None):
    if not scope:
        raise ValueError("Choose a project.")
    result = dict(
        builds=0,
        verified=0,
        accepted=0,
        applied=0,
        calls=0,
        tokens=0,
        repairs=0,
        retries=0,
        hits=0,
        learned=0,
        unmetered=0,
        independent=0,
        input=0,
        output=0,
        plan_calls=0,
        reported_usd=None,
        models={},
        cached_input=None,
        calls_per_acceptance=None,
        tokens_per_acceptance=None,
    )
    ids = []
    rows = afs.conn.execute(
        """SELECT value FROM state WHERE key=? AND json_extract(value,'$.scope')=?
        ORDER BY updated_at DESC,agent_id DESC LIMIT 100""",
        (KEY, scope),
    )
    for row in rows:
        run = json.loads(row[0])
        if visit:
            visit(run)
        if run.get("state") in LIVE or run.get("state") == "paused":
            continue
        ids.append(run["id"])
        result["builds"] += 1
        gates = [g for g in run.get("gates", []) if g.get("worker") == 0]
        verified = (
            run.get("state") in ("review", "applied")
            and run.get("exit") == 0
            and not run.get("unconfirmed")
            and not run.get("error")
            and (not run.get("acceptance") or bool(gates))
            and all(g.get("passed") is True for g in run.get("gates", []))
            and (not run.get("acceptance") or bool(gates))
            and all(g.get("after", {}).get("passed") is True for g in run.get("browser", []))
        )
        result["verified"] += int(verified)
        result["applied"] += int(run.get("state") == "applied")
        result["independent"] += int(bool(run.get("acceptance")))
        result["accepted"] += int(bool(verified and gates and run.get("acceptance")))
        usage = run.get("usage") or {}
        result["unmetered"] += int("tokens" not in usage)
        if usage.get("usd") is not None:
            result["reported_usd"] = round((result["reported_usd"] or 0) + usage["usd"], 6)
        for key in ("calls", "tokens", "input", "output", "plan_calls"):
            result[key] += usage.get(key) or 0
        for worker in run.get("workers", []):
            result["retries"] += max(0, len(worker.get("attempts", [])) - 1)
            result["repairs"] += worker.get("repaired", 0)
            result["hits"] += worker.get("hits", 0)
        result["learned"] += len(run.get("learned", []))
        if run.get("savedExampleStatus"):
            result["learned"] += len(run.get("qualified_examples", []))
    if ids:
        rows = afs.conn.execute(
            """SELECT json_extract(payload,'$.model'),sum(coalesce(json_extract(payload,'$.calls'),1)),
               sum(json_extract(payload,'$.tokens')),sum(json_extract(payload,'$.detail.cache_read'))
               FROM events WHERE event_type='model_usage' AND agent_id IN ("""
            + ",".join("?" for _ in ids)
            + ") GROUP BY 1",
            ids,
        )
        for name, calls, tokens, cached in rows:
            if cached is not None:
                result["cached_input"] = (result["cached_input"] or 0) + cached
            result["models"][name or "Unknown"] = dict(calls=calls, tokens=tokens or 0)
    if result["accepted"] and not result["unmetered"]:
        for key in ("tokens", "calls"):
            result[key + "_per_acceptance"] = round(result[key] / result["accepted"], 2)
    return result
