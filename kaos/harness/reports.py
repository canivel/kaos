"""``report_problem``: how an agent working with nobody watching says that
something about its task or surroundings is wrong.

In a conversation the agent tells the person. In an unattended run (background
credit, a team worker, a benchmark trial) there is nobody to tell, and the
agent either works around a broken harness in silence or writes hand-off notes
nothing reads. This tool gives those runs one place to say it: a missing file,
a sign-in that does not work, a tool that fails without an error. The reports
are evidence for ``kaos audit`` (kaos.harness.audit.problem_reports).

A report is agent-authored text: it is cut to size, journaled as data, shown
as data, and never acted on by KAOS. It changes no setting, permission or
budget, and it does not stop the run.
"""

from __future__ import annotations

from typing import Callable

from kaos.ccr.tools import ToolDefinition

KINDS = ("missing_file", "access", "tool", "environment", "instructions", "other")
MAX_REPORTS = 5            # per run: a report is a signal, not a log
NAME = "report_problem"

DESCRIPTION = (
    "Tell the people who run this harness about a problem with the task or its "
    "surroundings that you cannot fix from here and that they would want to know: "
    "a file or service the task needs is missing, a sign-in or permission does not "
    "work, a tool fails or returns nothing without an error, the instructions "
    "contradict each other. Nobody is watching this run, so this is the only way "
    "they find out. It does not stop the run and nobody answers: carry on with "
    "what you can still do. Not for ordinary errors you can work around.")


def tool_definition(journal: Callable[[str, dict], object], *, scope: str = "",
                    on_report: Callable[[dict], None] | None = None) -> ToolDefinition:
    """The tool, writing through ``journal(event_type, payload)``."""
    count = {"n": 0}

    def report_problem(summary: str, kind: str = "other", detail: str = "") -> str:
        summary = " ".join(str(summary or "").split())[:400]
        if len(summary) < 8:
            return "Say in one sentence what is wrong."
        if count["n"] >= MAX_REPORTS:
            return (f"Already recorded {MAX_REPORTS} reports for this run; "
                    f"carry on with the work.")
        count["n"] += 1
        data = {"kind": kind if kind in KINDS else "other", "summary": summary,
                "detail": str(detail or "")[:1200], "scope": scope}
        journal("problem_report", data)
        if on_report is not None:
            try:
                on_report(data)
            except Exception:  # noqa: BLE001 — telling the UI is a convenience
                pass
        return "Recorded. Nobody will answer during this run: carry on with what you can do."

    return ToolDefinition(
        name=NAME, description=DESCRIPTION,
        parameters={"type": "object", "properties": {
            "summary": {"type": "string",
                        "description": "One sentence: what is wrong and what it blocks"},
            "kind": {"type": "string", "enum": list(KINDS)},
            "detail": {"type": "string",
                       "description": "The exact error text or what you tried, if it helps"},
        }, "required": ["summary"]},
        handler=report_problem)
