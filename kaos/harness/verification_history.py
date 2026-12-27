"""Per-edit evidence for the native verifier. Never a cache of executable results."""

import ast
from collections import OrderedDict
import re
from hashlib import sha256


def unordered_fingerprint(output):
    """Only compare short, flat Python set displays for advisory feedback.

    Never change the actual result hash, loop-stop conditions or transcript.
    Preserve labels, type distinctions and all other output verbatim.
    """
    if not output or len(output) > 8192 or "{" not in output:
        return None
    normalized = []
    found = False
    for line in output.splitlines(keepends=True):
        match = re.fullmatch(r"([^{}\r\n]{0,100}?)(\{[^{}\r\n]{1,1024}\})([ \t\r\n]*)", line)
        if not match:
            normalized.append(line)
            continue
        try:
            node = ast.parse(match[2], mode="eval").body
        except (SyntaxError, RecursionError, ValueError):
            return None
        if (
            not isinstance(node, ast.Set)
            or not 2 <= len(node.elts) <= 64
            or any(
                not isinstance(v, ast.Constant) or type(v.value) not in (str, int)
                for v in node.elts
            )
        ):
            normalized.append(line)
            continue
        values = sorted(repr(x.value) for x in node.elts)
        normalized.append((match[1], values, match[3]))
        found = True
    return sha256(repr(normalized).encode()).digest() if found else None


class VerificationHistory:
    """Compare actual observations, not guesses about equivalent shell programs."""

    def __init__(self, guide):
        self.guide = guide
        self.reset()

    def reset(self):
        self.length = self.growing = 0
        self.last_result = None
        self.shape = None
        self.consecutive = 0
        self.outputs = OrderedDict()
        self.pending = None
        self.warned = False
        self.failure = None
        self.failures = 0

    def capture(self, call, result):
        """Capture only the real foreground result, before rendering and clipping."""
        if not result or result.timed_out or result.interrupted or result.returncode is None:
            self.reset()
            return
        self.pending = (
            call,
            self.fingerprint(call.input["command"], result.output),
            unordered_fingerprint(result.output) if result.returncode == 0 else None,
            result.returncode,
        )

    @staticmethod
    def fingerprint(command, output):
        return tuple(
            sha256((s or "").encode("utf-8", errors="replace")).digest() for s in (command, output)
        )

    def seed(self, command, output):
        key, value = self.fingerprint(command, output)
        self.outputs[key] = value

    def finish_batch(self, calls):
        if len(calls) != 1 or not self.pending or self.pending[0] is not calls[0]:
            # No result from an unrelated or denied tool may complete a sample.
            self.reset()

    def consume(self, session):
        """Called only after confirming the same checked workspace and HEAD."""
        if not self.pending:
            return ""
        call, (key, value), unordered, code = self.pending
        self.pending = None
        if code:
            # Different ad-hoc probes can produce exactly the same diagnostic.
            # No exit status, tool result or permission is inferred from a hash.
            same = self.failure == (code, value)
            count = self.failures + 1 if same else 1
            self.reset()
            self.failure, self.failures = (code, value), count
            if count == 2:
                session._journal(
                    "verification_history", {"result": "same_failure", "guided": self.guide}
                )
                if self.guide:
                    return (
                        "Two commands failed with the same output on this revision. "
                        "Isolate the first failure with one small example. Check the expected "
                        "value against the requirement before changing the implementation. "
                        "Resolve or disclose the failure before delivery."
                    )
            return ""
        self.failure, self.failures = None, 0
        length = len(call.input["command"])
        self.growing = (
            self.growing + 1 if (length > self.length >= 800 and self.last_result == value) else 0
        )
        self.length, self.last_result = length, value
        prior = self.outputs.get(key)
        kind = "new" if prior is None else ("repeat" if prior == value else "changed")
        self.outputs[key] = value
        self.outputs.move_to_end(key)
        if len(self.outputs) > 24:
            self.outputs.popitem(last=False)
        shape = (key, unordered) if unordered else None
        self.consecutive = self.consecutive + 1 if shape and shape == self.shape else 1
        self.shape = shape
        if self.growing == 2 and self.guide:
            session._journal("verification_history", {"result": "growing", "guided": True})
            return (
                "Three growing commands returned the same successful output on this edit. "
                "Run only the missing assertion next, or commit if ready."
            )
        if kind == "changed" and self.consecutive == 3:
            session._journal("verification_history", {"result": "set_order", "guided": self.guide})
            if self.guide:
                return (
                    "Repeated command. Only the displayed order of set members appears to vary. "
                    "If order matters, test it directly. Otherwise check a different requirement "
                    "or commit the verified change when ready."
                )
            return ""
        show = self.guide and kind == "repeat" and not self.warned
        session._journal("verification_history", {"result": kind, "guided": show})
        if kind != "repeat":
            self.warned = False
        if show:
            self.warned = True
            return (
                "Same command, same successful result on this edit. "
                "Check a distinct remaining requirement or use git_commit with explicit paths if ready."
            )
        return ""
