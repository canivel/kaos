"""Hand off a complete single-file edit to the independent Factory checks."""

import asyncio
from pathlib import Path

from kaos.harness import regression
from kaos.harness.focused import _stop


class FileHandoff:
    """A native worker can submit a complete file without another inference."""

    def __init__(self, target, command, siblings=()):
        self.siblings = siblings
        self.target = target
        self.command = command

    async def ready(self, backend, calls, results):
        s = backend._session
        if (self.siblings and len(calls) == 1 and calls[0].name in ("write_file", "edit_file")
                and calls[0].input.get("path") == self.target and not backend._cancelled
                and not s.permissions.last_refusal and not s.hooks
                and results[0]["content"].startswith(("wrote ", "edited "))):
            from kaos.harness import factory_inputs

            source = await factory_inputs._read(s.workspace, self.target, s.permissions, s.hooks, 32768)
            if missing := factory_inputs.unbound_module(source, self.siblings):
                results[0]["content"] += (
                    f"\n{self.target} references {missing} without a binding. "
                    f"Check whether it needs 'import {missing}' from the completed prerequisite."
                )
                return False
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
        regression.require_tests(check)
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
        or not (run.get("acceptance") or worker.get("examples"))
        or run["acceptance"] == run["verify"]
        or session.workspace.check_sandbox == "none"
        or not Path(target).suffix
    ):
        return ""
    siblings = {
        Path(file).stem for index in worker.get("inputs", [])
        for file in run["workers"][index - 1].get("files", [])
        if file.endswith(".py") and Path(file).parent == Path(target).parent
        and Path(file).stem.isidentifier()
    } if target.endswith(".py") else set()
    session.file_handoff = FileHandoff(target, run["verify"], siblings)
    return (
        f"\nSubmit the complete {target} with write_file when ready. Kaos runs the assigned "
        "check immediately and ends this assignment if it passes. Use edit_file for partial "
        "edits. Other workers own the other files. Import dependencies you use."
    )
