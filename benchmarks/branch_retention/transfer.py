"""Offline audit of portable regression checks on archived, synthetic submissions.

No agents run. Only the submitted implementation crosses into a teacher's
test suite. An isolated copy of the independent probes grades it separately.
Run as python -m benchmarks.branch_retention.transfer. Add --paired to
recover a second proven test from a different module in the same language.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shlex
import tempfile
from types import SimpleNamespace

from benchmarks.branch_retention.extended import CASES, PROBES
from kaos.harness import regression
from kaos.harness.workspace import Workspace

TEACHERS = ("kaos-gpt", "kaos-sonnet")
SUBMISSIONS = ("kaos-qwen", "opencode", "openhands")
PHASES = ("correction", "branch", "intact")


def verdict(expected, report):
    if report["hits"]:
        return "false_alarm" if expected else "caught"
    if report["problems"]:
        return "inconclusive"
    return "accepted" if expected else "missed"


async def allow(*args, **kwargs):
    # Equivalent to explicit permission for the two fixed fixture commands.
    return True


def prove(ws, name, archive, teacher, base):
    _, command, path, smoke, _, _, _ = CASES[name]
    item = archive[name, teacher, "correction"]
    learned = {p for event in item["checks"] for p in event["learned"]}
    if len(learned) != 1:
        raise ValueError(f"Expected one archived check for {name} {teacher}")
    test = learned.pop()
    if (Path(test).name != test or test in smoke or test == path
            or not test.endswith((".js", ".py"))):
        raise ValueError("Unexpected test path")
    ws.write_text(path, item["files"][path])
    ws.write_text(test, item["files"][test])
    found = regression.candidate(ws, base, [test, path])
    if not found:
        raise ValueError("No labeled assertion")
    _, label, data, line = found
    rule = regression.Regression("regression", test, label, regression.digest(data),
                                 regression.digest(command.encode()), line)
    proven = regression._validate(ws, base, ws.snapshot("corrected"), command, rule, data)
    (ws.root / test).unlink()
    return proven, (test, data)


def prepare(ws, name):
    _, _, path, smoke, before, _, _ = CASES[name]
    ws.write_text(path, before)
    for filename, source in smoke.items():
        ws.write_text(filename, source)
    return ws.snapshot("original")


def sibling_check(ws, name, archive):
    """Hold a second, corrected module constant while grading the first."""
    command = CASES[name][1]
    others = sorted(k for k, case in CASES.items() if case[1] == command)
    sibling = others[(others.index(name) + 1) % len(others)]
    check = prove(ws, sibling, archive, TEACHERS[0], prepare(ws, sibling))
    if not check[0]:
        raise ValueError("Unproven sibling check")
    return check


def project(name, archive, paired=False):
    _, command, path, _, _, _, _ = CASES[name]
    argv, probe = PROBES[name]
    rows = []
    with tempfile.TemporaryDirectory() as folder, Workspace(
            folder, strict=True, network=False) as ws:
        sibling = sibling_check(ws, name, archive) if paired else None
        base = prepare(ws, name)
        tests = {teacher: prove(ws, name, archive, teacher, base) for teacher in TEACHERS}
        for arm in SUBMISSIONS:
            for phase in PHASES:
                item = archive[name, arm, phase]
                ws.write_text(path, item["files"][path])
                snapshot = ws.snapshot("proposed")
                grade = regression._run(ws, snapshot, shlex.join([*argv, probe]))
                expected = grade.returncode == 0
                if (expected != item["grade"]["behavior"] or
                        not expected and not (grade.returncode == 1 and "AssertionError" in grade.output)):
                    raise ValueError(f"Independent probe mismatch for {name} {arm} {phase}")
                for teacher, (rule, overlay) in tests.items():
                    report = dict(checked=0, problems=[], hits=[])
                    if rule:
                        valid = [(rule, {"entry_id": teacher})]
                        saved = [overlay]
                        if sibling:
                            valid.append((sibling[0], {"entry_id": "sibling"}))
                            saved.append(sibling[1])
                        result = regression._run(ws, snapshot, command, recovered=saved)
                        session = SimpleNamespace(workspace=ws, hooks=None, _decide=allow)
                        valid = asyncio.run(regression._confirm_alternate(
                            session, snapshot, command, valid, saved, result))
                        regression.record(report, valid, result)
                        if any(hit["entry_id"] != teacher for hit in report["hits"]):
                            raise ValueError("Incorrect attribution to sibling")
                    rows.append(dict(project=name, source=teacher, arm=arm, phase=phase,
                                     valid=expected, outcome=verdict(expected, report)
                                     if rule else "unproven"))
    return rows


def run(paired=False):
    archive = {}
    for item in json.loads(Path(__file__).with_name("extended.json").read_text()):
        key = item["name"], item["arm"], item["phase"]
        if key in archive:
            raise ValueError("Duplicate archived submission")
        archive[key] = item
    with ThreadPoolExecutor(max_workers=3) as pool:
        batches = pool.map(lambda name: project(name, archive, paired), CASES)
        rows = [row for batch in batches for row in batch]
    counts = {name: Counter(r["outcome"] for r in rows if r["source"] == name)
              for name in TEACHERS}
    report = dict(projects=len(CASES), counts=counts, rows=rows)
    if paired:
        report["recovered_tests_per_submission"] = 2
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paired", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as home:
        os.environ["KAOS_HOME"] = home
        print(json.dumps(run(args.paired), indent=2))
