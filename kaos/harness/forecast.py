"""Day-ahead demand. Pure local procedures. No repository code or network access."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median

DATA = Path(__file__).parents[1] / "ui/static/demand"
PINS = {
    "history": "c2ef9bd53d5f6b9841da976d9bd47e77113add62cd7c604b60d96a9622b9e0e0",
    "holdout": "cdb34c353fdeca3a74b7e9c4600d2fcc2fa4ca2c8b5ff3a5745142b8d11550fd",
}
HOUR = timedelta(hours=1)
FORMAT = "%Y-%m-%dT%H"
BASELINE = "Last week"
CANDIDATES = ("Hourly median", "Weekday median", "Recent blend")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def parse(raw):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    if next(reader, None) != ["hour", "kw"]:
        raise ValueError("Expected exactly two columns, hour and kw.")
    values = []
    for stamp, kw in reader:
        if not values:
            first = datetime.strptime(stamp, FORMAT)
        if stamp != (first + len(values) * HOUR).strftime(FORMAT):
            raise ValueError("Use consecutive hours. Keep missing readings as blank kW values.")
        value = float(kw) if kw else None
        if value is not None and (not math.isfinite(value) or not 0 <= value <= 1e9):
            raise ValueError("Expected a finite, nonnegative kW value up to 1 billion.")
        values.append(value)
        if len(values) > 100000:
            raise ValueError("Limit the series to 100,000 hours.")
    if not values:
        raise ValueError("No observations.")
    return first, values


def read_data(source, cwd):
    if source in ("sample", "peak"):
        pieces = [(DATA / (name + ".csv")).read_bytes() for name in PINS]
        if list(map(digest, pieces)) != list(PINS.values()):
            raise ValueError("The bundled readings have changed.")
        raw = pieces[0] + pieces[1].split(b"\n", 1)[1]
        split = pieces[0].count(b"\n") - 1
        if source == "peak":
            # Fixed disjoint development window from the rolling backtest.
            raw = b"".join(pieces[0].splitlines(keepends=True)[: 1 + split - 28 * 24])
            split -= 56 * 24
    elif source == "project":
        path = Path(cwd) / "demand.csv"
        if path.is_symlink() or not path.is_file():
            raise ValueError("Choose a project with a regular demand.csv file.")
        with path.open("rb") as handle:
            raw = handle.read(4_000_001)
        if len(raw) > 4_000_000:
            raise ValueError("Limit demand.csv to 4 MB.")
        split = None
    else:
        raise ValueError("Select the UCI sample or project data.")
    try:
        first, values = parse(raw)
    except (csv.Error, OverflowError, UnicodeError) as e:
        raise ValueError("Use UTF-8 CSV with valid hourly timestamps.") from e
    if split is None:
        split = len(values) - (first.hour + len(values)) % 24 - 28 * 24
    train_end = split - 84 * 24
    if train_end < 56 * 24:
        raise ValueError("Provide at least 168 complete days of hourly readings.")
    return first, values, train_end, split, digest(raw)


def fit(train, first):
    groups = [[] for _ in range(168)]
    for i, value in enumerate(train):
        if value is not None:
            groups[(first.weekday() * 24 + first.hour + i) % 168].append(value)
    if min(map(len, groups)) < 4:
        raise ValueError("Need at least four training samples per weekday and hour.")
    return {
        "weekday": [median(g) for g in groups],
        "hour": [median(v for g in groups[h::24] for v in g) for h in range(24)],
    }


def available_week(values, origin, delays=None):
    # A bucket becomes visible only after its end AND delivery. Never read a future label.
    if origin < 168 or origin > len(values):
        raise ValueError("Need a full prior week.")
    return [
        values[i] if (delays or {}).get(i, i + 1) <= origin else None
        for i in range(origin - 168, origin)
    ]


def predict(model, method, weekday, week):
    if len(week) != 168 or type(weekday) is not int or not 0 <= weekday <= 6:
        raise ValueError("Supply 168 hourly readings and weekday 0–6.")
    if method not in (BASELINE, *CANDIDATES):
        raise ValueError("Unknown forecast method.")
    out = []
    for h in range(24):
        typical = model["weekday"][weekday * 24 + h]
        if method == BASELINE:
            y = week[h]
        elif method == CANDIDATES[0]:
            y = model["hour"][h]
        elif method == CANDIDATES[1]:
            y = typical
        else:
            recent = [x for x in week[h::24] if x is not None]
            y = (median(recent) + typical) / 2 if recent else typical
        out.append(y)
    return out


def serve(artifact, weekday, week):
    if not isinstance(week, list) or any(
        x is not None and (type(x) not in (int, float) or not 0 <= x <= 1e9) for x in week
    ):
        raise ValueError("Use nonnegative kW numbers or null.")
    obj = json.loads(artifact)
    if obj["version"] != 1:
        raise ValueError("Unknown artifact version.")
    return predict(obj["model"], obj["method"], weekday, week)


def score(values, first, start, stop, model, method):
    errors, peak, series = [], [], []
    for origin in range(start, stop - 23, 24):
        weekday = (first + origin * HOUR).weekday()
        week = available_week(values, origin)
        predictions = predict(model, method, weekday, week)
        for h, y in enumerate(predictions):
            actual = values[origin + h]
            if actual is None or week[h] is None:
                continue
            err = abs(actual - y)
            errors.append(err)
            if 17 <= h <= 21:
                peak.append(err)
            if len(series) < 72:
                series.append([origin + h, actual, week[h], y])
    if len(errors) < 0.8 * ((stop - start) // 24 * 24) or len(peak) < 0.8 * (
        (stop - start) // 24 * 5
    ):
        raise ValueError("Less than 80% paired coverage overall or during peak hours.")
    return dict(method=method, mae=mean(errors), peak=mean(peak), n=len(errors), series=series)


def qualifies(base, candidate):
    return (
        base["n"] == candidate["n"]
        and candidate["mae"] < base["mae"]
        and candidate["peak"] <= base["peak"]
    )


def alarm(reference, current):
    return current > max(1e-9, reference * 1.25)


def pipeline(data):
    first, values, train_end, split, checksum = data

    def date(i):
        return (first + i * HOUR).strftime(FORMAT)

    yield dict(
        summary="Predict the next 24 hours at midnight.",
        facts={
            "Target": "Mean hourly power · kW",
            "Primary metric": "Mean absolute error",
            "Peak guard": "No MAE increase from 17:00 through 21:59",
            "Publication": "Local review only",
        },
    )
    train = values[:train_end]
    yield dict(
        summary=f"{len(values):,} consecutive hourly slots. Test dates reserved.",
        facts={
            "Train": date(0) + " → " + date(train_end - 1),
            "Validate from": date(train_end),
            "Test from": date(split),
            "SHA-256": checksum,
        },
    )
    observed = [x for x in train if x is not None]
    if len(observed) < len(train) * 0.8:
        raise ValueError("More than 20% of training readings are missing.")
    profile = fit(train, first)
    yield dict(
        summary=f"{len(observed):,} training readings. No future values used to fill gaps.",
        facts={
            "Missing hours": len(train) - len(observed),
            "Median kW": round(median(observed), 4),
            "Maximum kW": max(observed),
            "Peak median hour": f"{profile['hour'].index(max(profile['hour'])):02d}:00",
        },
        profile=profile["hour"],
    )
    valid = values[:split]
    baseline = score(valid, first, train_end, split, profile, BASELINE)
    yield dict(
        summary="Use the same hour last week as the reference forecast.",
        facts={"Validation MAE": round(baseline["mae"], 5), "Paired hours": baseline["n"]},
        series=baseline["series"],
    )
    candidates = [score(valid, first, train_end, split, profile, m) for m in CANDIDATES]
    best = min(candidates, key=lambda r: r["mae"])
    artifact = json.dumps(dict(version=1, model=profile, method=best["method"]), sort_keys=True)
    yield dict(
        summary=best["method"] + " selected on validation error.",
        facts={c["method"]: round(c["mae"], 5) for c in candidates},
        series=best["series"],
        artifact_hash=digest(artifact.encode()),
    )
    base = score(values, first, split, len(values), profile, BASELINE)
    test = score(values, first, split, len(values), profile, best["method"])
    passed = qualifies(base, test)
    yield dict(
        summary="Candidate passed both error checks."
        if passed
        else (
            "Evening error increased. Keep last week’s forecast."
            if test["peak"] > base["peak"]
            else "Average error did not fall. Keep last week’s forecast."
        ),
        facts={
            "Paired test hours": test["n"],
            "Baseline peak MAE": round(base["peak"], 5),
            "Candidate peak MAE": round(test["peak"], 5),
        },
        baseline=base["mae"],
        candidate=test["mae"],
        passed=passed,
        series=test["series"],
    )
    if not passed:
        return
    count = 0
    for i in range(split, len(values) - 23, 24):
        weekday = (first + i * HOUR).weekday()
        week = available_week(values, i)
        if serve(artifact, weekday, week) != predict(profile, best["method"], weekday, week):
            raise ValueError("Reloaded predictions differ from batch.")
        count += 24
    # Replay a delayed delivery through the same point-in-time input filter.
    origin_weekday = (first + split * HOUR).weekday()
    early = available_week(values, split, {split - 1: split})
    late = available_week(values, split, {split - 1: split + 1})
    amended = values[:split]
    amended[-1] = 123456.0
    if (
        late[-1] is not None
        or early[-1] != values[split - 1]
        or available_week(amended, split)[-1] != 123456.0
        or serve(artifact, origin_weekday, late)
        != serve(artifact, origin_weekday, available_week(amended, split, {split - 1: split + 1}))
    ):
        raise ValueError("A late observation changed a prediction.")
    yield dict(
        summary=f"{count:,} predictions match after reloading the model.",
        facts={
            "Batch vs serving": "Exact match",
            "Delayed reading": "Excluded",
            "On-time reading": "Eligible",
        },
    )
    rollback = json.dumps(dict(version=1, method=BASELINE, model=profile))
    if serve(rollback, weekday, week) != week[:24]:
        raise ValueError("Rollback did not restore the seasonal baseline.")
    threshold = best["mae"] * 1.25
    if not alarm(best["mae"], threshold + 1):
        raise ValueError("The simulated drift alert did not fire.")
    yield dict(
        summary="Review drift before use."
        if alarm(best["mae"], test["mae"])
        else "Ready for local review. Nothing was deployed.",
        facts={
            "Alert above MAE": round(threshold, 5),
            "Test alert": "Triggered" if alarm(best["mae"], test["mae"]) else "Clear",
            "Simulated drift": "Detected",
            "Rollback replay": "Baseline restored",
        },
        artifact=artifact,
    )
