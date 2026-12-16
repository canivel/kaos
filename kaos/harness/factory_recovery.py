"""A bounded retry from the original snapshot after an owner check fails."""

import re


class AcceptanceFailure(ValueError):
    """Only a completed, failing combined acceptance check can trigger recovery."""


def failure_kind(output):
    """Classify diagnostics locally. Never return project-controlled log text."""
    category = "behavior"
    for name, pattern in (
        (
            "dependency",
            r"\b(?:ImportError|ModuleNotFoundError|NameError|ReferenceError|ERR_MODULE_NOT_FOUND)\b",
        ),
        ("syntax", r"\b(?:SyntaxError|IndentationError)\b"),
        ("interface", r"\b(?:TypeError|AttributeError|KeyError)\b"),
    ):
        if re.search(pattern, output):
            category = name
            break
    return category


def diagnose(run, number, evidence):
    """Return a coarse category and a routing hint, never the command or test output."""
    output = evidence["output"]
    category = failure_kind(output)
    workers = run["workers"]
    if not number and len(workers) == 1:
        number = 1
    if not number:
        # A frame can suggest where to retry. Never use this for learning credit.
        owners = {
            w["number"]
            for w in workers
            for path in w["files"]
            if re.search(
                r'(?:File "(?:[^"\n]*/)?' + re.escape(path) + r'", line \d+'
                r"|(?:^|[\s(])(?:file://)?(?:[^\s()]+/)?" + re.escape(path) + r":\d+:\d+\b)",
                output,
                re.M,
            )
        }
        if len(owners) == 1:
            number = owners.pop()
    return dict(category=category, worker=number or None, exit=evidence["exit"])


def prepare(run, ledger):
    """Keep verified prerequisites. Invalidate a worker and all of its dependents."""
    info = run["diagnosis"]
    number = info["worker"]
    if (
        not run.get("retry_acceptance")
        or run.get("recovery")
        or run.get("issue")
        or run.get("approved_tree")
        or run.get("recheck_of")
        or run.get("reconciled")
        or not number
        or info["exit"] != 1
        or ledger.gate()
    ):
        return False
    selected = [w for w in run["workers"] if w["number"] == number or number in w["inputs"]]
    if any(len(w["attempts"]) != 1 or w.get("evolution") for w in selected):
        return False
    run["recovery"] = dict(**info, rerun=[w["number"] for w in selected], status="running")
    for w in selected:
        for key in ("checkpoint", "digest", "artifacts", "evaluation"):
            w.pop(key, None)
        w.update(state="waiting", files=[])
        w["notes"].append(
            "Repeating after failed acceptance."
            if w["number"] == number
            else "A prerequisite changed. Rebuilding with the new inputs."
        )
    for key in ("tree", "exit", "output", "report", "result", "diagnosis"):
        run.pop(key, None)
    run.update(state="building", gates=[], patch="", files=[], candidates=[])
    return True


def instruction(run, worker):
    info = run.get("recovery")
    if not info or info["worker"] != worker["number"]:
        return ""
    return (
        "\nThe combined acceptance check failed. "
        + {
            "dependency": "Check imports, exports and missing names.",
            "interface": "Check types, public signatures and missing inputs.",
            "syntax": "Check the syntax of the complete file.",
            "behavior": "Recheck the requested behavior, including edge cases.",
        }[info["category"]]
    )
