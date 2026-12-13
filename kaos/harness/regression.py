"""Validate a regression test with the project's own runner, independent of language.

The agent writes an ordinary test in the project. Memory contains a fingerprint,
never source code or a command. Only the verifier known *before* the edit is
eligible. Use fresh network-disabled copies for the counterfactual and replay.
"""
from __future__ import annotations

import asyncio
from contextlib import ExitStack
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile

from kaos.harness import autopilot
from kaos.harness.permissions import denied
from kaos.harness.workspace import Workspace, WorkspaceError

_MARK = re.compile(rb"\bKAOS_EXPECT:([a-z][a-z0-9_-]{2,62})\b")
_CORRECTION = re.compile(
    r"\b(?:fix|correct|bug|regression|instead of|should(?:n't| not)?|never|wrong|"
    r"must(?:n't| not)?|broken|regressed|replace|incorrect|always|exclude)\b", re.I)
_RESTRICTED = re.compile(
    r"\b(?:only|without (?:adding|creating)|no (?:new )?(?:files|tests)|"
    r"(?:don't|do not|never) (?:add|write|create|modify|change|touch) (?:any |new )?(?:tests?|files?))\b", re.I)
_LIMIT = 128_000
_ERRORS = (OSError, WorkspaceError, ValueError, subprocess.SubprocessError)


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Regression:
    kind: str
    test: str
    label: str
    content_hash: str
    command_hash: str
    line: int

    def __post_init__(self):
        if (type(self.line) is not int or not 1 <= self.line <= _LIMIT
                or self.kind != "regression" or not isinstance(self.test, str)
                or not self.test or self.test.startswith(("/", "-")) or "\\" in self.test or ":" in self.test
                or any(p in ("", ".", "..", ".git") for p in self.test.split("/"))
                or any(ord(c) < 32 for c in self.test)
                or not re.fullmatch("[a-z][a-z0-9_-]{2,62}", self.label)
                or not all(re.fullmatch("[0-9a-f]{64}", h)
                           for h in (self.content_hash, self.command_hash))):
            raise ValueError("invalid regression test")

    @property
    def title(self):
        return self.label.replace("_", " ").replace("-", " ").capitalize()


def verifier(session):
    return autopilot.known_verify(session.afs, session.scope, session.config)


def instruction(session, text, command):
    if (not command or session.workspace.check_sandbox == "none"
            or getattr(session.permissions, "mode", "") not in ("ask", "auto")
            or not _CORRECTION.search(text) or _RESTRICTED.search(text.replace("’", "'"))):
        return ""
    if hasattr(session.permissions, "rules") and denied("bash", command, session.permissions.rules()["deny"]):
        return ""
    return (
        "\n\n[KAOS regression test] If this corrects observable behavior and the user's "
        "scope permits, also create one small NEW test file discovered by the existing "
        "project test runner. Include configuration and data corrections. Exercise the "
        "public behavior with synthetic data, including "
        "an edge case. Assert the expected result, not source text. Include a unique "
        "KAOS_EXPECT:short_snake_case_description in the failing assertion message "
        "(printed on failure only). Keep the test independent of the fix. Do not change "
        "test configuration or existing tests. Skip if not applicable.")


def missing_test(session, before, paths, text, command):
    """One reminder for a correction to existing files with no accompanying test.

    Do not broaden an edit-only request, ask twice after a refusal, or keep
    prompting when the agent chose a different way to write the test.
    """
    if (not instruction(session, text, command) or session.check_mode != "auto"
            or session.permissions.mode != "auto" or getattr(session.permissions, "last_refusal", "")
            or len(paths) > 10 or session._budget_gate()
            or not re.search(r"\b(?:fix|bug|regression|broken|incorrect|wrong)\b", text, re.I)
            or re.search(r"\b(?:stop|wait|leave|skip|no|without|don't|do not|just)\b",
                         text.replace("’", "'"), re.I)):
        return False
    from kaos.harness import settings_checks
    if settings_checks.mentions(text) and all(path.endswith(settings_checks.SUFFIXES) for path in paths):
        return False
    for path in paths:
        if (re.search(r"(?:^|[/_.-])(?:tests?|specs?)(?:[/_.-]|$)", path, re.I)
                or not (session.workspace.root / path).is_file()
                or session.workspace._shadow("cat-file", "-e", f"{before}:{path}",
                                             check=False).returncode):
            return False
    return not active(session)


