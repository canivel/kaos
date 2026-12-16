"""Local, consent-bound specialist selection. Only the owner supplies commands."""

from __future__ import annotations

import ast
import time
import json
from pathlib import Path
import re

from kaos.harness import checks, specialists, evolution_policy as policy, evolution_repair as repair
from kaos.harness.workspace import scope_key
from kaos.harness import evolution_cases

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
                [str(job.get("label") or "")[:60], job.get("deliverable"), job.get("criteria")]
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
            ev.update(at=run.get("applied") or run.get("finished") or run["started"])
            yield w, passed, run["id"]


def _report(service, cwd, state):
    """Join attributed, distinct deliveries with the current owner policy."""
    rows = {}
    lessons = {}
    now = time.time()
    for w, passed, rid in records(service, cwd):
        ev = w["evaluation"]
        key = ev["key"]
        settings = policy.control(state, key)
        item = rows.setdefault(
            key,
            dict(
                id=key,
                role=w["role"],
                label=w.get("label", ""),
                title=w.get("title", w["role"]),
                model=w["model"],
                path=w["outputs"][0],
                verified=0,
                failed=0,
                last=ev["verdict"],
                latest=rid,
                evidence=[],
                retired=settings.get("retired", False),
                frozen=settings.get("frozen", False),
                active=None,
                candidate=None,
                rollback=(ev["verdict"] == "failed" and ev["at"] > settings.get("reset", 0))
                or settings.get("rollback", False),
                rule=None,
                evaluator=w.get("prediction", {}).get("evaluator"),
            ),
        )
        if "frozen" not in settings and service.afs.get_state_or(rid, HOLD + "." + key, False):
            item["frozen"] = True
        item["verified" if passed else "failed"] += 1
        sample = policy.sample(w, passed, rid, state)
        item["evidence"].append(sample)
        if passed and ev.get("lesson") and sample["at"] >= now - policy.MAX_AGE:
            lessons.setdefault(ev["lesson"], []).append((key, ev, sample))
    active = (
        {repair.signature(r): r for r, _ in checks.entries(service.bank, scope_key(cwd))}
        if rows
        else set()
    )
    for key, item in rows.items():
        settings = policy.control(state, key)
        item.update(policy.progress(item["evidence"]))
        item["recent"] = policy.window_summary(item["evidence"], item["level"])
        item["feedback"] = item["evidence"][0]["feedback"]
        item["version"] = specialists.EVOLVED
        item["confirmations"] = 0
        if not (item["frozen"] or item["retired"] or item["rollback"] or item["stale"]):
            if state["mode"] in ("review", "auto"):
                for digest, observations in lessons.items():
                    if (
                        not item["evaluator"]
                        or digest not in active
                        or not any(record[0] == key for record in observations)
                    ):
                        continue
                    # Discovery needs independent files in separate builds. Neither
                    # qualifies as a confirmation. A third build must exercise the
                    # previously frozen rule on a new original input.
                    discovery = {}
                    confirmations = []
                    seen = set()
                    cases = set()
                    for identity_, ev, sample in sorted(observations, key=lambda o: o[2]["at"]):
                        if (
                            sample["feedback"] == "reject"
                            or not sample["control"]
                            or not sample["repeat"]
                        ):
                            continue
                        if not ev.get("case") or ev["case"] in cases or ev["original"] in seen:
                            continue
                        cases.add(ev["case"])
                        seen.add(ev["original"])
                        if len(discovery) < 2:
                            if sample["run"] not in discovery.values():
                                discovery.setdefault(rows[identity_]["path"], sample["run"])
                        elif (
                            identity_ == key
                            and ev["held_out"]
                            and ev.get("predicted")
                            and ev.get("evaluator") == item["evaluator"]
                            and sample["run"] not in discovery.values()
                            and sample["at"] > settings.get("reset", 0)
                        ):
                            confirmations.append(sample["run"])
                    if not confirmations:
                        continue
                    if settings.get("active") and (
                        settings["active"] != digest
                        or settings.get("evaluator") != item["evaluator"]
                    ):
                        continue
                    rule = active[digest]
                    item["rule"] = dict(
                        title=rule.title, target=rule.target, replacement=rule.replacement
                    )
                    item["confirmations"] = len(confirmations)
                    if (
                        settings.get("active") == digest
                        and settings.get("evaluator") == item["evaluator"]
                    ):
                        item["active"] = digest
                        item["version"] = policy.version(digest)
                    elif not settings.get("active"):
                        item["candidate"] = digest
                    break
        item["status"] = policy.status(item)
    return list(rows.values())


