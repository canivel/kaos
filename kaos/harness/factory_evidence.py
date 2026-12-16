"""Project-local evidence for model selection and additive regression coverage."""

from __future__ import annotations

from dataclasses import asdict
import re

from kaos.harness import checks, regression

_CATEGORIES = {
    "repair": r"fix|repair|correct|bug|regression",
    "refactor": r"refactor|simplify|rename|restructure",
    "tests": r"tests?|coverage|assertions?",
    "documentation": r"docs?|document|readme",
}


def category(task):
    match = re.search(r"\b(?:" + "|".join(_CATEGORIES.values()) + r")\b", task.lower())
    if match:
        return next(
            name for name, pattern in _CATEGORIES.items() if re.fullmatch(pattern, match[0])
        )
    return "implementation"


def choose(records, task, model, fallback, command):
    """Only compare explicit acceptance results for the same job class and command.

    One observation per model per build, with retries attributed separately.
    Do not turn unreviewed successes, provider errors or policy stops into wins.
    """
    if not command or not fallback or fallback == model:
        raise ValueError("Routing needs two different models and a worker acceptance test.")
    kind = category(task)
    scores = {name: dict(passed=0, trials=0) for name in (model, fallback)}
    for run in records:
        if run["state"] not in ("applied", "failed") or run["mode"] == "off":
            continue
        seen = set()
        for w in run["workers"]:
            if w.get("acceptance") != command or category(w["task"]) != kind:
                continue
            for attempt in w.get("attempts", []):
                name = attempt["model"]
                gate = attempt.get("acceptance")
                if name not in scores or not gate or name in seen or attempt.get("interrupted"):
                    continue
                if attempt.get("served", name) != name or attempt.get("mixed"):
                    continue
                passed = gate["passed"]
                if passed and (run["state"] != "applied" or not attempt.get("passed")):
                    continue
                if not passed and gate["exit"] != 1:
                    continue
                seen.add(name)
                scores[name]["trials"] += 1
                scores[name]["passed"] += int(passed)
    a, b = scores.values()
    enough = min(a["trials"], b["trials"]) >= 2

    def rate(s):
        return (s["passed"] + 1) / (s["trials"] + 2)

    switch = enough and rate(b) - rate(a) >= 0.15
    reason = (
        "Higher acceptance rate"
        if switch
        else "Keep first choice until both models have two trials"
        if not enough
        else "No clear advantage for the alternate"
    )
    return dict(
        category=kind,
        preferred=model,
        alternate=fallback,
        scores=scores,
        selected=fallback if switch else model,
        reason=reason,
    )


def extension(source, bank, files, proof, command, base):
    """Check that a new counterexample expands an existing local regression.

    Keep each test independent. Require a single shared implementation path,
    the old proof, its original failure, and two green baseline controls.
    Only local immutable snapshots may supply the older evidence.
    """
    paths = [p for p in files if p != proof["path"]]
    if len(paths) != 1:
        return None
    for old, item in checks.entries(bank, source.scope):
        if (
            not isinstance(old, regression.Regression)
            or old.command_hash != proof["rule"]["command_hash"]
        ):
            continue
        if old.label == proof["rule"]["label"] or old.test == proof["path"]:
            continue
        data = regression._read(source.root, old.test)
        if not data or regression.digest(data) != old.content_hash:
            continue
        for event in bank.trace(item["entry_id"]).get("events", []):
            prev = event["payload"]
            if (
                event["event_type"] != "check_proof"
                or event["agent_id"] != item["source_session"]
                or prev.get("rule") != asdict(old)
                or prev.get("path") != old.test
                or prev.get("before_failures") != 2
                or prev.get("after_passes") != 2
            ):
                continue
            before, after = prev.get("snapshot"), prev.get("corrected")
            if not all(
                isinstance(x, str)
                and re.fullmatch(r"[0-9a-f]{40,64}", x)
                and source.has_snapshot(x)
                for x in (before, after)
            ):
                continue
            changed = source._shadow(
                "diff", "--no-renames", "--name-only", "-z", before, after
            ).stdout.split("\0")
            if paths[0] not in changed or old.test not in changed:
                continue
            if prev.get("implementation", paths[0]) != paths[0]:
                continue
            if "implementation" not in prev and set(changed) - {"", old.test, paths[0]}:
                continue
            if regression._validate(source, before, after, command, old, data) != old:
                continue
            for _ in range(2):
                if not regression.passed(regression._run(source, base, command)):
                    return None
            return dict(
                parent=item["entry_id"],
                title=old.title,
                test=old.test,
                revision=prev.get("extension", {}).get("revision", 1) + 1,
                original_failures=2,
                original_passes=2,
                baseline_passes=2,
            )
    return None