FOLLOW_UP = (
    "There is no new regression test for this correction. Add one small new test file "
    "discovered by this project's existing test command. Exercise the behavior you just "
    "fixed, including changed configuration values where applicable. Put "
    "KAOS_EXPECT:short_snake_case_description in the assertion failure message. "
    "Do not edit any existing files. If the user restricted the scope, or this is not "
    "testable, stop without changes.")


def _read(root, path):
    file = root / path
    if (not file.is_file() or file.resolve() != file or file.stat().st_size > _LIMIT):
        return b""
    return file.read_bytes()


def candidate(workspace, before, paths):
    if len(paths) < 2 or len(paths) > 100:
        return None
    for path in sorted(paths):
        if PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts:
            continue
        data = _read(workspace.root, path)
        match = _MARK.search(data)
        if not match or b"\x00" in data:
            continue
        if workspace._shadow("cat-file", "-e", f"{before}:{path}", check=False).returncode:
            return path, match[1].decode(), data, data.count(b"\n", 0, match.start()) + 1
    return None


async def _permit(session, command, purpose):
    if session.workspace.check_sandbox not in ("seatbelt", "bwrap", "appcontainer"):
        return False
    detail = {"command": command}
    if not await session._decide(purpose + " · " + command, "execute", detail, tool="bash"):
        return False
    if session.hooks:
        allowed, _ = await asyncio.to_thread(
            session.hooks.pre_tool, "bash", detail, str(session.workspace.root))
        if not allowed:
            return False
    return True


def _run(workspace, snapshot, command, overlay=None, *, holdout=None):
    """Only materialize the new test on the old tree. No repo mutation or live secrets."""
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp).resolve()
        if workspace.check_sandbox == "appcontainer":
            from kaos.harness import wincheck
            sid = stack.enter_context(wincheck.profile(root))
        elif workspace.check_sandbox not in ("seatbelt", "bwrap"):
            raise WorkspaceError("Regression checks require an offline sandbox")
        repo = root / "project"
        repo.mkdir()
        workspace._checkout_snapshot(snapshot, repo)
        if holdout:
            # Exclude the learned assertion from BOTH independent scorers.
            # Only the disposable checkout changes, never the real suite.
            data = _read(repo, holdout.test)
            if not data or digest(data) != holdout.content_hash:
                raise ValueError("cannot isolate regression test")
            (repo / holdout.test).unlink()
        if overlay:
            path, data = overlay
            dest = repo / path
            if dest.resolve() != dest or dest.is_symlink():
                raise ValueError("test path is not a regular file")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as file:
                file.write(data)
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
        env.update(HOME=str(root), TMPDIR=str(root), CI="1", PYTHONDONTWRITEBYTECODE="1")
        if workspace.check_sandbox == "appcontainer":
            return wincheck.run(repo, command, env, sid)
        with Workspace(repo, sandbox=workspace.check_sandbox, network=False, strict=True) as copy:
            argv = copy._wrap(command, pipefail=True, writable=[str(root)])
            return copy._execute(argv, command, 30, repo, env, copy.sandbox)


def _validate(workspace, before, after, command, rule, data):
    marker = "KAOS_EXPECT:" + rule.label
    # Require the same assertion in two fresh runs. Timeouts, missing
    # executables and unrelated suite failures cannot establish the proof.
    for _ in range(2):
        old = _run(workspace, before, command, (rule.test, data))
        if not (0 < old.returncode < 124 and re.search(re.escape(marker) + r"(?![a-z0-9_-])", old.output)):
            return False
        new = _run(workspace, after, command)
        if new.returncode or marker in new.output:
            return False
    return True


