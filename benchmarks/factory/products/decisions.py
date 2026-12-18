"""Private transfer suite. Keep reference solutions and seed faults outside all checkouts."""

import argparse
import json
from pathlib import Path
import sys

from cases import CASES, Product, javascript
from independent_report import compare as report, read
from outcome_controls import OUTCOMES, score
from transfer_dec17 import Maintenance

TASKS = {}
CONTROLS = {}


def add(
    name, area, goal, parts, visible, hidden, fault, initial=None, *, tasks=TASKS, controls=CONTROLS
):
    files = {k: spec for k, spec, _ in parts}
    if parts[0][0].endswith(".py"):
        case = Product(area, goal + " Python standard library only.", files, visible, hidden)
    else:
        case = javascript(area, goal, files, visible, hidden)
    if initial is not None:
        case = Maintenance(**vars(case), initial=initial)
    good = {k: body + "\n" for k, _, body in parts}
    assert sum(v.count(fault[0]) for v in good.values()) == 1
    tasks[name] = case
    controls[name] = good, {k: v.replace(*fault) for k, v in good.items()}


add(
    "classifier",
    "data science",
    "Choose a decision threshold for a binary classifier. Do not mutate inputs.",
    [
        (
            "metrics.py",
            "counts(rows,cut) takes [integer_score,label_0_or_1] rows. Predict 1 for score >= cut. Return [true positives,false positives,false negatives].",
            """def counts(rows,cut):
    tp=sum(s>=cut and y==1 for s,y in rows)
    return [tp,sum(s>=cut and y==0 for s,y in rows),sum(y==1 for s,y in rows)-tp]""",
        ),
        (
            "tune.py",
            "choose(rows,cuts,penalty) uses counts. Among integer cuts return the cut with minimum cost (false positives + penalty times false negatives). Prefer smaller cut on ties. Empty cuts return None. Penalty is a positive integer.",
            """from metrics import counts
def choose(rows,cuts,penalty):
    def cost(c):
        _,fp,fn=counts(rows,c)
        return fp+penalty*fn,c
    return min(cuts,key=cost,default=None)""",
        ),
    ],
    "from tune import choose\nassert choose([[1,0],[5,1]],[3,7],2)==3\n",
    """from metrics import counts
from tune import choose
import itertools
assert choose([],[],2) is None
for labels in itertools.product((0,1),repeat=4):
    a=[[s,y] for s,y in zip((3,0,2,2),labels)]
    base=[r[:] for r in a]
    for k in range(5):
        hist=[[0,0],[0,0]]
        for s,y in a: hist[y][int(s>=k)]+=1
        assert counts(a,k)==[hist[1][1],hist[0][1],hist[1][0]]
    for p in [1,4]:
        c=[4,2,1,0,2]
        costs=[(sum(0 if (s>=t)==bool(y) else p if y else 1 for s,y in a),t) for t in c]
        assert choose(a,c,p)==min(costs)[1]
        assert c==[4,2,1,0,2] and a==base
""",
    ("penalty*fn,c", "penalty*fn,-c"),
)


