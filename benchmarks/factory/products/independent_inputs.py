"""Supplementary tests on saved submissions. No agents, model calls or access to prior outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import tempfile

from extended_products import TASKS as MORE, REFERENCES as EXT_REF
from independent_products import TASKS, REFERENCES
from kaos.harness.acceptance_examples import equal
from kaos.harness.workspace import Workspace
from module_report import signature

COUNT = 64
PRODUCTS = TASKS | MORE


def inputs(name, rng):
    n = rng.randrange(10)
    integer = rng.randint
    pick = rng.choice
    ids = ["A", "b", "Z", "x", "7", "01"]
    rows = range(n)
    if name == "ledger":
        payments = [[pick(ids), pick(ids), integer(-2, 9)] for _ in rows]
        return [payments], [{x: integer(0, 15) for x in ids[:4]}, payments]
    if name == "drafts":
        changes = [[pick(ids), integer(0, 2), pick([None, "", "X", "Y"])] for _ in rows]
        cut = integer(0, n)
        return [changes], [changes[:cut], changes[cut:]]
    if name == "samples":
        values = [pick([None, None, 0, -2, 5]) for _ in rows]
        return [values], [values, integer(0, 3)]
    if name == "cooldown":
        casts = sorted(integer(0, 14) for _ in rows)
        delay = integer(0, 4)
        return [casts, delay], [casts, delay, integer(0, 5)]
    if name == "rollouts":
        base = [[integer(0, 3), pick([None, -2, 0, 1, 4])] for _ in rows]
        new = [[integer(0, 3), pick([None, -1, 0, 1, 5])] for _ in rows]
        return [base], [base, new]
    if name == "cart":
        items = [[pick(ids), integer(-1, 5)] for _ in rows]
        return [items], [items, {x: integer(0, 100) for x in ids[:5]}]
    if name == "shifts":
        busy = [[integer(-3, 10), integer(-2, 14)] for _ in rows]
        return [busy], [busy, integer(-2, 1), integer(1, 14), integer(1, 5)]
    if name == "chapters":
        lengths = [integer(0, 4) for _ in rows]
        return [lengths], [lengths, integer(-1, sum(lengths) + 1)]
    if name == "retention":
        events = [[pick(ids), integer(0, 4)] for _ in rows]
        return [events], [events, integer(0, 3)]
    if name == "medals":
        plays = [[pick(ids), integer(-2, 2)] for _ in rows]
        return [plays], [plays, integer(0, 6)]
    if name == "dispatch":
        jobs = [[str(i), integer(0, 10), integer(1, 5)] for i in rows]
        rng.shuffle(jobs)
        return [jobs, integer(0, 10)], [jobs]
    if name == "radio":
        packets = [[integer(0, 5), pick(["", "a", "0", "X"])] for _ in rows]
        return [packets], [packets, integer(0, 5)]
    if name == "weights":
        obs = [[integer(0, 1), integer(0, 1), integer(0, 5)] for _ in rows]
        return [obs], [obs]
    if name == "wrapped_route":
        w, h = integer(1, 5), integer(1, 5)
        start = [rng.randrange(w), rng.randrange(h)]
        blocked = [
            [x, y] for x in range(w) for y in range(h) if [x, y] != start and rng.random() < 0.25
        ]
        return [start, pick("UDLR"), w, h], [
            start,
            "".join(pick("UDLR") for _ in rows),
            w,
            h,
            blocked,
        ]
    raise ValueError(name)


def batch(name, generate=inputs):
    rng = random.Random("kaos-dec16-independent-v1/" + name)
    return [generate(name, rng) for _ in range(COUNT)]


PYTHON = """
import importlib, json, copy
def encode(value):
    if isinstance(value,tuple):raise ValueError("tuple in list interface")
    if isinstance(value,list):return [encode(v) for v in value]
    if isinstance(value,dict):return {"mapping":sorted([[type(k).__name__,k,encode(v)] for k,v in value.items()])}
    return value
def invoke(file,name,args):
    try:
        before=copy.deepcopy(args)
        fn=getattr(importlib.import_module(file[:-3]),name)
        output=encode(fn(*args))
        if args==before:return [output]
    except Exception:pass
    return []
print(json.dumps([[invoke(*spec,args) for spec,args in zip(specs,case)] for case in cases],allow_nan=False))
"""
NODE = """
async function invoke(file,name,args){
    try{
        const fn=(await import('./'+file))[name];
        const old=JSON.stringify(args);
        const value=await fn(...args);
        if(old===JSON.stringify(args)){
            return [JSON.parse(JSON.stringify(value,(_,x)=>{
                if(x===undefined || (typeof x==="number"&&!Number.isFinite(x)))throw Error();
                return x;
            }))];
        }
    }catch{}
    return [];
}
const out=[];
for(const pair of cases){
    out.push([await invoke(...specs[0],pair[0]),await invoke(...specs[1],pair[1])]);
}
console.log(JSON.stringify(out));
"""


def run(name, files, *, products=PRODUCTS, generate=inputs):
    case = products[name]
    specs = [[f, re.search(r"(\w+)\(", desc)[1]] for f, desc in case.files.items()]
    raw = json.dumps(batch(name, generate), separators=(",", ":"))
    if specs[0][0].endswith(".py"):
        program = f"import json\nspecs={specs!r}\ncases=json.loads({raw!r})\n" + PYTHON
        argv = ["python3", "-B", "-c", program]
    else:
        program = f"const specs={json.dumps(specs)},cases={raw};\n" + NODE
        argv = ["node", "--input-type=module", "-e", program]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "project"
        case.seed(root)
        for filename in case.files:
            (root / filename).write_text(files.get(filename, ""))
        with Workspace(root, strict=True, network=False) as ws:
            r = ws.run_argv(argv, timeout=20)
        if r.returncode == 0:
            try:
                result = json.loads(r.output)
                if isinstance(result, list) and len(result) == COUNT:
                    return result
            except (ValueError, RecursionError):
                pass
    return [None] * COUNT


def reference(name):
    case = PRODUCTS[name]
    expected = run(name, dict(zip(case.files, (REFERENCES | EXT_REF)[name], strict=True)))
    if not all(pair and len(pair) == 2 and all(pair) for pair in expected):
        raise ValueError(f"Broken reference for {name}")
    return expected


def evaluate(folder, cases, arms, expected, *, generate=inputs):
    results = {}
    for name, case in cases.items():
        scores = {}
        for arm in arms:
            trial = folder / name / arm
            info = json.loads((trial / "score.json").read_text())
            if (info["task"], info["arm"], info["contract"]) != (name, arm, signature(case)):
                raise ValueError("Different score identity or contract")
            actual = run(
                name,
                json.loads((trial / "submission.json").read_text()),
                products=cases,
                generate=generate,
            )
            scores[arm] = sum(equal(a, b) for a, b in zip(actual, expected[name], strict=True))
        digest = hashlib.sha256(json.dumps(batch(name, generate)).encode()).hexdigest()
        results[name] = dict(pairs=COUNT, matched=scores, inputs_sha256=digest)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    cases = MORE if args.extended else TASKS
    arms = ["adaptive"] if args.replay else ["adaptive", "opencode", "openhands"]
    expected = {name: reference(name) for name in cases}
    print(json.dumps(evaluate(args.folder, cases, arms, expected), indent=2))
