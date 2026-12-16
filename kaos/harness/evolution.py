"""Local, consent-bound specialist selection. Only the owner supplies commands."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re

from kaos.harness import checks, specialists
from kaos.harness.workspace import scope_key

MODES = ("evaluate", "review", "auto")
HINTS = {
    "evaluation": r"evaluate|evaluation|metric|score|backtest|evaluate_model|mae|rmse",
    "serving": r"serve|serving|endpoint|inference|handler|route|api",
    "model": r"model|predict|forecast|train|classifier|regression|baseline",
    "data": r"features|rows|ingest|dataset|schema|clean|preprocess|normalize|etl",
}
HOLD = "factory.specialist.hold.v1"


def _named(job):
    return bool(job.get("label") or job.get("deliverable") or job.get("criteria"))


def _role(job):
    # User-defined stages keep their own identity. Historical science hints
    # apply only to plain file assignments without a named responsibility.
    if _named(job):
        return "component"
    stem = Path(job["outputs"][0]).stem.lower().replace("_", " ")
    for text in (stem, job["task"].lower().replace("_", " ")):
        found = [r for r, pattern in HINTS.items() if re.search(r"\b(?:" + pattern + r")\b", text)]
        if len(found) == 1:
            return found[0]
    return "component"


def _history(db, cwd):
    from kaos.harness.factory import KEY

    root = str(Path(cwd).resolve())
    rows = db.conn.execute(
        """SELECT value FROM state WHERE key=? AND json_extract(value,'$.cwd')=?
           AND json_extract(value,'$.scope')=? AND json_extract(value,'$.state') IN ('applied','failed')
           AND EXISTS (SELECT 1 FROM json_each(state.value,'$.workers') w WHERE json_extract(w.value,'$.evolution') IS NOT NULL)
           ORDER BY updated_at DESC, agent_id DESC LIMIT 200""",
        (KEY, root, scope_key(root)),
    )
    for row in rows:
        run = json.loads(row[0])
        if not run.get("recheck_of") and run.get("mode") != "off" and not run.get("issue"):
            yield run


def identity(config, job, verify, acceptance):
    from kaos.harness.factory import _fingerprint

    name = job["model"]
    return _fingerprint(
        [
            job["outputs"],
            job.get("after", []),
            name,
            (config.get("models") or {}).get(name),
            verify.strip(),
            (job.get("acceptance") or acceptance).strip(),
            acceptance.strip(),
            specialists.EVOLVED,
            *(
                [job.get("label") or "", job.get("deliverable"), job.get("criteria")]
                if _named(job)
                else []
            ),
        ]
    )


def records(service, cwd):
    """One outcome per distinct input artifact and evaluator. A recheck never adds evidence."""
    seen = set()
    for run in _history(service.afs, cwd):
        for w in run["workers"]:
            ev = w.get("evaluation", {})
            if (
                not ev.get("key")
                or not ev.get("input")
                or ev.get("verdict") not in ("verified", "failed")
            ):
                continue
            passed = ev["verdict"] == "verified"
            if passed and (run["state"] != "applied" or run.get("error")):
                continue
            key = ev["key"], ev["input"]
            if key in seen:
                continue
            seen.add(key)
            yield w, passed, run["id"]


def overview(service, cwd):
    rows = {}
    for w, passed, rid in records(service, cwd):
        key = w["evaluation"]["key"]
        item = rows.setdefault(
            key,
            dict(
                id=key,
                role=w["role"],
                version=w["procedure"],
                verified=0,
                failed=0,
                last="verified" if passed else "failed",
                latest=rid,
                frozen=False,
            ),
        )
        item["verified" if passed else "failed"] += 1
        if service.afs.get_state_or(rid, HOLD + "." + key, False):
            item["frozen"] = True
    return list(rows.values())


def freeze(service, cwd, key, enabled):
    if type(enabled) is not bool:
        raise ValueError("Choose freeze or restore.")
    items = [rid for w, _, rid in records(service, cwd) if w["evaluation"]["key"] == key]
    if not items:
        raise ValueError("Choose a specialist from this project.")
    for rid in items:
        service.afs.set_state(rid, HOLD + "." + key, enabled)
    return overview(service, cwd)


def select(service, cwd, assignments, verify, acceptance, mode):
    """Return a draft. Never change model, tools, commands, files or prerequisite edges."""
    from kaos.harness import agent_pool
    from kaos.harness.factory import _command

    if mode not in MODES:
        raise ValueError("Choose evaluate, review or auto.")
    if not _command(verify) or not _command(acceptance) or verify.strip() == acceptance.strip():
        raise ValueError("Choose separate verification and final acceptance tests.")
    jobs = agent_pool.compile_team(assignments)
    if any(not isinstance(w.get("model"), str) or not w["model"].strip() for w in jobs):
        raise ValueError("Choose a model for each assignment.")
    for w in jobs:
        if w.get("auto_route"):
            raise ValueError("Select one model per specialist. Turn off model routing first.")
        w["after"] = sorted(set(w["after"]))
        w["role"] = _role(w)
    pool = agent_pool.teams(service.afs, cwd, project=False)["pool"]
    matches = [
        t
        for t in pool
        if len(t["steps"]) == len(jobs)
        and all(
            s["type"] == Path(j["outputs"][0]).suffix
            and s["after"] == j["after"]
            and (s["role"] == j["role"] or (j["role"] == "component" and not _named(j)))
            for s, j in zip(t["steps"], jobs)
        )
    ]
    evidence = {x["id"]: x for x in overview(service, cwd)}
    decisions = []
    for index, w in enumerate(jobs):
        key = identity(service.config, w, verify, acceptance)
        prior = evidence.get(key)
        source = "new"
        if prior and prior["frozen"]:
            source = "frozen"
        elif prior and prior["last"] == "failed":
            source = "rollback"
        elif prior and (prior["role"] == w["role"] or (w["role"] == "component" and not _named(w))):
            w["role"] = prior["role"]
            source = "project"
        elif len(matches) == 1:
            w["role"] = matches[0]["steps"][index]["role"]
            source = "pool"
        if source in ("frozen", "rollback"):
            w["procedure"] = specialists.DIRECT
        else:
            w.update(procedure=specialists.EVOLVED, evolution=mode)
        decisions.append(
            dict(
                source=source,
                role=w["role"],
                procedure=w["procedure"],
                evidence=prior,
                team=matches[0]["id"] if source == "pool" else None,
            )
        )
    specialists.contracts(jobs)
    return dict(assignments=jobs, selection=decisions, requires_approval=True)


def validate(service, cwd, assignments, verify, acceptance):
    """Revalidate saved drafts, including when a scheduled run becomes due."""
    evolving = [w for w in assignments if w.get("evolution")]
    if not evolving:
        return
    expected = select(service, cwd, assignments, verify, acceptance, evolving[0]["evolution"])
    if specialists.seal(expected["assignments"]) != specialists.seal(assignments):
        raise ValueError(
            "Specialist selection changed. Select specialists and approve the new draft."
        )


def conflicts(session, path, code):
    """Evaluate only active declarative checks before the proposed code executes."""
    if not session.learning or session.check_mode == "off":
        return []
    issues = []
    for rule, _ in checks.entries(session.bank, session.scope):
        if not isinstance(rule, (checks.Rule, checks.Literal)) or not rule.applies(path):
            continue
        if isinstance(rule, checks.Rule) and not path.endswith(".py"):
            continue
        try:
            body = ast.parse(code) if isinstance(rule, checks.Rule) else code
            if any(rule.violations(body)):
                issues.append(rule.title)
        except (SyntaxError, ValueError, RecursionError):
            return ["Invalid Python syntax"]
    return issues[:3]


async def evaluate(service, run, gate, before, after, worker):
    """Replay a withheld owner test with and without exactly this worker's change."""
    from kaos.harness.factory import _fingerprint

    if not worker.get("evolution") or run.get("recheck_of") or run.get("issue"):
        return
    command = worker["acceptance"] or run["acceptance"]
    attempt = worker["attempts"][-1]
    if (
        attempt.get("mixed")
        or attempt.get("served", worker["current"]) != worker["model"]
        or len(worker["attempts"]) != 1
    ):
        worker["evaluation"] = {"verdict": "unattributed"}
        return
    path = worker["outputs"][0]
    ws = gate.workspace
    raw = ws._shadow("rev-parse", before + ":" + path, check=False)
    original = raw.stdout.strip() if not raw.returncode else "absent"
    ev = dict(
        key=identity(service.config, worker, run["verify"], run["acceptance"]),
        input=_fingerprint([original, path]),
        verdict="inconclusive",
    )
    worker["evaluation"] = ev
    # The first passing run is the ordinary independent gate on the combined tree.
    confirm = await service._accept(gate, after, command)
    if not confirm["passed"]:
        raise ValueError("Independent acceptance was unstable. No specialist credit.")
    # Snapshot a copy of the combined tree, then revert just the selected file.
    from kaos.harness.factory import _copy

    with _copy(ws, after, []) as (copy, _):
        reverse = ws._shadow("diff", "--binary", after, before, "--", ":(literal)" + path).stdout
        if not reverse:
            return
        copy.apply_patch(reverse)
        excluded = copy.snapshot("without specialist output")
        from kaos.harness import regression
        import asyncio

        verdicts = []
        for _ in range(2):
            service._checkpoint()
            if not await regression._permit(gate, command, "Check specialist contribution"):
                raise ValueError("Project policy blocked independent evaluation.")
            result = await asyncio.to_thread(regression._run, copy, excluded, command)
            verdicts.append(result.returncode)
            service._checkpoint()
        ev.update(without=verdicts, with_output=[0, 0])
        if verdicts == [1, 1]:
            ev["verdict"] = "verified"
    worker["notes"].append("Independent evaluation · " + ev["verdict"])


