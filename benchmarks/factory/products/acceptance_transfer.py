"""Unseen, independent example-quality controls. The model gets only the public product."""
from cases import Product, javascript

TRANSFER = {}
REFERENCES = {}
FAULTS = {}


def add(name, module, filename, goal, spec, visible, hidden, solution, mutation):
    create = Product if filename.endswith(".py") else javascript
    TRANSFER[name] = create(module, goal, {filename: spec}, visible, hidden)
    REFERENCES[name] = (solution + "\n",)
    FAULTS[name] = mutation


add("parcels", "shipping", "bins.py", "Pack parcels in arrival order. Pure Python.",
    "loads(weights,cap) returns the successive bin totals. Weights and cap are positive integers. "
    "Skip individual weights above cap. Start a new bin only if the next item would exceed cap. No empty bins.",
    "from bins import loads\nassert loads([1,1],5)==[2]",
    "from bins import loads\nassert loads([1,3,7,2],4)==[4,2] and loads([],3)==[]",
    """def loads(weights,cap):
    out=[]
    for x in weights:
        if x>cap: continue
        if out and out[-1]+x<=cap: out[-1]+=x
        else: out.append(x)
    return out""", ("+x<=cap", "+x<cap"))

add("licenses", "saas", "seats.py", "Compute billable users on a date. Pure Python.",
    "count(rows,day) takes [user,start,end] rows, string names and integer dates. Count distinct users with "
    "at least one active interval. Start is inclusive, end exclusive. Empty intervals do not count.",
    "from seats import count\nassert count([['a',1,4]],2)==1",
    "from seats import count\nx=[['a',1,4],['a',2,4],['b',2,2]]\nassert count(x,4)==0 and count(x,2)==1",
    "def count(rows,day): return len({u for u,a,b in rows if a<=day<b})",
    ("day<b", "day<=b"))

add("ranks", "science", "ranker.py", "Rank observations with ties in Python.",
    "dense(values) returns ranks in the original order for a list of integers. Highest value has rank 1. "
    "Equal values have equal ranks. Use consecutive distinct ranks with no gaps.",
    "from ranker import dense\nx=[5,1]\nassert dense(x)==[1,2]",
    "from ranker import dense\nassert dense([1,3,3,2])==[3,1,1,2] and dense([])==[]",
    "def dense(values): return [1+sorted(set(values),reverse=True).index(x) for x in values]",
    ("set(values)", "values"))

add("labels", "localization", "labels.py", "Deduplicate interface labels. Pure Python.",
    "compact(labels) returns a list of trimmed nonempty ASCII strings, first spelling wins. "
    "Remove duplicates ignoring case after trimming. Keep input order.",
    "from labels import compact\nx=[' Home ','Log In']\nassert compact(x)==['Home','Log In']",
    "from labels import compact\nassert compact(['b',' A ','B','a',''])==['b','A']",
    """def compact(labels):
    d={}
    for v in labels:
        t=v.strip()
        if t:d.setdefault(t.lower(),t)
    return list(d.values())""", ("t.lower()", "t"))

add("frame", "game", "cursor.mjs", "Move a cursor on a circular timeline.",
    "export advance(index,delta,size) for integers. Index starts in [0,size-1], size positive. "
    "Return the new zero-based index after signed delta steps. Wrap in both directions, including multiple laps.",
    "import {advance} from './cursor.mjs';assert.equal(advance(1,1,6),2);",
    "import {advance} from './cursor.mjs';assert.equal(advance(1,-9,6),4);assert.equal(advance(0,3,3),0);",
    "export function advance(i,d,n){return ((i+d)%n+n)%n}", ("((i+d)%n+n)%n", "(i+d)%n"))

add("roster", "mobile", "roster.mjs", "Display the most recent distinct contacts.",
    "export latest(ids,n) returns up to n distinct strings, most recent first. Input ordered oldest to newest. "
    "Last message sets position. n is a nonnegative integer.",
    "import {latest} from './roster.mjs';assert.deepEqual(latest(['a','b'],2),['b','a']);",
    "import {latest} from './roster.mjs';assert.deepEqual(latest(['a','b','a'],3),['a','b']);"
    "assert.deepEqual(latest(['a'],0),[]);",
    "export function latest(ids,n){return [...new Set([...ids].reverse())].slice(0,n)}",
    ("[...new Set([...ids].reverse())]", "[...new Set(ids)].reverse()"))

add("bursts", "telemetry", "group.mjs", "Group arrivals into sessions.",
    "export sessions(times,gap) takes nondecreasing integer times and a nonnegative integer gap. Return group "
    "sizes in order. Start a new group only if time since the previous arrival exceeds gap. Keep duplicates.",
    "import {sessions} from './group.mjs';const a=[0,1,9];assert.deepEqual(sessions(a,3),[2,1]);",
    "import {sessions} from './group.mjs';assert.deepEqual(sessions([1,1,2,8],1),[3,1]);"
    "assert.deepEqual(sessions([],2),[]);",
    """export function sessions(times,gap){
const a=[];times.forEach((t,i)=>{if(!i||t-times[i-1]>gap)a.push(1);else a[a.length-1]++});return a}""",
    ("]>gap", "]>=gap"))

add("route", "routing", "paths.mjs", "Normalize a URL path without decoding.",
    "export clean(path) splits an absolute string path on slash. Ignore empty segments and '.'. "
    "A '..' segment removes the last retained segment if any. Never move above root. Return a single leading slash "
    "and retained segments joined by slash. Do not append a trailing slash.",
    "import {clean} from './paths.mjs';const p='/a//b';assert.equal(clean(p),'/a/b');",
    "import {clean} from './paths.mjs';assert.equal(clean('/x/../y/./'),'/y');assert.equal(clean('/../../'),'/');",
    """export function clean(path){const a=[];for(const x of path.split('/')){
if(x==='..')a.pop();else if(x&&x!=='.')a.push(x)}return '/'+a.join('/')}""",
    ("a.pop()", "void 0"))


if __name__ == "__main__":
    from outcome_controls import OUTCOMES, score

    OUTCOMES.update(TRANSFER)
    for key, case in TRANSFER.items():
        filename, = case.files
        good, = REFERENCES[key]
        bad = good.replace(*FAULTS[key])
        assert all(score(key, {filename: good}).values())
        verdict = score(key, {filename: bad})
        assert verdict["scope"] and verdict["smoke"] and verdict["owner"] and not verdict["hidden"], key
        print(key, "passed")
