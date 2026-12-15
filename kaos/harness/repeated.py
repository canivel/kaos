"""Propose API migrations observed in separate, accepted Factory changes."""

import ast
from dataclasses import asdict
import json
from pathlib import PurePosixPath
import re

from kaos.harness import call_sites, checks, regression

# Match one qualified call. Never infer a rule from arbitrary string literals,
# arguments, comments, test data, or an entire source line.
_CALL = re.compile(
    r"(?P<prefix>\s*(?:(?:return|await|throw|yield)\s+)*(?:(?:(?:let|const|var|val|final)\s+)?[a-zA-Z_]\w*\s*=\s*)?(?:await\s+)?)(?P<name>[a-zA-Z_]\w{0,31}(?:\.[a-zA-Z_]\w{0,31}){1,3}\()(?P<rest>.*)"
)
_SUFFIXES = call_sites.SUFFIXES | {".py"}
_EVENT = "factory.call_substitution"


def replacement(path, before, after):
    file = PurePosixPath(path)
    if file.suffix not in _SUFFIXES or not before or not after:
        return None
    a, b = before.splitlines(), after.splitlines()
    if len(a) != len(b):
        return None
    changes = [(x, y) for x, y in zip(a, b) if x != y]
    if len(changes) != 1:
        return None
    x, y = (_CALL.fullmatch(s) for s in changes[0])
    if not x or not y or x["prefix"] != y["prefix"] or x["rest"] != y["rest"]:
        return None
    old, new = x["name"], y["name"]
    if old == new or old in after or before.count(old) != 1 or new in before:
        return None
    line = next(i for i, (left, right) in enumerate(zip(a, b), 1) if left != right)
    if file.suffix == ".py":
        # Require an actual call on the edited line. A docstring can contain
        # identical-looking examples, and a surviving alias still calls the old API.
        try:
            original, edited = ast.parse(before), ast.parse(after)
        except (SyntaxError, ValueError, RecursionError):
            return None
        rule = checks.Rule(str(file.parent), "call", old[:-1], replacement=new[:-1])
        preferred = checks.Rule(rule.directory, "call", rule.replacement)
        if (
            list(rule.violations(original)) != [line]
            or any(rule.violations(edited))
            or line not in preferred.violations(edited)
        ):
            return None
        return rule
    original_sites = call_sites.sites(before, file.suffix)
    edited_sites = call_sites.sites(after, file.suffix)
    if (
        original_sites.get(old) != [line]
        or old in edited_sites
        or line not in edited_sites.get(new, [])
    ):
        return None
    return checks.Literal("qualified", str(file.parent), file.suffix, old, new)


def _accepted(run):
    # A single worker's test also covers the whole patch when it passed again
    # on the combined tree. A failed attempt or a partial plan cannot qualify.
    if run.get("acceptance"):
        number = 0
    else:
        workers = run.get("workers", [])
        if len(workers) != 1:
            return False
        worker = workers[0]
        attempts = worker.get("attempts", [])
        if (
            not worker.get("acceptance")
            or not attempts
            or not attempts[-1].get("passed")
            or not attempts[-1].get("acceptance", {}).get("passed")
            or set(worker["files"]) != set(run["files"])
        ):
            return False
        number = worker["number"]
    return any(g["worker"] == number and g["passed"] for g in run["gates"])


def observe(service, run, workspace, before, after):
    from kaos.harness.factory import TEST

    if run["mode"] == "off" or run["state"] != "applied" or run["exit"] != 0 or not _accepted(run):
        return []
    scope = workspace.scope
    command = regression.digest(run["verify"].encode())
    saved = []
    for path in run["files"]:
        if any(
            w.get("evolution") == "evaluate" and path in w.get("files", []) for w in run["workers"]
        ):
            continue
        if TEST.search(path) or PurePosixPath(path).suffix not in _SUFFIXES:
            continue
        try:
            old = checks._source(workspace, path, before)
            new = checks._source(workspace, path, after)
            rule = replacement(path, old, new)
        except (ValueError, OSError):
            continue
        if not rule:
            continue
        signature = regression.digest((checks.canonical(rule) + command).encode())
        db = service.afs.conn
        previous = db.execute(
            """SELECT e.agent_id,e.event_id,json_extract(e.payload,'$.file') FROM events e
            JOIN harness_sessions s ON s.session_id=e.agent_id
            WHERE s.scope=? AND e.event_type=? AND e.agent_id<>?
            AND json_extract(e.payload,'$.signature')=? AND json_extract(e.payload,'$.file')<>?
            ORDER BY e.event_id DESC LIMIT 1""",
            (scope, _EVENT, run["id"], signature, regression.digest(path.encode())),
        ).fetchone()
        current = service.afs.events.log(
            run["id"], _EVENT, dict(signature=signature, file=regression.digest(path.encode()))
        )
        db.commit()
        if previous is None or any(
            other == rule for other, _ in checks.entries(service.bank, scope, None)
        ):
            continue
        proof = service.afs.events.log(
            run["id"],
            "check_proof",
            dict(
                snapshot=before,
                corrected=after,
                rule=asdict(rule),
                path=path,
                line=min(rule.violations(ast.parse(old) if isinstance(rule, checks.Rule) else old)),
                earlier_build=previous[0],
            ),
        )
        db.commit()
        from kaos.harness.evolution import activate

        automatic = activate(service, run, path, previous[0], previous[2], rule)
        result = service.bank.apply(
            scope,
            dict(
                operation="ADD",
                layer="record",
                kind="check",
                text=json.dumps(asdict(rule), sort_keys=True),
                subject=path,
                status="active" if automatic else "pending",
                observations=[previous[0], run["id"]],
                source_events=[current, proof],
            ),
            run["id"],
        )
        if result.accepted:
            saved.append(checks.describe(rule, service.bank.get(result.entry_id)))
    return saved
