"""Keep a failed check visible when a Factory worker starts varying debug commands."""

from __future__ import annotations

import re

from kaos.harness.tools import WRITE_TOOLS


class RepairFocus:
    """A successful diagnostic does not imply that the failing test passed.

    Only activate after a worker edit and an observable command failure. Skip
    exploration before the first edit. Preserve tool/result pairs and the full
    journal. Hints are advisory and never grant a tool, retry or approval.
    """

    def __init__(self):
        self.changed = False
        self.failed = None
        self.diagnostics = []
        self.offline_reported = False

    def observe(self, calls, results):
        hint = None
        for call, result in zip(calls, results, strict=True):
            tool = call.name
            text = result.get("content")
            if not isinstance(text, str) or text.startswith("Error:"):
                continue
            if tool in WRITE_TOOLS:
                self.changed = True
                self.failed = None
                self.diagnostics.clear()
                hint = None
                continue
            if not self.changed or tool != "bash":
                continue
            command = call.input.get("command")
            if not command:
                continue
            if re.search(r"\[(?:exit code -?\d+|command timed out|interrupted)\]\s*$", text):
                if (
                    not self.offline_reported
                    and re.search(
                        r"(?i)socket\.bind|sock\.bind|bind\(|server_bind|listen E(?:PERM|ACCES)",
                        text,
                    )
                    and re.search(
                        r"(?i)operation not permitted|permission denied|E(?:PERM|ACCES)", text
                    )
                ):
                    self.offline_reported = True
                    hint = (
                        "Factory runs this worker offline. A denied socket bind cannot verify the "
                        "service. Test the handler in process and run the assigned verification. "
                        "Report that live service behavior remains unverified."
                    )
                    continue
                if not self.failed:
                    self.failed = command
                continue
            if not self.failed:
                continue
            if command == self.failed:
                self.failed = None
                self.diagnostics.clear()
                hint = None
                continue
            self.diagnostics.append(result)
            count = len(self.diagnostics)
            if count == 3:
                hint = (
                    "Three other commands have run since a failure. Check the first failed assertion. "
                    "Trace the input through the final return, including later writes and resets. "
                    "Make the smallest supported edit and rerun the failed test. Keep its requirements intact."
                )
            elif count == 6:
                hint = (
                    "Six diagnostic commands have run without another file edit. "
                    "Verify the original behavior now. If it still fails, patch the cause or report "
                    "the blocker so the next worker can use the remaining budget."
                )
        return hint

    def messages(self, messages):
        if len(self.diagnostics) < 3:
            return messages
        # Keep the two newest observations and all failures verbatim. Never
        # rewrite persisted history, assistant calls or non-text payloads.
        old = {id(msg) for msg in self.diagnostics[:-2]}

        def focus(msg):
            if id(msg) in old and len(msg["content"]) > 600:
                text = msg["content"]
                return dict(
                    msg, content=text[:280] + "\n[earlier diagnostic shortened]\n" + text[-260:]
                )
            return msg

        return [focus(m) for m in messages]
