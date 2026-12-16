"""Local Factory blueprints. Only reviewed text and dependencies travel."""

import json
import re
import sqlite3
from uuid import uuid4

from kaos.harness import factory_modules
from kaos.harness.factory import MAX_WORKERS, _dependencies
from kaos.harness.workflows import recommend


BUILTINS = factory_modules.MODULES


def _text(value, limit):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or "\0" in value:
        raise ValueError(f"Enter text between 1 and {limit} characters.")
    return value.strip()


def extract(assignments):
    """Allowlist portable fields. Never deserialize a build or copy its execution options."""
    if not isinstance(assignments, list) or not 1 <= len(assignments) <= MAX_WORKERS:
        raise ValueError("Choose one to six steps.")
    steps = []
    for job in assignments:
        if not isinstance(job, dict):
            raise ValueError("Each step needs an assignment.")
        step = dict(task=_text(job.get("task"), 3000), after=job.get("after", []))
        for field, limit in (("label", 60), ("deliverable", 300), ("criteria", 500)):
            if job.get(field) not in ("", None):
                step[field] = _text(job[field], limit)
        # Older templates can carry a fixed role. Retain the brief, never the procedure.
        if job.get("role"):
            from kaos.harness import specialists

            profile = specialists.profile(dict(
                task=step["task"], role=job["role"], outputs=job.get("outputs"),
                procedure=specialists.DIRECT,
            ))
            step.setdefault("label", _text(job["role"], 60))
            if "deliverable" not in step:
                step["deliverable"] = _text(", ".join(profile["outputs"]), 300)
        steps.append(step)
    _dependencies(steps)
    for step in steps:
        step["after"] = sorted(set(step["after"]))
    return steps


def save(db, name, assignments, terms, *, approved=False, replace=None):
    if approved is not True:
        raise ValueError("Review the pattern before saving.")
    name = _text(name, 64)
    reserved = ["Auto-detect", "General", *(v["name"] for v in BUILTINS.values())]
    if name.casefold() in {v.casefold() for v in reserved} or not name.isprintable():
        raise ValueError("Choose a different pattern name.")
    if not isinstance(terms, list) or len(terms) > 8:
        raise ValueError("Enter up to eight match phrases.")
    phrases = list(dict.fromkeys(_text(t, 60).casefold() for t in terms))
    if any(len(t) < 2 or not t.isprintable() or "," in t for t in phrases):
        raise ValueError("Use separate match phrases of at least two characters.")
    item = dict(name=name, terms=phrases, assignments=extract(assignments))
    key = uuid4().hex
    try:
        with db.conn as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS factory_patterns_v1 "
                "(id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, body TEXT NOT NULL)"
            )
            if replace is not None:
                _remove(conn, replace)
            conn.execute(
                "INSERT INTO factory_patterns_v1 VALUES (?,?,?)",
                (key, name.casefold(), json.dumps(item)),
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError("A pattern with this name already exists.") from exc
    return dict(id=key, module=factory_modules.describe(key, item), **item)


def _remove(conn, key):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key) or not _exists(conn):
        raise ValueError("Choose a saved pattern.")
    if not conn.execute("DELETE FROM factory_patterns_v1 WHERE id=?", (key,)).rowcount:
        raise ValueError("Pattern changed. Reopen Patterns.")


def delete(db, key, *, approved=False):
    if approved is not True:
        raise ValueError("Confirm deletion first.")
    with db.conn as conn:
        _remove(conn, key)
    return dict(deleted=key)


def _exists(conn):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='factory_patterns_v1'"
    ).fetchone()


def _library(db):
    yield from BUILTINS.items()
    if _exists(db.conn):
        for key, body in db.conn.execute("SELECT id,body FROM factory_patterns_v1 ORDER BY name"):
            item = json.loads(body)
            if any(step.get("role") for step in item["assignments"]):
                # An old pin approved restricted outputs. Change its digest and
                # require a fresh review before the template can match again.
                item = dict(item, terms=[], assignments=extract(item["assignments"]))
            yield key, item


def preview(db, key, goal=None):
    for identity, item in _library(db):
        if key == identity:
            steps = extract(item["assignments"])
            if goal is not None:
                for step in steps:
                    if "{{goal}}" in step["task"]:
                        template = step["task"]
                        request = _text(goal, 4000)
                        # Each worker also receives the full goal. A reference fits even
                        # when an otherwise valid template fills all 3,000 characters.
                        size = len(template) + template.count("{{goal}}") * (len(request) - 8)
                        step["task"] = template.replace(
                            "{{goal}}", request if size <= 3000 else "the goal"
                        )
            return dict(
                id=key,
                module=factory_modules.describe(key, item),
                **item,
                built_in=key in BUILTINS,
                requires_approval=True,
            ) | {"assignments": steps}
    raise ValueError("Pattern unavailable. Reopen Patterns.")


def discover(db, goal="", cwd=None, tasks=None):
    """Prefer explicit goal matches to planner text. Leave ambiguous matches to the user."""
    if not isinstance(goal, str) or (
        tasks is not None
        and (
            not isinstance(tasks, list)
            or len(tasks) > MAX_WORKERS
            or not all(isinstance(t, str) for t in tasks)
        )
    ):
        raise ValueError("Supply a goal and up to six assignments.")
    route = recommend(goal, cwd) if cwd else {}
    items, scores = [], {}
    inputs = [(2, goal.casefold()), (1, "\n".join(tasks or []).casefold())]
    for key, item in _library(db):
        items.append(
            dict(
                id=key,
                name=item["name"],
                built_in=key in BUILTINS,
                steps=len(item["assignments"]),
                module=factory_modules.describe(key, item),
            )
        )
        for priority, text in inputs:
            hits = [
                t for t in item["terms"] if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", text)
            ]
            if hits:
                scores[key] = (priority, len(hits), max(map(len, hits)))
                break
    if route.get("workflow") == "demand":
        scores.setdefault("science", (2, 1, 0))
    top = max(scores.values(), default=None)
    best = [key for key, score in scores.items() if score == top]
    pin = factory_modules.preference(db, cwd)
    modules = [
        key for key, score in scores.items() if score[0] == 2 and key in factory_modules.MODULES
    ]
    reason = None
    if pin:
        best = [pin["id"]] if pin["valid"] else []
        reason = "Pinned for this project" if best else "Review the updated project module"
    elif len(modules) > 1 and not (len(best) == 1 and best[0] not in BUILTINS):
        best = []
        reason = "Multiple workflows match. Combine steps in Advanced"
    return dict(
        pinned=pin,
        patterns=items,
        suggested=best[0] if len(best) == 1 else None,
        reason=reason
        or (
            "Choose between matches"
            if len(best) > 1
            else "Matches your goal"
            if best and scores[best[0]][0] == 2
            else "Matches your plan"
            if best
            else "General"
        ),
        project_data=route.get("project_data", False),
        requires_approval=True,
    )
