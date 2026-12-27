"""Explicit promotion of data-only checks. No conversations or examples cross scopes."""

import hashlib
import secrets
from pathlib import Path

from kaos import Kaos
from kaos.harness import checks, shared
from kaos.harness.factory import Factory
from kaos.harness.runner_sync import verify_local
from kaos.harness.slack_admin import audit, require
from kaos.harness.workspace import scope_key

COMMANDS = {"rules", "offer", "catalog", "inspect-check", "adopt", "withdraw"}


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def active(hub, scope, spec):
    root = Path(spec["root"])
    if root.resolve(strict=True) != root:
        raise PermissionError
    with Kaos(str(hub.engine.path(scope))) as db:
        for rule, _ in checks.entries(Factory(db, None).bank, scope_key(root)):
            text = checks.canonical(rule)
            try:
                shared._check_text(text)
            except ValueError:
                continue
            if (
                isinstance(rule, (checks.Rule, checks.Literal, checks.Setting))
                and len(text) <= 1400
            ):
                yield fingerprint(text), text


def install(hub, scope, spec, text):
    rule = checks.decode(shared._check_text(text))
    sample = spec.get("proofs", {}).get(fingerprint(text))
    verify_local(rule, sample)
    root = Path(spec["root"])
    if root.resolve(strict=True) != root:
        raise PermissionError
    key = scope_key(root)
    with Kaos(str(hub.engine.path(scope))) as db:
        bank = Factory(db, None).bank
        with db.conn:
            db.conn.execute("BEGIN IMMEDIATE")
            existing = list(checks.entries(bank, key, None))
            if any(checks.canonical(r) == text for r, _ in existing):
                raise ValueError("Existing or retired rule. Review it locally.")
            if checks.ConflictIndex([(r, i) for r, i in existing if i["status"] == "active"]).find(
                rule
            ):
                raise ValueError("Resolve the local conflict first.")
            added = bank.apply(
                key, dict(operation="ADD", layer="record", kind="check", text=text), _commit=False
            )
            if not added.accepted:
                raise ValueError("Conflicting check.")


def command(hub, user, scope, spec, cmd, arg):
    from kaos.harness.slack_host import DENIED

    private = scope.startswith("personal:")
    reviewer = user in spec.get("reviewers", [])
    if not spec.get("sharing") or not spec.get("root"):
        return DENIED
    if cmd == "rules":
        return (
            "\n".join(f"{key} · {text}" for key, text in active(hub, scope, spec))[:2150]
            or "No eligible checks."
        )
    with hub.db() as db:
        require(db, user)
        if cmd == "offer":
            key, _, target = arg.partition(" ")
            if private:
                project = hub.cfg.get("projects", {}).get(target, {})
                if (
                    user not in project.get("members", [])
                    or not project.get("sharing")
                    or project.get("roles", {}).get(user) == "viewer"
                ):
                    return DENIED
                dest = "project:" + target
            elif reviewer and target == "organization" and hub.cfg.get("curators"):
                dest = "organization"
            else:
                return DENIED
            text = dict(active(hub, scope, spec)).get(key)
            if not text:
                return DENIED
            cid = secrets.token_hex(8)
            db.execute(
                "INSERT INTO catalog VALUES(?,?,?,?,?,?,?,?,NULL)",
                (
                    cid,
                    hub.catalog_version,
                    user,
                    scope,
                    dest,
                    hub.pack(cid, text),
                    hub.now() + 86400,
                    "pending",
                ),
            )
            audit(db, hub.now(), "check_offered", user, cid)
            return "Offered " + cid + ". Independent review required."
        if cmd == "withdraw":
            if not db.execute(
                "UPDATE catalog SET state='withdrawn',body=NULL WHERE id=? AND policy=? AND author=? AND source=?",
                (arg, hub.catalog_version, user, scope),
            ).rowcount:
                return DENIED
            audit(db, hub.now(), "check_withdrawn", user, arg)
            return "Offer withdrawn. Existing project copies remain local."
        if private or not reviewer:
            return DENIED
        rows = db.execute(
            """SELECT * FROM catalog WHERE policy=? AND body IS NOT NULL AND
           ((state='pending' AND expiry>? AND author<>? AND (destination=? OR (destination='organization' AND source=? AND ?)))
           OR (state='approved' AND destination='organization' AND source<>?)) ORDER BY expiry DESC""",
            (
                hub.catalog_version,
                hub.now(),
                user,
                scope,
                scope,
                user in hub.cfg.get("curators", []),
                scope,
            ),
        ).fetchall()
        if cmd == "catalog":
            return (
                "\n".join(
                    r["id"]
                    + " · "
                    + (
                        "Organization library"
                        if r["state"] == "approved"
                        else "Organization proposal"
                        if r["destination"] == "organization"
                        else "Project proposal"
                    )
                    for r in rows[:30]
                )
                or "No offers."
            )
        row = next((r for r in rows if r["id"] == arg), None)
        if not row:
            return DENIED
        require(db, row["author"])
        if row["approved_by"]:
            require(db, row["approved_by"])
        text = hub.unpack(arg, row["body"])
        src = row["source"]
        _, name = src.split(":", 1)
        src_spec = hub.cfg["personal" if src.startswith("personal:") else "projects"][name]
        if dict(active(hub, src, src_spec)).get(fingerprint(text)) != text:
            return "The source check was retired or changed."
        label = arg + ":" + scope
        publish = row["destination"] == "organization" and row["state"] == "pending"
        if cmd == "inspect-check":
            db.execute(
                "INSERT OR REPLACE INTO check_reads VALUES(?,?,?,?)",
                (label, user, fingerprint(text), hub.now() + 600),
            )
            return f"{text}\n{fingerprint(text)}\nUse adopt {arg} to " + (
                "publish to opted-in project reviewers."
                if publish
                else "validate and install in this project."
            )
        if (
            cmd != "adopt"
            or not db.execute(
                "DELETE FROM check_reads WHERE label=? AND uid=? AND digest=? AND expiry>?",
                (label, user, fingerprint(text), hub.now()),
            ).rowcount
        ):
            return "Use inspect-check ID before adopting."
        try:
            if publish:
                verify_local(checks.decode(text), spec.get("proofs", {}).get(fingerprint(text)))
                db.execute(
                    "UPDATE catalog SET state='approved',approved_by=? WHERE id=?", (user, arg)
                )
            else:
                install(hub, scope, spec, text)
                if row["state"] == "pending":
                    db.execute("UPDATE catalog SET state='installed',body=NULL WHERE id=?", (arg,))
        except ValueError:
            return "No change. Check local proof, conflicts and retired decisions."
        audit(db, hub.now(), "check_published" if publish else "check_installed", user, arg)
        return (
            "Approved for the organization catalog."
            if publish
            else "Verified and installed in this project."
        )
