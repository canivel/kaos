"""Private out-of-sample test for Kaos f851fd1. Freeze before any model calls."""

import json
from dataclasses import dataclass
from pathlib import Path
import sys

from cases import CASES, Product, javascript
from independent_report import compare as report, read
from outcome_controls import OUTCOMES, score


@dataclass
class Maintenance(Product):
    initial: dict | None = None

    def seed(self, root):
        super().seed(root)
        for file, source in self.initial.items():
            (root / file).write_text(source)


TASKS = {}
CONTROLS = {}


def add(name, area, goal, components, visible, hidden, mutation, initial=None):
    files = {file: spec for file, spec, _ in components}
    if components[0][0].endswith(".py"):
        case = Product(area, goal + " Python standard library only.", files, visible, hidden)
    else:
        case = javascript(area, goal, files, visible, hidden)
    if initial:
        case = Maintenance(**vars(case), initial=initial)
    TASKS[name] = case
    good = {file: code + "\n" for file, _, code in components}
    CONTROLS[name] = good, {file: code.replace(*mutation) for file, code in good.items()}


add(
    "release_waves",
    "devtools",
    "Group packages into simultaneous dependency waves. Do not mutate input.",
    [
        (
            "dependencies.py",
            "requirements(names,edges) takes unique string names and [package,dependency] pairs. Return a dict from each name to a sorted, duplicate-free list of its direct dependencies. Ignore edges with either endpoint unknown. Keep self edges.",
            """def requirements(names,edges):
    return {n:sorted({b for a,b in edges if a==n and b in names}) for n in names}""",
        ),
        (
            "waves.py",
            "waves(names,edges) uses requirements. Each round emit ALL remaining names whose dependencies completed before this round, sorted ascending. Return a list of rounds. If any cycle exists return None, even after progress.",
            """from dependencies import requirements
def waves(names,edges):
    d=requirements(names,edges); left=set(names); out=[]
    while left:
        nxt=sorted(n for n in left if left.isdisjoint(d[n]))
        if not nxt:return None
        left.difference_update(nxt); out.append(nxt)
    return out""",
        ),
    ],
    "from waves import waves\nassert waves(['b','a'],[['b','a']])==[['a'],['b']]",
    """from dependencies import requirements
from waves import waves
import copy,random
r=random.Random(650)
assert waves([],[])==[] and waves(['a','b'],[['b','b']]) is None
for i in range(64):
 names=r.sample(list('abcdefg'),1+i%7); edges=[]
 for a in names:
    for b in names:
        if a!=b and r.random()<0.2: edges.append([a,b])
 edges+=edges[:1]+[[names[0],'?'],['?',names[0]]]
 old=copy.deepcopy((names,edges))
 graph={k:set() for k in names}
 for a,b in edges:
    if a in graph and b in graph:graph[a].add(b)
 assert requirements(names,edges)=={k:sorted(v) for k,v in graph.items()}
 result=[]
 while graph:
    free=sorted(k for k,v in graph.items() if not v)
    if not free:result=None;break
    result.append(free)
    graph={k:v.difference(free) for k,v in graph.items() if k not in free}
 assert waves(names,edges)==result and (names,edges)==old""",
    ("if not nxt:return None", "if not nxt:return out"),
)


add(
    "sprite_spans",
    "graphics",
    "Encode byte-valued pixel rows without modifying them.",
    [
        (
            "spans.mjs",
            "export spans(row) returns [value,count] pairs for each maximal consecutive group of equal pixels in order. Never merge across a different pixel.",
            """export function spans(row){const a=[];for(const v of row){const p=a.at(-1);if(p&&p[0]===v)p[1]++;else a.push([v,1])}return a}""",
        ),
        (
            "texture.mjs",
            "export pack(rows,limit) uses spans per row. Split each pair into chunks of at most limit pixels, full chunks first. Return one flat array alternating count then value, with a single zero count terminating EVERY row, including empty rows. limit is a positive integer.",
            """import {spans} from './spans.mjs';
export function pack(rows,limit){const out=[];for(const r of rows){for(let [v,n] of spans(r)){while(n>0){const m=Math.min(limit,n);out.push(m,v);n-=m}}out.push(0)}return out}""",
        ),
    ],
    "import {pack} from './texture.mjs';assert.deepEqual(pack([[3,3,1]],3),[2,3,1,1,0]);",
    """import {pack} from './texture.mjs';import {spans} from './spans.mjs';
assert.deepEqual(spans([]),[]);assert.deepEqual(spans([0,0,1,0]),[[0,2],[1,1],[0,1]]);
assert.deepEqual(pack([],2),[]);
for(let i=0;i<64;i++){
 const rows=Object.freeze([[],Array(i).fill(i%3),[2,0,2,2,0,0,0],[]].map(Object.freeze));
 const k=i%6+1,expected=[];
 for(const row of rows){
   for(let j=0;j<row.length;){let n=1;while(n<k&&row[j+n]===row[j])n++;
      expected.push(n,row[j]);j+=n}
   expected.push(0)}
 assert.deepEqual(pack(rows,k),expected);
}""",
    ("out.push(0)", "if(r.length)out.push(0)"),
)


