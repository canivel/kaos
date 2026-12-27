"""Decode one explicit exact edit. Never infer a path, combine actions or apply changes."""

from __future__ import annotations


def exact_edit(value, *, target=None):
    """Return canonical arguments or None. Only a single-file caller may supply target."""
    if not isinstance(value, dict):
        return None
    if set(value) == {"edits"}:
        edits = value["edits"]
        if not isinstance(edits, list) or len(edits) != 1:
            return None
        value = edits[0]
    elif set(value) in ({"edit"}, {"edit_file"}):
        value = next(iter(value.values()))
    if not isinstance(value, dict):
        return None
    args = dict(value)
    if target is not None:
        # Some flat protocols carry the destination in the action's name field.
        for alias in ("edit", "edit_file"):
            if alias in args:
                if "path" in args or args[alias] != target:
                    return None
                args["path"] = args.pop(alias)
        args.setdefault("path", target)
        if args["path"] != target:
            return None
    if set(args) - {"path", "old_string", "new_string", "replace_all"}:
        return None
    if any(not isinstance(args.get(k), str) for k in ("path", "old_string", "new_string")):
        return None
    if (
        not args["path"].strip()
        or not args["old_string"]
        or args["old_string"] == args["new_string"]
    ):
        return None
    if args.get("replace_all", False) is not False:
        return None
    return args
