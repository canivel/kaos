"""A narrowly scoped specialist revision, exercised on held-out contributions.

The rule is frozen before the build. A later accepted one-site correction
can count as confirmation only if it is exactly reproducible, removing it
fails twice, and keeping it passes twice. Never infer a rule from a prompt.
"""

from __future__ import annotations

import ast

from kaos.harness import call_sites, checks, regression, repeated, evolution_cases


def signature(rule):
    return regression.digest(checks.canonical(rule).encode())


def _python_site(rule, text, result):
    """Locate a known, qualified API in a nested expression without inferring new rules."""
    if (
        not call_sites.valid(rule.target + "(")
        or not call_sites.valid(rule.replacement + "(")
        or text.count(rule.target) != 1
        or rule.replacement in text
        or rule.target in result
    ):
        return False
    try:
        original, edited = ast.parse(text), ast.parse(result)
    except (ValueError, SyntaxError, RecursionError):
        return False
    preferred = checks.Rule(rule.directory, "call", rule.replacement)
    old = list(rule.violations(original))
    if (
        len(old) != 1
        or any(preferred.violations(original))
        or any(rule.violations(edited))
        or list(preferred.violations(edited)) != old
    ):
        return False
    # Reject alias resolution, strings, comments and a suffix of a longer name.
    return any(
        isinstance(n, ast.Call)
        and n.lineno == old[0]
        and ast.get_source_segment(text, n.func) == rule.target
        for n in ast.walk(original)
    )


def rewrite(rule, path, text):
    """Only the exact call site the existing project rule describes."""
    if (
        not isinstance(rule, (checks.Rule, checks.Literal))
        or rule.kind not in ("call", "qualified")
        or not rule.replacement
        or not rule.applies(path)
        or not text
        or len(text) > 12000
    ):
        return None
    suffix = "(" if rule.kind == "call" else ""
    old, new = rule.target + suffix, rule.replacement + suffix
    if text.count(old) != 1 or new in text:
        return None
    # Non-Python checks use lexers, not parsers. Only propose a single
    # balanced site. A multiline or ambiguous expression stays for review.
    if rule.kind == "qualified":
        line = next(s for s in text.splitlines() if old in s)
        suffix = line.split(old, 1)[1]
        depth = 1
        for ch in suffix:
            if ch == "(":
                depth += 1
            if ch == ")":
                depth -= 1
            if depth < 0:
                return None
        if depth != 0:
            return None
    result = text.replace(old, new)
    if rule.kind == "call" and path.endswith(".py"):
        return result if _python_site(rule, text, result) else None
    # This also rejects comments, strings, aliases, ambiguous edits and invalid syntax.
    return result if repeated.replacement(path, text, result) == rule else None


def proof(worker, ws, before, after, run):
    path = worker["outputs"][0]
    old, new = checks._source(ws, path, before), checks._source(ws, path, after)
    rule = repeated.replacement(path, old, new)
    if not rule or rewrite(rule, path, old) != new or rewrite(rule, path, new) is not None:
        return {}
    key = signature(rule)
    return dict(
        lesson=key,
        held_out=key in run.get("prior_lessons", []),
        original=evolution_cases.structural(path, old),
        **evolution_cases.verify(worker, run, ws, after, key, new),
    )


def proposal(session, path, text):
    """Never use inactive, foreign or ambiguous rules. Approval covers the final content."""
    digest = getattr(session, "specialist_repair", None)
    if not digest or not session.learning or session.check_mode == "off":
        return text
    from kaos.harness import evolution, evolution_policy

    evolution_policy.guard(session.factory, session.run)
    for rule, _ in checks.entries(session.bank, session.scope):
        if signature(rule) != digest:
            continue
        corrected = rewrite(rule, path, text)
        if corrected and not evolution.conflicts(session, path, corrected):
            session._check_event(note="Applied a verified call substitution to this draft.")
            return corrected
    return text
