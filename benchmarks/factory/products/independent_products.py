"""A fresh paired evaluation. The graders and independent implementations stay outside projects."""

import sys
from cases import CASES, Product, javascript

TASKS, REFERENCES, FAULTS = {}, {}, {}


def add(key, domain, goal, first, second, visible, hidden, fault):
    files = {name: spec for name, spec, _ in (first, second)}
    if first[0].endswith(".py"):
        product = Product(
            domain, goal + " Python, pure functions, standard library only.", files, visible, hidden
        )
    else:
        product = javascript(domain, goal, files, visible, hidden)
    TASKS[key] = product
    REFERENCES[key] = tuple(text + "\n" for _, _, text in (first, second))
    FAULTS[key] = fault


add(
    "ledger",
    "saas",
    "Report outstanding invoice balances by customer. Do not mutate inputs.",
    (
        "payments.py",
        "settled(rows) takes [paymentId,customer,cents] rows with string IDs and signed integer cents. First occurrence of each paymentId wins globally. Return a dict of summed cents per customer, keeping zero totals.",
        """def settled(rows):
    out={};seen=set()
    for p,c,x in rows:
        if p in seen: continue
        seen.add(p)
        out[c]=out.get(c,0)+x
    return out""",
    ),
    (
        "debts.py",
        "due(bills,rows) uses settled. Bills is a dict mapping customer to invoiced cents. Return [customer,unpaid] pairs only for billed customers with strictly positive unpaid cents after subtracting payments. Sort by decreasing unpaid then ascending customer string.",
        """from payments import settled
def due(bills,rows):
    d=settled(rows)
    return sorted([[k,v-d.get(k,0)] for k,v in bills.items() if v>d.get(k,0)],key=lambda p:(-p[1],p[0]))""",
    ),
    "from debts import due\nassert due({'a':10},[['x','a',2]])==[['a',8]]",
    """from debts import due
from payments import settled
r=[['a','z',4],['a','x',7],['b','x',-2],['c','q',0],['d','t',11]]
assert settled(r)=={'z':4,'x':-2,'q':0,'t':11}
assert due({'z':10,'x':4,'a':2,'t':6},r)==[['x',6],['z',6],['a',2]]
assert due({},[])==[] and due({'a':0},[])==[]""",
    ("if p in seen:", "if False:"),
)

add(
    "drafts",
    "mobile",
    "Reconcile offline text drafts without changing any inputs.",
    (
        "versions.mjs",
        "export latest(rows) takes [id,version,text] rows with string IDs, integer versions, and string or null text. Return one row per ID in first appearance order. Highest version wins, later row on ties. Keep null rows.",
        """export function latest(rows){const m=new Map; for(const r of rows){if(!m.has(r[0])||m.get(r[0])[1]<=r[1])m.set(r[0],r)}return [...m.values()]}""",
    ),
    (
        "sync.mjs",
        "export merge(remote,local) uses latest on remote rows followed by local rows. Drop winning rows with null text. Return [id,text] pairs sorted by id ascending (ASCII). Keep empty strings.",
        """import {latest} from './versions.mjs';
export const merge=(a,b)=>latest([...a,...b]).filter(r=>r[2]!==null).map(([i,v,t])=>[i,t]).sort((x,y)=>x[0]<y[0]?-1:1)""",
    ),
    "import {merge} from './sync.mjs';assert.deepEqual(merge([['a',1,'x']],[['a',2,'y']]),[['a','y']]);",
    """import {merge} from './sync.mjs';import {latest} from './versions.mjs';
const a=Object.freeze([['x',2,'a'],['z',2,'b'],['x',1,'bad'],['a',3,'ok']].map(Object.freeze));
const b=Object.freeze([['z',2,null],['x',2,''],['a',1,null]].map(Object.freeze));
assert.deepEqual(latest([...a,...b]),[['x',2,''],['z',2,null],['a',3,'ok']]);
assert.deepEqual(merge(a,b),[['a','ok'],['x','']]);assert.deepEqual(merge([],[]),[])""",
    ("[1]<=r[1]", "[1]<r[1]"),
)

