"""Run or replay a frozen Kaos/OpenCode cohort. No selective retries."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess

from archive import check
import confirmation
import independent
from run import RUN, TASKS, run, serve, trial
import transfer

ARMS = ("kaos", "opencode")


def schedule(tasks):
    for i, task in enumerate(tasks):
        for order, arm in enumerate(ARMS if i % 2 == 0 else ARMS[::-1], 1):
            yield task, arm, order


def checks(folder):
    path = folder / "home/state.db"
    if not path.exists():
        return []
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        records = db.execute("SELECT text, source_events FROM memory_bank "
                             "WHERE kind='check' AND status='active'").fetchall()
    return [rule for text, events in records if (rule := json.loads(text)).get("kind") == "regression"
            and json.loads(events)]


def verified(row):
    for rule in row.get("checks", []):
        data = row["files"][rule["test"]].encode()
        assert rule["content_hash"] == hashlib.sha256(data).hexdigest()
        command = trial.CASES[row["task"]][1]
        assert rule["command_hash"] == hashlib.sha256(command.encode()).hexdigest()
        assert ("KAOS_EXPECT:" + rule["label"]).encode() in data
    return bool(row.get("checks"))


def price(row):
    return row["input"] * 7 + row["output"] * 28


def wins(rows, group, metric):
    best = {}
    for r in rows:
        if r["passed"]:
            best[r["task"]] = min(best.get(r["task"], float("inf")), metric(r))
    return sum(r["passed"] and metric(r) == best[r["task"]] for r in group)


def summarize(rows):
    for arm in ARMS:
        group = [r for r in rows if r["harness"] == arm]
        n = sum(r["passed"] for r in group)
        protected = sum(r["passed"] and r["grade"]["protected"] for r in group)
        inputs, outputs, seconds, startup, calls = (
            sum(r[key] for r in group) for key in ("input", "output", "seconds", "startup", "calls"))
        cents = (inputs * 7 + outputs * 28) / 1e6
        stats = dict(tasks=len(group), fixed=n, protected=protected, calls=calls,
                     input=inputs, output=outputs, seconds=round(seconds, 3), cents=round(cents, 5))
        stats.update(fastest=wins(rows, group, lambda r: r["seconds"]), cheapest=wins(rows, group, price))
        if n:
            stats.update(seconds_per_fix=round(seconds / n, 3),
                         after_first_request_per_fix=round((seconds - startup) / n, 3),
                         cents_per_fix=round(cents / n, 5))
        if arm == "kaos":
            stats["verified_rules_on_completed_fixes"] = sum(verified(r) and r["passed"] for r in group)
        print(arm, json.dumps(stats), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cohort", choices=("original", "transfer", "independent", "confirmation"))
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    tasks = TASKS
    if args.cohort == "transfer":
        transfer.install(trial)
        tasks = transfer.TASKS
    if args.cohort == "independent":
        independent.install(trial)
        tasks = independent.TASKS
    if args.cohort == "confirmation":
        confirmation.install(trial)
        tasks = confirmation.TASKS
    if args.replay:
        rows = json.loads(args.replay.read_text())["runs"]
    else:
        if not os.environ.get("RUN") or not RUN.is_absolute():
            parser.error("Set RUN to a fresh absolute directory")
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        if subprocess.check_output(["git", "status", "--porcelain"]):
            parser.error("Commit the tested code before running the pair")
        stamp = RUN / "protocol.json"
        protocol = dict(commit=head, cohort=args.cohort)
        if stamp.exists():
            assert json.loads(stamp.read_text()) == protocol
        else:
            assert not list(RUN.glob("*/*/record.json"))
            stamp.write_text(json.dumps(protocol))
        gateway = serve()
        rows = []
        for name, arm, order in schedule(tasks):
            folder = RUN / name / arm
            if (folder / "agent.log").exists() and not (folder / "record.json").exists():
                raise RuntimeError(f"Incomplete record for {name}/{arm}. Inspect the logs before resuming.")
            run(gateway, arm, name, order)
            r = json.loads((folder / "record.json").read_text())
            if arm == "kaos":
                r["checks"] = checks(folder)
                print("Verified check stored:", verified(r), flush=True)
            rows.append(r)
        assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == head
        assert not subprocess.check_output(["git", "status", "--porcelain"])
        (RUN / "paired.json").write_text(json.dumps(dict(**protocol, runs=rows), indent=2) + "\n")
    assert [(r["task"], r["harness"], r["order"]) for r in rows] == list(schedule(tasks))
    for row in rows:
        assert 0 <= row["startup"] <= row["seconds"]
        check(row)
    summarize(rows)


if __name__ == "__main__":
    main()