def dashboard(service, cwd, *, public=False):
    state = policy.read(service, cwd)
    items = _report(service, cwd, state)
    for item in items:
        if item["candidate"]:
            item["candidate"] = evolution_cases.approval(state, item)
        item.pop("evaluator")
    if public:
        for item in items:
            for key in ("path", "title", "label", "model", "rule"):
                item.pop(key)
    return dict(specialists=items, policy=policy.public(state), history=state["history"])


def overview(service, cwd):
    return dashboard(service, cwd, public=True)["specialists"]


def manage(
    service,
    cwd,
    action,
    *,
    key=None,
    mode=None,
    limit=None,
    run=None,
    candidate=None,
    approved=False,
):
    if approved is not True:
        raise ValueError("Approve the local specialist change first.")
    with policy.change(service, cwd) as state:
        if action == "configure":
            if limit is None:
                limit = state["limit"] or 8
            if (
                mode not in policy.MODES
                or type(limit) is not int
                or not (int(mode != "off") <= limit <= 100)
            ):
                raise ValueError("Choose an evolution mode and a daily limit from 1 to 100.")
            state.update(configured=True, mode=mode, limit=limit)
            policy.log(state, action, version=mode)
        elif action in policy.ACTIONS:
            rows = _report(service, cwd, state)
            item = next((i for i in rows if i["id"] == key), None)
            if not item:
                raise ValueError("Choose a specialist from this project.")
            spec = state["roles"].setdefault(key, {})
            if action in ("freeze", "unfreeze"):
                spec["frozen"] = action == "freeze"
            elif action == "retire":
                spec.update(retired=True, active=None, reset=time.time())
            elif action == "restore":
                spec.update(
                    retired=False, active=None, frozen=False, rollback=False, reset=time.time()
                )
            elif action == "promote":
                if (
                    not item["candidate"]
                    or candidate != evolution_cases.approval(state, item)
                    or not evolution_cases.unchanged(service, cwd, item)
                ):
                    raise ValueError("Review the current eligible revision first.")
                spec.update(active=item["candidate"], evaluator=item["evaluator"])
            else:
                if not any(
                    row["run"] == run and row["verdict"] == "verified" for row in item["evidence"]
                ):
                    raise ValueError("Choose a verified delivery from this specialist.")
                votes = state["votes"].setdefault(key, {})
                if action == "withdraw":
                    votes.pop(run, None)
                else:
                    votes[run] = action
                    if action == "reject" and spec.get("active"):
                        spec.update(active=None, rollback=True, reset=time.time())
            policy.log(state, action, key, policy.version(spec.get("active")))
        else:
            raise ValueError("Unknown specialist action.")
    return dashboard(service, cwd)


def freeze(service, cwd, key, enabled):
    if type(enabled) is not bool:
        raise ValueError("Choose freeze or restore.")
    manage(service, cwd, "freeze" if enabled else "unfreeze", key=key, approved=True)
    return overview(service, cwd)


def select(service, cwd, assignments, verify, acceptance, mode):
    """Return a draft. Never change model, tools, commands, files or prerequisite edges."""
    from kaos.harness import agent_pool
    from kaos.harness.factory import _command

    if mode not in MODES:
        raise ValueError("Choose evaluate, review or auto.")
    if not _command(verify) or not _command(acceptance) or verify.strip() == acceptance.strip():
        raise ValueError("Choose separate verification and final acceptance tests.")
    state = policy.read(service, cwd)
    policy.allowed(state, mode)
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
        w.pop("evolution_revision", None)
        if prior and prior["retired"]:
            source = "retired"
        elif prior and prior["frozen"]:
            source = "frozen"
        elif prior and prior["rollback"]:
            source = "rollback"
        elif prior and (prior["role"] == w["role"] or (w["role"] == "component" and not _named(w))):
            w["role"] = prior["role"]
            source = "project"
        elif len(matches) == 1:
            w["role"] = matches[0]["steps"][index]["role"]
            source = "pool"
        if source in ("frozen", "rollback", "retired"):
            w["procedure"] = specialists.DIRECT
        else:
            w.update(procedure=specialists.EVOLVED, evolution=mode)
            if state["configured"]:
                w["evolution_revision"] = state["revision"]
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


def _input(ws, path, snapshot):
    try:
        return evolution_cases.structural(path, checks._source(ws, path, snapshot))
    except (OSError, ValueError, RecursionError):
        return "unknown"