add(
    "samples",
    "data",
    "Build a data quality report for ordered sensor samples. Never mutate the list.",
    (
        "gaps.py",
        "missing(values) takes a list of integers or None. Return [start,end] index pairs in order for every maximal consecutive block of None, with end exclusive.",
        """def missing(values):
    out=[]
    for i,x in enumerate(values):
        if x is not None:continue
        if out and out[-1][1]==i:out[-1][1]+=1
        else:out.append([i,i+1])
    return out""",
    ),
    (
        "repair.py",
        "fill(values,limit) uses missing. Replace a missing block with the value immediately before it only if a preceding value exists and the whole block length is at most limit (nonnegative integer). Return a new list. Never partially fill a block.",
        """from gaps import missing
def fill(values,limit):
    out=values[:]
    for a,b in missing(values):
        if a and b-a<=limit:out[a:b]=[values[a-1]]*(b-a)
    return out""",
    ),
    "from repair import fill\nassert fill([1,None,2],2)==[1,1,2]",
    """from repair import fill
from gaps import missing
a=[None,0,None,None,2,None,None,None,-1,None];before=a[:]
assert missing(a)==[[0,1],[2,4],[5,8],[9,10]]
assert fill(a,2)==[None,0,0,0,2,None,None,None,-1,-1] and a==before
assert fill([],0)==[] and fill([None,None],4)==[None,None] and fill(a,0)==a""",
    ("b-a<=limit", "b-a<limit"),
)

add(
    "cooldown",
    "game",
    "Simulate ability use from input events. Do not modify inputs.",
    (
        "casts.mjs",
        "export accepted(times,delay) takes nondecreasing integer times and a nonnegative integer delay. Accept the first cast. Accept each later cast only if at least delay time has elapsed since the last accepted cast. Return accepted times in order.",
        """export function accepted(a,d){const out=[];for(const t of a)if(!out.length||t-out.at(-1)>=d)out.push(t);return out}""",
    ),
    (
        "buff.mjs",
        "export uptime(times,delay,duration) uses accepted. Each accepted cast activates a buff from its time for duration time units (nonnegative integer). Return total time active counting overlaps once, including time after the last event.",
        """import {accepted} from './casts.mjs';
export function uptime(t,d,n){let total=0,end=-Infinity;for(const x of accepted(t,d)){total+=x+n-Math.max(x,end);end=x+n}return total}""",
    ),
    "import {uptime} from './buff.mjs';assert.equal(uptime([1,5],2,3),6);",
    """import {uptime} from './buff.mjs';import {accepted} from './casts.mjs';
const a=Object.freeze([0,1,2,2,3,9]);assert.deepEqual(accepted(a,2),[0,2,9]);
assert.deepEqual(accepted([1,1,1],0),[1,1,1]);assert.equal(uptime(a,2,4),10);
assert.equal(uptime([],1,2),0);assert.equal(uptime([0,0,1],0,3),4);assert.equal(uptime(a,2,0),0);""",
    (">=d", ">d"),
)

add(
    "rollouts",
    "research",
    "Compare experiment scores only on common seeds without changing the source rows.",
    (
        "attempts.py",
        "best(rows) takes [seed,score] rows with integer seed and integer or None score. Return a dictionary of maximum nonmissing score per seed. Omit seeds with only missing scores.",
        """def best(rows):
    out={}
    for k,v in rows:
        if v is not None:out[k]=max(out.get(k,v),v)
    return out""",
    ),
    (
        "compare_runs.py",
        "paired(base,candidate) uses best on each run. For common seeds return [seed,delta] pairs where delta is candidate minus base. Sort by decreasing absolute delta, then increasing numeric seed. Include zero deltas.",
        """from attempts import best
def paired(base,candidate):
    a,b=best(base),best(candidate)
    return sorted([[k,b[k]-a[k]] for k in a.keys() & b.keys()],key=lambda r:(-abs(r[1]),r[0]))""",
    ),
    "from compare_runs import paired\nassert paired([[1,4]],[[1,7]])==[[1,3]]",
    """from compare_runs import paired
from attempts import best
a=[[10,-1],[2,0],[2,-1],[5,None],[9,1],[7,2]]
assert best(a)=={10:-1,2:0,9:1,7:2}
assert paired(a,[[10,1],[2,-2],[7,2],[9,-5],[5,0],[8,2]])==[[9,-6],[2,-2],[10,2],[7,0]]
assert paired([],[])==[] and best([[1,None]])=={}""",
    ("-abs(r[1])", "-r[1]"),
)

