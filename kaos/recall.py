"""Bounded, offline query expansion. Never rewrite stored text or structured FTS syntax."""

import re

_GROUPS = (
    "auth authentication login signin logon",
    "logout signout logoff",
    "retry retries retrying reattempt",
    "dedup dedupe deduplication duplicates duplicate idempotency idempotent",
    "upload uploads uploading uploader",
    "config configuration settings preferences prefs",
    "db database databases",
    "test tests testing",
    "repo repos repository repositories",
    "dependency dependencies package packages",
    "timeout timeouts timedout",
    "rollback revert undo",
    "bug bugs defect defects regression regressions",
    "cache caching cached",
    "remove delete deletion deleted removing",
    "concurrency concurrent parallel parallelism",
    "credentials secrets tokens token",
    "price prices pricing cost costs",
    "latency performance speed slow",
)
_ALIASES = {word: frozenset(row.split()) for row in _GROUPS for word in row.split()}


def tokens(text):
    words = re.findall(r"[^\W_]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).casefold())
    return {w for w in words if len(w) >= 3 or w in _ALIASES}


def aliases(words):
    return {alias for word in words for alias in _ALIASES.get(word, ())} - words


def expand(query):
    if not re.fullmatch(r"[\w ]{1,160}", query) or set(query.split()) & {
        "OR",
        "AND",
        "NOT",
        "NEAR",
    }:
        return None
    words = query.casefold().split()
    if not words or len(words) > 8 or not any(word in _ALIASES for word in words):
        return None
    return " AND ".join(
        "(" + " OR ".join(f'"{term}"' for term in sorted(_ALIASES.get(w, [w]))) + ")" for w in words
    )
