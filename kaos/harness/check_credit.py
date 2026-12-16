"""Measure the impact of a check on an actual edit, without another model call.

The agent's edit just before a single check requested a repair is the control.
Compare that snapshot with the repaired snapshot under the same verifier. This
measures the effect of the repair, not whether the rule is universally correct.
"""
from __future__ import annotations

import asyncio
import re

from kaos.harness import autopilot, regression

_TEST_FILE = re.compile(r"(?:^|[/_.-])(?:tests?|specs?|__tests__)(?:[/_.-]|$)", re.I)
_RUNNER = {"package.json", "pyproject.toml", "Makefile", "Cargo.toml", "pytest.ini",
           "setup.cfg", "tox.ini", "conftest.py", "go.mod", "pom.xml", "build.gradle"}
_ASSERTION = re.compile(r"AssertionError|ERR_ASSERTION|assertion failed|KAOS_EXPECT:|"
                        r"(?m:^E +assert |^FAIL: )", re.I)
_EMPTY = re.compile(r"Ran 0 tests?\b|^(?:#|ℹ) tests 0\s*$|no tests (?:ran|found)", re.I | re.M)


# A test runner can exit zero when it skipped every case. Never turn this
# into positive evidence for keeping a check, or negative evidence against it.
_SKIPPED = re.compile(
    r"^[= ]*\d+ (?:skipped|xfailed|deselected)(?:, \d+ (?:skipped|xfailed|deselected|warnings?))*"
    r" in [\d.]+s(?: \([\d:]+\))?[= ]*$"  # pytest
    r"|^Ran (\d+) tests? in [\d.]+s\s+OK \(skipped=\1\)$"  # unittest
    r"|^(?:#|ℹ) pass 0[ \t]*$"  # Node's TAP and spec summaries
    r"|^Tests:\s+(?:\d+ (?:skipped|todo),\s+)+\d+ total\s*$",  # Jest
    re.I | re.M,
)
_COLOR = re.compile(r"\x1b\[[0-9;]*m")


def _score(result):
    output = _COLOR.sub("", result.output).replace("\r", "")
    if _EMPTY.search(output) or (result.returncode == 0 and _SKIPPED.search(output)):
        return None
    if result.returncode == 0:
        return True
    # A broken runner, timeout, missing dependency or empty suite is not a loss.
    if result.returncode == 1 and _ASSERTION.search(result.output):
        return False
    return None


def compare(workspace, before, after, command, holdout=None):
    """Repeat each arm in clean offline copies. Only stable pairs can vote."""
    outcomes = []
    for snapshot in (before, after, after, before):
        result = regression._run(workspace, snapshot, command, holdout=holdout)
        passed = _score(result)
        if passed is None:
            return None
        outcomes.append(passed)
        if len(outcomes) == 2 and not any(outcomes):
            return None
    if outcomes[0] != outcomes[3] or outcomes[1] != outcomes[2]:
        return None
    return outcomes[0], outcomes[1]


def candidate(session, report, command):
    """Capture a control only when a single rule could explain the repair."""
    ids = {hit["entry_id"] for hit in report["hits"]}
    if (len(ids) != 1 or not command or session.check_mode == "off"
            or len(report["problems"]) != len(report["hits"])
            or session.workspace.check_sandbox not in ("seatbelt", "bwrap", "appcontainer")
            or session.metadata.get("credit_for")):
        return None
    entry_id = ids.pop()
    if session.bank.evaluated(entry_id, session.agent_id):
        return None
    limit = autopilot.settings(session.config)["credit_per_day"]
    if not limit or autopilot._credit_runs_today(session.afs) >= limit:
        return None
    return entry_id, session.workspace.snapshot("before check repair")


async def measure(session, candidate, recurrences, command, report):
    """Charge one paired comparison to the existing daily replay allowance."""
    from kaos.harness.checks import decode

    entry_id, before = candidate
    if report["hits"] or regression.verifier(session) != command:
        return None
    entry = session.bank.get(entry_id)
    if not entry or entry["scope"] != session.scope or entry["status"] != "active":
        return None
    rule = decode(entry["text"])
    holdout = rule if isinstance(rule, regression.Regression) else None
    # A different assertion can fail even when the learned test now passes.
    # Require a real recheck before trying the independent suite.
    if holdout:
        if holdout.test not in report.get("regressions", ()):
            return None
    elif not all(hit["fixed"] for hit in recurrences):
        return None
    ws = session.workspace
    after = ws.snapshot("after check repair")
    paths = set(ws._shadow("diff", "--name-only", "-z", before, after).stdout.split("\0")) - {""}
    if not paths or any(_TEST_FILE.search(p) or p.split("/")[-1] in _RUNNER for p in paths):
        return None
    if not holdout and not paths.issubset({hit["path"] for hit in recurrences}):
        return None
    if holdout and (holdout.test in paths or holdout.command_hash != regression.digest(command.encode())):
        return None
    limit = autopilot.settings(session.config)["credit_per_day"]
    if autopilot._credit_runs_today(session.afs) >= limit or session._budget_gate():
        return None
    if not await regression._permit(session, command, "Evaluate this check twice before and twice after repair"):
        return None
    evidence = dict(entry_id=entry_id, before=before, after=after,
                    command_hash=regression.digest(command.encode()),
                    held_out=holdout.test if holdout else None)
    if not session._journal("check_credit_start", evidence):
        return None
    started = asyncio.get_running_loop().time()
    pair = await asyncio.to_thread(compare, ws, before, after, command, holdout)
    evidence["evaluation_ms"] = round((asyncio.get_running_loop().time() - started) * 1000)
    if pair is None:
        session._journal("check_credit_skipped", dict(entry_id=entry_id, reason="inconclusive"))
        return None
    before_pass, after_pass = pair
    if after_pass and report["problems"]:
        return None
    op = session.bank.apply(session.scope, dict(
        operation="EVALUATE", target=entry_id, before_pass=before_pass,
        after_pass=after_pass, **evidence), session.agent_id)
    if not op.accepted:
        return None
    delta = int(after_pass) - int(before_pass)
    session._journal("credit_measurement", dict(
        **evidence, kind="check", delta=delta, with_pass=int(after_pass),
        without_pass=int(before_pass), trials=1, op_id=op.op_id))
    return delta