def failed(service, run, number, evidence, ws, before):
    """A failed team gate alone cannot identify a responsible worker."""
    from kaos.harness.factory import _fingerprint

    if evidence["exit"] != 1 or run.get("recheck_of") or (not number and len(run["workers"]) != 1):
        return
    w = run["workers"][(number or 1) - 1]
    if not w.get("evolution") or len(w["attempts"]) != 1:
        return
    attempt = w["attempts"][-1]
    if attempt.get("mixed") or attempt.get("served", w["current"]) != w["model"]:
        return
    path = w["outputs"][0]
    raw = ws._shadow("rev-parse", before + ":" + path, check=False)
    w["evaluation"] = dict(
        key=identity(service.config, w, run["verify"], run["acceptance"]),
        input=_fingerprint([raw.stdout.strip() if not raw.returncode else "absent", path]),
        verdict="failed",
    )


def qualified(run, path):
    return any(
        w.get("evolution") == "auto"
        and w.get("files") == [path]
        and w.get("evaluation", {}).get("verdict") == "verified"
        for w in run.get("workers", [])
    )


def activate(service, run, path, earlier, earlier_file, rule):
    """Require independently useful substitutions in two applied files under both opt-ins."""
    from kaos.harness.factory import KEY

    if run["mode"] != "auto" or not qualified(run, path):
        return False
    prev = service.afs.get_state_or(earlier, KEY, {})
    if (
        prev.get("state") != "applied"
        or prev.get("mode") != "auto"
        or prev.get("error")
        or prev.get("cwd") != run["cwd"]
        or prev.get("scope") != run["scope"]
    ):
        return False
    if checks.conflicts(service.bank, run["scope"], rule):
        return False
    from kaos.harness import regression

    return any(
        regression.digest(old.encode()) == earlier_file and qualified(prev, old)
        for old in prev.get("files", [])
        if old != path
    )
