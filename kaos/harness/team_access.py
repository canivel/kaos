"""Host-owned project grants, daily call reservations and curated application prompts."""

from copy import deepcopy
import re

ROLES = {"viewer", "builder", "reviewer"}


def resolve(config):
    """Organization defaults only apply within explicit project memberships."""
    cfg = deepcopy(config)
    for owner in [cfg, *cfg.get("projects", {}).values()]:
        roles = owner.get("roles", {})
        if not isinstance(roles, dict) or any(
            uid not in owner["members"] or role not in ROLES for uid, role in roles.items()
        ):
            raise ValueError("Assign a role only to an existing member.")
        cap = owner.get("pool", None)
        if "pool" in owner and (type(cap) is not int or not 1 <= cap <= 10000000):
            raise ValueError("Set a positive shared daily model call pool.")
        apps = owner.get("apps", {})
        if (
            not isinstance(apps, dict)
            or len(apps) > 50
            or any(
                not re.fullmatch("[a-z][a-z0-9_-]{0,39}", key)
                or not isinstance(value, str)
                or not 1 <= len(value) <= 640
                or value.count("{{request}}") != 1
                or not value.isprintable()
                for key, value in apps.items()
            )
        ):
            raise ValueError("Name each app and include {{request}} once in its brief.")
    for spec in cfg.get("projects", {}).values():
        members = spec["members"]
        reviewers = spec.get("reviewers", [])
        if not isinstance(reviewers, list) or not set(reviewers) <= set(members):
            raise ValueError("Assign reviewers from this project's members.")
        roles = {
            u: spec.get("roles", {}).get(
                u, "reviewer" if u in reviewers else cfg.get("roles", {}).get(u, "builder")
            )
            for u in members
        }
        if "roles" in cfg or "roles" in spec:
            spec["roles"] = roles
            spec["reviewers"] = [u for u in members if roles[u] == "reviewer"]
    return cfg


def pools(cfg, scope):
    for name, spec in (
        ("workspace", cfg),
        (scope, cfg.get("projects", {}).get(scope.removeprefix("project:"), {})),
    ):
        if "pool" in spec:
            yield name, spec["pool"]


def charge(db, cfg, scope, day, amount, error):
    for key, limit in pools(cfg, scope):
        db.execute(
            """INSERT INTO pool_meter VALUES (?,?,?) ON CONFLICT(pool)
          DO UPDATE SET used=CASE WHEN day=excluded.day THEN used+excluded.used ELSE excluded.used END,
          day=excluded.day""",
            (key, day, amount),
        )
        if db.execute("SELECT used FROM pool_meter WHERE pool=?", (key,)).fetchone()[0] > limit:
            raise error("Shared daily call pool exhausted.")


def usage(hub, uid, scope):
    day = hub.now() // 86400
    with hub.db() as db:
        row = db.execute("SELECT used FROM meter WHERE uid=? AND day=?", (uid, day)).fetchone()
        lines = [
            f"Your allowance · {row[0] if row else 0}/{hub.cfg.get('daily', 30)} calls reserved"
        ]
        for key, limit in pools(hub.cfg, scope):
            item = db.execute(
                "SELECT used FROM pool_meter WHERE pool=? AND day=?", (key, day)
            ).fetchone()
            lines.append(f"{key} · {item[0] if item else 0}/{limit} calls reserved")
        return "\n".join(lines) + "\nResets at midnight UTC. Builds reserve their full call limit."
