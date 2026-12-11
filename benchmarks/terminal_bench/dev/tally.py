"""Re-derive a comparison's table from its trial folders.

    python tally.py <registration.json> <out-dir> [--json]

One row per trial comes from Harbor's result.json and the agent's own
kaos_run.json and journal; nothing is read from anywhere else. Every trial is
listed, never dropped.

A registration with ``pairs`` ({name: {"with": arm, "without": arm}}) also gets
a paired table: each trial against the trial of the same task and round in the
other arm. A pair in which either trial ended on an error other than the agent
running out of its own time is void and left out (``VOID_EXCEPT``), and listed.
"""

from __future__ import annotations

import glob
import json
import os
import sqlite3
import sys


VOID_EXCEPT = ("AgentTimeoutError",)      # the agent's own doing: a failure, not void


def trials(out_dir: str) -> list[dict]:
    rows = []
    for cell in sorted(glob.glob(os.path.join(out_dir, "round*-*"))):
        rnd, _, arm = os.path.basename(cell).partition("-")
        for d in sorted(glob.glob(os.path.join(cell, "*", "*__*", ""))):
            task = os.path.basename(d.rstrip("/")).split("__")[0]
            row = {"round": rnd, "arm": arm, "task": task, "passed": False, "error": None,
                   "seconds": None, "tool_calls": None, "tokens": None, "usd": 0.0,
                   "checks": None, "reviews": None, "gaps": None, "problems": 0,
                   "profile": None, "models": [], "cut_off": 0}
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
            if not run and (res.get("agent_info") or {}).get("name") not in (None, "kaos"):
                rows.append(other_harness(row, res))
                continue
            usage = run.get("usage") or {}
            row.update(seconds=run.get("seconds"), tool_calls=run.get("tool_calls"),
                       tokens=usage.get("total_tokens"), checks=run.get("checks"),
                       reviews=run.get("reviews"), gaps=run.get("gaps"),
                       problems=len(run.get("problems") or []), profile=run.get("profile"))
            try:
                con = sqlite3.connect(d + "agent/kaos.db")
                models = set()
                for (payload,) in con.execute(
                        "SELECT payload FROM events WHERE event_type = 'model_usage'"):
                    data = json.loads(payload)
                    row["usd"] += data.get("list_usd") or 0.0
                    models.add(data.get("model"))
                row["models"] = sorted(m for m in models if m)
                # commands that outlived their wait and were handed back running
                row["cut_off"] = con.execute(
                    "SELECT COUNT(*) FROM tool_calls WHERE output LIKE '%still running after%'"
                ).fetchone()[0]
                con.close()
            except sqlite3.Error:
                pass
            rows.append(row)
    return rows


def other_harness(row: dict, res: dict) -> dict:
    """A trial of one of Harbor's own agents: what Harbor recorded for it.

    Input tokens there include the cached ones, as KAOS's do (it adds the three
    figures the CLI reports), and the cost is the agent's own estimate at list
    price. Tool calls and cut-off commands are not recorded the same way and
    are left empty.
    """
    info, used = res.get("agent_info") or {}, res.get("agent_result") or {}
    span = res.get("agent_execution") or {}
    try:
        from datetime import datetime
        at = lambda k: datetime.fromisoformat(span[k].replace("Z", "+00:00"))
        row["seconds"] = round((at("finished_at") - at("started_at")).total_seconds(), 1)
    except (KeyError, ValueError, AttributeError):
        pass
    if used.get("n_input_tokens") is not None:
        row["tokens"] = (used.get("n_input_tokens") or 0) + (used.get("n_output_tokens") or 0)
    row["usd"] = used.get("cost_usd") or 0.0
    row["profile"] = info.get("name")
    row["models"] = sorted((used.get("model_usage") or {}).keys()) or [
        m for m in [(info.get("model_info") or {}).get("name")] if m]
    return row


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