add(
    "captions",
    "media",
    "Assemble a subtitle track from unsorted word timings. Do not modify inputs.",
    [
        (
            "timings.mjs",
            "order(rows) takes [startMs,endMs,word] arrays. Drop rows with endMs<=startMs. Return a new array sorted by start ascending, stable on equal starts.",
            """export function order(rows){return rows.filter(r=>r[0]<r[1]).sort((a,b)=>a[0]-b[0])}""",
        ),
        (
            "cues.mjs",
            "cues(rows,gap,cap) uses order. Return [startMs,endMs,text] per group. Append the next word if its start minus current group end is at most gap and the group holds fewer than cap words. Keep the maximum end. Join words with one space. gap>=0, cap>=1.",
            """import {order} from './timings.mjs'
export function cues(rows,gap,cap){
 const out=[];let n=0
 for(const [a,b,w] of order(rows)){
   const last=out.at(-1)
   if(!last||a-last[1]>gap||n>=cap){out.push([a,b,w]);n=1}
   else{last[1]=Math.max(last[1],b);last[2]+=' '+w;n++}
 }
 return out
}""",
        ),
    ],
    "import {cues} from './cues.mjs';assert.deepEqual(cues([[2,4,'go'],[5,7,'now']],3,3),[[2,7,'go now']]);",
    """import {order} from './timings.mjs';import {cues} from './cues.mjs';
assert.deepEqual(order([[2,4,"c"],[1,1,"x"],[2,3,"b"],[4,2,"z"]]),[[2,4,"c"],[2,3,"b"]]);
assert.deepEqual(cues([],0,1),[]);
for(let gap=0;gap<5;gap++)for(let cap=1;cap<6;cap++)for(let t=8;t<=13;t++){
 const a=[[t,t+1,"c"],[1,8,"a"],[2,3,"b"]],before=structuredClone(a);
 const expected=cap===1?[[1,8,"a"],[2,3,"b"],[t,t+1,"c"]]:
 cap===2||t>8+gap?[[1,8,"a b"],[t,t+1,"c"]]:[[1,t+1,"a b c"]];
 assert.deepEqual(cues(a,gap,cap),expected);assert.deepEqual(a,before);
}""",
    ("a-last[1]>gap", "a-last[1]>=gap"),
    {
        "timings.mjs": "export function order(rows){return rows.sort()}\n",
        "cues.mjs": "export function cues(rows,gap,cap){return rows}\n",
    },
)


add(
    "manifest",
    "deployment",
    "Plan an incremental file update. Never change the input lists.",
    [
        (
            "indexer.py",
            "index(rows) takes [path,checksum,bytes] lists. Paths and checksums are nonempty strings. Return a dict mapping each path to [checksum,bytes] using the last row even if bytes is zero.",
            """def index(rows): return {p:[h,n] for p,h,n in rows}""",
        ),
        (
            "patcher.py",
            "delta(old,new) uses index on both. Return [removed_paths,download_paths,bytes_to_download]. Sort each list lexicographically. Download new paths or changed checksums only. A size-only change needs no download. Sum final new sizes once per downloaded path.",
            """from indexer import index
def delta(old,new):
    a,b=index(old),index(new)
    keys=sorted(p for p in b if p not in a or a[p][0]!=b[p][0])
    return [sorted(a.keys()-b.keys()),keys,sum(b[p][1] for p in keys)]""",
        ),
    ],
    "from patcher import delta\nassert delta([['a','f',2]],[['b','g',3]])==[['a'],['b'],3]",
    """from patcher import delta
from indexer import index
assert index([['a','1',8],['a','2',0]])=={'a':['2',0]}
assert delta([],[])==[[],[],0]
for x in range(8):
    for y in range(8):
        a=[['z','a',1],['n','x',x],['b','p',7],['r','1',0]]
        b=[['n','x',y],['b','p',9],['b','q',x],['a','h',y],['f','h',0]]
        assert delta(a,b)==[['r','z'],['a','b','f'],x+y]
        assert a[0][0]=='z' and b[-1][0]=='f'
""",
    ("a[p][0]!=b[p][0]", "a[p]!=b[p]"),
)


