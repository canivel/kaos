"""Hand off a complete single-file edit to the independent Factory checks."""

import asyncio
from pathlib import Path

from kaos.harness import regression
from kaos.harness.focused import _stop


class EmptySuite(ValueError):
    """Reassigning a worker cannot fix a missing verification result."""


class FileHandoff:
    """A native worker can submit a complete file without another inference."""

    def __init__(self, target, command):
        self.target = target
        self.command = command

    async def ready(self, backend, calls, results):
        s = backend._session
        if (
            len(calls) != 1
            or calls[0].name != "write_file"
            or calls[0].input.get("path") != self.target
            or not results[0]["content"].startswith("wrote ")
            or backend._cancelled
            or s.permissions.last_refusal
            or s.hooks
        ):
            return False
        ws = s.workspace
        if ws.changed_files(s.start_snapshot) != [self.target]:
            return False
        if not await regression._permit(s, self.command, "Verify the submitted file"):
            return False
        after = ws.snapshot("submitted file")
        check = await backend._guard(asyncio.to_thread(regression._run, ws, after, self.command))
        if regression.no_tests(check.output, success=check.returncode == 0):
            raise EmptySuite("Verification ran no tests. Check discovery and skip conditions.")
        if check.returncode:
            results[0]["content"] += "\nThe assigned check failed. Inspect and correct the edit."
            return False
        return not backend._cancelled and not ws.changed_files(after)

    def complete(self, backend):
        return _stop(
            backend, f"Submitted {self.target} after its project check passed.", "end_turn"
        )


def configure(session, worker, run):
    from kaos.harness.plan_checks import single_target
    from kaos.harness.session import NativeBackend

    target = single_target(worker["task"])
    if not isinstance(session.backend, NativeBackend):
        return ""
    if target:
        session.factory_target = target
    elif len(run["workers"]) > 1 and not run.get("issue") and not run.get("simple", {}).get("smoke_file"):
        # The planner lists the files it chose. A single path can qualify for
        # a verified submission, but only an explicit directive limits edits.
        _, marker, path = worker["task"].rpartition("\nFiles: ")
        if marker and single_target("Edit only " + path + ".") == path:
            target = path
    if not target:
        return ""
    if (
        run.get("full_turns")
        or worker.get("role")
        or session.hooks
        or not run.get("acceptance")
        or run["acceptance"] == run["verify"]
        or session.workspace.check_sandbox == "none"
        or not Path(target).suffix
    ):
        return ""
    session.file_handoff = FileHandoff(target, run["verify"])
    return (
        f"\nSubmit the complete {target} with write_file when ready. Kaos runs the assigned "
        "check immediately and ends this assignment if it passes. Use edit_file for partial "
        "edits. Other workers own the other files. Import dependencies you use."
    )
