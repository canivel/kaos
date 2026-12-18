"""Separate replication with a higher call limit. No prior-trial scores enter this cohort."""

import sys
from cases import CASES, Product, javascript
from outcome_controls import OUTCOMES, score

TASKS = {}
REFERENCES = {}
FAULTS = {}


def add(key, domain, goal, first, second, visible, hidden, fault):
    files = {name: spec for name, spec, _ in (first, second)}
    if first[0].endswith(".py"):
        product = Product(domain, goal + " Python, standard library only.", files, visible, hidden)
    else:
        product = javascript(domain, goal, files, visible, hidden)
    TASKS[key] = product
    REFERENCES[key] = tuple(text + "\n" for _, _, text in (first, second))
    FAULTS[key] = fault


add(
    "dispatch",
    "operations",
    "Schedule build jobs on a single machine. Never change the input.",
    (
        "queueing.py",
        "ready(rows,now) takes [id,arrival,duration] records. Unique string id, nonnegative integer arrival and positive integer duration. Return all rows with arrival <= now ordered by duration ascending, then arrival ascending, then id ascending.",
        "def ready(rows,now):return sorted([r for r in rows if r[1]<=now],key=lambda r:(r[2],r[1],r[0]))",
    ),
    (
        "schedule.py",
        "timeline(rows) uses ready at time zero and after every job finishes. Run its first available job to completion. If none is ready advance to the next arrival. Return [id,start,end] lists in execution order for all jobs.",
        """from queueing import ready
def timeline(rows):
    left=list(rows);t=0;out=[]
    while left:
        t=max(t,min(r[1] for r in left))
        r=ready(left,t)[0]
        left.remove(r)
        out.append([r[0],t,t+r[2]])
        t+=r[2]
    return out""",
    ),
    "from schedule import timeline\nassert timeline([['a',0,2]])==[['a',0,2]]",
    """from schedule import timeline
from queueing import ready
import copy
rows=[['z',2,4],['a',3,1],['b',2,4],['g',14,5],['x',6,1]]
before=copy.deepcopy(rows)
assert ready(rows,2)==[['b',2,4],['z',2,4]]
assert timeline(rows)==[['b',2,6],['a',6,7],['x',7,8],['z',8,12],['g',14,19]]
assert rows==before and timeline([])==[]""",
    ("r[2],r[1],r[0]", "r[2],r[1]"),
)

add(
    "radio",
    "mobile",
    "Reassemble out-of-order radio packets. Do not mutate inputs.",
    (
        "packets.mjs",
        "export collect(rows) takes [sequence,payload] pairs with nonnegative integer sequence and string payload. First nonempty payload for each sequence wins. Return [sequence,payload] pairs in ascending numeric order.",
        "export function collect(rows){const m=new Map;for(const [k,v] of rows)if(v&&!m.has(k))m.set(k,v);return [...m].sort((a,b)=>a[0]-b[0])}",
    ),
    (
        "buffer.mjs",
        "export drain(rows,start) uses collect. Starting at nonnegative integer start, join payloads for consecutive sequence numbers. Stop at the first gap. Return [joinedString,nextMissingSequence]. Ignore older packets.",
        """import {collect} from './packets.mjs';
export function drain(rows,start){let t='';for(const [k,v] of collect(rows)){if(k===start){t+=v;start++}}return [t,start]}""",
    ),
    "import {drain} from './buffer.mjs';assert.deepEqual(drain([[0,'a']],0),['a',1]);",
    """import {drain} from './buffer.mjs';import {collect} from './packets.mjs';
const a=Object.freeze([[10,'c'],[8,''],[12,'x'],[9,'b'],[8,'a'],[9,'later'],[7,'p']].map(Object.freeze));
assert.deepEqual(collect(a),[[7,'p'],[8,'a'],[9,'b'],[10,'c'],[12,'x']]);
assert.deepEqual(drain(a,8),['abc',11]);assert.deepEqual(drain(a,11),['',11]);assert.deepEqual(drain([],1),['',1]);""",
    ("v&&!m.has(k)", "v"),
)