add(
    "hotkeys",
    "editor",
    "Choose the longest matching key binding. Do not mutate inputs.",
    [
        (
            "chord.mjs",
            "tokens(text) splits a string on whitespace, drops empty tokens and lowercases ASCII letters. Return the list.",
            """export function tokens(s){return s.toLowerCase().split(/\\s+/).filter(Boolean)}""",
        ),
        (
            "bindings.mjs",
            "match(bindings,typed) uses tokens on typed and every binding text. Bindings are [text,action] pairs. Find the longest nonempty binding in tokens that is a prefix of typed. On ties the last declared wins. Return [action,unconsumed_tokens] or null.",
            """import {tokens} from './chord.mjs'
export function match(bindings,typed){
 const keys=tokens(typed);let size=0,out=null
 for(const [b,a] of bindings){
   const v=tokens(b)
   if(v.length&&v.length>=size&&v.every((k,i)=>keys[i]===k)){
     size=v.length;out=[a,keys.slice(size)]
   }
 }
 return out
}""",
        ),
    ],
    "import {match} from './bindings.mjs';assert.deepEqual(match([['g','go']],'G a'),['go',['a']]);",
    """import {tokens} from './chord.mjs';import {match} from './bindings.mjs';
assert.deepEqual(tokens('  A\\tB   c '),['a','b','c']);
assert.equal(match([[' ','zero'],['cat','x']],'catch'),null);
for(let n=1;n<=8;n++)for(let m=0;m<10;m++){
 const b=[[' ','blank']];
 for(let i=1;i<=n;i++){b.push(['a '.repeat(i),'old']);b.push(['A '.repeat(i),i]);}
 const before=structuredClone(b);
 assert.deepEqual(match(b,'a '.repeat(m)+'B'),m?[Math.min(n,m),[...Array(Math.max(m-n,0)).fill('a'),'b']]:null);
 assert.deepEqual(b,before);
}""",
    ("v.length>=size", "v.length>size"),
)

add(
    "bundles",
    "manufacturing",
    "Select a production mix. Do not change the inputs.",
    [
        (
            "offers.py",
            "offers(rows) takes [units,cost] integer pairs. Return a dictionary from each positive unit count to its lowest nonnegative cost. Ignore invalid rows. Free offers are valid.",
            """def offers(rows):
    out={}
    for n,c in rows:
        if n>0 and c>=0: out[n]=min(c,out.get(n,c))
    return out""",
        ),
        (
            "mix.py",
            "cost(rows,need) uses offers. Return the minimum total cost to produce exactly need units using any number of each offer, None if impossible. need is a nonnegative integer.",
            """from offers import offers
def cost(rows,need):
    options=offers(rows)
    dp=[0]
    for i in range(1,need+1):
        dp.append(min((dp[i-u]+c for u,c in options.items() if u<=i and dp[i-u] is not None),default=None))
    return dp[need]""",
        ),
    ],
    "from mix import cost\nassert cost([[2,1],[3,6]],4)==2",
    """from offers import offers
from mix import cost
assert offers([[2,1],[2,9],[0,1],[-1,1],[3,-1],[5,0]])=={2:1,5:0}
assert cost([],0)==0 and cost([],2) is None
for a,b in [(2,3),(5,2),(4,6),(1,7)]:
    for n in range(20):
        for x,y in [(2,4),(7,3),(0,2)]:
            rows=[[a,x],[b,y],[a,x+1]]
            expected=min((i*x+j*y for i in range(n+1) for j in range(n+1) if i*a+j*b==n),default=None)
            assert cost(rows,n)==expected
            assert rows[0]==[a,x]
""",
    ("min(c,out.get(n,c))", "c"),
    {
        "offers.py": "def offers(rows): return dict(rows)\n",
        "mix.py": "def cost(rows,need): return 0 if not need else None\n",
    },
)


add(
    "cooldown",
    "operations",
    "Adapt a polling interval to server responses. Do not mutate inputs.",
    [
        (
            "backoff.mjs",
            "delays(codes,base,cap) returns one integer delay per status. Start at base. On 429 or >=500, double the current delay, capped at cap. On 200..299 reset to base. Otherwise keep current delay. Emit after updating. 1<=base<=cap.",
            """export function delays(codes,base,cap){let d=base;return codes.map(c=>d=c===429||c>=500?Math.min(cap,d*2):c>=200&&c<300?base:d)}""",
        ),
        (
            "poll.mjs",
            "schedule(codes,base,cap,end) uses delays. Starting at zero accumulate each delay. Return the list of cumulative times that do not exceed end, excluding the initial zero.",
            """import {delays} from './backoff.mjs'
export function schedule(codes,base,cap,end){let t=0;return delays(codes,base,cap).map(d=>t+=d).filter(v=>v<=end)}""",
        ),
    ],
    "import {schedule} from './poll.mjs';assert.deepEqual(schedule([200,503,200],2,10,9),[2,6,8]);",
    """import {delays} from './backoff.mjs';import {schedule} from './poll.mjs';
assert.deepEqual(delays([],2,8),[]);
for(let a=1;a<=8;a++){
 const statuses=[500,429,400,299,300,499,503,200];
 const v=[2,3,3,1,1,1,2,1].map(x=>x*a);
 assert.deepEqual(delays(statuses,a,3*a),v);
 for(let t=0;t<=15*a;t++){
    const times=[2,5,8,9,10,11,13,14].map(x=>x*a);
    assert.deepEqual(schedule(statuses,a,3*a,t),times.filter(x=>x<=t));
 }
 assert.deepEqual(statuses,[500,429,400,299,300,499,503,200]);
}""",
    ("c>=500", "c>500"),
)


