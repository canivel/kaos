"""Run in a disposable environment from the repo root. This executes the submitted functions."""

import datetime as dt
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path.cwd() / "benchmarks/matched"))
from paired import confirmation, trial  # noqa: E402

confirmation.install(trial)
root = Path(__file__).resolve().parent
seed = 19177
rng = random.Random(seed)
n = rng.randint
pick = rng.choice


def inputs():
    points = [n(1, 8) for _ in range(n(0, 9))]
    limit = n(1, 40)
    start = dt.datetime(2024, 4, 1, tzinfo=dt.timezone.utc) + dt.timedelta(minutes=n(-2000, 2000))
    tz = dt.timezone(dt.timedelta(hours=n(-8, 9)))
    jobs = list("abcde")[: n(0, 5)]
    cap = n(1, 99)
    base = "abcdeXYZ"
    edits = []
    for _ in range(n(0, 4)):
        i = n(0, len(base) - 1)
        edits.append([i, n(i + 1, len(base)), pick(["", "xyz", "!"])])
    return dict(
        delivery=[[[pick("abc"), bool(n(0, 1))] for _ in range(n(0, 8))]],
        backoff=[n(0, 80)],
        discount=[n(0, 10000)],
        labels=[
            [
                pick(["", "  ", " A ", "b", "  C", "c", "A", " B", "B", "x y", "xy"])
                for _ in range(n(0, 9))
            ]
        ],
        playlist=[points, limit],
        calendar=[start.astimezone(tz).isoformat()],
        builds=[{i: [v for v in jobs if n(0, 5) == 0] for i in jobs}],
        counters=[[pick([None, n(0, cap), cap, 0]) for _ in range(n(0, 10))], cap],
        versions=[
            [[pick("abc"), n(0, 5), pick([None, 0, 2, 4, 6])] for _ in range(n(0, 10))],
            n(0, 7),
        ],
        percentile=[[n(-40, 100) for _ in range(n(0, 12))], n(0, 100)],
        cutoff=[n(0, 35), n(0, 15), [n(0, 50) for _ in range(n(0, 3))]],
        patches=[base, edits],
    )


def run(row, series):
    task = row["task"]
    case = trial.CASES[task]
    data = [s[task] for s in series]
    py = case[2].endswith(".py")
    ext = ".py" if py else ".js"
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / ("subject" + ext)).write_text(row["files"][case[2]])
        (base / ("control" + ext)).write_text(case[6])
        if task == "delivery":
            (base / "roster.py").write_text(case[3]["roster.py"])
        if py:
            import ast

            function = next(
                node.name for node in ast.parse(case[6]).body if isinstance(node, ast.FunctionDef)
            )
            code = """import json,sys,copy
from subject import FUNCTION as a
from control import FUNCTION as b
res=[]
for args in json.load(sys.stdin):
    ref=b(*copy.deepcopy(args))
    try:
        value=a(*args)
        res.append(type(value) is type(ref) and value==ref)
    except Exception:
        res.append(False)
print(json.dumps(res))
""".replace("FUNCTION", function)
            cmd = ["python3", "-B", "-c", code]
        else:
            code = """const a=require('./subject'),b=require('./control'),same=require('node:util').isDeepStrictEqual;
const data=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
console.log(JSON.stringify(data.map(args=>{const ref=b(...structuredClone(args));try{return same(a(...args),ref)}catch{return false}})));"""
            cmd = ["node", "-e", code]
        proc = subprocess.run(
            cmd,
            input=json.dumps(data),
            text=True,
            cwd=base,
            env={"HOME": tmp, "PATH": os.environ["PATH"]},
            timeout=12,
            check=True,
            capture_output=True,
        )
        return [i for i, v in enumerate(json.loads(proc.stdout.strip().splitlines()[-1])) if not v]


if __name__ == "__main__":
    series = [inputs() for _ in range(100)]
    folder = root / "verified" / "confirmation"
    results = []
    for row in json.loads((folder / "paired.json").read_text())["runs"]:
        missed = run(row, series)
        results.append({"task": row["task"], "harness": row["harness"], "missed": missed})
        if missed:
            print(row["task"], row["harness"], len(missed))
    (folder / "additional.json").write_text(
        json.dumps(dict(seed=seed, count=100, results=results), indent=2) + "\n"
    )