add(
    "weights",
    "data-science",
    "Compute weighted classification metrics from integer observations. Preserve the original rows.",
    (
        "tally.py",
        "confusion(rows) takes [truth,prediction,weight] rows. Truth and prediction are 0 or 1. Weight is a nonnegative integer. Return [true positives,false positives,false negatives,true negatives] as weighted sums.",
        "def confusion(rows):return [sum(w for a,b,w in rows if (a,b)==p) for p in [(1,1),(0,1),(1,0),(0,0)]]",
    ),
    (
        "metrics.py",
        "ratios(rows) uses confusion. Return a dictionary with keys precision, recall and f1. Each value is a fraction [numerator,denominator] reduced by gcd or None for zero denominator. F1 is 2TP/(2TP+FP+FN).",
        """from tally import confusion
from math import gcd
def ratios(rows):
    t,p,n,_=confusion(rows)
    def f(a,b):
        g=gcd(a,b)
        return [a//g,b//g] if b else None
    return dict(precision=f(t,t+p),recall=f(t,t+n),f1=f(2*t,2*t+p+n))""",
    ),
    "from metrics import ratios\nassert ratios([[1,1,1]])==dict(precision=[1,1],recall=[1,1],f1=[1,1])",
    """from metrics import ratios
from tally import confusion
rows=[[1,1,4],[0,1,2],[1,0,6],[0,0,7],[0,1,0]]
assert confusion(rows)==[4,2,6,7]
assert ratios(rows)==dict(precision=[2,3],recall=[2,5],f1=[1,2])
assert ratios([])==dict(precision=None,recall=None,f1=None)
assert ratios([[1,0,3]])==dict(precision=None,recall=[0,1],f1=[0,1])
assert rows==[[1,1,4],[0,1,2],[1,0,6],[0,0,7],[0,1,0]]""",
    ("recall=f(t,t+n)", "recall=f(t,t+p)"),
)

add(
    "wrapped_route",
    "game",
    "Move a character around a wrapping map. Never mutate any input.",
    (
        "movement.mjs",
        "export step(pos,dir,width,height) returns the new [x,y] after one move. U decreases y, D increases y, R increases x, L decreases x. Wrap both axes modulo the positive integer dimensions. Inputs start on the map.",
        """export function step([x,y],d,w,h){return [(x+(d==='R')-(d==='L')+w)%w,(y+(d==='D')-(d==='U')+h)%h]}""",
    ),
    (
        "walk.mjs",
        "export walk(start,moves,width,height,blocked) uses step. Follow a string of UDLR moves. Ignore moves onto any [x,y] in blocked. Return [finalPosition,distinctVisitedCount] counting the starting cell. Start is never blocked.",
        """import {step} from './movement.mjs';
export function walk(p,m,w,h,b){const seen=new Set([String(p)]);for(const d of m){const q=step(p,d,w,h);if(!b.some(x=>String(x)===String(q)))p=q;seen.add(String(p))}return [p,seen.size]}""",
    ),
    "import {walk} from './walk.mjs';assert.deepEqual(walk([0,0],'R',3,3,[]),[[1,0],2]);",
    """import {walk} from './walk.mjs';import {step} from './movement.mjs';
const p=Object.freeze([0,0]);assert.deepEqual(step(p,'U',4,3),[0,2]);
assert.deepEqual(walk(p,'LRLU',4,3,[[3,0]]),[[0,2],3]);assert.deepEqual(walk(p,'RRRR',4,1,[]),[p,4]);
assert.deepEqual(walk(p,'',1,1,[]),[p,1]);assert.deepEqual(walk(p,'LLUD',1,1,[]),[p,1]);""",
    ("if(!b.some(x=>String(x)===String(q)))", ""),
)


def controls():
    OUTCOMES.update(TASKS)
    for name, case in TASKS.items():
        original = REFERENCES[name]
        mutant = [s.replace(*FAULTS[name]) for s in original]
        good, bad = (score(name, dict(zip(case.files, v, strict=True))) for v in (original, mutant))
        if (
            not all(good.values())
            or not all(bad[k] for k in ("scope", "smoke", "owner"))
            or bad["hidden"]
        ):
            raise ValueError((name, good, bad))
        print(name, "passed controls")


if __name__ == "__main__":
    import compare

    if sys.argv[1:] == ["--controls"]:
        controls()
    else:
        CASES.update(TASKS)
        compare.RECOVERY = True
        compare.LIMIT = 24
        compare.SECONDS = 180
        if len(sys.argv) == 2:
            sys.argv.extend([*TASKS, "--arms", "adaptive", "opencode", "openhands"])
        compare.main()
