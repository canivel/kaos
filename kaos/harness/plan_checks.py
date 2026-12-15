"""Recognize explicit file edits in Factory assignments, without file access."""

import re

_EDIT = re.compile(
    r"(?<![\w./-])(?:edit|update|modify|change|delete|remove|overwrite|append\s+to"
    r"|add\s+(?:(?:a\s+)?(?:regression\s+)?(?:unit\s*)?tests?|coverage)\s+(?:in|to))"
    r"\s+(?:the\s+file\s+)?(?P<quote>[\"'`]?)"
    r"(?P<path>[a-z0-9_.\\/-]+\.[a-z0-9]+)(?P=quote)"
    r"(?=[\s,;:!?)\]]|\.(?:\s|$)|$)",
    re.IGNORECASE | re.ASCII,
)
_NEGATED = re.compile(
    r"\b(?:not|never|without|avoid|cannot|\w+n['’]t)\s+(?:(?:directly|ever|also)\s+)?$",
    re.IGNORECASE,
)


def edit_targets(task: str) -> list[str]:
    """Return distinct explicitly named relative files in order. This is only a hint."""
    if not isinstance(task, str):
        return []
    paths = {}
    for match in _EDIT.finditer(task):
        if _NEGATED.search(task, 0, match.start()):
            continue
        path = match["path"].replace("\\", "/").removeprefix("./")
        if path.startswith("/") or ".." in path.split("/"):
            continue
        paths[path] = None
    return list(paths)
