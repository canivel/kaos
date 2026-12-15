"""Draft verification and scheduling edits. Never run project or model commands."""

from __future__ import annotations

import json
import re
from pathlib import Path

from kaos.harness import autopilot

# Only known target names may become a command. Never copy a script body.
TARGETS = {
    "test:acceptance": "acceptance",
    "acceptance": "acceptance",
    "test:e2e": "e2e",
    "e2e": "e2e",
    "test:integration": "integration",
    "test:smoke": "smoke",
    "test:unit": "unit",
    "lint": "lint",
    "typecheck": "typecheck",
}


def _read(path):
    if path.is_symlink() or not path.is_file():
        return ""
    try:
        with path.open("rb") as stream:
            data = stream.read(256000)
        return data.decode("utf-8") if len(data) < 256000 else ""
    except (OSError, UnicodeError):
        return ""


def discover(root, known="", declined=False):
    root = Path(root)
    if not root.is_dir():
        raise ValueError("Choose an existing project folder.")
    choices = {}
    try:
        scripts = json.loads(_read(root / "package.json") or "{}").get("scripts")
    except (ValueError, AttributeError, RecursionError):
        scripts = None
    if isinstance(scripts, dict):
        manager = next(
            (
                m
                for p, m in (
                    ("pnpm-lock.yaml", "pnpm"),
                    ("yarn.lock", "yarn"),
                    ("bun.lockb", "bun"),
                    ("bun.lock", "bun"),
                )
                if (root / p).is_file()
            ),
            "npm",
        )
        for script, name in {"test": "tests", **TARGETS}.items():
            body = scripts.get(script)
            if isinstance(body, str) and body.strip() and "no test specified" not in body.lower():
                separator = " " if script == "test" and manager != "bun" else " run "
                choices.setdefault(name, manager + separator + script)
    for target in re.findall(
        r"^(test|acceptance|integration|lint|e2e|smoke)\s*:", _read(root / "Makefile"), re.M
    ):
        choices.setdefault("tests" if target == "test" else target, "make " + target)

    def has(name):
        file = root / name
        return not file.is_symlink() and file.is_file()

    if (
        any(has(x) for x in ("pytest.ini", "tox.ini", "conftest.py"))
        or "pytest" in _read(root / "pyproject.toml")
        or (has("pyproject.toml") and (root / "tests").is_dir())
    ):
        prefix = (
            "uv run python -m pytest -q"
            if has("uv.lock")
            else "poetry run pytest -q"
            if has("poetry.lock")
            else "python -m pytest -q"
        )
        choices.setdefault("tests", prefix)
        choices["pytest"] = prefix
    for marker, command in [
        ("Cargo.toml", "cargo test"),
        ("go.mod", "go test ./..."),
        ("pom.xml", "mvn test"),
        ("Package.swift", "swift test"),
    ]:
        if has(marker):
            choices.setdefault("tests", command)
    for filename, role, cmd in (
        ("smoke.py", "tests", "python smoke.py"),
        ("acceptance.py", "acceptance", "python acceptance.py"),
        ("acceptance.cjs", "acceptance", "node acceptance.cjs"),
        ("acceptance.test.js", "acceptance", "node --test acceptance.test.js"),
    ):
        if has(filename):
            choices.setdefault(role, cmd)
    verify = known or ("" if declined else choices.get("tests") or choices.get("unit", ""))
    if known:
        choices["project"] = known
    acceptance = (
        next(
            (
                choices[k]
                for k in ("acceptance", "e2e", "integration", "smoke")
                if k in choices and choices[k] != verify
            ),
            "",
        )
        if verify
        else ""
    )
    return dict(
        verify=verify,
        acceptance=acceptance,
        choices=choices,
        reason="Saved project command"
        if known
        else "Project verification is disabled"
        if declined
        else "Detected from project files"
        if verify
        else "No test target found",
        schedule=dict(delay=0, interval=0, count=1),
    )


def suggestion(afs, root, config):
    from kaos.harness.workspace import scope_key

    scope = scope_key(str(Path(root).resolve()))
    known = autopilot.known_verify(afs, scope, config)
    return discover(root, known or "", autopilot.project_verify(scope)["declined"])


