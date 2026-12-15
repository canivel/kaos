"""Versioned Factory procedures for local, explicitly approved forecast runs."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from kaos.harness import forecast

KEY = "factory.demand.v1"
VERSION = "demand/1"
STAGES = (
    ("Objective", "Define the prediction time, units and error limits."),
    ("Data audit", "Pin the input and reserve the final dates for testing."),
    ("Exploration", "Measure training gaps and typical hourly use."),
    ("Baseline", "Replay the same hour from one week earlier."),
    ("Training", "Compare three local models over 12 validation weeks."),
    ("Holdout", "Require lower overall error and no worse evening error."),
    ("Serving", "Reload the winner and replay a delayed reading."),
    ("Monitoring", "Test a drift alert and restore the baseline in memory."),
)


def recommend(goal, cwd, choice="auto"):
    if choice not in ("auto", "general", "demand") or not isinstance(goal, str):
        raise ValueError("Choose auto, general or demand.")
    root = Path(cwd or ".")
    path = root / "demand.csv"
    match = bool(
        re.search(r"\b(forecast\w*|predict\w*)\b", goal, re.I)
        and re.search(r"\b(electric\w*|energy|power|kw|load)\b", goal, re.I)
    )
    mixed = bool(re.search(r"\b(dashboard|saas|game|mobile|billing)\b", goal, re.I))
    try:
        sample = path.is_file() and not path.is_symlink()
        empty = not any(p.name not in {".git", ".kaos"} for p in root.iterdir())
    except OSError:
        sample = empty = False
    selected = choice
    if choice == "auto":
        selected = "demand" if match and (empty or sample) and not mixed else "general"
    return dict(
        workflow=selected,
        reason="Manual selection"
        if choice != "auto"
        else (
            "Power forecast requested with demand.csv"
            if sample
            else "Power forecast in an empty project"
        )
        if selected == "demand"
        else "Use General or choose a workflow explicitly.",
        project_data=sample,
        version=VERSION if selected == "demand" else None,
        stages=STAGES if selected == "demand" else [],
        model_calls=0 if selected == "demand" else None,
    )


def prepare(source, cwd):
    data = forecast.read_data(source, cwd)
    plan = dict(
        version=VERSION,
        source=source,
        budget=dict(model_calls=0, max_rows=100000, network=False),
        provenance="doi:10.24432/C58K54 · CC BY 4.0" if source != "project" else "Local demand.csv",
        acceptance=dict(metric="mae_kw", peak=[17, 21], min_coverage=0.8, drift_factor=1.25),
        sha256=data[-1],
        stages=STAGES,
        split=data[3],
        train_end=data[2],
        cwd=str(Path(cwd).resolve()) if source == "project" else "",
    )
    plan["lock"] = forecast.digest(json.dumps(plan, sort_keys=True).encode())
    return plan, data


def get(afs, rid):
    record = afs.get_state_or(rid, KEY)
    if not record or record.get("id") != rid:
        raise ValueError("Unknown forecast.")
    return record


def history(afs):
    rows = afs.conn.execute(
        "SELECT agent_id FROM state WHERE key=? ORDER BY updated_at DESC LIMIT 12", (KEY,)
    )
    return [
        {k: r[k] for k in ("id", "updated", "source", "state")}
        for r in (get(afs, x[0]) for x in rows)
    ]


def predict(afs, rid, weekday, week):
    r = get(afs, rid)
    if (
        r["state"] != "review"
        or forecast.digest(r["artifact"].encode()) != r["steps"][4]["artifact_hash"]
    ):
        raise ValueError("No verified model for this run.")
    return forecast.serve(r["artifact"], weekday, week)


class ForecastRun:
    def __init__(self, afs, source, cwd, lock):
        plan, data = prepare(source, cwd)
        if lock != plan["lock"]:
            raise ValueError("Inputs changed. Review the plan again.")
        self.afs = afs
        self.iterator = forecast.pipeline(data)
        self.record = dict(
            **plan, id=afs.spawn("factory-demand"), steps=[], state="running", elapsed_ms=0
        )
        self.save()

    def save(self):
        r = self.record
        r["updated"] = time.time()
        self.afs.set_state(r["id"], KEY, r)
        if r["state"] == "review":
            self.afs.complete(r["id"])
        elif r["state"] != "running":
            self.afs.fail(r["id"], r.get("error", "Stopped by user"))
        return r

    def advance(self, index, stop=False):
        r = self.record
        if r["state"] != "running" or index != len(r["steps"]):
            raise ValueError("This step is no longer active.")
        start = time.monotonic()
        if stop:
            r.update(state="stopped")
            self.iterator.close()
        else:
            try:
                item = next(self.iterator)
                if "artifact" in item:
                    r["artifact"] = item.pop("artifact")
                r["steps"].append(item)
                if item.get("passed") is False:
                    r.update(state="blocked", error=item["summary"])
                elif len(r["steps"]) == len(STAGES):
                    r.update(state="review")
            except (ValueError, ArithmeticError) as e:
                r.update(state="blocked", error=str(e))
        r["elapsed_ms"] += round((time.monotonic() - start) * 1000, 3)
        return self.save()


async def handle(factory, data):
    import asyncio

    action = data["action"]
    source, cwd = data.get("source", "sample"), data.get("cwd") or "."
    afs = factory.afs
    if action == "workflow":
        return await asyncio.to_thread(
            recommend, data.get("goal", ""), cwd, data.get("choice", "auto")
        )
    if action == "demand_history":
        return {"runs": history(afs)}
    if action == "demand_plan":
        plan, _ = await asyncio.to_thread(prepare, source, cwd)
        return plan
    rid = data.get("id")
    if action == "demand_predict":
        return {"kw": predict(afs, rid, data["weekday"], data["week"])}
    if not hasattr(factory, "forecast_lock"):
        factory.forecast_lock = asyncio.Lock()
    async with factory.forecast_lock:
        run = getattr(factory, "forecast_run", None)
        if action == "demand_start":
            if data.get("approved") is not True:
                raise ValueError("Review and approve this forecast first.")
            if run and run.record["state"] == "running":
                raise ValueError("Finish or stop the open forecast first.")
            factory.forecast_run = await asyncio.to_thread(
                ForecastRun, afs, source, cwd, data.get("lock")
            )
            return factory.forecast_run.record
        if action == "demand_show":
            r = get(afs, rid)
            if r["state"] == "running" and (not run or run.record["id"] != rid):
                r.update(state="interrupted", error="The previous session ended. Start a new run.")
            return r
        if action in ("demand_step", "demand_stop") and run and run.record["id"] == rid:
            return await asyncio.to_thread(run.advance, data["index"], action == "demand_stop")
        raise ValueError("Reopen the active forecast.")
