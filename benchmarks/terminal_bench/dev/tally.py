"""Re-derive a comparison's table from its trial folders.

    python tally.py <registration.json> <out-dir> [--json]

One row per trial comes from Harbor's result.json and the agent's own
kaos_run.json and journal; nothing is read from anywhere else. A trial with an
infrastructure error counts as a failure and is listed, never dropped.
"""

from __future__ import annotations

import glob
import json
import os
import sqlite3
import sys


def trials(out_dir: str) -> list[dict]:
    rows = []
    for cell in sorted(glob.glob(os.path.join(out_dir, "round*-*"))):
        rnd, _, arm = os.path.basename(cell).partition("-")
        for d in sorted(glob.glob(os.path.join(cell, "*", "*__*", ""))):
            task = os.path.basename(d.rstrip("/")).split("__")[0]
            row = {"round": rnd, "arm": arm, "task": task, "passed": False, "error": None,
                   "seconds": None, "tool_calls": None, "tokens": None, "usd": 0.0,
                   "checks": None, "reviews": None, "gaps": None, "problems": 0}
            try:
                res = json.load(open(d + "result.json"))
            except (OSError, ValueError):
                row["error"] = "no result"
                rows.append(row)
                continue
            reward = ((res.get("verifier_result") or {}).get("rewards") or {}).get("reward")
            row["passed"] = reward == 1.0
            row["error"] = (res.get("exception_info") or {}).get("exception_type")
            try:
                run = json.load(open(d + "agent/kaos_run.json"))
            except (OSError, ValueError):
                run = {}
            usage = run.get("usage") or {}
            row.update(seconds=run.get("seconds"), tool_calls=run.get("tool_calls"),
                       tokens=usage.get("total_tokens"), checks=run.get("checks"),
                       reviews=run.get("reviews"), gaps=run.get("gaps"),
                       problems=len(run.get("problems") or []))
            try:
                con = sqlite3.connect(d + "agent/kaos.db")
                for (payload,) in con.execute(
                        "SELECT payload FROM events WHERE event_type = 'model_usage'"):
                    row["usd"] += json.loads(payload).get("list_usd") or 0.0
                con.close()
            except sqlite3.Error:
                pass
            rows.append(row)
    return rows


def median(xs: list[float]) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    mid = len(xs) // 2
    return xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2


def summary(reg: dict, rows: list[dict]) -> dict:
    strata = reg.get("strata") or {}
    by_arm: dict = {}
    for arm in reg["arms"]:
        mine = [r for r in rows if r["arm"] == arm]
        by_arm[arm] = {
            "trials": len(mine), "passed": sum(r["passed"] for r in mine),
            "errors": sum(1 for r in mine if r["error"]),
            "median_seconds": median([r["seconds"] for r in mine]),
            "median_tool_calls": median([r["tool_calls"] for r in mine]),
            "median_tokens": median([r["tokens"] for r in mine]),
            "list_usd": round(sum(r["usd"] for r in mine), 2),
            "by_stratum": {name: f"{sum(r['passed'] for r in mine if r['task'] in tasks)}"
                                 f"/{sum(1 for r in mine if r['task'] in tasks)}"
                           for name, tasks in strata.items()}}
    by_task = {t: {arm: f"{sum(r['passed'] for r in rows if r['arm'] == arm and r['task'] == t)}"
                        f"/{sum(1 for r in rows if r['arm'] == arm and r['task'] == t)}"
                   for arm in reg["arms"]} for t in reg["tasks"]}
    out = {"arms": by_arm, "tasks": by_task}
    for name, (on, off) in (reg.get("factors") or {}).items():
        a = sum(by_arm[x]["passed"] for x in on)
        b = sum(by_arm[x]["passed"] for x in off)
        n = sum(by_arm[x]["trials"] for x in on)
        out.setdefault("factors", {})[name] = {
            "with": a, "without": b, "trials_each": n, "difference": a - b}
    return out


def main(argv: list[str]) -> int:
    reg = json.load(open(argv[1]))
    data = {"trials": trials(argv[2])}
    data["summary"] = summary(reg, data["trials"])
    if "--json" in argv:
        print(json.dumps(data, indent=1))
        return 0
    for arm, s in data["summary"]["arms"].items():
        print(f"{arm:14} {s['passed']}/{s['trials']} passed  errors {s['errors']}  "
              f"median {s['median_seconds']}s, {s['median_tool_calls']} tool calls, "
              f"{s['median_tokens']} tokens  list ${s['list_usd']}  {s['by_stratum']}")
    for name, f in (data["summary"].get("factors") or {}).items():
        print(f"{name}: {f['with']} with, {f['without']} without, of {f['trials_each']} "
              f"trials each: {f['difference']:+d}")
    for task, cells in data["summary"]["tasks"].items():
        print(f"  {task:34} " + "  ".join(f"{a} {v}" for a, v in cells.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