def revise(plan, message, locked=False):
    """Parse only complete requests. Never interpret unknown text as shell input."""
    if not isinstance(message, str) or len(message) > 400:
        raise ValueError("Describe one change in 400 characters or fewer.")
    text = re.sub(r"\s+", " ", message.lower().strip().rstrip(".!?")).removeprefix("please ")
    if text in ("reset", "restore defaults", "use suggested checks", "reset checks"):
        return {k: plan[k] for k in ("verify", "acceptance", "schedule")}
    if text in ("run now", "start now", "start after approval", "run once", "run after approval"):
        return {"schedule": dict(delay=0, count=1, interval=0)}
    timing = re.fullmatch(
        r"(?:(?:run|start|schedule)(?: it| the build| the tests)? )?(in|every) (\d{1,5}) (min(?:ute)?s?|hours?|days?)(?: for (\d{1,2}) (?:times|runs))?",
        text,
    )
    if timing:
        kind, n, unit, count = timing.groups()
        minutes = int(n) * (
            1440 if unit.startswith("day") else 60 if unit.startswith("hour") else 1
        )
        if kind == "every" and not count:
            raise ValueError("Choose a repeat limit, for example ‘every 2 hours for 3 runs’.")
        runs = int(count or 1)
        if (
            not (1 <= minutes <= 43200 and 1 <= runs <= 30)
            or (kind == "every" and (minutes < 5 or runs < 2))
            or (kind == "in" and count)
        ):
            raise ValueError(
                "Use a delay of 1 minute to 30 days or 2–30 runs at least 5 minutes apart."
            )
        return {"schedule": dict(delay=minutes, count=runs, interval=minutes if runs > 1 else 0)}
    if re.fullmatch(
        r"(?:skip|remove|drop|disable|no)(?: the)? (?:final|acceptance|final acceptance)(?: test| check)?s?",
        text,
    ):
        return {"acceptance": ""}
    if text in ("what runs", "when will it run", "show checks", "what will run", "show plan"):
        return {}
    if text in ("browser checks", "show browser checks", "add browser checks", "check the browser"):
        return {"browser": True}
    if text in ("remove new browser check", "remove draft browser check"):
        return {"scenario": None}
    scenario = re.fullmatch(
        r'(?:(?:on )?([\w./-]+\.html)[:,]? )?(?:click ([#.][\w-]+),? then )?expect ([#.][\w-]+) to (?:say|show|contain) "([^"]+)"',
        message.strip(),
        re.I,
    )
    if scenario:
        from kaos.harness.browser import validate

        page, click, expected, value = scenario.groups()
        steps = [{"click": click}] if click else []
        steps.append({"expect": expected, "text": value})
        return {
            "scenario": validate(
                dict(name="Check " + expected, page=page or "index.html", steps=steps)
            )
        }
    target = re.fullmatch(
        r"(?:(use|add|run|set|switch to) )?(?:(?:the )?(final|acceptance|main|test) (?:check|test|command) (?:to )?)?([a-z0-9: ._-]+?)(?: as (?:the )?(final|acceptance|main|test)(?: acceptance)?(?: check| test| command)?)?",
        text,
    )
    if target:
        verb, role, name, suffix = target.groups()
        name = (
            re.sub(r" tests?$", "", name).replace("end to end", "e2e").replace("end-to-end", "e2e")
        )
        options = plan["choices"]
        command = options.get(name) or next(
            (v for v in options.values() if v.lower() == name), None
        )
        if command and not (role and suffix):
            final = (role or suffix) in ("acceptance", "final") or (
                not (role or suffix)
                and (
                    verb == "add"
                    or name in ("acceptance", "integration", "smoke", "e2e", "lint", "typecheck")
                )
            )
            if locked and not final and command != plan["verify"]:
                raise ValueError(
                    "Learning uses your saved project test. Change it in project settings first."
                )
            return {"acceptance" if final else "verify": command}
    raise ValueError(
        "No changes made. Try ‘run in 30 minutes’, ‘show browser checks’ or a listed test target."
    )