def paired(reg: dict, rows: list[dict]) -> dict:
    """Each trial against the same task and round in the other arm."""
    by = {(r["arm"], r["task"], r["round"]): r for r in rows}
    strata = reg.get("strata") or {}
    out = {}
    for name, pair in (reg.get("pairs") or {}).items():
        valid, void = [], []
        for task in reg["tasks"]:
            for rnd in sorted({r["round"] for r in rows}):
                a, b = by.get((pair["with"], task, rnd)), by.get((pair["without"], task, rnd))
                if a is None or b is None:
                    continue
                bad = [f"{x['arm']}: {x['error']}" for x in (a, b)
                       if x["error"] and x["error"] not in VOID_EXCEPT]
                (void if bad else valid).append((task, rnd, a, b, bad))

        def block(items):
            w = [a for _, _, a, _, _ in items]
            wo = [b for _, _, _, b, _ in items]
            usd_w, usd_wo = sum(x["usd"] for x in w), sum(x["usd"] for x in wo)
            tok_w = sum(x["tokens"] or 0 for x in w)
            tok_wo = sum(x["tokens"] or 0 for x in wo)
            ok_w, ok_wo = sum(x["passed"] for x in w), sum(x["passed"] for x in wo)

            def each(total, solved, digits):
                # what a solved task took: failed trials' spending is still spending
                return round(total / solved, digits) if solved else None

            def ratio(a, b):
                return round(a / b, 3) if a is not None and b else None
            return {"pairs": len(items),
                    "tokens_with": tok_w, "tokens_without": tok_wo,
                    "tokens_per_solved_with": each(tok_w, ok_w, 0),
                    "tokens_per_solved_without": each(tok_wo, ok_wo, 0),
                    "tokens_per_solved_ratio": ratio(each(tok_w, ok_w, 0), each(tok_wo, ok_wo, 0)),
                    "usd_per_solved_with": each(usd_w, ok_w, 2),
                    "usd_per_solved_without": each(usd_wo, ok_wo, 2),
                    "usd_per_solved_ratio": ratio(each(usd_w, ok_w, 4), each(usd_wo, ok_wo, 4)),
                    "passed_with": sum(x["passed"] for x in w),
                    "passed_without": sum(x["passed"] for x in wo),
                    "list_usd_with": round(usd_w, 2), "list_usd_without": round(usd_wo, 2),
                    "cost_ratio": round(usd_w / usd_wo, 3) if usd_wo else None,
                    "pairs_cheaper_with": sum(1 for _, _, a, b, _ in items if a["usd"] < b["usd"]),
                    "token_ratio": round(tok_w / tok_wo, 3) if tok_wo else None,
                    "median_seconds_with": median([x["seconds"] for x in w]),
                    "median_seconds_without": median([x["seconds"] for x in wo]),
                    "tool_calls_with": sum(x["tool_calls"] or 0 for x in w),
                    "tool_calls_without": sum(x["tool_calls"] or 0 for x in wo),
                    "cut_off_with": sum(x["cut_off"] for x in w),
                    "cut_off_without": sum(x["cut_off"] for x in wo)}
        out[name] = {**block(valid),
                     "by_stratum": {s: block([i for i in valid if i[0] in tasks])
                                    for s, tasks in strata.items()},
                     "void": [{"task": t, "round": r, "why": bad} for t, r, _, _, bad in void]}
    return out


def main(argv: list[str]) -> int:
    reg = json.load(open(argv[1]))
    data = {"trials": trials(argv[2])}
    data["summary"] = summary(reg, data["trials"])
    data["paired"] = paired(reg, data["trials"])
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
    for name, p in data["paired"].items():
        print(f"{name}: {p['pairs']} valid pairs, {len(p['void'])} void | passed "
              f"{p['passed_with']} with, {p['passed_without']} without | list "
              f"${p['list_usd_with']} against ${p['list_usd_without']} (ratio {p['cost_ratio']}), "
              f"cheaper in {p['pairs_cheaper_with']} pairs | tokens ratio {p['token_ratio']} | "
              f"cut-off commands {p['cut_off_with']} against {p['cut_off_without']}")
        print(f"    per solved task: {p['tokens_per_solved_with']} tokens against "
              f"{p['tokens_per_solved_without']} (ratio {p['tokens_per_solved_ratio']}), "
              f"list ${p['usd_per_solved_with']} against ${p['usd_per_solved_without']} "
              f"(ratio {p['usd_per_solved_ratio']})")
        for s, b in p["by_stratum"].items():
            print(f"    {s:14} {b['pairs']} pairs  passed {b['passed_with']}/{b['passed_without']}"
                  f"  cost ratio {b['cost_ratio']}  cheaper in {b['pairs_cheaper_with']}")
        for v in p["void"]:
            print(f"    void: {v['task']} {v['round']} ({'; '.join(v['why'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
