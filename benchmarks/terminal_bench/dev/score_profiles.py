"""Check Harbor outputs and export scores only. Never publish raw jobs or transcripts."""
import argparse
from contextlib import closing
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def score(path, checksums, budgets):
    result = read(path)
    job = path.parents[1].name
    task = result["task_name"].split("/")[-1]
    error = (result.get("exception_info") or {}).get("exception_type")
    if result["task_checksum"] != checksums[task] or result["config"]["agent_timeout_multiplier"] != 0.4:
        raise ValueError(f"Task or budget changed for {job}")
    if error not in (None, "AgentTimeoutError"):
        raise ValueError(f"Unclassified infrastructure or agent error in {job}: {error}")
    span = result["agent_execution"]
    elapsed = datetime.fromisoformat(span["finished_at"]) - datetime.fromisoformat(span["started_at"])
    reward = ((result.get("verifier_result") or {}).get("rewards") or {}).get("reward")
    usage = result.get("agent_result") or {}
    agent = result["agent_info"]
    row = dict(job=job, task=task, checksum=checksums[task], result_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
               agent=agent["name"], model=agent["model_info"]["name"], version=agent.get("version"),
               seconds=round(elapsed.total_seconds(), 2), error=error, reward=reward,
               solved=not error and reward == 1, input_tokens=usage.get("n_input_tokens"),
               output_tokens=usage.get("n_output_tokens"))
    if error:
        return row
    verifier = path.parent / "verifier"
    if (not result.get("reward_valid", True) or reward not in (0, 1)
            or float((verifier / "reward.txt").read_text()) != reward):
        raise ValueError(f"Invalid reward for {job}")
    summary = read(verifier / "ctrf.json")["results"]["summary"]
    if (summary["tests"] <= 0 or summary["passed"] + summary["failed"] != summary["tests"]
            or (reward == 1) != (summary["passed"] == summary["tests"])):
        raise ValueError(f"Inconsistent test summary and reward for {job}")
    row.update(tests=summary["tests"], passed=summary["passed"])
    if agent["name"] == "kaos":
        flags = result["config"]["agent"]["kwargs"]
        model_file = "efficient.kaos.yaml"
        if row["model"] == "qwen":
            model_file = ("qwen-penalty.kaos.yaml" if job.endswith("-penalty") else
                          "qwen-direct.kaos.yaml" if job.endswith("-direct") else "qwen.kaos.yaml")
        allowed_files = {model_file}
        if model_file == "qwen.kaos.yaml":
            allowed_files.add("local.yaml")
        if Path(flags["kaos_config"]).name not in allowed_files:
            raise ValueError(f"Unexpected model config in {job}")
        row["model_config"] = model_file
        row["steps_per_turn"] = int(flags.get("max_iterations", 500))
        logs = path.parent / "agent"
        details = read(logs / "kaos_run.json")
        if details["arm"] != "off" or details["time_budget_sec"] != budgets[task]:
            raise ValueError(f"Unexpected KAOS settings for {job}")
        row.update(profile=details["profile"], stop=details["stop_reason"], retries=details["continues"],
                   calls=details["usage"]["calls"], tools=details["tool_calls"])
        with closing(sqlite3.connect((logs / "kaos.db").as_uri() + "?mode=ro", uri=True)) as db:
            row["tool_seconds"] = round(db.execute(
                "SELECT coalesce(sum(duration_ms),0) FROM tool_calls").fetchone()[0] / 1000, 2)
            row["late_calls"] = db.execute("SELECT count(*) FROM tool_calls WHERE julianday(started_at) > "
                                           "julianday(?)", (span["finished_at"],)).fetchone()[0]
            events = [json.loads(e) for e, in db.execute(
                "SELECT payload FROM events WHERE event_type = 'model_usage'")]
        if row["model"] != "qwen":
            row["served"] = sorted({model for e in events for model in e["detail"]["served"]})
            row["cache_read"] = sum(e["detail"]["cache_read"] for e in events)
            row["list_usd"] = round(sum(e["list_usd"] for e in events), 7)
    elif agent["name"] == "claude-code":
        row.update(served=sorted(usage.get("model_usage") or {}), cache_read=usage.get("n_cache_tokens"),
                   list_usd=round(usage["cost_usd"], 7))
    else:
        raise ValueError(f"Unexpected agent in {job}")
    if row["model"] != "qwen" and row["served"] != ["claude-sonnet-5-5"]:
        raise ValueError(f"Check model identity for {job}")
    return row


def compile_scores(jobs, *, control=False):
    baseline = read(HERE / "desktop-3.3.0-mini.results.json")
    plan = read(HERE / "shell-2026-12-12.json")
    time_limits = dict(zip(plan["tasks"], plan["budgets_seconds"], strict=True))
    checksums = {r["task"]: r["checksum"] for r in baseline["trials"]}
    trials = [score(p, checksums, time_limits) for p in sorted(jobs.resolve().glob("*/*__*/result.json"))]
    groups = {}
    arms = [("claude", "", None), ("kaos", "", "shell"), ("kaos", "-2", "shell"),
            ("kaos", "-sample", "sampled"), ("kaos", "-sample-2", "sampled"),
            ("local", "", "shell"), ("local", "-script", "script"), ("local", "-penalty", "script"),
            ("local", "-direct", "direct")]
    if control:
        arms = [("local", "-direct", "direct")]
    for arm, suffix, profile in arms:
        ids = [f"{arm}-{tag}{suffix}" for tag in ("log", "async", "vim")]
        rows = [r for r in trials if r["job"] in ids]
        expected = dict(zip(ids, time_limits, strict=True))
        agent = "claude-code" if arm == "claude" else "kaos"
        if (sorted(r["job"] for r in rows) != sorted(ids)
                or any(r["task"] != expected[r["job"]] or r["agent"] != agent or
                       (r["model"] == "qwen") != (arm == "local") or
                       (not r["error"] and r.get("profile") != profile) for r in rows)):
            raise ValueError(f"Missing, duplicate or unexpected trials for {ids}")
        expected_steps = {"direct": 3, "script": 6}.get(profile, 500)
        if any(r.get("steps_per_turn", expected_steps) != expected_steps for r in rows):
            raise ValueError(f"Unexpected step limits for {ids}")
        groups[arm + suffix] = dict(jobs=ids, solved=sum(r["solved"] for r in rows),
                                    passed=sum(r.get("passed", 0) for r in rows),
                                    seconds=float(sum(Decimal(str(r["seconds"])) for r in rows)))
    if len(trials) != len(arms) * 3:
        raise ValueError("Unexpected jobs. Account for all attempts.")
    if control:
        control_plan = read(HERE / "local-control-2026-12-12.json")
        return dict(registration="eca52b1", local_model=control_plan["model"],
                    local_revision=control_plan["revision"], groups=groups, trials=trials)
    return dict(registrations={"shell": "0958825", "script": "57b080a", "sampled": "596c0ca", "penalty": "95f04fa", "direct": "3fed61d"},
                baseline=plan["reference"], local_revision=baseline["metadata"]["model_revision"],
                timing="Harbor agent execution, seconds. Setup and grading excluded.",
                groups=groups, trials=trials)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", type=Path)
    parser.add_argument("--control", action="store_true", help="score the separate larger-model jobs")
    args = parser.parse_args()
    print(json.dumps(compile_scores(args.jobs, control=args.control), indent=2))