add(
    "cart",
    "saas",
    "Price a cart with one free item per full group of three units per SKU. Leave the inputs unchanged.",
    (
        "lines.mjs",
        "export totals(rows) takes [sku,change] pairs of string and signed integer. Return [sku,quantity] pairs for strictly positive final sums, in order of first appearance. Sum all changes before filtering.",
        """export function totals(rows){const m=new Map();for(const [s,n] of rows)m.set(s,(m.get(s)||0)+n);return [...m].filter(([,n])=>n>0)}""",
    ),
    (
        "checkout.mjs",
        "export bill(rows,prices) uses totals and a plain object of integer unit prices in cents. Ignore SKUs absent from own keys of prices. For each SKU charge all its units minus one free for every three. Return the total integer cents.",
        """import {totals} from './lines.mjs';
export function bill(rows,p){let t=0;for(const [s,n] of totals(rows))if(Object.hasOwn(p,s))t+=(n-Math.floor(n/3))*p[s];return t}""",
    ),
    "import {bill} from './checkout.mjs';assert.equal(bill([['a',2]],{a:4}),8);",
    """import {bill} from './checkout.mjs';import {totals} from './lines.mjs';
const r=Object.freeze([['z',-2],['a',7],['b',-1],['z',5],['x',8]].map(Object.freeze));
assert.deepEqual(totals(r),[['z',3],['a',7],['x',8]]);
assert.equal(bill(r,{a:2,z:1}),12);assert.equal(bill([['toString',3]],{}),0);assert.equal(bill([],{}),0);""",
    ("Math.floor(n/3)", "Math.floor(n/4)"),
)

add(
    "shifts",
    "operations",
    "Find available appointment slots. Do not modify input intervals.",
    (
        "windows.py",
        "union(rows) takes unsorted [start,end] integer pairs. Ignore end <= start. Merge overlapping or touching intervals and return sorted [start,end] lists.",
        """def union(rows):
    a=[]
    for s,e in sorted(rows):
        if e<=s:continue
        if a and s<=a[-1][1]: a[-1][1]=max(a[-1][1],e)
        else:a.append([s,e])
    return a""",
    ),
    (
        "slots.py",
        "available(rows,lo,hi,size) uses union. Return all start times for size-long slots fully inside [lo,hi) with no overlap with busy intervals. Try only lo, lo+size, lo+2*size, etc. All intervals half open. Integers lo <= hi and size > 0.",
        """from windows import union
def available(rows,lo,hi,size):
    busy=union(rows)
    return [t for t in range(lo,hi-size+1,size) if all(t+size<=s or t>=e for s,e in busy)]""",
    ),
    "from slots import available\nassert available([[1,2]],0,6,2)==[2,4]",
    """from slots import available
from windows import union
r=[[6,7],[3,3],[2,4],[1,2],[6,8],[9,7]]
assert union(r)==[[1,4],[6,8]] and r[0]==[6,7]
assert available(r,0,11,2)==[4,8] and available([[-2,0],[4,8]],0,4,2)==[0,2]
assert available([],1,1,1)==[]""",
    ("s<=a[-1][1]", "s<a[-1][1]"),
)

add(
    "chapters",
    "mobile",
    "Restore playback in a playlist after track lengths change. Leave inputs unchanged.",
    (
        "chapters.mjs",
        "export offsets(lengths) returns the starting time of each track. Track lengths are nonnegative integers. The first starts at zero. Keep zero-length tracks.",
        """export function offsets(a){let t=0;return a.map(n=>{const b=t;t+=n;return b})}""",
    ),
    (
        "seek.mjs",
        "export locate(lengths,t) uses offsets. Return [zeroBasedTrackIndex,elapsedInTrack] at integer time t. Track ends are exclusive. Skip zero-length tracks. Return null outside playback.",
        """import {offsets} from './chapters.mjs';
export function locate(a,t){const s=offsets(a);for(let i=0;i<a.length;i++)if(t>=s[i]&&t<s[i]+a[i])return [i,t-s[i]];return null}""",
    ),
    "import {locate} from './seek.mjs';assert.deepEqual(locate([2,5],3),[1,1]);",
    """import {offsets} from './chapters.mjs';import {locate} from './seek.mjs';
const a=Object.freeze([0,3,0,4]);assert.deepEqual(offsets(a),[0,0,3,3]);
assert.deepEqual(locate(a,0),[1,0]);assert.deepEqual(locate(a,3),[3,0]);
for(const t of [-1,7,8])assert.equal(locate(a,t),null);assert.equal(locate([],0),null);""",
    ("t<s[i]+a[i]", "t<=s[i]+a[i]"),
)

