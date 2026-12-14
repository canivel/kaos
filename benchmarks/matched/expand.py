"""Evaluate frozen submissions against additional generated inputs, never used as model context."""

import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from paired import trial, transfer, independent, TASKS

transfer.install(trial)
independent.install(trial)
seed = 38157
count = 100
rng = random.Random(seed)
pick = rng.choice


def n(limit=10):
    return rng.randint(0, limit)


def seq():
    return range(n(12))


def window():
    x = n(60)
    return [x, x + n(35) + 1]


def version():
    component = str(pick([n(99), n(10**24), 2**53 + n(3)]))
    return pick(
        [
            "1.0." + component,
            "2." + component + ".1",
            component + ".0.0",
            "0" + component + ".2.4",
            "v0.1",
            "00.3.1",
        ]
    )


def until():
    return pick([{}, {"ttl": None}, {"ttl": n(5), "created": n(10)}])


def amounts():
    k = 2**53 - 1
    return [pick([-k, k, 1, -1, 3, -2, n(40)]) for _ in seq()]


def route():
    return pick(["/", "/ab", "/A", "/a/b", "/a", "/abc", "/a/c", "/a/c/d", "/b"])


def part():
    return pick(["", "a", "b", "ac", "a|b", "a:b", "b,c", "a,b", "b:c", "a/c", "c", "a_b"])


def tiers():
    return [[v, n()] for v in sorted(set(n(15) + 1 for _ in range(1 + n(6))))]


def words(letters, limit):
    return "".join(pick(letters) for _ in range(n(limit)))


def inputs():
    return {
        "parking": [n(420)],
        "paging": [list(range(n(92))), 1 + n(7)],
        "stock": [n(60), n(60)],
        "alerts": [pick(["warning", "critical", "info"]), bool(n(1))],
        "cancels": [n(20000), n(72)],
        "seats": [n(), n()],
        "search": [words("abcdeFgHiJ \t\n   ", 80)],
        "shipping": [n(15000)],
        "payroll": [n(84), n(5000)],
        "captions": [words("cbxRa 9", 32)],
        "windows": window() + window(),
        "queue": [[dict(id=str(i), urgent=bool(n(1))) for i in seq()]],
        "ledger": [[[n(4), pick("abc"), n(800) - 400] for _ in seq()]],
        "cart": [[dict(cents=n(8000), quantity=n(3)) for _ in seq()], n(100)],
        "bursts": [[n(320) - 80 for _ in seq()]],
        "inventory": [[[pick("ab"), pick("xy"), n(3)] for _ in seq()]],
        "rollout": [n(130) - 15, [n(99) for _ in seq()]],
        "schedule": [[[a - 8, b - 8] for a, b in (window() for _ in seq())], n(65)],
        "invoice": [[n(1000) for _ in seq()], pick([n(3000), 1000, 500, 825, 5000])],
        "pagination": [sorted(set(n(40) - 10 for _ in seq())), pick([None, n(40) - 10]), n() - 2],
        "messages": [
            [dict(channel=part(), id=part(), revision=n(2), deleted=bool(n(1))) for _ in seq()]
        ],
        "allocations": [n(999), [n(5) for _ in seq()]],
        "expiry": [[dict(id=str(i), **until()) for i in seq()], n(15)],
        "dispatch": [[[i, pick("abcd"), n() - 4] for i in seq()], n() - 2],
        "slugs": [[pick(["aa", "a", "a-2", "a-2-2", "a-3", "b", "b-3", "b-2"]) for _ in seq()]],
        "plans": [n() - 2, n(20), [n(20) - 2 for _ in seq()]],
        "routing": [[route() for _ in seq()], route()],
        "throttle": [sorted(n(12) for _ in seq()), 1 + n(5), 1 + n(4)],
        "releases": [[version() for _ in seq()]],
        "metering": [n(24), tiers()],
        "clip": [words("ac🌙🌞è汉字 ѣ🌳", 18), n(25)],
        "overrides": [[[pick("abcd"), pick([None, 0, 1, False, True, "", "ok"])] for _ in seq()]],
        "sessions": [[[part(), part()] for _ in seq()]],
        "streak": [[n(28) - 7 for _ in seq()], n(5)],
        "retries": [amounts(), n() - 5],
        "pool": [[[a, b, n() + 1] for a, b in (window() for _ in seq())]],
        "batching": [[1 + n(20) for _ in seq()], 1 + n(20)],
    }


PYTHON = """import json,sys,copy
from candidate import {function} as actual
from reference import {function} as expected
def same(a,b):
    if type(a) is not type(b): return False
    if type(a) is list: return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    if type(a) is dict: return a.keys()==b.keys() and all(same(a[k],b[k]) for k in a)
    return a==b
out=[]
for args in json.load(sys.stdin):
    want=expected(*copy.deepcopy(args))
    try: out.append(same(actual(*args),want))
    except Exception: out.append(False)
print(json.dumps(out))
"""
NODE = """
const actual = require('./candidate'), expected = require('./reference');
const same = require('node:util').isDeepStrictEqual;
const data = JSON.parse(require('node:fs').readFileSync(0,'utf-8'));
console.log(JSON.stringify(data.map(args=>{
  const want=expected(...structuredClone(args));
  try {return same(actual(...args),want)} catch {return false}
})));
"""


def compare(row, data):
    name = row["task"]
    case = trial.CASES[name]
    py = case[2].endswith(".py")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        ext = ".py" if py else ".js"
        (path / ("candidate" + ext)).write_text(row["files"][case[2]])
        (path / ("reference" + ext)).write_text(case[6])
        script = PYTHON.format(function=case[6].split("(")[0].split()[1]) if py else NODE
        (path / ("check" + ext)).write_text(script)
        command = ["python3", "-B", "check.py"] if py else ["node", "check.js"]
        result = subprocess.run(
            command,
            cwd=path,
            env={"PATH": os.environ["PATH"], "HOME": tmp},
            input=json.dumps(data),
            text=True,
            capture_output=True,
            timeout=10,
            check=True,
        )
        answers = json.loads(result.stdout.strip().splitlines()[-1])
        assert len(answers) == count
        return [i for i, ok in enumerate(answers) if not ok]


def main():
    series = [inputs() for _ in range(count)]
    result = []
    root = Path(sys.argv[1])
    for cohort, names in [
        ("original", TASKS),
        ("transfer", transfer.TASKS),
        ("independent", independent.TASKS),
    ]:
        records = json.loads((root / cohort / "paired.json").read_text())["runs"]
        assert {r["task"] for r in records} == set(names)
        for row in records:
            task = row["task"]
            data = [s[task] for s in series]
            missed = compare(row, data)
            result.append(
                dict(
                    cohort=cohort,
                    task=task,
                    harness=row["harness"],
                    missed=missed,
                    fixed=row["passed"],
                )
            )
            if missed:
                print(task, row["harness"], len(missed), str(data[missed[0]])[:150])
    for arm in ["kaos", "opencode"]:
        rows = [r for r in result if r["harness"] == arm]
        print(
            arm,
            len(rows),
            sum(not r["missed"] for r in rows),
            "no mismatches",
            sum(r["fixed"] and not r["missed"] for r in rows),
            "also completed",
            sum(len(r["missed"]) for r in rows),
            "mismatched outputs",
        )
    (root / "additional.json").write_text(
        json.dumps(dict(seed=seed, count=count, results=result), indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
