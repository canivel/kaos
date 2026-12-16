"""Choose local previews from build outputs. No project-provided command strings."""

import json


def target(files, read):
    names = set(files)
    if "kaos_preview.py" in names:
        return "python"
    if {"features.py", "model.py", "evaluate.py", "serve.py"} <= names:
        return "forecast"
    if "kaos_web.py" in names:
        return "python-web"
    for name in ("app.py", "server.py"):
        if name in names and "PORT" in read(name) and "127.0.0.1" in read(name):
            return name
    if any(name.endswith(".swift") and "@main" in read(name) for name in files):
        return "ios"
    if any(name.split("/")[-1] == "MainActivity.java" for name in files):
        return "android"
    return None


SAMPLE = {"level_kw": 8.5, "evening_extra_kw": 3.0}
FORECAST = """import json,statistics
from model import predict
from serve import forecast
from evaluate import accept
inputs=json.load(open("kaos_input.json"))
def measurement(h):
    return float(inputs["level_kw"])+float(inputs["evening_extra_kw"])*(17<=h%24<=21)+((h//24)%4)*0.2
rows=[(h,h,measurement(h)) for h in range(192)]
pairs=[(h,measurement(h),*predict(rows,167,h)) for h in range(168,192)]
hours=list(range(192,216))
served=forecast(rows,191,hours,pairs)
assert len(served)==24
metrics={key:statistics.mean(abs(row[1]-row[i]) for row in pairs) for i,key in ((2,"Baseline MAE"),(3,"Candidate MAE"))}
print(json.dumps({"metrics":metrics,"decision":"Candidate" if accept(pairs) else "Baseline","predictions":[{"hour":h%24,"served kW":v,"actual kW":measurement(h)} for h,v in zip(hours,served)]},allow_nan=False))
"""


def _data(value):
    """Only bounded scalar fields are rendered. Reject invalid JSON numbers."""
    if not isinstance(value, dict) or len(value) > 24:
        raise ValueError("Use a JSON object with at most 24 fields.")
    for k, v in value.items():
        if (
            len(k) > 80
            or not isinstance(v, (str, int, float, bool, type(None)))
            or len(str(v)) > 500
        ):
            raise ValueError("Use short names and scalar values in preview rows.")
    json.dumps(value, allow_nan=False)
    return value


def example(runtime, text):
    if runtime == "forecast":
        return SAMPLE
    if runtime == "python" and text and len(text) <= 8000:
        try:
            return _data(json.loads(text))
        except (ValueError, RecursionError):
            pass
    return None


def infer(ws, info, inputs):
    """Run only inside a disposable, offline Factory workspace."""
    runtime = info["runtime"]
    if runtime == "forecast":
        if (ws.root / "kaos_preview.py").exists():
            raise ValueError("A previous preview script exists. Review the project first.")
        ws.write_text("kaos_preview.py", FORECAST)
    if inputs is None:
        inputs = info.get("example")
    if inputs is not None:
        if not info.get("example") or _data(inputs).keys() != info["example"].keys():
            raise ValueError("Keep the original preview input names.")
        ws.write_text("kaos_input.json", json.dumps(inputs, allow_nan=False))
    result = ws.run_argv(["python3", "-B", "kaos_preview.py"], timeout=45)
    if result.returncode:
        raise ValueError("Preview run failed. " + result.output[-420:])
    try:
        report = json.loads(result.output.strip().splitlines()[-1])
        if not isinstance(report, dict):
            raise ValueError
        metrics = _data(report.get("metrics", {}))
        rows = report.get("predictions", [])
        if not isinstance(rows, list) or not (rows or metrics):
            raise ValueError
        return dict(
            metrics=metrics,
            decision=str(report.get("decision") or "")[:120],
            predictions=[_data(row) for row in rows[:50]],
            total=len(rows),
            inputs=inputs,
        )
    except (IndexError, ValueError, RecursionError, TypeError) as exc:
        raise ValueError(
            "End kaos_preview.py with one JSON line containing metrics or predictions (an array of records)."
        ) from exc
