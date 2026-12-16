"""Suggest review cases from the brief alone. Never infer executable commands."""

from __future__ import annotations

import re

# These are independent hints, not a project classifier. The caller can edit,
# discard or replace each one, or provide a contract in any language.
_SIGNALS = (
    (
        "lower",
        r"at least|no less than|minimum|lower bound|floor of",
        "Check below, at and above the minimum. Include zero and a small positive value when valid.",
    ),
    (
        "upper",
        r"at most|no more than|maximum|upper bound|cap(?:ped)? (?:at|the)|up to",
        "Check below, at and above the limit. Distinguish rejection from clipping.",
    ),
    (
        "order",
        r"out of order|arbitrary order|unordered|latest|earliest|chronological|ties?",
        "Shuffle the same records and include a tie. Verify which record wins.",
    ),
    (
        "repeat",
        r"duplicates?|dedup\w*|idempoten\w*|retries|retry|exactly once|replay",
        "Repeat the same operation after a different one. Check the result and side effects.",
    ),
    (
        "interval",
        r"inclusive|exclusive|expiry|expires?|deadline|cutoff|time window",
        "Compare events just before, exactly at and just after the cutoff.",
    ),
    (
        "empty",
        r"empty|missing|nullable|null|optional",
        "Compare missing, empty and valid non-empty inputs separately.",
    ),
    (
        "scope",
        r"tenants?|workspaces?|organizations?|organisations?",
        "Repeat with two distinct owners using the same local identifier. Check isolation.",
    ),
)
_RULES = tuple(
    (key, re.compile(r"\b(?:" + pattern + r")\b", re.I), text) for key, pattern, text in _SIGNALS
)


def suggestions(goal, task="", *, limit=3):
    """Use a finite vocabulary so that a report never echoes private request text."""
    found = {}
    for source in (task, goal):
        if not isinstance(source, str):
            continue
        for key, signal, text in _RULES:
            if signal.search(source[:4000]):
                found.setdefault(key, text)
    return [dict(kind=k, text=v) for k, v in list(found.items())[:limit]]


def brief(goal, worker, *, single):
    """Custom criteria take precedence. Only give the whole goal to a single owner."""
    if worker.get("criteria"):
        return ""
    cases = suggestions(goal if single else "", worker["task"], limit=2)
    if not cases:
        return ""
    return "\nReview cases: " + " ".join(case["text"] for case in cases)
