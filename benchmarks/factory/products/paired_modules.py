"""Eight new two-module contracts, independent solutions and one deliberate fault each."""
import sys

from cases import CASES, Product, javascript

TASKS = {}
REFERENCES = {}
FAULTS = {}


def add(key, domain, goal, first, second, visible, hidden, fault):
    items = (first, second)
    files = {name: spec for name, spec, _ in items}
    if first[0].endswith(".py"):
        product = Product(domain, goal + " Pure Python, no dependencies.", files, visible, hidden)
    else:
        product = javascript(domain, goal, files, visible, hidden)
    TASKS[key] = product
    REFERENCES[key] = tuple(text + "\n" for _, _, text in items)
    FAULTS[key] = fault


add("quota", "saas", "Enforce a rolling API quota without charging denied requests.",
    ("window.py", "recent(times,now,width) returns a new list of all integer timestamps in (now-width, now] preserving order and duplicates. Width is positive.",
     "def recent(times,now,width): return [t for t in times if now-width<t<=now]"),
    ("quota.py", "allow(times,width,limit) uses recent. For nondecreasing integer arrival times return one boolean per arrival. Accept if fewer than limit previous accepted requests are still in the window. Limit is nonnegative. Do not modify inputs.",
     """from window import recent
def allow(times,width,limit):
    accepted,flags=[],[]
    for t in times:
        ok=len(recent(accepted,t,width))<limit
        flags.append(ok)
        if ok: accepted.append(t)
    return flags"""),
    "from quota import allow\nassert allow([1,2,3],5,2)==[True,True,False]",
    """from window import recent
from quota import allow
t=[0,0,1,3,3,4]
assert recent([7,1,3,5,3],5,4)==[3,5,3]
assert allow(t,3,2)==[True,True,False,True,True,False] and t==[0,0,1,3,3,4]
assert allow([1,2,4],3,1)==[True,False,True] and allow([0],2,0)==[False] and allow([],1,3)==[]""",
    ("now-width<t", "now-width<=t"))

add("split", "saas", "Allocate an invoice discount exactly in integer cents.",
    ("shares.py", "parts(weights,total) for nonnegative integer weights and total. Return [floorShare,remainder] per weight from divmod(weight*total,sum(weights)). If sum is zero return [0,0] per weight.",
     "def parts(weights,total): return [list(divmod(w*total,sum(weights))) if sum(weights) else [0,0] for w in weights]"),
    ("discount.py", "allocate(weights,total) uses parts. Return a list of integer shares. Give leftover cents one each in descending remainder order, earlier indices first on a tie. If no positive weight return zeros. Never mutate inputs.",
     """from shares import parts
def allocate(weights,total):
    p=parts(weights,total)
    a=[v for v,r in p]
    if any(weights):
        order=sorted(range(len(a)),key=lambda i:(-p[i][1],i))
        for i in order[:total-sum(a)]: a[i]+=1
    return a"""),
    "from discount import allocate\nassert allocate([1,3],8)==[2,6]",
    """from shares import parts
from discount import allocate
assert parts([2,3,2],4)==[[1,1],[1,5],[1,1]]
w=[1,1,1,0]
assert allocate(w,5)==[2,2,1,0] and w==[1,1,1,0]
assert allocate([0,0],20)==[0,0] and allocate([],12)==[]
assert allocate([4,1,3],7)==[3,1,3] and allocate([1],0)==[0]""",
    ("-p[i][1],i", "-p[i][1],-i"))

add("folds", "science", "Build chronological validation folds without splitting equal timestamps.",
    ("stamps.py", "cutoffs(times,n) returns the last n distinct integer timestamps sorted ascending. Zero returns []. Do not mutate times.",
     "def cutoffs(times,n): return sorted(set(times))[-n:] if n else []"),
    ("folds.py", "folds(times,n,gap) uses cutoffs. For each cutoff c in order return [train,test] with original row indices in input order. Train times must be strictly less than c-gap. Test times equal c. Skip folds with no training rows. n and gap nonnegative.",
     """from stamps import cutoffs
def folds(times,n,gap):
    out=[]
    for c in cutoffs(times,n):
        a=[i for i,t in enumerate(times) if t<c-gap]
        if a: out.append([a,[i for i,t in enumerate(times) if t==c]])
    return out"""),
    "from folds import folds\nassert folds([1,2,3],1,0)==[[[0,1],[2]]]",
    """from stamps import cutoffs
from folds import folds
a=[7,3,1,3,5,7]
assert cutoffs(a,2)==[5,7] and cutoffs(a,0)==[]
assert folds(a,5,2)==[[[2],[4]],[[1,2,3],[0,5]]]
assert folds(a,0,0)==[] and folds([],2,0)==[] and a==[7,3,1,3,5,7]""",
    ("t<c-gap", "t<=c-gap"))

