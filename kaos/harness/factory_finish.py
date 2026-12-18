"""Hand off a completed assignment to the independent Factory checks."""

import asyncio
from pathlib import Path

from kaos.harness import regression
from kaos.harness.focused import _stop


class FileHandoff:
    """A native worker can submit a complete file without another inference."""

    def __init__(self, target, command, siblings=()):
        self.siblings = siblings
        self.pending_import = None
        self.target = target
        self.command = command

    async def ready(self, backend, calls, results):
        s = backend._session
        if (len(calls) != 1 or calls[0].input.get("path") != self.target
                or backend._cancelled or s.permissions.last_refusal or s.hooks):
            self.pending_import = None
            return False
        write = calls[0].name == "write_file" and results[0]["content"].startswith("wrote ")
        edit = calls[0].name == "edit_file" and results[0]["content"].startswith("edited ")
        pending, self.pending_import = self.pending_import, None
        if not write and not (edit and pending):
            return False
        if self.siblings:
            from kaos.harness import factory_inputs

            source = await factory_inputs._read(s.workspace, self.target, s.permissions, s.hooks, 32768)
            if not write and not factory_inputs.import_repair(pending[0], source, pending[1]):
                return False
            if missing := factory_inputs.unbound_module(source, self.siblings):
                self.pending_import = (source, missing)
                results[0]["content"] += (
                    f"\n{self.target} references {missing} without a binding. "
                    f"Check whether it needs 'import {missing}' from the completed prerequisite."
                )
                return False
        return await self.verify(backend, results, {self.target})

    async def verify(self, backend, results, paths):
        s = backend._session
        ws = s.workspace
        if set(ws.changed_files(s.start_snapshot)) != paths:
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


class GroupHandoff(FileHandoff):
    """Stop only after every declared file was submitted together or in sequence."""

    def __init__(self, paths, command):
        super().__init__(None, command)
        self.paths = paths
        self.submitted = set()

    async def ready(self, backend, calls, results):
        s = backend._session
        if backend._cancelled or s.permissions.last_refusal or s.hooks or not calls:
            self.submitted.clear()
            return False
        for call, result in zip(calls, results, strict=True):
            path = call.input.get("path")
            if (call.name != "write_file" or not isinstance(path, str) or path not in self.paths
                    or not result["content"].startswith("wrote ")):
                # Mixed batches, draft edits and shell activity invalidate previous submissions.
                self.submitted.clear()
                return False
            self.submitted.add(path)
        return self.submitted == self.paths and await self.verify(backend, results, self.paths)

    def complete(self, backend):
        return _stop(backend, "Submitted the complete file set after its project check passed.", "end_turn")


def _group(session, worker, run):
    from kaos.harness.evolution_cases import test_path
    from kaos.harness.plan_checks import single_target

    if (len(run["workers"]) != 1 or run.get("issue") or run.get("simple", {}).get("smoke_file")
            or worker.get("procedure") or not run.get("acceptance")):
        return ""
    brief, marker, listing = worker["task"].rpartition("\nFiles: ")
    paths = listing.split(", ")
    if not marker or "\nFiles: " in brief or len(paths) < 2 or len(set(paths)) != len(paths):
        return ""
    if any(single_target("Edit only " + p + ".") != p or Path(p).as_posix() != p for p in paths):
        return ""
    acceptance = test_path(run["acceptance"])
    if not acceptance or acceptance in paths or test_path(run["verify"]) in paths:
        return ""
    session.file_handoff = GroupHandoff(set(paths), run["verify"])
    return (
        "\nUse edit_file for drafts. Submit finished files with consecutive write_file calls. "
        "Kaos runs the assigned check on the complete set and ends this assignment if it passes."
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
    if (
        run.get("full_turns")
        or worker.get("role")
        or session.hooks
        or not (run.get("acceptance") or worker.get("examples"))
        or run["acceptance"] == run["verify"]
        or session.workspace.check_sandbox == "none"
    ):
        return ""
    if not target:
        return _group(session, worker, run)
    if not Path(target).suffix:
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