add(
    "ballots",
    "collaboration",
    "Count votes with editable ballots. Do not modify inputs.",
    [
        (
            "latest.py",
            "active(records) takes [voter,choice] pairs of strings in chronological order. Return a dict of each voter's last choice. An empty choice withdraws that ballot. A later choice can reinstate it.",
            """def active(records):
    return {v:c for v,c in dict(records).items() if c}""",
        ),
        (
            "results.py",
            "leaders(records,minimum) uses active. Return all choices tied for highest count in ascending lexicographic order, or [] if no choice reaches minimum. minimum is a positive integer.",
            """from latest import active
from collections import Counter
def leaders(records,minimum):
    d=Counter(active(records).values())
    n=max(d.values(),default=0)
    return sorted(k for k,v in d.items() if v==n and v>=minimum)""",
        ),
    ],
    "from results import leaders\nassert leaders([['a','z'],['b','z'],['c','x']],1)==['z']",
    """from latest import active
from results import leaders
from itertools import product
assert active([['a','z'],['a',''],['b','a'],['a','t']])=={'b':'a','a':'t'}
for seq in product(('a','x',''),repeat=4):
    a=[['s','z'],['p','x'],*map(list,zip('pqrs',seq))]
    for n in range(1,5):
        counts=[seq.count(k) for k in 'ax']
        assert leaders(a,n)==[k for k in 'ax' if seq.count(k)==max(counts) and seq.count(k)>=n]
    assert a[0]==['s','z'] and a[-1][0]=='s'
""",
    ("dict(records).items()", "dict(r for r in records if r[1]).items()"),
    {
        "latest.py": "def active(records): return dict(records)\n",
        "results.py": "def leaders(records,minimum): return []\n",
    },
)


add(
    "mosaic",
    "graphics",
    "Implement reversible serpentine indexing for an LED panel.",
    [
        (
            "panel.mjs",
            "point(index,width,height) returns the [x,y] for a zero-based integer index. The top row runs left to right, the next right to left, alternating thereafter. Origin is top left. Return null outside the panel. Dimensions are positive integers.",
            """export function point(i,w,h){if(i<0||i>=w*h)return null;const y=Math.floor(i/w);return [y%2?w-1-i%w:i%w,y]}""",
        ),
        (
            "wiring.mjs",
            "wire(x,y,width,height) returns the inverse integer index for integer coordinates, null outside the panel. Must agree with point. Do not enumerate the panel.",
            """export function wire(x,y,w,h){if(x<0||x>=w||y<0||y>=h)return null;return y*w+(y%2?w-1-x:x)}""",
        ),
    ],
    "import {wire} from './wiring.mjs';assert.deepEqual(wire(1,0,5,3),1);",
    """import {point} from './panel.mjs';import {wire} from './wiring.mjs';
for(let w=1;w<=8;w++)for(let h=1;h<=7;h++){
 let coords=[];
 for(let j=0;j<h;j++){
  const row=Array.from({length:w},(_,i)=>[i,j]);coords.push(...(j%2?row.reverse():row));
 }
 coords.forEach(([x,y],i)=>{assert.deepEqual(point(i,w,h),[x,y]);assert.equal(wire(x,y,w,h),i)});
 for(const i of [-1,w*h])assert.equal(point(i,w,h),null);
 for(const [x,y] of [[-1,0],[0,-1],[w,0],[0,h]])assert.equal(wire(x,y,w,h),null);
}""",
    ("w-1-x", "w-x"),
    {
        "panel.mjs": "export function point(i,w,h){return [i%w, Math.floor(i/w)]}\n",
        "wiring.mjs": "export function wire(x,y,w,h){return x*h+y}\n",
    },
)


