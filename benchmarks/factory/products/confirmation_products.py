"""Fresh confirmation after e4716f3. Fixed limits, independent hidden inputs, no retries of benchmark attempts."""

import json
from pathlib import Path
import sys

from cases import CASES, Product, javascript
from independent_report import compare as report, read
from outcome_controls import OUTCOMES, score

TASKS = {}
CONTROLS = {}


def add(name, area, goal, modules, visible, hidden, mutation):
    files = {key: spec for key, spec, _ in modules}
    if modules[0][0].endswith(".py"):
        case = Product(area, goal + " Python, standard library only.", files, visible, hidden)
    else:
        case = javascript(area, goal, files, visible, hidden)
    TASKS[name] = case
    good = {k: s + "\n" for k, _, s in modules}
    CONTROLS[name] = good, {k: s.replace(*mutation) for k, s in good.items()}


add(
    "assets",
    "publishing",
    "Create web slugs for a media library.",
    [
        (
            "segments.mjs",
            "export extract(text) returns an array of maximal sequences of letters or digits. Preserve case. Input is ASCII. Everything outside this class separates segments.",
            "export function extract(text){return text.match(/[a-zA-Z0-9]+/g)||[]}",
        ),
        (
            "slugs.mjs",
            "export slugs(titles) uses extract on each title string. Lowercase the segments and join with hyphens. Use item for an empty result. Keep output unique in order by trying suffixes -2, -3 and so on until unused if the base is taken. Return the array of slugs.",
            """import {extract} from './segments.mjs';
export function slugs(titles){
 const used=new Set;return titles.map(text=>{
 const base=extract(text).join('-').toLowerCase()||'item';let s=base,n=2;
 while(used.has(s))s=base+'-'+n++;
 used.add(s);return s})}""",
        ),
    ],
    "import {slugs} from './slugs.mjs';assert.deepEqual(slugs(['Blue Sky']),['blue-sky']);",
    """import {extract} from './segments.mjs';import {slugs} from './slugs.mjs';
assert.deepEqual(extract('a6B/4__r2'),['a6B','4','r2']);assert.deepEqual(extract(''),[]);
assert.deepEqual(slugs(Object.freeze(['a','A-2','a','A 2','','!?','a-3'])),['a','a-2','a-3','a-2-2','item','item-2','a-3-2']);
for(let n=0;n<64;n++){
 const s='x'+n+'z';assert.deepEqual(slugs([s,s,s]),[s,s+'-2',s+'-3']);
}""",
    ("while(used.has(s))", "if(used.has(s))"),
)

add(
    "buffers",
    "systems",
    "Simulate a bounded least-recently-used cache. Never modify the inputs.",
    [
        (
            "recency.py",
            "touch(keys,key,capacity) takes a list of distinct strings ordered oldest first, a string key, and a nonnegative integer capacity. Return a new list after moving or inserting key at the newest end, dropping oldest entries until within capacity.",
            """def touch(keys,key,capacity):
    return ([k for k in keys if k!=key]+[key])[-capacity:] if capacity else []""",
        ),
        (
            "trace.py",
            "simulate(requests,capacity) uses touch on every string request starting empty. Return [hitCount,missCount,finalKeys]. A hit requires that the key was cached before the request.",
            """from recency import touch
def simulate(requests,capacity):
    hits=0;keys=[]
    for key in requests:
        hits+=int(key in keys);keys=touch(keys,key,capacity)
    return [hits,len(requests)-hits,keys]""",
        ),
    ],
    "from trace import simulate\nassert simulate(['p'],2)==[0,1,['p']]",
    """from trace import simulate
from recency import touch
import random
p=['a','b','c']
assert touch(p,'a',2)==['c','a'] and p==['a','b','c']
rng=random.Random(72)
for i in range(64):
 cap=i%5
 x=rng.choices('abcde',k=i%19);before=x[:];cache={};hit=0
 for k in x:
    if k in cache:hit+=1;del cache[k]
    cache[k]=True
    if len(cache)>cap:del cache[next(iter(cache))]
 assert simulate(x,cap)==[hit,len(x)-hit,list(cache)] and x==before""",
    ("if capacity else []", "if capacity else [key]"),
)

add(
    "mixer",
    "audio",
    "Calculate the output of a mono audio mixer. Never modify inputs.",
    [
        (
            "clamp.mjs",
            "export saturate(values) takes an array of integers and returns a new array clamped to signed 16-bit range [-32768,32767].",
            "export function saturate(values){return values.map(v=>Math.min(32767,Math.max(-32768,v)))}",
        ),
        (
            "mix.mjs",
            "export mix(tracks) takes an array of integer sample arrays of different lengths. Sum by index padding with zero through the longest track, then use saturate once on the final sums. Return the mixed array or [] if there are no samples.",
            """import {saturate} from './clamp.mjs';
export function mix(tracks){let a=[];for(const t of tracks) t.forEach((v,i)=>a[i]=(a[i]||0)+v);return saturate(a)}""",
        ),
    ],
    "import {mix} from './mix.mjs';assert.deepEqual(mix([[1,2],[3]]),[4,2]);",
    """import {mix} from './mix.mjs';import {saturate} from './clamp.mjs';
assert.deepEqual(saturate([-50000,-1,50000]),[-32768,-1,32767]);assert.deepEqual(mix([]),[]);
assert.deepEqual(mix([[],[]]),[]);
for(let i=0;i<64;i++){
 const tracks=Object.freeze([[32767,i,-i],[i,-2*i],[-i,0,-40000]].map(Object.freeze));
 assert.deepEqual(mix(tracks),[32767,0-i,-32768]);
}""",
    ("-32768", "-32767"),
)

add(
    "tracking",
    "analytics",
    "Compute event counts on a fixed reporting grid without changing the inputs.",
    [
        (
            "buckets.py",
            "index_at(t,origin,width) takes integers and a positive width. Return the integer bin index, with bin 0 covering [origin,origin+width). Include negative bin indices for earlier timestamps.",
            "def index_at(t,origin,width):return (t-origin)//width",
        ),
        (
            "activity.py",
            "histogram(events,origin,width,count) uses index_at on unsorted integer timestamps. Return a list of event counts for bin indices 0 through count-1, zeros included. Ignore out-of-range events and count duplicates. count is nonnegative.",
            """from buckets import index_at
def histogram(events,origin,width,count):
    out=[0]*count
    for t in events:
        b=index_at(t,origin,width)
        if 0<=b<count:out[b]+=1
    return out""",
        ),
    ],
    "from activity import histogram\nassert histogram([10,11],10,5,1)==[2]",
    """from buckets import index_at
from activity import histogram
import random
assert index_at(2,3,4)==-1 and index_at(-6,3,4)==-3
rng=random.Random(91)
for i in range(64):
 o=i-31; w=i%6+1; n=i%9
 x=[o+w*n,o-1,o,o,o+w]+rng.choices(range(-45,45),k=10);old=x[:]
 assert histogram(x,o,w,n)==[sum(o+j*w<=t<o+(j+1)*w for t in x) for j in range(n)]
 assert x==old""",
    ("(t-origin)//width", "int((t-origin)/width)"),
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
