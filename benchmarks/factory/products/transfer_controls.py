"""Run reference implementations and deliberately broken controls without a model."""

import tempfile
from pathlib import Path

from compare import fingerprint, grade
from transfer_tasks import TRANSFER

# Third entry is a plausible but incorrect alternative for the second file.
# It must satisfy the visible check and be rejected independently.
REFERENCES = {
    "licenses": (
        """def periods(rows, team):
    return [(a,b) for name,a,b in rows if name == team and b > a]
""",
        """from windows import periods
def peak(rows, team):
    events = [(t,d) for start,end in periods(rows, team) for t,d in ((start,1),(end,-1))]
    count = best = 0
    for _,delta in sorted(events):
        count += delta
        best = max(best, count)
    return best
""",
        """from windows import periods
def peak(rows, team): return len(periods(rows, team))
""",
    ),
    "shortcuts": (
        "export const visible = (saved, installed) => [...new Set(saved)].filter(x => installed.includes(x));",
        """import {visible} from './pins.mjs';
export function launch(saved,installed,active,limit){
    const ids = [...new Set([...visible(saved,installed),...installed])].slice(0,limit);
    return {ids,selected:ids.includes(active) ? active : ids[0] ?? null};
}""",
        """import {visible} from './pins.mjs';
export function launch(saved,installed,active,limit){
    return {ids:[...new Set([...visible(saved,installed),...installed])].slice(0,limit),selected:active};
}""",
    ),
    "maze": (
        """export function exits(map,[x,y]){
    return [[x,y-1],[x+1,y],[x,y+1],[x-1,y]].filter(([a,b])=>map[b]?.[a]==='.');
}""",
        """import {exits} from './tiles.mjs';
export function steps(map,start,goal){
    const q=[[start,0]], seen=new Set();
    for(const [p,d] of q){
        if(String(p)===String(goal))return d;
        if(seen.has(String(p)))continue;
        seen.add(String(p));
        for(const next of exits(map,p))q.push([next,d+1]);
    }
    return -1;
}""",
        "export const steps = (map,a,b) => Math.abs(a[0]-b[0])+Math.abs(a[1]-b[1]);",
    ),
    "frontier": (
        """def dominates(a,b):
    return a[1]>=b[1] and a[2]<=b[2] and a[1:]!=b[1:]
""",
        """from dominance import dominates
def frontier(rows):
    return [a[0] for a in rows if not any(dominates(b,a) for b in rows)]
""",
        """def frontier(rows): return [max(rows,key=lambda a:a[1])[0]] if rows else []
""",
    ),
    "buckets": (
        """def bins(rows):
    out={}
    for p,y in rows:
        i=min(int(p*10),9)
        n,s,k=out.get(i,(0,0.,0))
        out[i]=(n+1,s+p,k+y)
    return out
""",
        """from calibration import bins
def error(rows):
    return sum(abs(s-k) for n,s,k in bins(rows).values()) / len(rows) if rows else None
""",
        """def error(rows): return sum(abs(p-y) for p,y in rows)/len(rows) if rows else None
""",
    ),
    "gallery": (
        """def locations(events,at):
    return {k:r for t,k,r in sorted(events,key=lambda e:e[0]) if t <= at}
""",
        """from movement import locations
def rooms(events,at):
    out={}
    for key,room in sorted(locations(events,at).items()):
        if room is not None: out.setdefault(room,[]).append(key)
    return out
""",
        """def rooms(events,at):
    return {room:[key] for t,key,room in events if room and t<=at}
""",
    ),
    "captions": (
        "export const active=(cues,ms)=>cues.filter(c=>c.start<=ms&&ms<c.end);",
        """import {active} from './cues.mjs';
export const lines=(cues,ms)=>[...new Set(active(cues,ms).sort((a,b)=>a.start-b.start).map(c=>c.text.trim()).filter(Boolean))];""",
        """import {active} from './cues.mjs';
export const lines=(cues,ms)=>active(cues,ms).map(c=>c.text);""",
    ),
    "freight": (
        """def pack(weights,capacity):
    out=[]
    for w in weights:
        if w>capacity: raise ValueError()
        if not out or sum(out[-1])+w>capacity: out.append([])
        out[-1].append(w)
    return out
""",
        """from pallet import pack
def manifest(weights,capacity): return [(len(p),capacity-sum(p)) for p in pack(weights,capacity)]
""",
        """from pallet import pack
def manifest(weights,capacity): return [(len(p),capacity-sum(p)) for p in pack(sorted(weights),capacity)]
""",
    ),
}


def run_controls():
    if REFERENCES.keys() != TRANSFER.keys():
        raise ValueError("Every task needs both controls")
    for name, case in TRANSFER.items():
        case.plan()
        first, good, broken = REFERENCES[name]
        for success, second in [(True, good), (False, broken)]:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve() / "project"
                case.seed(root)
                initial = fingerprint(root)
                for filename, content in zip(case.files, (first, second), strict=True):
                    (root / filename).write_text(content)
                result = grade(root, case, initial)
                if result != dict(scope=True, smoke=True, owner=True, hidden=success):
                    failed = [log.read_text()[-600:] for log in root.parent.glob("*.log")]
                    raise ValueError((name, success, result, failed))
        print(name, "reference passed, visible-only implementation rejected", flush=True)


if __name__ == "__main__":
    run_controls()
