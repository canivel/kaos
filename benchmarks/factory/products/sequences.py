"""Private trial. 42 two-file projects, one hidden regression per project."""

import decisions
from project_cases import project

TASKS = {}
CONTROLS = {}


def add(key, goal, spec, f, caller, g, visible, hidden, mutation, repair=None):
    assert key not in TASKS
    js = f.startswith("export ")
    ext = ".mjs" if js else ".py"
    a, b = (s.partition("(")[0] for s in (spec, caller))
    link = f"import {{{a}}} from './{a}.mjs'\n" if js else f"from {a} import {a}\n"
    parts = [(a + ext, spec, f), (b + ext, caller, link + g)]
    seed = None
    if repair:
        seed = {a + ext: repair[0] + "\n", b + ext: link + repair[1] + "\n"}
    area = ("state", "composition", "transfer")[len(TASKS) // 14]
    project(TASKS, CONTROLS, key, area, goal, parts, (0, *visible), hidden, mutation, seed)


add(
    "gimbal",
    "Simulate a camera gimbal.",
    "angles(steps) Start at 2. Apply signed changes in order. Clamp to [-3, 6] after each step. Report the angle after every step.",
    """def angles(s):
    v=2;r=[]
    for x in s:v=min(6,max(-3,v+x));r.append(v)
    return r""",
    "motion(steps) Uses angles. Return the sum of absolute differences between adjacent values.",
    "def motion(s):return sum(abs(a-b) for a,b in zip(angles(s),angles(s)[1:]))",
    ([[1, -2, 4]], [3, 1, 5]),
    [
        (0, [[8, -1, -12, 1]], [6, 5, -3, -2]),
        (1, [[8, -1, -12, 1]], 10),
        (1, [[]], 0),
        (0, [[0]], [2]),
    ],
    ("min(6,max", "min(7,max"),
)

add(
    "hunger",
    "Track a pet's energy meter.",
    "energy(changes) Starting at 9, add signed deltas in order. Never go above 10. Return the level after each change.",
    "export function energy(c){let a=9;return c.map(x=>a=Math.min(10,a+x))}",
    "resting(changes) Calls energy. Return the final value or zero if empty.",
    "export function resting(c){return energy(c).at(-1)??0}",
    ([[-4, 2, -2]], [5, 7, 5]),
    [(0, [[4, -2]], [10, 8]), (1, [[]], 0), (1, [[5, -15]], -5), (1, [[0]], 9)],
    ("Math.min(10", "Math.min(11"),
    (
        "export function energy(c){return c.map(x=>9+x)}",
        "export function resting(c){return energy(c)[0]}",
    ),
)

add(
    "vaultlevel",
    "Measure reserve levels.",
    "reserves(events) Start from 5. Apply signed increments in order. Never go below 3. Record the level after each event.",
    """def reserves(es):
    a=5;out=[]
    for e in es:a=max(3,a+e);out.append(a)
    return out""",
    "returnsMade(events) Uses reserves. Count visits to any previously visited level including the starting level.",
    "def returnsMade(es):return len(es)+1-len(set([5]+reserves(es)))",
    ([[-1, 2]], [4, 6]),
    [(0, [[-4, 1]], [3, 4]), (1, [[-4, 2, 0, -6]], 3), (1, [[1, -1]], 1), (1, [[]], 0)],
    ("1-len(set([5]+reserves(es)))", "0-len(set(reserves(es)))"),
    ("def reserves(es):return [5+e for e in es]", "def returnsMade(es):return len(reserves(es))"),
)

add(
    "liftload",
    "Track lift occupancy between stops.",
    "load(ds) Start at 0. Add signed changes in order. Clamp between 0 and 8 after each stop. Return the load after each stop.",
    "export function load(ds){let n=0;return ds.map(x=>n=Math.max(0,Math.min(8,n+x)))}",
    "rises(ds) Calls load. Count increases between consecutive readings.",
    "export function rises(ds){return load(ds).filter((x,i,a)=>i&&x>a[i-1]).length}",
    ([[2, -1, 1]], [2, 1, 2]),
    [(0, [[9, -1, -10, 2]], [8, 7, 0, 2]), (1, [[1, 1, 0, 2]], 2), (1, [[1]], 0), (1, [[]], 0)],
    ("x>a[i-1]", "x>=a[i-1]"),
)

add(
    "grantpool",
    "Allocate compute grants on arrival. Give as much of the requested amount as remains available.",
    "grants(rows,limit) For ordered [group,request] integer pairs return the grant for each application. Requests are positive. Total grants for each group cannot exceed limit. A group may appear again.",
    """def grants(rows,limit):
    r={};out=[]
    for k,x in rows:
        a=r.get(k,limit);g=min(x,a);r[k]=a-g;out.append(g)
    return out""",
    "denied(rows,limit) Uses grants. Return total request minus total grants.",
    "def denied(r,l):return sum(x for _,x in r)-sum(grants(r,l))",
    ([[[5, 3], [7, 1], [5, 5]], 6], [3, 1, 3]),
    [
        (0, [[[2, 3], [2, 1], [1, 4], [2, 1]], 3], [3, 0, 3, 0]),
        (1, [[[3, 4], [7, 8], [3, 5]], 5], 7),
        (1, [[], 0], 0),
        (0, [[[1, 1]], 0], [0]),
    ],
    ("a=r.get(k,limit)", "a=r.get(k) or limit"),
)

add(
    "loyaltywindow",
    "Track the number of unique customers in the most recent k purchases.",
    "counts(ids,k) After each string id give the distinct count over at most the last k purchases including this one. k is positive.",
    "export function counts(ids,k){return ids.map((_,i)=>new Set(ids.slice(Math.max(0,i-k+1),i+1)).size)}",
    "peak(ids,k) Uses counts. Return the earliest index with maximum count, or -1 if there is none.",
    "export function peak(ids,k){let c=counts(ids,k);return c.indexOf(Math.max(...c))}",
    ([["a", "b", "a"], 3], [1, 2, 2]),
    [
        (0, [["b", "c", "c", "a"], 2], [1, 2, 1, 2]),
        (1, [["x", "y", "z"], 2], 1),
        (1, [[], 2], -1),
        (0, [["a", "b"], 1], [1, 1]),
    ],
    ("i-k+1", "i-k"),
    (
        "export function counts(ids,k){return ids.map((x,i)=>i+1)}",
        "export function peak(ids,k){return ids.length-1}",
    ),
)

add(
    "parkinglot",
    "Keep a list of parking spaces in use.",
    "occupied(log) A positive id parks, a negative id leaves. Repeated arrivals and unknown exits do nothing. Return the number of occupied spaces after each event.",
    """def occupied(log):
    s=set();r=[]
    for x in log:
        if x>0:s.add(x)
        else:s.discard(-x)
        r.append(len(s))
    return r""",
    "vacant(log) Uses occupied. Return indices at which the lot is empty after the event.",
    "def vacant(log):return [i for i,n in enumerate(occupied(log)) if not n]",
    ([[2, 1, -2]], [1, 2, 1]),
    [
        (0, [[2, 2, -1, -2]], [1, 1, 1, 0]),
        (1, [[-2, 2, -2, -2]], [0, 2, 3]),
        (1, [[]], []),
        (0, [[3, -3, 3]], [1, 0, 1]),
    ],
    ("if not n", "if not n and i>0"),
    ("def occupied(log):return [int(x>0) for x in log]", "def vacant(log):return [0]"),
)

add(
    "radiohold",
    "Debounce a noisy on/off signal.",
    "stable(bits) Given an array of zeros and ones, start off. Switch only after the last two raw samples agree. Return the numeric state at each sample.",
    "export function stable(b){let s=0;return b.map((x,i)=>x===b[i-1]?s=x:s)}",
    "flips(bits) Uses stable. Return indices where the debounced signal changes.",
    "export function flips(b){let a=stable(b);return a.flatMap((x,i)=>i&&x!==a[i-1]?[i]:[])}",
    ([[1, 1, 0]], [0, 1, 1]),
    [
        (0, [[1, 0, 1, 0]], [0, 0, 0, 0]),
        (1, [[1, 1, 0, 0, 1, 1]], [1, 3, 5]),
        (0, [[0, 1, 1, 1, 0, 0]], [0, 0, 1, 1, 1, 0]),
        (1, [[]], []),
    ],
    ("x===b[i-1]", "x===1&&x===b[i-1]"),
)

add(
    "undoqueue",
    "Support undo and redo in a line editor.",
    "buffer(ops) Single letters append. '-' undoes one append and '+' redoes one. Ignore impossible actions. New letters clear redo history. Return final string.",
    """def buffer(ops):
    a=[];b=[]
    for x in ops:
        if x=='-':
            if a:b.append(a.pop())
        elif x=='+':
            if b:a.append(b.pop())
        else:a.append(x);b.clear()
    return ''.join(a)""",
    "lengths(ops) Uses buffer. Return text length after each action. Input is a string.",
    "def lengths(s):return [len(buffer(s[:i+1])) for i in range(len(s))]",
    (["ab-+"], "ab"),
    [(0, ["ab-c+"], "ac"), (0, ["abc--++"], "abc"), (1, ["-a-b+"], [0, 1, 0, 1, 1]), (0, [""], "")],
    (";b.clear()", ""),
)

add(
    "drainpipe",
    "Track work waiting in a single queue.",
    "pending(events) Integer pair [arrival,capacity] means serve old backlog first, then add arrival. Both nonnegative. Report backlog after every event, initially zero.",
    "export function pending(e){let b=0;return e.map(([x,c])=>b=Math.max(0,b-c)+x)}",
    "busy(events) Uses pending. Return longest consecutive run of positive backlog, or zero.",
    "export function busy(e){let m=0,k=0;for(let v of pending(e)){k=v?k+1:0;m=Math.max(m,k)}return m}",
    ([[[3, 0], [1, 2]]], [3, 2]),
    [
        (0, [[[2, 4], [0, 3], [1, 2]]], [2, 0, 1]),
        (1, [[[1, 1], [1, 0], [0, 5], [2, 3]]], 2),
        (1, [[]], 0),
        (1, [[[0, 0]]], 0),
    ],
    ("Math.max(0,b-c)+x", "Math.max(0,b-c+x)"),
    (
        "export function pending(e){return e.map(x=>x[0])}",
        "export function busy(e){return e.length}",
    ),
)

add(
    "teamturn",
    "Rotate turns as players leave.",
    "order(players,steps) Copy unique names. Starting at index zero remove the current name after advancing by each nonnegative step, wrapping around. Continue from the successor. Stop when steps or names run out. Return removed names.",
    """def order(p,s):
    p=p[:];i=0;r=[]
    for x in s:
        if not p:break
        i=(i+x)%len(p);r.append(p.pop(i))
    return r""",
    "left(players,steps) Uses order. Return remaining names in original order.",
    "def left(p,s):return [x for x in p if x not in order(p,s)]",
    ([["A", "B", "C"], [1]], ["B"]),
    [
        (0, [["A", "B", "C", "D"], [1, 0, 3]], ["B", "C", "A"]),
        (1, [["a", "b"], [8, 2, 1]], []),
        (0, [[], [2]], []),
        (1, [["a", "b", "c"], [2]], ["a", "b"]),
    ],
    ("i=(i+x)", "i=(0+x)"),
    ("def order(p,s):return p[:len(s)]", "def left(p,s):return p[len(s):]"),
)

add(
    "lockerkeys",
    "Toggle access to lockers.",
    "openIds(ids) Each positive integer toggles its locker. Initially all are closed. Return the open ids sorted numerically.",
    "export function openIds(a){let s=new Set();for(let x of a)s.has(x)?s.delete(x):s.add(x);return [...s].sort((a,b)=>a-b)}",
    "occupiedAt(ids) Uses openIds. Return number of open lockers after every toggle.",
    "export function occupiedAt(a){return a.map((_,i)=>openIds(a.slice(0,i+1)).length)}",
    ([[3, 1, 3]], [1]),
    [
        (0, [[10, 2, 1]], [1, 2, 10]),
        (0, [[1, 1, 1]], [1]),
        (1, [[3, 1, 3, 1]], [1, 2, 1, 0]),
        (1, [[]], []),
    ],
    (".sort((a,b)=>a-b)", ".sort()"),
)

add(
    "pulses",
    "Schedule non-overlapping pulses.",
    "admit(times,width) Nondecreasing integer times. Accept the first event and each event at least width ticks after the last accepted one. Return accepted indices.",
    """def admit(t,w):
    r=[]
    for i,x in enumerate(t):
        if not r or x-t[r[-1]]>=w:r.append(i)
    return r""",
    "missed(times,width) Uses admit. Return the number of rejected events.",
    "def missed(t,w):return len(t)-len(admit(t,w))",
    ([[1, 2, 5], 3], [0, 2]),
    [
        (0, [[0, 1, 3, 3, 6], 3], [0, 2, 4]),
        (1, [[3, 3, 5], 2], 1),
        (1, [[], 1], 0),
        (0, [[1, 1], 0], [0, 1]),
    ],
    (">=w", ">w"),
)

add(
    "wifiages",
    "Measure reconnection delays.",
    "ages(log) Array of booleans. True means connected. Report null until the first connection, then samples since last connection, including zero for connected.",
    "export function ages(log){let t=null;return log.map(x=>t=x?0:t===null?null:t+1)}",
    "late(log,k) Uses ages. Count known ages greater than k, where k is nonnegative.",
    "export function late(log,k){return ages(log).filter(x=>x!==null&&x>k).length}",
    ([[True, False, False]], [0, 1, 2]),
    [
        (0, [[False, True, False, True]], [None, 0, 1, 0]),
        (1, [[False, True, False, False], 1], 1),
        (1, [[], 0], 0),
        (0, [[False]], [None]),
    ],
    ("let t=null", "let t=0"),
    (
        "export function ages(log){return log.map(x=>x?0:1)}",
        "export function late(log,k){return log.length}",
    ),
)

add(
    "depthsurvey",
    "Recover depth changes at successive stations.",
    "profile(base,steps) Starting from integer base, return the initial depth followed by depths after each signed movement.",
    """def profile(b,s):
    from itertools import accumulate
    return list(accumulate(s,initial=b))""",
    "distance(base,steps) Uses profile. Return the sum of absolute changes between successive readings.",
    "def distance(b,s):return sum(abs(y-x) for x,y in zip(profile(b,s),profile(b,s)[1:]))",
    ([4, [2, -1, 3]], [4, 6, 5, 8]),
    [(0, [2, []], [2]), (1, [2, []], 0), (1, [4, [2, -1, 3]], 6), (1, [1, [-4, 4]], 8)],
    ("abs(y-x)", "y-x"),
    ("def profile(b,s):return [b+x for x in s]", "def distance(b,s):return sum(s)"),
)

add(
    "trialpoints",
    "Measure improving rounds.",
    "totals(moves) Return cumulative sums of signed integers.",
    "export function totals(a){let n=0;return a.map(x=>n+=x)}",
    "wins(moves) Uses totals. Return the number of increases between adjacent results.",
    "export function wins(a){return totals(a).filter((x,i,v)=>i>0&&x>v[i-1]).length}",
    ([[2, 0, -1, 3]], [2, 2, 1, 4]),
    [(1, [[2, 0, -1, 3]], 1), (1, [[1]], 0), (0, [[-1, -3, 0]], [-1, -4, -4]), (1, [[]], 0)],
    ("x>v", "x>=v"),
    (
        "export function totals(a){return a.map(Math.abs)}",
        "export function wins(a){return totals(a).length}",
    ),
)

add(
    "streakid",
    "Count how often a sensor reading repeats.",
    "stableValues(xs) Round each nonnegative integer down to its nearest multiple of 5, in order.",
    "def stableValues(a):return [x-x%5 for x in a]",
    "repeats(xs) Calls stableValues. Count of duplicate results after their first occurrence.",
    "def repeats(a):return len(a)-len(set(stableValues(a)))",
    ([[2, 3, 7, 4, 9]], [0, 0, 5, 0, 5]),
    [
        (1, [[2, 3, 7, 4, 9]], 3),
        (1, [[]], 0),
        (0, [[5, 10, 19]], [5, 10, 15]),
        (1, [[1, 2, 3, 4]], 3),
    ],
    (
        "len(a)-len(set(stableValues(a)))",
        "len({x for x in stableValues(a) if stableValues(a).count(x)>1})",
    ),
)

add(
    "brightstrip",
    "Model an LED display with a decaying brightness.",
    "fade(values) Initially zero. At every tick halve current brightness rounding down, then add the next integer. Return the list after each tick.",
    "export function fade(v){let b=0;return v.map(x=>b=Math.floor(b/2)+x)}",
    "dim(values) Uses fade. Count decreases between successive readings.",
    "export function dim(v){return fade(v).filter((x,i,a)=>i&&x<a[i-1]).length}",
    ([[6, 1, 2, 0]], [6, 4, 4, 2]),
    [(0, [[3, 2, -5, 0]], [3, 3, -4, -2]), (1, [[6, 1, 2, 0]], 2), (1, [[]], 0), (1, [[3, 2]], 0)],
    ("x<a[i-1]", "x<=a[i-1]"),
)

add(
    "congestion",
    "Apply transfer fees.",
    "fees(data) For [size,price] integer pairs return the charge per transfer equal to the lesser of twice size and price. Values are nonnegative.",
    "def fees(data):return [min(2*s,p) for s,p in data]",
    "remaining(data) Uses fees. Return total price minus total charges.",
    "def remaining(d):return sum(p for _,p in d)-sum(fees(d))",
    ([[[3, 9], [7, 6]]], [6, 6]),
    [(0, [[[0, 5], [4, 8]]], [0, 8]), (1, [[[3, 9], [7, 6]]], 3), (1, [[]], 0), (1, [[[2, 8]]], 4)],
    ("sum(p for _,p", "sum(p for p,_"),
    ("def fees(d):return [s+p for s,p in d]", "def remaining(d):return sum(fees(d))"),
)

add(
    "photopicker",
    "Find the last usable exposure.",
    "brightness(raw) For each integer pixel return its value clamped to 0 through 255 inclusive, in input order.",
    "export function brightness(v){return v.map(x=>Math.min(255,Math.max(0,x)))}",
    "sample(raw) Uses brightness. Return the last result or zero if empty.",
    "export function sample(v){return brightness(v).at(-1)??0}",
    ([[-2, 5, 300]], [0, 5, 255]),
    [(0, [[0, 260, 10]], [0, 255, 10]), (1, [[-2, 5, 300]], 255), (1, [[]], 0), (1, [[15, 3]], 3)],
    ("at(-1)", "at(0)"),
)

add(
    "routingfees",
    "Price shipments using a zone table.",
    "rate(zones,id) Return the last matching fee from [id,fee] pairs or 0 if absent. Integer ids.",
    "def rate(z,k):return dict(z).get(k,0)",
    "invoice(zones,ids) Call rate independently for each id and return one answer per query in input order.",
    "def invoice(z,ids):return [rate(z,i) for i in ids]",
    ([[[1, 4], [1, 8], [4, 3]], 1], 8),
    [
        (0, [[], 1], 0),
        (1, [[[2, 3], [1, 7], [2, 0]], [2, 1, 2, 3]], [0, 7, 0, 0]),
        (1, [[[5, 2]], [5, 5]], [2, 2]),
    ],
    ("for i in ids", "for i in sorted(set(ids))"),
)

add(
    "billunits",
    "Bill storage by begun blocks.",
    "blocks(s,k) Nonnegative size and positive block size. Return the number of blocks required including any fractional final block.",
    "export function blocks(s,k){return Math.ceil(s/k)}",
    "bill(sizes,k) Sum blocks for each size separately.",
    "export function bill(a,k){return a.reduce((s,x)=>s+blocks(x,k),0)}",
    ([7, 4], 2),
    [(0, [0, 4], 0), (1, [[1, 1, 1], 4], 3), (1, [[], 1], 0), (1, [[8, 9], 4], 5)],
    ("s+blocks(x,k)", "s+Math.floor(x/k)"),
    (
        "export function blocks(s,k){return Math.floor(s/k)}",
        "export function bill(a,k){return blocks(a.reduce((x,y)=>x+y,0),k)}",
    ),
)

add(
    "transcript",
    "Compare token counts across transcripts.",
    "words(text) Lowercase ASCII text. Return all maximal runs of letters a-z in order. Punctuation and digits separate them.",
    """def words(s):
    import re
    return re.findall('[a-z]+',s.lower())""",
    "overlap(a,b) Use words to return common word count with multiplicity. Count each word the smaller number of times it occurs in either text.",
    """def overlap(a,b):
    from collections import Counter
    return sum((Counter(words(a)) & Counter(words(b))).values())""",
    (["Go!go2Fly"], ["go", "go", "fly"]),
    [(0, ["23!!"], []), (1, ["Go go go!", "GO.go"], 2), (1, ["A-B", "b c a"], 2), (1, ["", ""], 0)],
    ("sum((Counter(words(a)) & Counter(words(b))).values())", "len(set(words(a))&set(words(b)))"),
    ("def words(s):return s.split()", "def overlap(a,b):return len(words(a))"),
)

add(
    "biomes",
    "Convert terrain samples into ranges.",
    "bands(heights) Classify heights as 0 for negatives, 1 for zero to 9, 2 for 10 and above. Return one class per height.",
    "export function bands(h){return h.map(x=>x<0?0:x<10?1:2)}",
    "sections(heights) Use bands. Return maximal adjacent spans as [class,start,endExclusive] in order.",
    "export function sections(h){let r=[];bands(h).forEach((x,i)=>{if(r.at(-1)?.[0]===x)r.at(-1)[2]=i+1;else r.push([x,i,i+1])});return r}",
    ([[-3, 2, 10]], [0, 1, 2]),
    [
        (0, [[0, 9]], [1, 1]),
        (1, [[-1, -1, 0, 9, 10]], [[0, 0, 2], [1, 2, 4], [2, 4, 5]]),
        (1, [[]], []),
        (1, [[1, 2]], [[1, 0, 2]]),
    ],
    ("i+1;else", "i;else"),
)

add(
    "denoms",
    "Normalize invoice fractions.",
    "fraction(n,d) Return [n,d] reduced by greatest common divisor with denominator positive. Nonzero denominator.",
    """def fraction(n,d):
    import math
    f=math.gcd(n,d)*(1 if d>0 else -1)
    return [n//f,d//f]""",
    "split(a,b) Inputs [n,d]. Use fraction to add both fractions and return their normalized sum.",
    "def split(a,b):return fraction(a[0]*b[1]+b[0]*a[1],a[1]*b[1])",
    ([4, -8], [-1, 2]),
    [
        (0, [0, -7], [0, 1]),
        (1, [[1, 6], [1, 3]], [1, 2]),
        (1, [[2, 3], [2, -3]], [0, 1]),
        (1, [[-1, 2], [1, 6]], [-1, 3]),
    ],
    ("a[0]*b[1]", "a[0]*a[1]"),
)

add(
    "latencyplot",
    "Group packet latency observations.",
    "slot(t,w) Return zero-based bin index for signed integer t, bin width w>0, with half-open bins anchored at zero.",
    "export function slot(t,w){return Math.floor(t/w)}",
    "bins(times,w) Use slot to return [index,count] pairs sorted by numeric index for nonempty bins.",
    "export function bins(a,w){let m=new Map;for(let t of a){let k=slot(t,w);m.set(k,(m.get(k)||0)+1)}return [...m].sort((a,b)=>a[0]-b[0])}",
    ([9, 4], 2),
    [
        (0, [-1, 5], -1),
        (1, [[-1, 0, 2, 11, 50, 11], 5], [[-1, 1], [0, 2], [2, 2], [10, 1]]),
        (1, [[], 1], []),
        (0, [0, 4], 0),
    ],
    ("Math.floor", "Math.trunc"),
    (
        "export function slot(t,w){return t/w}",
        "export function bins(a,w){return a.map(t=>[slot(t,w),1])}",
    ),
)

add(
    "wavefront",
    "Track a sensor sampling clock.",
    "ticks(gaps) Return cumulative sums of signed integers.",
    """def ticks(g):
    from itertools import accumulate
    return list(accumulate(g))""",
    "jitter(gaps) Uses ticks. Return the range of the readings. Empty gives zero.",
    "def jitter(g):return max(ticks(g),default=0)-min(ticks(g),default=0)",
    ([[2, 2, -1]], [2, 4, 3]),
    [(1, [[2, 2, -1]], 2), (1, [[]], 0), (1, [[-3]], 0), (0, [[0, 1, 0]], [0, 1, 1])],
    ("min(ticks(g),default=0)", "min([0]+ticks(g))"),
    ("def ticks(g):return g[::-1]", "def jitter(g):return len(g)"),
)

add(
    "origins",
    "Match files to a deduplicated set of source ids.",
    "sources(records) For [sourceId,score] pairs, return unique integer source ids in first occurrence order.",
    "export function sources(r){return [...new Set(r.map(x=>x[0]))]}",
    "indices(records) Use sources. Give the zero-based source index corresponding to every original record.",
    "export function indices(r){let a=sources(r);return r.map(x=>a.indexOf(x[0]))}",
    ([[[3, 0], [1, 5], [3, 8]]], [3, 1]),
    [
        (1, [[[3, 0], [1, 5], [3, 8]]], [0, 1, 0]),
        (0, [[]], []),
        (1, [[[2, 7], [2, 0]]], [0, 0]),
        (0, [[[0, 0]]], [0]),
    ],
    ("a=sources(r)", "a=sources(r).sort()"),
)

add(
    "nights",
    "Compute booked nights with conflicting reservations.",
    "nights(stays) Given integer [checkIn,checkOut] dates return sorted distinct booked nights, excluding checkout. Ignore empty or reversed stays.",
    "def nights(a):return sorted({i for l,r in a for i in range(l,r)})",
    "gap(stays,start,end) Use nights. Return longest unbooked stretch inside [start,end), as [firstDay,length]. Break ties by earliest day. Return [] if none.",
    """def gap(a,l,r):
    free=set(range(l,r))-set(nights(a));best=[]
    for x in sorted(free):
        y=x
        while y in free:y+=1
        if not best or y-x>best[1]:best=[x,y-x]
    return best""",
    ([[[1, 4], [2, 5]]], [1, 2, 3, 4]),
    [
        (0, [[[1, 1], [8, 2]]], []),
        (1, [[[2, 3]], 0, 5], [0, 2]),
        (1, [[[0, 6]], 0, 5], []),
        (1, [[], 2, 6], [2, 4]),
    ],
    ("y-x>best", "y-x>=best"),
)

add(
    "timesheets",
    "Split night shifts for payroll.",
    "minutes(a,b) Minutes in shift from minute a to b, wrap overnight if end is earlier. Equal means zero. Inputs 0 to 1439.",
    "export function minutes(a,b){return (b-a+1440)%1440}",
    "extra(shifts,limit) Use minutes. Given [start,end] pairs, give the overtime minutes contributed by each shift after crossing cumulative limit.",
    "export function extra(s,l){let n=0;return s.map(([a,b])=>{let t=n;n+=minutes(a,b);return Math.max(0,n-l)-Math.max(0,t-l)})}",
    ([1400, 20], 60),
    [
        (0, [0, 0], 0),
        (1, [[[1400, 20], [40, 80], [2, 7]], 70], [0, 30, 5]),
        (1, [[[0, 20]], 20], [0]),
        (1, [[], 0], []),
    ],
    ("-Math.max(0,t-l)", ""),
    (
        "export function minutes(a,b){return b-a}",
        "export function extra(s,l){return s.map(([a,b])=>minutes(a,b)-l)}",
    ),
)

add(
    "pagecache",
    "Simulate a small cache.",
    "cache(keys,k) Integer capacity k>=0. Each string request moves its key to most recent or inserts and evicts the least recent if necessary. Return final keys oldest first.",
    """def cache(a,k):
    r=[]
    for x in a:
        if x in r:r.remove(x)
        r.append(x)
        if len(r)>k:r.pop(0)
    return r""",
    "hits(keys,k) Use cache. Return positions of requests already cached immediately before the request.",
    "def hits(a,k):return [i for i,x in enumerate(a) if x in cache(a[:i],k)]",
    ([["a", "b", "a"], 2], ["b", "a"]),
    [
        (0, [["a", "b", "a", "c"], 2], ["a", "c"]),
        (1, [["a", "b", "a", "c", "b"], 2], [2]),
        (1, [["a", "a"], 0], []),
        (0, [["a"], 0], []),
    ],
    ("r.pop(0)", "r.pop()"),
    ("def cache(a,k):return a[:k]", "def hits(a,k):return []"),
)

add(
    "wildcards",
    "Select routing patterns.",
    "fits(mask,key) Equal length strings. A '?' in mask matches exactly one character, anything else matches literally. ASCII.",
    "export function fits(m,k){return m.length===k.length&&[...m].every((x,i)=>x==='?'||x===k[i])}",
    "select(masks,key) Use fits. Return index of matching mask with fewest question marks, prefer earliest on ties, or -1.",
    "export function select(a,k){let p=-1,v=Infinity;a.forEach((m,i)=>{let n=m.split('?').length;if(fits(m,k)&&n<v){v=n;p=i}});return p}",
    (["a?", "ax"], True),
    [
        (0, ["ab", "abc"], False),
        (1, [["??", "?z", "x?"], "xz"], 1),
        (1, [["a?"], "zy"], -1),
        (1, [[".", "?"], "."], 0),
    ],
    ("n<v", "n<=v"),
)

add(
    "paydown",
    "Reconcile payments oldest first.",
    "balances(invoices,amount) Array of nonnegative integer debts. Apply nonnegative payment to debts from left to right. Return remaining balances.",
    """def balances(a,p):
    r=[]
    for v in a:
        paid=min(v,p);r.append(v-paid);p-=paid
    return r""",
    "closed(invoices,payments) Use balances. Return a list per payment of indices newly paid off. Initially zero balances never count.",
    """def closed(a,ps):
    r=[]
    for p in ps:
        b=balances(a,p);r.append([i for i,x in enumerate(a) if x and not b[i]]);a=b
    return r""",
    ([[5, 8], 7], [0, 6]),
    [
        (0, [[2], 5], [0]),
        (1, [[2, 0, 5], [3, 1, 3]], [[0], [], [2]]),
        (1, [[0], [0]], [[]]),
        (1, [[], [5]], [[]]),
    ],
    ("if x and not b", "if not b"),
)

add(
    "expiryorder",
    "Pick the next support escalation.",
    "active(items,t) Items [id,opened,expiry,priority] with unique integer ids. Keep rows where opened<=t<expiry in input order.",
    "export function active(a,t){return a.filter(([i,o,e])=>o<=t&&t<e)}",
    "pick(items,t) Use active. Highest priority first, then earliest expiry then smallest id. Return id or null.",
    "export function pick(a,t){return active(a,t).sort((x,y)=>y[3]-x[3]||x[2]-y[2]||x[0]-y[0])[0]?.[0]??null}",
    ([[[3, 0, 4, 5], [1, 2, 9, 1]], 1], [[3, 0, 4, 5]]),
    [
        (0, [[[1, 1, 3, 9]], 3], []),
        (1, [[[7, 0, 4, 2], [3, 1, 4, 2], [1, 1, 9, 2]], 1], 3),
        (1, [[], 0], None),
        (1, [[[0, 0, 1, 1]], 0], 0),
    ],
    ("t<e", "t<=e"),
    ("export function active(a,t){return a}", "export function pick(a,t){return a[0][0]}"),
)

add(
    "linewrap",
    "Lay out captions in a fixed width box.",
    "wrap(words,w) Pack consecutive nonempty words greedily into lines with single spaces, width at most w. Never split a word. A long word stands alone. Return strings.",
    """def wrap(a,w):
    r=[]
    for x in a:
        if r and len(r[-1])+1+len(x)<=w:r[-1]+=' '+x
        else:r.append(x)
    return r""",
    "ragged(words,w) Use wrap. Sum squared unused width on all except the final line. Unused width cannot be negative.",
    "def ragged(a,w):return sum(max(0,w-len(x))**2 for x in wrap(a,w)[:-1])",
    ([["hi", "us", "go"], 5], ["hi us", "go"]),
    [
        (0, [[], 2], []),
        (1, [["toolong", "abc", "def", "a"], 4], 2),
        (1, [["x"], 4], 0),
        (0, [["a", "b", "c"], 3], ["a b", "c"]),
    ],
    ("wrap(a,w)[:-1]", "wrap(a,w)"),
    ("def wrap(a,w):return a", "def ragged(a,w):return len(a)"),
)

add(
    "playlistmix",
    "Interleave two playlists without consecutive repeats.",
    "zipTracks(a,b) Alternate string tracks starting from a, append any leftover tracks. Return an array.",
    "export function zipTracks(a,b){return Array.from({length:Math.max(a.length,b.length)},(_,i)=>[a[i],b[i]]).flat().filter(x=>x!==undefined)}",
    "mix(a,b) Use zipTracks. Collapse adjacent equal tracks to one. Keep non-adjacent repeats.",
    "export function mix(a,b){return zipTracks(a,b).filter((x,i,r)=>!i||r[i-1]!==x)}",
    ([["x", "z"], ["y"]], ["x", "y", "z"]),
    [
        (0, [[], ["b", "b"]], ["b", "b"]),
        (1, [["a", "b", "a"], ["a", "b"]], ["a", "b", "a"]),
        (1, [[], []], []),
        (1, [["x"], ["x", "x"]], ["x"]),
    ],
    ("r[i-1]!==x", "r.indexOf(x)===i"),
)

add(
    "recipebook",
    "Expand a recipe dependency graph.",
    "parts(book,item) book maps names to lists of ingredients. Recursively expand depth first, keeping duplicates. A name not in book is a leaf. No cycles. Return leaf names.",
    """def parts(b,x):
    if x not in b:return [x]
    return [v for y in b[x] for v in parts(b,y)]""",
    "shopping(book,items) Use parts. Return a dictionary of total leaf quantities across all requested items.",
    """def shopping(b,a):
    from collections import Counter
    return dict(Counter(y for x in a for y in parts(b,x)))""",
    ([{"a": ["b", "c"], "b": ["x", "y"]}, "a"], ["x", "y", "c"]),
    [
        (0, [{"a": []}, "a"], []),
        (1, [{"pie": ["x", "x", "y"]}, ["pie", "pie", "y"]], {"x": 4, "y": 3}),
        (1, [{}, []], {}),
        (0, [{}, "s"], ["s"]),
    ],
    ("for x in a for y", "for x in set(a) for y"),
)

add(
    "priceladder",
    "Compute cumulative tier prices.",
    "price(units,rates) Nonnegative integer units. rates is a nonempty list of per-unit rates, the last rate repeats forever. Return total.",
    "export function price(n,r){let s=0;for(let i=0;i<n;i++)s+=r[Math.min(i,r.length-1)];return s}",
    "batches(sizes,rates) Use price. Return incremental costs per batch as if they were one continuous order.",
    "export function batches(a,r){let t=0;return a.map(x=>{let p=price(t,r);t+=x;return price(t,r)-p})}",
    ([3, [4, 2]], 8),
    [
        (0, [0, [9]], 0),
        (1, [[2, 1, 0, 2], [4, 2]], [6, 2, 0, 4]),
        (1, [[1, 1, 1], [5, 3, 1]], [5, 3, 1]),
        (1, [[], [2]], []),
    ],
    ("price(t,r)-p", "price(x,r)"),
    (
        "export function price(n,r){return n*r[0]}",
        "export function batches(a,r){return a.map(x=>price(x,r))}",
    ),
)

add(
    "deskspace",
    "Locate free adjacent desks.",
    "blocks(row) String of dots for empty and hashes for occupied. Return maximal empty runs as [start,length] in row order.",
    """def blocks(r):
    import re
    return [[m.start(),len(m[0])] for m in re.finditer('[.]+',r)]""",
    "book(row,n) Use blocks. Find shortest empty run that fits n>0, breaking ties by largest start. Return starting index or -1.",
    "def book(r,n):return -min([(l,-s) for s,l in blocks(r) if l>=n],default=(0,1))[1]",
    (["..#."], [[0, 2], [3, 1]]),
    [(0, ["##"], []), (1, ["...#..#..", 2], 7), (1, ["#", 1], -1), (1, ["..", 2], 0)],
    ("if l>=n", "if l>n"),
    ("def blocks(r):return [[0,len(r)]]", "def book(r,n):return 0"),
)

add(
    "lagmatch",
    "Align two timestamp streams.",
    "prior(times,t) Sorted integer times. Return index of last sample at or before t, or -1.",
    "export function prior(a,t){return a.findLastIndex(x=>x<=t)}",
    "align(times,queries,k) Use prior. Return indices per query in order, replacing missing or older than k by -1. k>=0.",
    "export function align(a,q,k){return q.map(t=>{let i=prior(a,t);return i>=0&&t-a[i]<=k?i:-1})}",
    ([[1, 4, 9], 6], 1),
    [
        (0, [[1, 4, 4], 4], 2),
        (1, [[2, 4, 4, 8], [5, 1, 7, 4], 1], [2, -1, -1, 2]),
        (1, [[], [5], 1], [-1]),
        (1, [[2], [2], 0], [0]),
    ],
    ("x<=t", "x<t"),
)

add(
    "batchstats",
    "Report recovery from threshold breaches.",
    "alarms(samples,threshold) Return maximal runs of samples strictly above threshold as [start,endExclusive].",
    """def alarms(a,t):
    r=[]
    for i,x in enumerate(a):
        if x<=t:continue
        if r and r[-1][1]==i:r[-1][1]+=1
        else:r.append([i,i+1])
    return r""",
    "recovery(samples,threshold) Use alarms. Return the value immediately following each run or None if still in breach.",
    "def recovery(a,t):return [a[e] if e<len(a) else None for _,e in alarms(a,t)]",
    ([[1, 4, 5, 0], 2], [[1, 3]]),
    [
        (0, [[2, 4, 2, 4], 2], [[1, 2], [3, 4]]),
        (1, [[1, 4, 2, 4], 2], [2, None]),
        (1, [[], 3], []),
        (1, [[3, 3], 3], []),
    ],
    ("x<=t", "x<t"),
)

add(
    "fragile",
    "Calculate parcel loads.",
    "pack(weights,cap) In order, pack positive integer weights into contiguous batches without exceeding cap. Start a new batch only when necessary. All weights fit individually. Return arrays of weights.",
    "export function pack(a,c){let b=[],s=0;for(let x of a){if(!b.length||s+x>c){b.push([]);s=0}b.at(-1).push(x);s+=x}return b}",
    "spare(weights,cap) Use pack. Return unused capacity in each batch.",
    "export function spare(a,c){return pack(a,c).map(b=>c-b.reduce((x,y)=>x+y,0))}",
    ([[2, 4, 1], 5], [[2], [4, 1]]),
    [
        (0, [[3, 1, 3, 1], 4], [[3, 1], [3, 1]]),
        (1, [[2, 4, 1], 5], [3, 0]),
        (1, [[], 4], []),
        (1, [[5], 5], [0]),
    ],
    ("c-b.reduce", "c-b.length-b.reduce"),
    (
        "export function pack(a,c){return a.map(x=>[x])}",
        "export function spare(a,c){return a.map(x=>c-x)}",
    ),
)

if __name__ == "__main__":
    decisions.main(TASKS, CONTROLS)
