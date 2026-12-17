"""Frozen after f32f9c8. Same model, 24 calls and 180 seconds per attempt."""

import json
from pathlib import Path
import sys

from cases import CASES, Product, javascript
from independent_report import compare as report, read
from outcome_controls import OUTCOMES, score

TASKS = {}
CONTROLS = {}


def task(name, area, goal, first, second, visible, hidden, mutation):
    files = {key: spec for key, spec, _ in [first, second]}
    constructor = javascript if first[0].endswith(".mjs") else Product
    if constructor is Product:
        goal += " Python, standard library only."
    TASKS[name] = constructor(area, goal, files, visible, hidden)
    good = {key: code + "\n" for key, _, code in [first, second]}
    bad = {key: code.replace(*mutation) for key, code in good.items()}
    CONTROLS[name] = (good, bad)


task(
    "outages",
    "operations",
    "Measure downtime inside a reporting window without modifying input.",
    (
        "intervals.py",
        "merge(rows) takes unsorted [start,end] integer pairs. Discard pairs with end <= start. Coalesce overlapping or touching half-open intervals. Return disjoint [start,end] lists ordered by start.",
        """def merge(rows):
    out=[]
    for s,e in sorted(rows):
        if s>=e:continue
        if out and s<=out[-1][1]:out[-1][1]=max(out[-1][1],e)
        else:out.append([s,e])
    return out""",
    ),
    (
        "downtime.py",
        "duration(rows,lo,hi) uses merge and returns the total length of the union inside [lo,hi). Return 0 if hi <= lo.",
        """from intervals import merge
def duration(rows,lo,hi):
    return sum(max(0,min(hi,b)-max(lo,a)) for a,b in merge(rows))""",
    ),
    "from downtime import duration\nassert duration([[2,5]],0,7)==3",
    """from downtime import duration
from intervals import merge
import copy
x=[[8,12],[2,4],[-3,0],[3,5],[0,2],[3,3],[6,5],[1,2],[9,11]]
old=copy.deepcopy(x)
assert merge(x)==[[-3,5],[8,12]]
assert duration(x,-2,10)==9 and duration(x,7,5)==0
assert duration([],0,10)==0 and duration(x,5,8)==0 and x==old""",
    ("s<=out", "s<out"),
)

task(
    "inventory",
    "saas",
    "Fulfill stock requests in order without mutating any input.",
    (
        "stock.mjs",
        "export combine(rows) sums repeated [sku,quantity] pairs into a plain object by sku. Quantities are positive integers and skus are lowercase letters. Return {} for empty input.",
        "export function combine(rows){const o={};for(const [k,n] of rows)o[k]=(o[k]??0)+n;return o}",
    ),
    (
        "orders.mjs",
        "export fulfill(stock,orders) takes a plain object of available counts and an array of orders. Each order is an array of pairs for combine. Accept an entire order only if all its combined counts fit the remaining stock. Missing items have zero stock. Empty orders succeed. Return [acceptedIndices,remainingStock] using zero-based indices and keeping depleted keys.",
        """import {combine} from './stock.mjs';
export function fulfill(stock,orders){
const r={...stock},a=[];
orders.forEach((rows,i)=>{const p=Object.entries(combine(rows));
if(p.every(([k,n])=>(r[k]??0)>=n)){a.push(i);for(const [k,n] of p)r[k]-=n}});
return [a,r]}""",
    ),
    "import {fulfill} from './orders.mjs';assert.deepEqual(fulfill({a:3},[[['a',1]]]),[[0],{a:2}]);",
    """import {fulfill} from './orders.mjs';import {combine} from './stock.mjs';
assert.deepEqual(combine([['q',1],['q',4]]),{q:5});
const stock=Object.freeze({a:4,b:2}),x=[[['a',3],['a',2]],[['b',2],['c',1]],[],[['a',4],['b',1]],[['b',2]]];
const old=JSON.stringify(x);
assert.deepEqual(fulfill(stock,x),[[2,3],{a:0,b:1}]);assert.equal(JSON.stringify(x),old);
assert.deepEqual(fulfill({},[[],[['x',1]]]),[[0],{}]);""",
    (">=n", ">n"),
)