_CAPACITY_ERROR = re.compile(
    r"(?im)^\s*(?:(?:OS|IO)Error:\s*\[(?:Errno (?:28|24|23|12|122)|WinError 112)\]"
    r"|(?:SystemError|Error):\s*(?:ENOSPC|EDQUOT|EMFILE|ENFILE|ENOMEM)\b"
    r"|(?:MemoryError|java\.lang\.OutOfMemoryError)(?::|\s*$))"
)


def _failure_class(output):
    """Local hints only. Never retain raw diagnostics or convert a failure to a pass."""
    from kaos.harness.factory_recovery import failure_kind

    tail = output[-2000:]
    if _CAPACITY_ERROR.search(tail):
        return "capacity"
    if re.search(r"(?m)^\s*(?:AssertionError|AssertionFailedError)\b", tail):
        return "assertion"
    return failure_kind(tail)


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
    original = _input(ws, path, before)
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
        failures = set()
        for _ in range(2):
            service._checkpoint()
            if not await regression._permit(gate, command, "Check specialist contribution"):
                raise ValueError("Project policy blocked independent evaluation.")
            result = await asyncio.to_thread(regression._run, copy, excluded, command)
            verdicts.append(result.returncode)
            if result.returncode == 1:
                failures.add(_failure_class(result.output))
            service._checkpoint()
        ev.update(without=verdicts, with_output=[0, 0])
        if "capacity" in failures:
            ev["reason"] = "runner_capacity"
        elif len(failures) > 1:
            ev["reason"] = "different_failures"
        elif verdicts == [1, 1]:
            ev["verdict"] = "verified"
            if worker.get("evolution") in ("review", "auto"):
                ev.update(repair.proof(worker, ws, before, after, run))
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
    if _failure_class(evidence.get("output", "")) == "capacity":
        w["evaluation"] = {"verdict": "inconclusive", "reason": "runner_capacity"}
        return
    path = w["outputs"][0]
    original = _input(ws, path, before)
    w["evaluation"] = dict(
        key=identity(service.config, w, run["verify"], run["acceptance"]),
        input=_fingerprint([original, path]),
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


def prepare(service, cwd, workers, verify, acceptance):
    jobs = [w for w in workers if w.get("evolution")]
    if not jobs:
        return {}
    state = policy.read(service, cwd)
    overview_ = {item["id"]: item for item in _report(service, cwd, state)}
    for w in jobs:
        if state["configured"] and w.get("evolution_revision") != state["revision"]:
            raise ValueError("Evolution settings changed. Review the plan again.")
        if w["evolution"] in ("review", "auto"):
            key = identity(service.config, w, verify, acceptance)
            active = overview_.get(key, {}).get("active")
            if active:
                w["repair"] = active
                w["repair_evaluator"] = overview_[key]["evaluator"]
    revision = policy.reserve(service, cwd, jobs, state["revision"])
    return dict(
        evolution_revision=revision,
        prior_lessons=[
            repair.signature(rule) for rule, _ in checks.entries(service.bank, scope_key(cwd))
        ],
    )


def finish(service, run):
    """Preserve review mode. Only automatic, corroborated, applied trials promote."""
    if "evolution_revision" not in run or run.get("recheck_of") or run.get("issue"):
        return
    if run["state"] not in ("applied", "failed"):
        return
    state = policy.read(service, run["cwd"], run["scope"])
    if not state["configured"] or state["revision"] != run["evolution_revision"]:
        return
    if state["mode"] not in ("review", "auto"):
        return
    with policy.change(service, run["cwd"]) as state:
        if state["revision"] != run["evolution_revision"]:
            return
        rows = {i["id"]: i for i in _report(service, run["cwd"], state)}
        for w in run["workers"]:
            ev = w.get("evaluation", {})
            key = ev.get("key")
            item = rows.get(key)
            if not item or item["latest"] != run["id"]:
                continue
            spec = state["roles"].setdefault(key, {})
            if item["last"] == "failed" and spec.get("active"):
                spec.update(active=None, rollback=True, reset=time.time())
                policy.log(state, "rollback", key, specialists.EVOLVED)
            elif (
                state["mode"] == run["mode"] == w.get("evolution") == "auto"
                and run["state"] == "applied"
                and not run.get("error")
                and ev.get("predicted")
                and item["candidate"] == ev.get("lesson")
                and item["candidate"]
                and item["confirmations"] >= 2
                and item["level"] >= 1
                and not item["failed"]
                and not any(row["feedback"] == "reject" for row in item["evidence"])
            ):
                spec.update(active=item["candidate"], evaluator=item["evaluator"])
                policy.log(state, "promote", key, policy.version(spec["active"]))