add(
    "sensor_windows",
    "analytics",
    "Extend existing rolling analytics to support missing readings and medians. Keep both existing functions working. Never modify input.",
    [
        (
            "history.py",
            "recent(values,width) must still return the last width raw entries. Add observed(values,width) to return the non-None entries from that suffix, preserving order and zeros. width is positive. Readings are integers or None.",
            """def recent(values,width):return values[-width:]
def observed(values,width):return [v for v in recent(values,width) if v is not None]""",
        ),
        (
            "trend.py",
            "keep last(values) returning the final raw value or None for empty. Add medians(values,width,minimum) using observed on every prefix of lengths 1 through len(values). Return one median per prefix or None when fewer than minimum observed values are available. Average the middle pair for even counts. minimum is positive.",
            """from history import observed
from statistics import median
def last(values):return values[-1] if values else None
def medians(values,width,minimum):
    out=[]
    for i in range(1,len(values)+1):
        v=observed(values[:i],width)
        out.append(median(v) if len(v)>=minimum else None)
    return out""",
        ),
    ],
    "from trend import medians\nassert medians([3,1],2,1)==[3,2]",
    """from trend import last,medians
from history import recent,observed
import random
r=random.Random(827)
for i in range(64):
 x=r.choices([None,None,-3,0,1,4,8],k=i%17);orig=x[:];w=1+i%6;m=1+i%4
 assert last(x)==(orig[-1] if orig else None) and recent(x,w)==orig[-w:]
 assert observed(x,w)==[v for v in orig[-w:] if v!=None]
 expected=[]
 for j in range(len(x)):
    a=sorted(v for t,v in enumerate(orig) if j-w<t<=j and v is not None)
    n=len(a)
    expected.append(None if n<m else (a[(n-1)//2]+a[n//2])/2)
 assert medians(x,w,m)==expected and x==orig""",
    ("if v is not None", "if v"),
    {
        "history.py": "def recent(values, width):\n    return values[-width:]\n",
        "trend.py": "def last(values):\n    return values[-1] if values else None\n",
    },
)


add(
    "folder_rollup",
    "storage",
    "Aggregate file sizes under folders without double counting. Keep inputs unchanged.",
    [
        (
            "paths.mjs",
            "export normalize(path) takes an absolute path string. Remove empty segments and dots. A .. segment pops one component if possible. Return an absolute path with no trailing slash except root.",
            """export function normalize(path){const a=[];for(const s of path.split('/')){if(s==='..')a.pop();else if(s&&s!=='.')a.push(s)}return '/'+a.join('/')}""",
        ),
        (
            "usage.mjs",
            "export usage(entries,folder) uses normalize on folder and every file path. entries are [path,bytes] pairs with nonnegative integer sizes. Last entry per normalized path wins. Return total bytes of strict descendants of folder at any depth. Exclude a file exactly equal to folder.",
            """import {normalize} from './paths.mjs';
export function usage(entries,folder){const f=normalize(folder),p=f==='/'?f:f+'/';let n=0;
for(const [s,b] of new Map(entries.map(([k,v])=>[normalize(k),v])))if(s!==f&&s.startsWith(p))n+=b;return n}""",
        ),
    ],
    "import {usage} from './usage.mjs';assert.equal(usage([['/a/p',4]],'/a'),4);",
    """import {usage} from './usage.mjs';import {normalize} from './paths.mjs';
assert.equal(normalize('/../a/.//b/../../..'),'/');assert.equal(normalize('//x/./z/../y/'),'/x/y');
for(let i=0;i<64;i++){
 const a='/team'+i,b=a+'x';
 const x=Object.freeze([[a+'/f',5],[a+'/sub/../f',i],[a+'//deep/q',3],[b+'/k',4],[a,7]].map(Object.freeze));
 assert.equal(usage(x,a+'/./'),i+3);
 assert.equal(usage(x,'/'),i+14);
 assert.equal(usage(x,a+'/deep'),3);assert.equal(usage(x,b),4);
}""",
    ("s.startsWith(p)", "s.startsWith(f)"),
)