add(
    "hysteresis",
    "instrumentation",
    "Detect sustained alarm periods. Do not modify inputs.",
    [
        (
            "relay.py",
            "states(samples,low,high) starts off. For each number turn on at or above high, off at or below low, otherwise keep previous state. None forces off. Return booleans after each update. low<high.",
            """def states(samples,low,high):
    out=[]
    on=False
    for v in samples:
        if v is None or v<=low: on=False
        elif v>=high: on=True
        out.append(on)
    return out""",
        ),
        (
            "alarms.py",
            "runs(samples,low,high,length) uses states. Return [start,end] pairs for maximal consecutive on runs containing at least length samples. Use zero-based inclusive start and exclusive end. Include a run reaching the end. length is a positive integer.",
            """from relay import states
def runs(samples,low,high,length):
    out=[]
    start=None
    for i,on in enumerate(states(samples,low,high)+[False]):
        if on and start is None: start=i
        if not on and start is not None:
            if i-start>=length: out.append([start,i])
            start=None
    return out""",
        ),
    ],
    "from alarms import runs\nassert runs([1,6,8,0],1,5,1)==[[1,3]]",
    """from relay import states
from alarms import runs
from itertools import groupby,product
for seq in product([1,2,3,None],repeat=4):
    a=list(seq)
    expected=[next((x==3 for x in reversed(seq[:i]) if x!=2),False) for i in range(1,len(seq)+1)]
    assert states(a,1,3)==expected
    for n in [1,2,3]:
        spans=[]
        for k,g in groupby(enumerate(expected),lambda pair:pair[1]):
            indices=[i for i,_ in g]
            if k and len(indices)>=n: spans.append([indices[0],indices[-1]+1])
        assert runs(a,1,3,n)==spans
    assert a==list(seq)
""",
    ("i-start>=length", "i-start>length"),
)


def controls(tasks=TASKS, variants=CONTROLS):
    import tempfile
    from kaos.harness.workspace import Workspace

    OUTCOMES.update(tasks)
    for key, (good, bad) in variants.items():
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "project"
            tasks[key].seed(root)
            with Workspace(root, strict=True, network=False) as ws:
                assert ws.run("python3 -B smoke.py").returncode == 0, key
                assert ws.run("python3 -B acceptance.py").returncode != 0, key
                assert ws.run_argv(["python3", "-B", "-c", tasks[key].hidden]).returncode != 0, key
        assert all(score(key, good).values()), key
        assert score(key, bad) == dict(scope=True, smoke=True, owner=True, hidden=False), key


def main(tasks=TASKS, variants=CONTROLS):
    import compare

    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path, nargs="?")
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--report", action="store_true")
    a = parser.parse_args()
    if a.controls:
        controls(tasks, variants)
        return
    if not a.path:
        parser.error("Choose a trial directory")
    if a.report:
        rows = read(a.path, tasks, limit=24)
        result = report(rows, tasks, limit=24)
        print(json.dumps(result, indent=2))
        (a.path.parent / "scores.json").write_text(json.dumps(rows, indent=2))
        return
    CASES.update(tasks)
    compare.LIMIT, compare.SECONDS, compare.RECOVERY = 24, 180, True
    sys.argv = [sys.argv[0], str(a.path), *tasks, "--arms", "adaptive", "opencode", "openhands"]
    compare.main()


if __name__ == "__main__":
    main()