add(
    "retention",
    "data",
    "Compute exact cohort retention counts. Do not modify the inputs.",
    (
        "cohorts.py",
        "joined(events) takes an unsorted list of [user,day] rows. Return a dict mapping each string user to their earliest integer day. Duplicates are allowed.",
        """def joined(events):
    d={}
    for u,t in events:d[u]=min(t,d.get(u,t))
    return d""",
    ),
    (
        "retention.py",
        "counts(events,offset) uses joined. For each distinct first day return [day,cohortSize,returners] in ascending day order. Returners are distinct users with an event exactly offset days after their first day. Offset is a nonnegative integer.",
        """from cohorts import joined
def counts(events,offset):
    first=joined(events)
    seen={(u,t) for u,t in events}
    d={}
    for u,t in first.items():
        row=d.setdefault(t,[t,0,0]);row[1]+=1;row[2]+=int((u,t+offset) in seen)
    return [d[k] for k in sorted(d)]""",
    ),
    "from retention import counts\nassert counts([['a',1],['a',3]],2)==[[1,1,1]]",
    """from cohorts import joined
from retention import counts
e=[['a',5],['b',1],['a',1],['a',5],['c',-2],['b',6],['b',6]]
assert joined(e)=={'a':1,'b':1,'c':-2}
assert counts(e,4)==[[-2,1,0],[1,2,1]] and counts(e,0)==[[-2,1,1],[1,2,2]]
assert counts([],1)==[]""",
    ("min(t,d.get(u,t))", "d.get(u,t)"),
)

add(
    "medals",
    "game",
    "Build the end-of-round scoreboard without mutating rows.",
    (
        "scores.mjs",
        "export scores(rows) takes [player,points] rows of string IDs and signed integers. Return a list of [player,total] pairs sorted by descending summed points. Break ties by first appearance. Include zero totals.",
        """export function scores(rows){const m=new Map();for(const [p,n] of rows)m.set(p,(m.get(p)||0)+n);return [...m].sort((a,b)=>b[1]-a[1])}""",
    ),
    (
        "medals.mjs",
        "export winners(rows,places) uses scores. Return the player IDs occupying the first places positions plus everyone tied with the last included score, in scoreboard order. Places is a nonnegative integer. Return [] for zero places.",
        """import {scores} from './scores.mjs';
export function winners(rows,n){const s=scores(rows);return n?s.filter(([,v],i)=>i<n||v===s[n-1][1]).map(([p])=>p):[]}""",
    ),
    "import {winners} from './medals.mjs';assert.deepEqual(winners([['a',4],['b',2]],1),['a']);",
    """import {scores} from './scores.mjs';import {winners} from './medals.mjs';
const a=Object.freeze([['z',1],['a',2],['q',0],['x',-1],['z',1],['r',5]].map(Object.freeze));
assert.deepEqual(scores(a),[['r',5],['z',2],['a',2],['q',0],['x',-1]]);
assert.deepEqual(winners(a,2),['r','z','a']);assert.deepEqual(winners(a,0),[]);
assert.deepEqual(winners([],1),[]);assert.deepEqual(winners(a,9),['r','z','a','q','x']);""",
    ("||v===s[n-1][1]", ""),
)


def controls():
    from outcome_controls import OUTCOMES, score

    OUTCOMES.update(TASKS)
    for name, case in TASKS.items():
        original = REFERENCES[name]
        mutant = [s.replace(*FAULTS[name]) for s in original]
        good, bad = (
            score(name, dict(zip(case.files, variant, strict=True)))
            for variant in (original, mutant)
        )
        if (
            not all(good.values())
            or not all(bad[k] for k in ("scope", "smoke", "owner"))
            or bad["hidden"]
        ):
            raise ValueError((name, good, bad))
        print(name, "passed controls", flush=True)


if __name__ == "__main__":
    import compare

    if sys.argv[1:] == ["--controls"]:
        controls()
    else:
        CASES.update(TASKS)
        compare.RECOVERY = True
        compare.LIMIT = 16
        compare.SECONDS = 180
        if len(sys.argv) == 2:
            sys.argv.extend([*TASKS, "--arms", "adaptive", "opencode", "openhands"])
        compare.main()