add("drift", "science", "Detect sustained changes in a sensor with missing readings.",
    ("runs.py", "spans(values,limit) returns a list of [start,end] index pairs for maximal consecutive runs of integers strictly above limit. End is exclusive. None breaks a run. Never modify values.",
     """def spans(values,limit):
    out=[]
    for i,v in enumerate(values):
        if v is not None and v>limit:
            if out and out[-1][1]==i: out[-1][1]=i+1
            else: out.append([i,i+1])
    return out"""),
    ("alarms.py", "alerts(values,limit,length) uses spans. Return one index per qualifying run, where the run first reaches the positive integer length. Include a run ending at the last reading.",
     "from runs import spans\ndef alerts(values,limit,length): return [a+length-1 for a,b in spans(values,limit) if b-a>=length]"),
    "from alarms import alerts\nassert alerts([1,5,6],2,2)==[2]",
    """from alarms import alerts
from runs import spans
a=[4,4,None,4,3,7,8,9]
assert spans(a,3)==[[0,2],[3,4],[5,8]]
assert alerts(a,3,2)==[1,6] and alerts(a,3,1)==[0,3,5]
assert alerts([],3,1)==[] and alerts([-1,None,0],-2,1)==[0,2] and a[2] is None""",
    ("v>limit", "v>=limit"))

add("pins", "mobile", "Restore a list of pinned conversations from a persisted command stream.",
    ("commands.mjs", "export decode(token) taking a string. First character P means pin and U means unpin. Return [firstCharacter,remainingString] for a nonempty suffix, otherwise null. Ignore unknown prefixes by returning null. IDs are case sensitive.",
     "export function decode(s){return s.length>1&&'PU'.includes(s[0])?[s[0],s.slice(1)]:null}"),
    ("pins.mjs", "export pins(tokens,cap) using decode on each string. Pin moves that ID to the front. Unpin removes it. After every operation drop oldest pins beyond nonnegative integer cap. Return IDs newest first, no duplicates. Do not mutate tokens.",
     """import {decode} from './commands.mjs';
export function pins(tokens,cap){
let a=[];for(const t of tokens){const d=decode(t);if(!d)continue;
a=a.filter(x=>x!==d[1]);if(d[0]==='P')a.unshift(d[1]);a=a.slice(0,cap)}return a}"""),
    "import {pins} from './pins.mjs';assert.deepEqual(pins(['Pa','Pb'],2),['b','a']);",
    """import {pins} from './pins.mjs';import {decode} from './commands.mjs';
assert.deepEqual(decode('UP1'),['U','P1']);assert.equal(decode('P'),null);assert.equal(decode('pa'),null);
const a=Object.freeze(['Pa','Pb','Pa','Pc','Uc','P','z','P__proto__']);
assert.deepEqual(pins(a,2),['__proto__','a']);assert.deepEqual(pins(a,0),[]);
assert.deepEqual(pins(['Pa','Pb','Ua','Pa','Pb'],3),['b','a']);""",
    ("a=a.slice(0,cap)", "a=a.slice(0,cap+1)"))

add("quiet", "mobile", "Delay a notification through overlapping quiet periods on a repeating day.",
    ("clock.mjs", "export inside(minute,start,end) for integer minutes in [0,1439]. Return boolean for start inclusive, end exclusive. If start exceeds end wrap through midnight. Equal endpoints mean empty.",
     "export function inside(m,s,e){return s>e?m>=s||m<e:m>=s&&m<e}"),
    ("notify.mjs", "export wait(now,periods) using inside with [start,end] rows. Return the smallest nonnegative number of minutes until outside every period, or null if the whole day is covered. No mutation.",
     """import {inside} from './clock.mjs';
export function wait(now,periods){for(let i=0;i<1440;i++){
if(!periods.some(([a,b])=>inside((now+i)%1440,a,b)))return i}return null}"""),
    "import {wait} from './notify.mjs';assert.equal(wait(100,[[90,110]]),10);",
    """import {inside} from './clock.mjs';import {wait} from './notify.mjs';
assert.equal(inside(20,20,20),false);assert.equal(inside(0,1410,1),true);
assert.equal(wait(1439,Object.freeze([[1430,4],[2,12]].map(Object.freeze))),13);
assert.equal(wait(3,[[2,4],[4,2]]),null);assert.equal(wait(10,[[5,10]]),0);assert.equal(wait(1,[]),0);""",
    ("m>=s&&m<e", "m>=s&&m<=e"))

