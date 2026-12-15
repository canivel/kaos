"""Project teams come from verified Factory history. Share only the typed graph locally."""

import hashlib
import json
from pathlib import Path

from kaos.harness import specialists
from kaos.harness.component import SOURCE
from kaos.harness.factory import KEY, _dependencies
from kaos.harness.plan_checks import single_target
from kaos.harness.workspace import scope_key

SHARE = "factory.portable.v1"


def compile_team(assignments, graph=None):
    """Specialize a reviewed plan without asking another model to classify it."""
    if not isinstance(assignments, list) or not 1 <= len(assignments) <= 4:
        raise ValueError("Choose one to four assignments.")
    if graph is not None and len(graph) != len(assignments):
        raise ValueError(f"This team needs {len(graph)} assignments.")
    jobs = []
    for i, a in enumerate(assignments):
        if not isinstance(a, dict) or not isinstance(a.get("task"), str):
            raise ValueError("Enter the assignments first.")
        target = single_target(a["task"])
        # The read-only planner appends its explicit list of files to the brief.
        _, marker, files = a["task"].rpartition("\nFiles: ")
        if marker:
            if "," in files or (target and target != files):
                raise ValueError(f"Assignment {i + 1} must specify one consistent output.")
            target = files
        if not target or Path(target).suffix not in SOURCE:
            raise ValueError(
                f"Start assignment {i + 1} with “Edit only src/file.py.” using your source path."
            )
        role = "component"
        after = a.get("after", [])
        if graph is not None:
            step = graph[i]
            if Path(target).suffix != step["type"]:
                raise ValueError(f"Assignment {i + 1} requires a {step['type']} file.")
            role, after = step["role"], step["after"]
        job = dict(a, role=role, procedure=specialists.DIRECT, outputs=[target], after=after)
        job.pop("evolution", None)
        jobs.append(job)
    specialists.contracts(jobs)
    _dependencies(jobs)
    return jobs


def _graph(run):
    workers = run.get("workers", [])
    if (
        run.get("state") not in ("review", "applied")
        or not run.get("acceptance")
        or not run.get("gates")
        or not all(g["passed"] for g in run["gates"])
        or not 1 <= len(workers) <= 4
    ):
        return None
    steps = []
    for w in workers:
        if (
            w.get("procedure") not in (specialists.DIRECT, specialists.EVOLVED)
            or len(w["outputs"]) != 1
            or w.get("files") != w["outputs"]
            or not w.get("artifacts", {}).get("digest")
            or w.get("role") not in (*specialists.ROLES, "component")
        ):
            return None
        suffix = Path(w["outputs"][0]).suffix
        if suffix not in SOURCE:
            return None
        steps.append(dict(role=w["role"], type=suffix, after=w["after"], procedure=w["procedure"]))
    return steps


def share(db, cwd, rid, enabled):
    run = db.get_state_or(rid, KEY, {})
    if (
        type(enabled) is not bool
        or run.get("scope") != scope_key(cwd)
        or run.get("cwd") != str(Path(cwd).resolve())
        or (enabled and not _graph(run))
    ):
        raise ValueError("Choose a verified team in this folder.")
    db.set_state(rid, SHARE, enabled)
    return {"shared": enabled}


def teams(db, cwd, *, project=True):
    """Expose no origin, task, path, model, command or approval in another folder."""
    local = []
    pool = {}
    scope = scope_key(cwd)
    root = str(Path(cwd).resolve())
    rows = db.conn.execute(
        """SELECT r.value,s.value FROM state r LEFT JOIN state s
        ON s.agent_id=r.agent_id AND s.key=?
        WHERE r.key=? AND (s.value='true' OR
          (json_extract(r.value,'$.scope')=? AND json_extract(r.value,'$.cwd')=?))
        AND json_extract(r.value,'$.state') IN ('review','applied')
        ORDER BY r.updated_at DESC""",
        (SHARE, KEY, scope, root),
    )
    for row, flag in rows:
        run = json.loads(row)
        graph = _graph(run)
        if not graph:
            continue
        if flag == "true":
            key = hashlib.sha256(json.dumps(graph, sort_keys=True).encode()).hexdigest()[:16]
            pool[key] = dict(id=key, steps=graph)
        if project and run["scope"] == scope and run["cwd"] == root:
            jobs = [
                {
                    k: w[k]
                    for k in ("task", "outputs", "role", "procedure", "after", "evolution")
                    if k in w
                }
                for w in run["workers"]
            ]
            local.append(dict(id=run["id"], assignments=jobs, shared=flag == "true"))
    return dict(project=local, pool=list(pool.values()))


def draft(db, cwd, assignments, team=None):
    if team is None:
        return compile_team(assignments)
    for item in teams(db, cwd, project=False)["pool"]:
        if item["id"] == team:
            return compile_team(assignments, item["steps"])
    raise ValueError("This team is no longer in the local pool.")
