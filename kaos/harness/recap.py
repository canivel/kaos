"""Desktop chat summaries. Derive the fallback from this turn, without another model call."""

import re
import subprocess
from pathlib import PurePosixPath

from kaos.harness.workspace import WorkspaceError

GUIDANCE = (
    "After editing files, finish with a short reply in the user's language. "
    "Explain what the user can now do, what you actually tested and any gaps. "
    "Suggest one concrete next step, such as how to try the feature. "
    "Respect explicit output requests. Never end with just a tool call or 'done'."
)

_INTERRUPTED = {
    "cancelled": "Work stopped before completion.",
    "budget": "Work stopped at the budget limit.",
    "tool_loop": "Work stopped because the agent repeated the same actions.",
    "max_turn_requests": "Work stopped at the step limit.",
    "max_tokens": "The model reached its output limit.",
    "check_failed": "Verification failed.",
}


def _names(paths):
    # File names can contain Markdown delimiters, newlines or direction overrides.
    return ", ".join(
        "`" + "".join(c if c.isprintable() and c != "`" else "?" for c in p[:120]) + "`"
        for p in paths
    )


def _changes(workspace, snapshot, paths):
    verbs = {}
    try:
        # Use the existing private snapshot. Do not stage anything in the user's Git index.
        raw = workspace._shadow("diff", "--name-status", "--no-renames", "-z", snapshot, "HEAD")
        fields = raw.stdout.split("\0")
        verbs = dict(zip(fields[1::2], fields[::2]))
    except (OSError, UnicodeError, WorkspaceError, subprocess.SubprocessError):
        pass  # Still have the changed paths even if Git cannot classify them.
    shown = paths[:4]
    groups = {"Added": [], "Updated": [], "Removed": [], "Changed": []}
    for path in shown:
        groups[
            {"A": "Added", "M": "Updated", "D": "Removed"}.get(verbs.get(path), "Changed")
        ].append(path)
    lines = [verb + " " + _names(items) + "." for verb, items in groups.items() if items]
    if len(paths) > len(shown):
        extra = len(paths) - len(shown)
        lines.append(f"{extra} more file{'s' if extra != 1 else ''} changed.")
    return " ".join(lines), [p for p in paths if verbs.get(p) != "D"]


def fallback(workspace, snapshot, paths, final, stop, checked):
    """Progress before the last tool is not a final reply. Keep substantive answers intact."""
    if not paths:
        return ""
    stopped = stop not in ("end_turn", "completed", "stop")
    # A terse acknowledgement can follow a long progress message. Do not
    # use a word count alone, as some languages do not use spaces.
    if not stopped and (len(final) > 32 or len(final.split()) >= 5):
        active = re.fullmatch(
            r"(?:i(?:'ve| have) )?(?:completed|finished|implemented|made) (?:all )?"
            r"(?:the )?(?:requested )?(?:work|task|changes)[.!]?",
            final,
            re.I,
        )
        passive = re.fullmatch(
            r"(?:all|the) (?:requested )?changes "
            r"have been (?:completed|made|implemented)[.!]?",
            final,
            re.I,
        )
        if not active and not passive:
            return ""
    summary, remaining = _changes(workspace, snapshot, paths)
    lines = [summary]
    if stopped:
        lines.insert(0, _INTERRUPTED.get(stop, "The agent stopped before completion."))
        action = (
            "Review the failure and rerun the failing check before using these changes."
            if stop == "check_failed"
            else "Review the partial changes before continuing."
        )
    else:
        lines.append(
            "Matching Kaos checks passed."
            if checked
            else "Kaos has no confirmed test result for these changes."
        )
        suffixes = {PurePosixPath(p).suffix.lower() for p in remaining}
        html = next((p for p in remaining if p.lower().endswith(".html")), None)
        if not remaining:
            action = (
                "Check that nothing still depends on the removed files, then run the project tests."
            )
        elif html:
            action = f"Open {_names([html])} in a browser and try the updated page."
        elif suffixes & {".html", ".css", ".tsx", ".jsx", ".vue", ".svelte"}:
            action = "Open the updated page and try the changed flow in a browser."
        elif suffixes <= {".md", ".rst", ".mdx"}:
            action = "Preview the updated documentation and check its links."
        else:
            action = "Run the project tests and try the changed behavior."
    return "\n\n".join([*lines, "### Next step\n" + action])