add("tiles", "game", "Find exits reachable within a movement budget on a tile map.",
    ("neighbors.mjs", "export moves(grid,r,c) for a rectangular array of strings. Return [row,column] pairs for walkable neighbors in up,right,down,left order. Stay in bounds. Only # blocks movement.",
     """export function moves(g,r,c){return [[r-1,c],[r,c+1],[r+1,c],[r,c-1]].filter(([i,j])=>i>=0&&i<g.length&&j>=0&&j<g[0].length&&g[i][j]!=='#')}"""),
    ("exits.mjs", "export exits(grid,r,c,budget) using moves. From walkable start find all E tiles reachable in at most budget steps including start. Return unique [row,column] pairs sorted by row then column numerically. Never modify grid.",
     """import {moves} from './neighbors.mjs';
export function exits(g,r,c,budget){
const q=[[r,c,0]],seen=new Set,out=[];
for(const [i,j,d] of q){const k=i+','+j;if(seen.has(k))continue;seen.add(k);
if(g[i][j]==='E')out.push([i,j]);if(d<budget)for(const a of moves(g,i,j))q.push([...a,d+1])}
return out.sort((a,b)=>a[0]-b[0]||a[1]-b[1])}"""),
    "import {exits} from './exits.mjs';assert.deepEqual(exits(['.E'],0,0,1),[[0,1]]);",
    """import {moves} from './neighbors.mjs';import {exits} from './exits.mjs';
const g=Object.freeze(['E.E','.#.','..E']);
assert.deepEqual(moves(g,0,1),[[0,2],[0,0]]);
assert.deepEqual(exits(g,2,2,1),[[2,2]]);assert.deepEqual(exits(g,2,2,2),[[0,2],[2,2]]);assert.deepEqual(exits(g,2,2,0),[[2,2]]);
assert.deepEqual(exits(['.#E'],0,0,5),[]);
assert.deepEqual(exits(['..E.......E'],0,5,7),[[0,2],[0,10]]);""",
    ("d<budget", "d<=budget"))

add("combo", "game", "Compute a rhythm game's best combo from an ordered event replay.",
    ("chains.mjs", "export chains(events,gap) for nondecreasing [time,hit] rows with integer times and boolean hits. Return arrays of hit times, one per nonempty combo. A miss or a delay strictly greater than gap since the preceding hit starts a new combo at the next hit. Preserve duplicates.",
     """export function chains(events,gap){const out=[];let a=[];
for(const [t,h] of events){if(!h||(a.length&&t-a.at(-1)>gap))a=[];
if(h){if(!a.length)out.push(a);a.push(t)}}return out}"""),
    ("best.mjs", "export best(events,gap) using chains. Pick most hits, then shortest elapsed time from first to last hit, then earliest start. Return [start,end,count] or null if no hits. No mutation.",
     """import {chains} from './chains.mjs';
export function best(e,g){const a=chains(e,g).sort((x,y)=>y.length-x.length||(x.at(-1)-x[0])-(y.at(-1)-y[0]))[0];
return a?[a[0],a.at(-1),a.length]:null}"""),
    "import {best} from './best.mjs';assert.deepEqual(best([[1,true],[2,true]],2),[1,2,2]);",
    """import {chains} from './chains.mjs';import {best} from './best.mjs';
const e=Object.freeze([[1,true],[4,true],[4,false],[4,true],[4,true],[9,true],[9,true]].map(Object.freeze));
assert.deepEqual(chains(e,3),[[1,4],[4,4],[9,9]]);assert.deepEqual(best(e,3),[4,4,2]);
assert.equal(best([[1,false]],2),null);assert.deepEqual(best([[1,true],[2,true],[4,true]],1),[1,2,2]);""",
    ("t-a.at(-1)>gap", "t-a.at(-1)>=gap"))


def controls():
    from outcome_controls import OUTCOMES, score

    OUTCOMES.update(TASKS)
    for name, case in TASKS.items():
        original = REFERENCES[name]
        mutant = [s.replace(*FAULTS[name]) for s in original]
        good, bad = (score(name, dict(zip(case.files, variant, strict=True)))
                     for variant in (original, mutant))
        if not all(good.values()) or not bad["smoke"] or bad["hidden"]:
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
