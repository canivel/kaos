"""Independent solutions and a way to check existing submissions without model calls."""
from pathlib import Path
import argparse
import json
import tempfile

from compare import fingerprint, grade
from outcomes import OUTCOMES as BASE
from holdout import HOLDOUT

OUTCOMES = {**BASE, **HOLDOUT}

REFERENCE = {
    "outage": ("""def downtime(windows,start,end):
    cursor=start
    total=0
    for a,b in sorted(windows):
        stop=min(end,b)
        total+=max(0, stop-max(cursor,a))
        if b>a: cursor=max(cursor,stop)
    return total
""",),
    "inbox": ("""export function unread(rows,team){
const state=new Map;
for(const [t,id,n,read] of rows)if(t===team&&(!state.has(id)||state.get(id)[0]<=n))state.set(id,[n,read]);
return [...state.keys()].filter(k=>!state.get(k)[1]).sort();}
""",),
    "credits": (
        """def unique(rows,team):
    found = {}
    for t,event,d in rows:
        if t==team and type(d) is int: found.setdefault(event,d)
    return list(found.values())
""",
        """from batches import unique
def balance(rows,team,start):
    for d in unique(rows,team): start=max(0,start+d)
    return start
"""),
    "lags": (
        """def known(rows,at):
    d = {k:v for k,t,a,v in rows if t<at and a<=at}
    return [d[k] for k in sorted(d)]
""",
        """from history import known
import statistics
def median(rows,at):
    x=known(rows,at)
    return statistics.median(x) if x else None
"""),
    "respawn": (
        """export function points(feed){
const m=new Map;
for(const [k,t,s] of feed)if(!m.has(k)||t>=m.get(k)[0])m.set(k,[t,s]);
return [...m].map(([k,[,s]])=>[k,s]);}
""",
        """import {points} from './events.mjs';
export function podium(feed,n){
const p=points(feed).sort((a,b)=>b[1]-a[1]);
return n?p.filter(([,s],i)=>i<n||s===p[n-1][1]).map(([id])=>id):[];}
"""),
    "undo": (
        """export function history(a){
let text='';const u=[],r=[];
for(const x of a){
 if(x.startsWith('+')&&x.length>1){u.push(text);text+=x.slice(1);r.length=0;}
 else if(x==='<'&&u.length){r.push(text);text=u.pop();}
 else if(x==='>'&&r.length){u.push(text);text=r.pop();}
}
return [text,u.length,r.length];}
""",
        """import {history} from './edits.mjs';
export function buttons(a){const h=history(a);return ['save','undo','redo'].filter((x,i)=>h[i]);}
"""),
}


def score(name, files):
    case = OUTCOMES[name]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve() / "project"
        case.seed(root)
        initial = fingerprint(root)
        for path in case.files:
            if path in files:
                (root / path).write_text(files[path])
        return grade(root, case, initial)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("trials", nargs="*", type=Path)
    args = parser.parse_args()
    for name, case in OUTCOMES.items():
        result = score(name, dict(zip(case.files, REFERENCE[name], strict=True)))
        if not all(result.values()):
            raise ValueError((name, result))
        print(name, "reference passed")
    for trials in args.trials:
        for path in sorted(trials.glob("*/*/score.json")):
            record = json.loads(path.read_text())
            files = json.loads(path.with_name("submission.json").read_text())
            checks = score(record["task"], files) if record["checks"]["scope"] else record["checks"]
            print(record["task"], record["arm"], "exit", record["exit"], "checks", checks)