async def learn(session, before, changed, command):
    if not command or session.check_mode == "off" or session.workspace.check_sandbox == "none":
        return []
    from kaos.harness import checks
    try:
        found = candidate(session.workspace, before, changed)
        if not found:
            return []
        path, label, data, line = found
        rule = Regression("regression", path, label, digest(data), digest(command.encode()), line)
        if any(previous == rule for previous, _ in checks.entries(session.bank, session.scope, None)):
            return []
        if not await _permit(session, command, "Test the original and corrected versions twice each"):
            session._check_event(note="Regression test saved to the project. Validation was not approved.")
            return []
        after = session.workspace.snapshot("regression test")
        if not await asyncio.to_thread(_validate, session.workspace, before, after, command, rule, data):
            session._check_event(note=f"{path} was not learned. Expected the same assertion to fail "
                                      "twice before the fix and pass twice afterwards.")
            return []
        if session.workspace.diff(after, stat=True).strip():
            session._check_event(note="The project changed during validation. No regression test was learned.")
            return []
        proof = session._journal("check_proof", dict(snapshot=before, corrected=after, path=path,
                                                     rule=asdict(rule), before_failures=2, after_passes=2))
        result = session.bank.add(session.scope, "record", json.dumps(asdict(rule), sort_keys=True),
                                  kind="check", subject=path, session_id=session.agent_id,
                                  source_events=[proof] if proof else [],
                                  status="pending" if session.check_mode == "review" else "active")
        if result.accepted:
            return [checks.describe(rule, session.bank.get(result.entry_id))]
    except _ERRORS:
        session._check_event(note="KAOS could not validate the new regression test in a clean copy.")
    return []


def active(session):
    from kaos.harness.checks import entries
    return [(rule, item) for rule, item in entries(session.bank, session.scope)
            if isinstance(rule, Regression)]


def _guard(session, rules, command, report):
    valid = []
    for rule, item in rules:
        try:
            same = digest(_read(session.workspace.root, rule.test)) == rule.content_hash
        except OSError:
            same = False
        if not same:
            report["problems"].append(f"{rule.test}: learned test changed or missing. "
                                      "Restore it or review the check in Learning.")
        elif not command or rule.command_hash != digest(command.encode()):
            report["problems"].append(f"{rule.test}: the test command changed. Review the check in Learning.")
        else:
            valid.append((rule, item))
    return valid


def record(report, rules, result):
    """Attribute failures only to tests whose marker the runner actually emitted."""
    report["checked"] += len(rules)
    report["regressions"] = [rule.test for rule, _ in rules]
    if not result.returncode:
        return
    failed = False
    for rule, item in rules:
        if (0 < result.returncode < 124 and
                re.search("KAOS_EXPECT:" + re.escape(rule.label) + r"(?![a-z0-9_-])", result.output)):
            report["hits"].append(dict(entry_id=item["entry_id"], path=rule.test, line=rule.line))
            report["problems"].append(f"{rule.test}: {rule.title}. Read the assertion and fix the "
                                      "implementation. Keep the regression test unchanged.")
            failed = True
    if not failed:
        report["problems"].append("Project tests did not pass. Could not confirm the learned behavior.")


def verify(session, command, result, report):
    """Reuse the explicitly requested test run. Never execute a second command here."""
    valid = _guard(session, active(session), command, report)
    if valid:
        record(report, valid, result)


async def replay(session, changed, report, learned=()):
    if not changed or session.check_mode == "off":
        return
    rules = active(session)
    if not rules:
        return
    command = verifier(session)
    valid = _guard(session, rules, command, report)
    if not valid:
        return
    if any(item.get("kind") == "regression" and item["status"] == "active" for item in learned):
        # Validation already ran this command on the current tree.
        report["checked"] += len(valid)
        report["regressions"] = [rule.test for rule, _ in valid]
        return
    if not command or not await _permit(session, command, "Replay learned regression tests"):
        report["problems"].append("Regression tests could not run. Check permissions and sandbox support.")
        return
    try:
        snapshot = session.workspace.snapshot("replay regression tests")
        result = await asyncio.to_thread(_run, session.workspace, snapshot, command)
        record(report, valid, result)
    except _ERRORS:
        report["problems"].append("KAOS could not run the regression tests in a clean copy.")