task(
    "tokens",
    "search",
    "Build a positional index for case-insensitive phrase lookup.",
    (
        "lexing.py",
        "words(text) returns the lowercase list of maximal nonempty runs of ASCII letters or digits in the original text. Every other character separates runs.",
        """import re
def words(text):return [w.lower() for w in re.findall('[a-zA-Z0-9]+',text)]""",
    ),
    (
        "phrases.py",
        "locate(text,query) tokenizes both strings with words. Return all zero-based token offsets where the contiguous query occurs, in ascending order including overlaps. A query without words has no matches.",
        """from lexing import words
def locate(text,query):
    t=words(text);q=words(query)
    return [i for i in range(len(t)) if q and t[i:i+len(q)]==q]""",
    ),
    "from phrases import locate\nassert locate('sun moon','moon')==[1]",
    """from phrases import locate
from lexing import words
assert words('ÉA_42,i9…B')==['a','42','i9','b']
assert locate('A/a-a A','a A')==[0,1,2]
assert locate('cat cats cat','cat')==[0,2] and locate('x','---')==[]
assert locate('','x')==[] and locate('a','a a')==[]""",
    ("if q and t", "if t"),
)

task(
    "keyframes",
    "animation",
    "Sample a one-dimensional animation without changing any input.",
    (
        "frames.mjs",
        "export normalize(rows) takes unsorted [time,value] pairs of integers. Keep the last supplied value per time. Return [time,value] pairs sorted by increasing numeric time.",
        "export function normalize(rows){return [...new Map(rows)].sort((a,b)=>a[0]-b[0])}",
    ),
    (
        "sample.mjs",
        "export sample(rows,t) uses normalize. Return null if empty. Clamp to nearest endpoint outside the range. Otherwise return the linearly interpolated numeric value at time t without rounding.",
        """import {normalize} from './frames.mjs';
export function sample(rows,t){
const a=normalize(rows);if(!a.length)return null;if(t<=a[0][0])return a[0][1];
for(let i=1;i<a.length;i++){const [x,y]=a[i-1],[u,v]=a[i];if(t<=u)return y+(v-y)*(t-x)/(u-x)}
return a.at(-1)[1]}""",
    ),
    "import {sample} from './sample.mjs';assert.equal(sample([[0,2],[2,4]],1),3);",
    """import {sample} from './sample.mjs';import {normalize} from './frames.mjs';
const a=Object.freeze([[12,0],[2,8],[-2,2],[2,5]].map(Object.freeze));
assert.deepEqual(normalize(a),[[-2,2],[2,5],[12,0]]);
assert.equal(sample(a,0),3.5);assert.equal(sample(a,2),5);assert.equal(sample(a,7),2.5);
assert.equal(sample(a,-9),2);assert.equal(sample(a,15),0);assert.equal(sample([],1),null);
assert.equal(sample([[1,4]],10),4);""",
    ("new Map(rows)", "new Map([...rows].reverse())"),
)


def controls():
    OUTCOMES.update(TASKS)
    for name, (good, bad) in CONTROLS.items():
        assert all(score(name, good).values()), name
        assert score(name, bad) == dict(scope=True, smoke=True, owner=True, hidden=False), name


if __name__ == "__main__":
    import compare

    if sys.argv[1:] == ["--controls"]:
        controls()
    elif sys.argv[1] == "--report":
        path = Path(sys.argv[2])
        rows = read(path, TASKS, limit=24) if path.is_dir() else json.loads(path.read_text())
        result = report(rows, TASKS, limit=24)
        if len(sys.argv) == 4:
            Path(sys.argv[3]).write_text(json.dumps(rows, indent=2) + "\n")
        print(json.dumps(result, indent=2))
    else:
        CASES.update(TASKS)
        compare.RECOVERY = True
        compare.LIMIT = 24
        compare.SECONDS = 180
        sys.argv.extend([*TASKS, "--arms", "adaptive", "opencode", "openhands"])
        compare.main()
