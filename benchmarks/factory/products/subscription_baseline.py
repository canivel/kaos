"""Separate Claude Code baseline for the private transfer suite. Requires native login."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from compare import fingerprint, grade, matched
from module_report import signature
from outcome_controls import OUTCOMES, score
from transfer_dec17 import TASKS, report  # noqa: F401 (original suite for offline checks)

MODEL = "claude-opus-5-5"
LIMIT = 24
SECONDS = 180
BASE = [
    "claude",
    "--safe-mode",
    "--restricted",
    "--no-chrome",
    "--no-session-persistence",
    "--strict-mcp-config",
    "--permission-mode",
    "dontAsk",
    "--model",
    MODEL,
    "--max-turns",
    str(LIMIT),
    "--output-format",
    "json",
]


def environment(root):
    env = {
        k: os.environ[k]
        for k in ("HOME", "USER", "LOGNAME", "PATH", "LANG", "TMPDIR")
        if k in os.environ
    }
    return dict(env, PWD=str(root), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")


def subscription(root):
    env = environment(root)
    auth = json.loads(
        subprocess.check_output(
            ["claude", "auth", "status", "--json"], env=env, cwd=root, timeout=20
        )
    )
    if not (
        auth.get("loggedIn")
        and auth.get("authMethod") == "claude.ai"
        and auth.get("subscriptionType") == "max"
    ):
        raise RuntimeError("Expected signed-in Claude Max")
    usage = json.loads(
        subprocess.check_output(
            [*BASE, "--tools", "", "-p", "/usage"], env=env, cwd=root, timeout=30
        )
    )
    text = usage.get("result", "")
    if (
        usage.get("is_error")
        or usage.get("num_turns") != 0
        or "currently using your subscription" not in text.lower()
    ):
        raise RuntimeError("Included usage not confirmed")
    if any(int(n) >= 95 for n in re.findall(r"(\d+)% used", text)):
        raise RuntimeError("Low subscription quota")


def command(case):
    goal = (
        case.goal
        + " Implement all contracts in README.md. Edit only "
        + ", ".join(case.files)
        + ". Do not modify tests. Verify with python3 -B smoke.py and the combined result with python3 -B acceptance.py."
    )
    settings = dict(
        sandbox=dict(
            enabled=True,
            autoAllowBashIfSandboxed=False,
            allowUnsandboxedCommands=False,
            network=dict(allowedDomains=[]),
        ),
        permissions=dict(deny=["Edit(./smoke.py)", "Edit(./acceptance.py)", "Edit(./README.md)"]),
    )
    return [
        *BASE,
        "--settings",
        json.dumps(settings),
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash",
        "--allowedTools",
        "Read",
        "Glob",
        "Grep",
        "Edit",
        "Write",
        "Bash(python3 -B smoke.py)",
        "Bash(python3 -B acceptance.py)",
        "-p",
        goal,
    ]


def parse(path):
    for line in reversed(path.read_text(errors="replace").splitlines()):
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if data.get("type") == "result":
                return data
    raise RuntimeError("Missing result. Inspect the local log before continuing.")


def one(folder, key, case):
    root = folder / "project"
    folder.mkdir(mode=0o700)
    case.seed(root)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subscription(root)
    initial = fingerprint(root)
    print("Start", key, flush=True)
    code, seconds, _ = matched.measure(
        command(case), environment(root), root, folder / "result.log", SECONDS
    )
    data = parse(folder / "result.log") if code != 124 else {}
    models = list(data.get("modelUsage", {}))
    if code != 124 and not any(k.startswith(MODEL) for k in models):
        raise RuntimeError("No confirmed Opus 5.5 usage. Stopping.")
    checks = grade(root, case, initial)
    submitted = {
        k: (root / k).read_text()
        for k in case.files
        if (root / k).is_file()
        and not (root / k).is_symlink()
        and (root / k).stat().st_size < 256000
    }
    (folder / "submission.json").write_text(json.dumps(submitted))
    if checks.get("scope") and checks != score(key, submitted):
        raise RuntimeError("Clean regrade differed")
    usage = data.get("usage", {})
    passed = (
        code == 0
        and data.get("subtype") == "success"
        and not data.get("is_error")
        and all(checks.values())
    )
    row = dict(
        task=key,
        contract=signature(case),
        models=models,
        exit=code,
        seconds=seconds,
        checks=checks,
        turns=data.get("num_turns"),
        status=data.get("subtype", "timeout"),
        passed=passed,
        usage={
            k: usage[k]
            for k in (
                "input_tokens",
                "output_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
            )
            if k in usage
        },
        denials=len(data.get("permission_denials", [])),
    )
    (folder / "score.json").write_text(json.dumps(row))
    print(key, passed, seconds, row["turns"], flush=True)
    if (
        re.search(
            r"rate.limit|extra usage|insufficient credit|subscription limit|overage",
            str(data.get("result", "")),
            re.I,
        )
        and not passed
    ):
        raise RuntimeError("Check subscription status")
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("run", type=Path)
    p.add_argument("--run-subscription", action="store_true")
    p.add_argument("--suite", choices=["transfer", "decisions"], default="transfer")
    args = p.parse_args()
    from transfer_regrade import task_set, collect

    tasks = task_set(args.suite)
    root = args.run.resolve()
    if not shutil.which("claude"):
        raise RuntimeError("Claude Code required")
    with tempfile.TemporaryDirectory() as tmp:
        subscription(Path(tmp))
    if not args.run_subscription:
        print("Confirmed native subscription. No tasks submitted.")
        return
    reference = json.loads((root / "scores.json").read_text())
    report(reference, tasks, limit=LIMIT)
    dest = root / "claude-opus55"
    dest.mkdir(mode=0o700, exist_ok=True)
    OUTCOMES.update(tasks)
    records = []
    for key, case in tasks.items():
        folder = dest / key
        existing = folder / "score.json"
        row = json.loads(existing.read_text()) if existing.is_file() else one(folder, key, case)
        if row["contract"] != signature(case) or row["task"] != key:
            raise RuntimeError("Contract changed")
        records.append(row)
    (dest / "summary.json").write_text(json.dumps(records, indent=2))
    regraded = collect(root, tasks)
    (root / "regrade.json").write_text(json.dumps(regraded, indent=2))
    native = [row for row in regraded if row["arm"] == "claude-opus55"]
    print("Original directory checks", sum(r["passed"] for r in records), "of", len(records))
    print("Ignoring empty directories", sum(r["completed"] for r in native), "of", len(native))


if __name__ == "__main__":
    main()