add(
    "quota_split",
    "billing",
    "Allocate indivisible credits in proportion to integer weights. Keep inputs unchanged.",
    [
        (
            "shares.py",
            "shares(weights,total) takes a list of nonnegative integer weights and a nonnegative integer total. Return [floor,remainder] pairs in order using integer division of weight*total by sum(weights). If sum is zero return [0,0] for each entry.",
            """def shares(weights,total):
    d=sum(weights)
    return [list(divmod(w*total,d)) if d else [0,0] for w in weights]""",
        ),
        (
            "allocation.py",
            "allocate(weights,total) uses shares. Return a list of floor amounts with the leftover credits distributed one per entry in order of decreasing remainder, lower index first on ties. If sum of weights is zero return all zeros.",
            """from shares import shares
def allocate(weights,total):
    a=shares(weights,total); out=[v for v,r in a]
    if sum(weights):
        for i in sorted(range(len(a)),key=lambda i:(-a[i][1],i))[:total-sum(out)]:out[i]+=1
    return out""",
        ),
    ],
    "from allocation import allocate\nassert allocate([1,2],6)==[2,4]",
    """from shares import shares
from allocation import allocate
import random
r=random.Random(998)
assert allocate([1,1,1],2)==[1,1,0] and allocate([0,0],9)==[0,0]
for i in range(64):
 w=r.choices([0,1,2,7,20],k=i%11);orig=w[:];t=i*i;d=sum(w) or 1
 q=[t*x//d for x in w];res=[t*x-a*d for a,x in zip(q,w)]
 assert shares(w,t)==[[v,r] for v,r in zip(q,res)]
 if sum(w):
    for _ in range(t-sum(q)):
        j=res.index(max(res));q[j]+=1;res[j]=-1
 assert allocate(w,t)==q and w==orig""",
    ("(-a[i][1],i)", "(-a[i][1],-i)"),
)


add(
    "edit_history",
    "editor",
    "Extend the existing editor with redo. Preserve append and existing add behavior. Never mutate inputs.",
    [
        (
            "buffer.mjs",
            "Keep export append(text,chunk) concatenating strings. Add export apply(text,action) where ['add',chunk] appends via append and ['cut',n] drops the last n characters (nonnegative integer, clamp at empty). All text is ASCII.",
            """export function append(text,chunk){return text+chunk}
export function apply(text,[op,v]){return op==='add'?append(text,v):text.slice(0,Math.max(0,text.length-v))}""",
        ),
        (
            "editor.mjs",
            "Update export replay(actions) to use apply starting from empty text. Support ['undo'] and ['redo'] one step at a time, ignoring unavailable steps. A text-changing action clears redo history. Edits that leave text unchanged do not affect either history. Return final text.",
            """import {apply} from './buffer.mjs';
export function replay(actions){let history=[''],i=0;for(const a of actions){
if(a[0]==='undo')i=Math.max(0,i-1);else if(a[0]==='redo')i=Math.min(history.length-1,i+1);
else{const v=apply(history[i],a);if(v!==history[i]){history=history.slice(0,i+1);history.push(v);i++}}}
return history[i]}""",
        ),
    ],
    "import {replay} from './editor.mjs';assert.equal(replay([['add','ab'],['undo']]),'');",
    """import {append,apply} from './buffer.mjs';import {replay} from './editor.mjs';
assert.equal(append('x','b'),'xb');assert.equal(apply('abc',['cut',0]),'abc');assert.equal(apply('a',['cut',5]),'');
for(let i=0;i<64;i++){
 const p='x'+i,u=['undo'],r=['redo'],a=['add',p],b=['add','!'],z=['cut',0];
 const actions=Object.freeze([u,a,b,u,z,r].map(Object.freeze));
 assert.equal(replay(actions),p+'!');
 assert.equal(replay([a,b,u,['add','?'],r]),p+'?');
 assert.equal(replay([a,b,u,u,r,r,r]),p+'!');
 assert.equal(replay([a,['cut',i],u]),i?p:'');
}""",
    ("if(v!==history[i])", "if(true)"),
    {
        "buffer.mjs": "export function append(text,chunk){return text+chunk}\n",
        "editor.mjs": "import {append} from './buffer.mjs';\nexport function replay(actions){return actions.reduce((s,a)=>append(s,a[1]),'')}\n",
    },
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
