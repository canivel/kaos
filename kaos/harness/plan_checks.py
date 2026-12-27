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


def _relative_path(value):
    path = value.replace("\\", "/").removeprefix("./")
    return None if path.startswith("/") or ".." in path.split("/") else path


def edit_targets(task: str) -> list[str]:
    """Return distinct explicitly named relative files in order. This is only a hint."""
    if not isinstance(task, str):
        return []
    paths = {}
    for match in _EDIT.finditer(task):
        if _NEGATED.search(task, 0, match.start()):
            continue
        if path := _relative_path(match["path"]):
            paths[path] = None
    if target := single_target(task):
        paths = {target: None, **paths}
    return list(paths)


def single_target(task: str) -> str | None:
    """Recognize only a complete opening directive such as 'Edit only src/foo.py.'"""
    match = re.match(r"^\s*edit\s+only\s+(\S+?)(?:[.!](?=\s|$)|$)", task, re.IGNORECASE)
    if not match:
        return None
    text = "edit " + match[1]
    path = _EDIT.fullmatch(text)
    return _relative_path(path["path"]) if path else None


def requested_file(goal):
    """Bind only a standalone single-file instruction in the original request."""
    if not isinstance(goal, str) or "```" in goal:
        return None
    targets = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", goal):
        match = re.fullmatch(
            r"\s*(?:please\s+)?(?:edit|modify|update|change|touch)\s+only\s+"
            r"(?:the\s+file\s+)?(\S+?)\s*[.!;]?\s*", sentence, re.I,
        )
        if match:
            target = single_target("Edit only " + match[1])
            if not target or any(p in ("", ".", "..") for p in target.split("/")):
                return None
            targets.append(target)
    return targets[0] if len(set(targets)) == 1 else None


def check_scope(goal, paths):
    target = requested_file(goal)
    if target and set(paths) != {target}:
        raise ValueError(f"The request allows changes to {target} alone.")
