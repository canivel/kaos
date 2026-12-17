"""36 fresh projects. First six per area target supported semantics. The others test transfer."""

import decisions
from project_cases import project

TASKS = {}
CONTROLS = {}


def pair(key, area, goal, spec, code, spec2, code2, visible, hidden, fault, initial=None):
    ext = ".mjs" if "export function" in code else ".py"
    parts = [(s.split("(")[0] + ext, s, c) for s, c in ((spec, code), (spec2, code2))]
    seed = None
    if initial:
        seed = {file: body + "\n" for (file, _, _), body in zip(parts, initial, strict=True)}
    project(TASKS, CONTROLS, key, area, goal, parts, visible, hidden, fault, seed)


S = "state"
pair(
    "cashflow",
    S,
    "Track cash changes and identify the worst deficit.",
    "ledger(changes) Show running totals for signed integers, including a balance after every transaction. Start from zero.",
    """def ledger(changes):
    from itertools import accumulate
    return list(accumulate(changes))""",
    "deficit(changes) uses ledger to return the largest amount below zero as a positive integer, or zero if never negative.",
    """from ledger import ledger
def deficit(changes):return -min([0]+ledger(changes))""",
    (0, [[4, -7, 5]], [4, -3, 2]),
    [
        (0, [[-1, -2, 4]], [-1, -3, 1]),
        (0, [[5, -7, 4]], [5, -2, 2]),
        (1, [[2, -8, -4]], 10),
        (1, [[]], 0),
        (1, [[9]], 0),
    ],
    (
        "list(accumulate(changes))",
        "[] if not changes else list(accumulate([max(changes[0],0)]+changes[1:]))",
    ),
    ("def ledger(changes):return [sum(changes)]", "def deficit(changes):return min(changes)"),
)

pair(
    "climbchart",
    S,
    "Render a record altitude plot and mark new records.",
    "peaks(heights) Display the running maximum of signed integer heights, one result per reading.",
    """export function peaks(a){let h=-Infinity;return a.map(x=>h=Math.max(h,x))}""",
    "records(heights) uses peaks. Give indices of strict record highs, including index 0 if nonempty. Indices start at zero.",
    """import {peaks} from './peaks.mjs'
export function records(a){let p=peaks(a);return p.flatMap((x,i)=>!i||p[i-1]<x?[i]:[])}""",
    (0, [[2, 6, 1]], [2, 6, 6]),
    [
        (0, [[-8, -9, -1]], [-8, -8, -1]),
        (0, [[1, 6, 2]], [1, 6, 6]),
        (1, [[5, 5, 6, 3, 9]], [0, 2, 4]),
        (1, [[]], []),
    ],
    ("-Infinity", "0"),
)

pair(
    "thermals",
    S,
    "Estimate overnight temperature by sensor readings.",
    "floors(readings) Give the running minimum for these signed integer values.",
    """def floors(readings):
    low=None
    out=[]
    for x in readings:
        low=x if low is None else min(low,x)
        out.append(low)
    return out""",
    "falls(readings) uses floors. Count strict decreases in the running low, ignoring the first reading.",
    """from floors import floors
def falls(readings):
    p=floors(readings)
    return sum(b<a for a,b in zip(p,p[1:]))""",
    (0, [[5, 2, 8]], [5, 2, 2]),
    [
        (0, [[5, 2, 8, 3, 0]], [5, 2, 2, 2, 0]),
        (0, [[0, 5, -2]], [0, 0, -2]),
        (1, [[4, 4, 2, 1, 2]], 2),
        (1, [[]], 0),
    ],
    ("low is None", "not low"),
)

pair(
    "wheelpress",
    S,
    "Build a low-power sensor history view.",
    "atTime(log,t) Return the latest string value at time t or earlier from unsorted [time,value] rows. Integer times. The later input row wins ties. Use null if no reading qualifies.",
    """export function atTime(log,t){let best=null;for(let r of log)if(r[0]<=t&&(!best||r[0]>=best[0]))best=r;return best?best[1]:null}""",
    "history(log,queries) Resolve each query independently with atTime. Keep query order.",
    """import {atTime} from './atTime.mjs'
export function history(log,q){return q.map(x=>atTime(log,x))}""",
    (1, [[[6, "a"], [1, "b"]], [1, 6]], ["b", "a"]),
    [
        (0, [[[1, "a"], [1, "b"]], 1], "b"),
        (1, [[[1, "a"], [2, "b"]], [3, 0, 1]], ["b", None, "a"]),
        (1, [[], [1]], [None]),
        (1, [[[6, "a"], [1, "b"]], [6, 1]], ["a", "b"]),
    ],
    ("q.map", "[...q].sort((a,b)=>a-b).map"),
    (
        "export function atTime(a,t){return a[0][1]}",
        "export function history(a,q){return q.map(x=>a[0][1])}",
    ),
)

pair(
    "readprogress",
    S,
    "Summarize a reading session.",
    "pages(actions) Starting at page 1, apply the signed increments in order. Never go below page 1. Return the page after each action.",
    """def pages(a):
    p=1
    out=[]
    for d in a:p=max(1,p+d);out.append(p)
    return out""",
    "revisits(actions) uses pages. Count visits after an increment to any already seen page, including the starting page.",
    """from pages import pages
def revisits(a):return len(a)+1-len(set([1]+pages(a)))""",
    (0, [[5, -2, 1]], [6, 4, 5]),
    [
        (0, [[-5, 3, 0]], [1, 4, 4]),
        (1, [[1, -1, 1, 0]], 3),
        (1, [[]], 0),
        (1, [[3]], 0),
        (0, [[5, -2]], [6, 4]),
    ],
    ("1]+pages(a)", "1]+pages(a)[1:]"),
    ("def pages(a):return list(a)", "def revisits(a):return 0"),
)

pair(
    "triplog",
    S,
    "Estimate passenger loads and crowding.",
    "loads(events) Each [on,off] pair first removes up to off passengers then adds on passengers. Values are nonnegative integers. Start empty and report passenger load after each event.",
    """export function loads(events){let n=0;return events.map(([a,b])=>n=Math.max(0,n-b)+a)}""",
    "fullStops(events,limit) uses loads. Count stops at or above the positive limit.",
    """import {loads} from './loads.mjs'
export function fullStops(e,l){return loads(e).filter(x=>x>=l).length}""",
    (0, [[[5, 0], [2, 4], [0, 1]]], [5, 3, 2]),
    [(0, [[[3, 2], [2, 5]]], [3, 2]), (1, [[[3, 0], [0, 0], [1, 2]], 3], 2), (1, [[], 1], 0)],
    ("0,n-b)+a", "0,n-b+a)"),
)

pair(
    "relock",
    S,
    "Reconstruct the current locks for resources.",
    "locks(events) Return a dictionary from resource to current user for [user,resource,verb] strings. First TAKE wins until that user does DROP. Ignore unsuccessful attempts.",
    """def locks(events):
    d={}
    for u,k,v in events:
        if v=='TAKE':d.setdefault(k,u)
        elif d.get(k)==u:del d[k]
    return d""",
    "mine(events,user) uses locks and returns the user's held resource names in ASCII order.",
    """from locks import locks
def mine(events,user):return sorted(k for k,v in locks(events).items() if user==v)""",
    (0, [[["u", "a", "TAKE"], ["u", "b", "TAKE"]]], {"a": "u", "b": "u"}),
    [
        (0, [[["x", "a", "TAKE"], ["y", "a", "DROP"]]], {"a": "x"}),
        (1, [[["x", "b", "TAKE"], ["y", "b", "TAKE"]], "x"], ["b"]),
        (1, [[["z", "a", "TAKE"], ["z", "a", "DROP"]], "z"], []),
    ],
    ("d.get(k)==u", "k in d"),
)

pair(
    "tollcap",
    S,
    "Reconcile a commuter card.",
    "fares(rides,cap) For ordered [day,cost] integer pairs return how much to charge on each ride. Costs are positive. Total charges on each day cannot exceed cap. A day may appear again.",
    """export function fares(rs,c){let d=new Map();return rs.map(([k,x])=>{let a=d.get(k)??c,v=Math.min(a,x);d.set(k,a-v);return v})}""",
    "savings(rides,cap) uses fares. Return total cost minus charges.",
    """import {fares} from './fares.mjs'
export function savings(r,c){let f=fares(r,c);return r.reduce((a,x,i)=>a+x[1]-f[i],0)}""",
    (0, [[[1, 2], [1, 8]], 6], [2, 4]),
    [
        (0, [[[0, 8], [0, 1], [2, 5]], 4], [4, 0, 4]),
        (1, [[[1, 6], [2, 2], [1, 5]], 6], 5),
        (1, [[], 6], 0),
    ],
    ("??c", "||c"),
    (
        "export function fares(r,c){return r.map(x=>x[1])}",
        "export function savings(r,c){return r.length}",
    ),
)

pair(
    "seatswap",
    S,
    "Manage seating changes.",
    "seats(events) Process [person,seat] string pairs. A successful move frees the previous seat. An occupied target cancels the move. Return a mapping from person to final seat.",
    """def seats(events):
    d={}
    for p,s in events:
        if s not in d.values():d[p]=s
    return d""",
    "available(events,names) uses seats and returns unoccupied seat names in the supplied order.",
    """from seats import seats
def available(e,n):return [s for s in n if s not in seats(e).values()]""",
    (0, [[["x", "1"], ["y", "1"]]], {"x": "1"}),
    [
        (0, [[["x", "1"], ["y", "2"], ["x", "2"]]], {"x": "1", "y": "2"}),
        (1, [[["x", "1"], ["x", "2"]], ["2", "1"]], ["1"]),
        (1, [[], ["x"]], ["x"]),
    ],
    ("if s not in d.values():", "d.pop(p,None)\n        if s not in d.values():"),
    ("def seats(events):return dict(events)", "def available(events,names):return names"),
)

pair(
    "renewals",
    S,
    "Handle expiring coupons.",
    "expiry(uses,d) For nondecreasing integer days of use, starting on the first use, a pass lasts d days counting the start day. Renew on each uncovered use. Return the purchased start days.",
    """export function expiry(a,d){let s=[];for(let t of a)if(!s.length||t>=s.at(-1)+d)s.push(t);return s}""",
    "spend(uses,d,price) uses expiry. Return total cost. d and price are positive integers.",
    """import {expiry} from './expiry.mjs'
export function spend(a,d,p){return expiry(a,d).length*p}""",
    (0, [[2, 3, 9], 3], [2, 9]),
    [(0, [[0, 1, 2, 3], 3], [0, 3]), (1, [[1, 1, 2], 1, 8], 16), (1, [[], 1, 5], 0)],
    ("t>=", "t>"),
)

pair(
    "signrun",
    S,
    "Detect market trend reversals.",
    "turns(changes) Ignore zero deltas. Return original zero-based indices where the sign differs from the previous nonzero integer delta.",
    """def turns(a):
    p=0
    out=[]
    for i,x in enumerate(a):
        if x*p<0:out.append(i)
        if x:p=x
    return out""",
    "direction(changes) uses turns. Return the sign after the last reversal as 1 or -1, or zero if no reversal.",
    """from turns import turns
def direction(a):
    t=turns(a)
    return (1 if a[t[-1]]>0 else -1) if t else 0""",
    (0, [[1, -2, 4]], [1, 2]),
    [(0, [[0, 5, 0, -2]], [3]), (1, [[4, 0, -3]], -1), (1, [[1, 2, 3]], 0), (1, [[]], 0)],
    ("if x:p=x", "p=x"),
)

pair(
    "scorepad",
    S,
    "Implement a scoreboard with cancellation.",
    "score(actions) Positive integers add a score. A zero cancels just the last still active score if present. Return the remaining entries in original order.",
    """export function score(a){let s=[];for(let x of a)if(x)s.push(x);else s.pop();return s}""",
    "bonus(actions) uses score. Sum remaining entries, doubling those at even one-based positions.",
    """import {score} from './score.mjs'
export function bonus(a){return score(a).reduce((s,x,i)=>s+x*(i%2?2:1),0)}""",
    (0, [[1, 2, 0]], [1]),
    [(0, [[0, 3, 4, 0, 0]], []), (1, [[2, 4, 0, 8]], 18), (1, [[]], 0)],
    ("s.pop()", "s.length>1&&s.pop()"),
    ("export function score(a){return a.filter(Boolean)}", "export function bonus(a){return 1}"),
)


C = "choice"
pair(
    "dispatchfare",
    C,
    "Pick a courier quote.",
    "quote(bids) From nonempty [vendor,cost] pairs, return the vendor with the lowest cost. On ties take the first one.",
    """export function quote(b){return b.reduce((a,x)=>a[1]<=x[1]?a:x)[0]}""",
    "vendors(bids) list unique vendors alphabetically. Names are ASCII and costs are integer cents.",
    """export function vendors(b){return [...new Set(b.map(x=>x[0]))].sort()}""",
    (0, [[["z", 2], ["b", 1]]], "b"),
    [
        (0, [[["z", 2], ["b", 2]]], "z"),
        (1, [[["z", 3], ["a", 1], ["z", 2]]], ["a", "z"]),
        (0, [[["a", 2], ["z", 2]]], "a"),
    ],
    ("<=", "<"),
    ("export function quote(b){return b[0][0]}", "export function vendors(b){return b}"),
)

pair(
    "pitchdesk",
    C,
    "Choose a track for an encore.",
    "encore(votes) Given nonempty [song,rating] rows, give the song with the highest rating. When ratings tie, the last entry wins.",
    """def encore(votes):return max(reversed(votes),key=lambda x:x[1])[0]""",
    "spread(votes) Return the difference between highest and lowest integer ratings, or zero for no votes.",
    """def spread(votes):
    a=[r for s,r in votes]
    return max(a)-min(a) if a else 0""",
    (0, [[["j", 8], ["m", 3]]], "j"),
    [(0, [[["x", 2], ["y", 2]]], "y"), (1, [[["x", -1], ["y", 5]]], 6), (1, [[]], 0)],
    ("reversed(votes)", "votes"),
)

pair(
    "releasequeue",
    C,
    "Allocate deployment windows.",
    "ranked(jobs) Sort [name,urgency] pairs by descending integer urgency, preserving input order for ties. Return names.",
    """export function ranked(j){return [...j].sort((a,b)=>b[1]-a[1]).map(x=>x[0])}""",
    "deploy(jobs,slots) uses ranked. Return the first slots names. slots is nonnegative.",
    """import {ranked} from './ranked.mjs'
export function deploy(j,s){return ranked(j).slice(0,s)}""",
    (1, [[["x", 1], ["a", 2], ["v", 3]], 2], ["v", "a"]),
    [
        (0, [[["x", 1], ["a", 1]]], ["x", "a"]),
        (1, [[["z", 0]], 0], []),
        (1, [[], 0], []),
        (1, [[["x", 0]], 2], ["x"]),
    ],
    ("slice(0,s)", "slice(0,s||undefined)"),
)

pair(
    "prefixmail",
    C,
    "Page a subscription list.",
    "unique(names) Keep the first spelling of each ASCII subscriber name, ignoring case for duplicates. Keep arrival order.",
    """def unique(names):
    d={}
    for n in names:d.setdefault(n.lower(),n)
    return list(d.values())""",
    "page(names,k) uses unique. Output the first k unique names. k may be zero.",
    """from unique import unique
def page(names,k):return unique(names)[:k]""",
    (1, [["B", "b", "a", "D"], 2], ["B", "a"]),
    [
        (0, [["B", "b", "a"]], ["B", "a"]),
        (1, [["A"], 0], []),
        (1, [["a", "b", "c"], 1], ["a"]),
        (1, [[], 0], []),
    ],
    ("[:k]", "[:k or None]"),
    ("def unique(names):return sorted(set(names))", "def page(names,k):return names[:k]"),
)

pair(
    "fastlane",
    C,
    "Qualify devices by throughput.",
    "fast(speed) Return true when speed is at least 120.",
    """export function fast(n){return n>=120}""",
    "passing(readings) uses fast. Return how many integer readings qualify.",
    """import {fast} from './fast.mjs'
export function passing(a){return a.filter(fast).length}""",
    (0, [152], True),
    [(0, [120], True), (0, [119], False), (1, [[0, 120, 121]], 2), (1, [[]], 0)],
    (">=", ">"),
    ("export function fast(n){return n>200}", "export function passing(a){return a.length}"),
)

pair(
    "coldsupply",
    C,
    "Monitor frozen cargo.",
    "cool(t) Return true if t is below -8.",
    """def cool(t):return t < -8""",
    "breach(temperatures) uses cool. Return the first index of a reading outside the permitted range, or None. Temperatures are signed integers.",
    """from cool import cool
def breach(a):return next((i for i,x in enumerate(a) if not cool(x)),None)""",
    (0, [-10], True),
    [(0, [-8], False), (1, [[-12, -9, -8]], 2), (1, [[]], None), (1, [[1]], 0)],
    ("t <", "t <="),
)

pair(
    "cargo",
    C,
    "Optimize two packages under an integer weight limit.",
    "packing(weights,cap) Choose two distinct indices with maximum combined weight no larger than cap. Return the lexicographically smallest ascending pair of indices among optimal pairs, or []. All weights positive.",
    """def packing(w,c):
    a=[(-x-w[j],i,j)for i,x in enumerate(w)for j in range(i+1,len(w)) if x+w[j]<=c]
    return list(min(a)[1:]) if a else []""",
    "room(weights,cap) uses packing. Return remaining space or cap if no pair fits.",
    """from packing import packing
def room(w,c):return c-sum(w[i]for i in packing(w,c))""",
    (0, [[3, 5, 9], 10], [0, 1]),
    [(0, [[4, 5, 6, 7], 11], [0, 3]), (1, [[2, 7, 3], 10], 0), (1, [[9], 2], 2)],
    ("<=c", "<c"),
)

pair(
    "contest",
    C,
    "Award medals using dense ranking.",
    "ranks(values) Return one rank per score in input order, highest 1. Equal scores share a rank, with no gaps after ties.",
    """export function ranks(a){let v=[...new Set(a)].sort((x,y)=>y-x);return a.map(x=>v.indexOf(x)+1)}""",
    "medals(values,n) uses ranks. Return zero-based indices of competitors ranked n or better, in input order. n is positive.",
    """import {ranks} from './ranks.mjs'
export function medals(a,n){return ranks(a).flatMap((r,i)=>r<=n?[i]:[])}""",
    (0, [[5, 3, 7]], [2, 3, 1]),
    [(0, [[4, 9, 9, 1]], [2, 1, 1, 3]), (1, [[2, 3, 3, 1], 2], [0, 1, 2]), (1, [[], 1], [])],
    ("new Set(a)", "a"),
    (
        "export function ranks(a){return a.map((_,i)=>i+1)}",
        "export function medals(a,n){return a.slice(0,n)}",
    ),
)

pair(
    "librarylot",
    C,
    "Choose the nearest available book.",
    "locate(shelves,start) A shelf array contains 0 for empty or 1 for book. Scan in both directions on a circle. Return the nearest book's index. Prefer clockwise (increasing) on equal distance. Return None if no book. start is a valid index.",
    """def locate(a,s):
    for i in range(len(a)):
        for j in ((s+i)%len(a),(s-i)%len(a)):
            if a[j]:return j""",
    "walk(shelves,start) uses locate. Return minimum steps to the book or -1 when missing.",
    """from locate import locate
def walk(a,s):
    j=locate(a,s)
    return -1 if j is None else min(abs(j-s),len(a)-abs(j-s))""",
    (0, [[0, 1, 0, 0], 0], 1),
    [
        (0, [[0, 1, 0, 1], 0], 1),
        (1, [[1, 0, 0, 0, 0], 4], 1),
        (1, [[0, 0], 1], -1),
        (1, [[1], 0], 0),
    ],
    ("(s+i)%len(a),(s-i)%len(a)", "(s-i)%len(a),(s+i)%len(a)"),
    ("def locate(a,s):return s", "def walk(a,s):return 0"),
)

pair(
    "segments",
    C,
    "Choose a contiguous display block.",
    "span(values,k) Return the earliest zero-based start of k consecutive integers with greatest sum. Return -1 if k is larger than the array. k positive.",
    """export function span(a,k){let p=-1,b=-Infinity;for(let i=0;i+k<=a.length;i++){let t=a.slice(i,i+k).reduce((x,y)=>x+y);if(t>b){p=i;b=t}}return p}""",
    "block(values,k) uses span. Return the winning subarray, or [] if impossible.",
    """import {span} from './span.mjs'
export function block(a,k){let i=span(a,k);return i<0?[]:a.slice(i,i+k)}""",
    (0, [[1, 2, 7], 2], 1),
    [(0, [[2, 3, 2], 2], 0), (1, [[-5, -1, -8], 1], [-1]), (1, [[1], 2], [])],
    ("t>b", "t>=b"),
)

pair(
    "ballotbox",
    C,
    "Find a strict majority winner.",
    "winner(names) Return a candidate's name only if they got over half of all votes. Otherwise return an empty string. Names are nonempty.",
    """def winner(a):return next((x for x in a if a.count(x)*2>len(a)),'')""",
    "margin(names) uses winner. Return the winner's vote count minus all losing votes, or zero without a winner.",
    """from winner import winner
def margin(a):return max(0,2*a.count(winner(a))-len(a))""",
    (0, [["q", "r", "q"]], "q"),
    [(0, [["q", "r"]], ""), (1, [["a", "a", "a", "b"]], 2), (0, [[]], "")],
    ("2>len", "2>=len"),
)

pair(
    "cubicles",
    C,
    "Seat teams in the tightest available room.",
    "pickRoom(rooms,size) Given [name,capacity] pairs with integer capacities, return the name of the smallest room that fits. For equal capacity prefer ASCII smaller name. Return null if unavailable.",
    """export function pickRoom(a,s){return a.filter(x=>x[1]>=s).sort((x,y)=>x[1]-y[1]||(x[0]<y[0]?-1:1))[0]?.[0]??null}""",
    "allocate(rooms,sizes) uses pickRoom for each team in order, removing booked rooms by name. Return room names or null for each team. Room names unique.",
    """import {pickRoom} from './pickRoom.mjs'
export function allocate(a,s){return s.map(n=>{let p=pickRoom(a,n);a=a.filter(x=>x[0]!==p);return p})}""",
    (1, [[["X", 4], ["Y", 2]], [1, 1]], ["Y", "X"]),
    [
        (0, [[["Z", 4], ["A", 4]], 4], "A"),
        (1, [[["X", 1]], [2, 1, 1]], [None, "X", None]),
        (1, [[], [1]], [None]),
    ],
    (">=s", ">s"),
    (
        "export function pickRoom(a,s){return a[0][0]}",
        "export function allocate(a,s){return s.map(x=>a[0][0])}",
    ),
)


P = "pipeline"
pair(
    "slugline",
    P,
    "Normalize two-word headings for a route.",
    "slug(text) Trim ASCII whitespace, lowercase it and replace each run of whitespace with a dash.",
    """def slug(s):return '-'.join(s.lower().split())""",
    "route(text) uses slug. Put a slash before the slug. For a blank heading return just the slash.",
    """from slug import slug
def route(s):return '/'+slug(s)""",
    (0, [" Red Bug "], "red-bug"),
    [
        (0, [" Go   Home "], "go-home"),
        (0, ["hi\t you"], "hi-you"),
        (1, [" HeY "], "/hey"),
        (1, ["  "], "/"),
    ],
    (".split()", ".strip().split(' ')"),
    ("def slug(s):return s.lower()", "def route(s):return s"),
)

pair(
    "envmap",
    P,
    "Convert deployment identifiers to environment labels.",
    "label(text) Trim an ASCII string, uppercase it and convert underscores to hyphens.",
    """export function label(s){return s.trim().toUpperCase().replaceAll('_','-')}""",
    "dedupe(words) uses label and returns unique nonempty labels in order of first appearance.",
    """import {label} from './label.mjs'
export function dedupe(a){return [...new Set(a.map(label).filter(Boolean))]}""",
    (0, [" east_1 "], "EAST-1"),
    [(0, [" x__y "], "X--Y"), (1, [[" e_1", "E-1", "x", "  "]], ["E-1", "X"]), (1, [[]], [])],
    ("replaceAll", "replace"),
)

pair(
    "colorlookup",
    P,
    "Expand palette references.",
    "lookup(palette,key) Palette is a list of [name,color] strings. Last matching key wins. Return an empty string for no match.",
    """def lookup(a,k):return dict(a).get(k,'')""",
    "paint(palette,queries) For each query independently call lookup. Return colors in input order.",
    """from lookup import lookup
def paint(a,q):return [lookup(a,k)for k in q]""",
    (1, [[["u", "jade"], ["b", "red"]], ["b", "u"]], ["red", "jade"]),
    [
        (0, [[["a", "1"], ["a", "2"]], "a"], "2"),
        (1, [[["u", "jade"], ["b", "red"]], ["u", "b"]], ["jade", "red"]),
        (1, [[], ["a", "a"]], ["", ""]),
    ],
    ("for k in q", "for k in sorted(q)"),
)

pair(
    "pricingbands",
    P,
    "Quote shipping using weight bands.",
    "cost(bands,w) In unsorted [maxWeight,price] rows choose the smallest maxWeight that covers integer w inclusively. Thresholds unique. Return null if nothing fits.",
    """export function cost(b,w){return b.filter(r=>r[0]>=w).sort((a,b)=>a[0]-b[0])[0]?.[1]??null}""",
    "quotes(bands,requests) Use cost for each weight. Return one answer per request in the same order.",
    """import {cost} from './cost.mjs'
export function quotes(b,q){return q.map(w=>cost(b,w))}""",
    (1, [[[8, 9], [4, 3]], [2, 7]], [3, 9]),
    [
        (0, [[[8, 9], [4, 3]], 4], 3),
        (1, [[[8, 9], [4, 3]], [7, 2, 7]], [9, 3, 9]),
        (1, [[], [1]], [None]),
    ],
    ("q.map", "[...new Set(q)].map"),
    ("export function cost(b,w){return b[0][1]}", "export function quotes(b,q){return q}"),
)

pair(
    "metriclabel",
    P,
    "Compact metric names.",
    "compact(text) Strip surrounding whitespace, lowercase ASCII and replace every run of whitespace with one dash.",
    """def compact(s):return '-'.join(s.lower().split())""",
    "metric(text) uses compact. Return the first two dash-separated sections as a list. Drop empty sections before counting.",
    """from compact import compact
def metric(s):return [x for x in compact(s).split('-')if x][:2]""",
    (0, [" RAM cache "], "ram-cache"),
    [
        (0, ["X   Cache"], "x-cache"),
        (0, ["A\t B"], "a-b"),
        (1, [" A--B C "], ["a", "b"]),
        (1, [" "], []),
    ],
    (".split()", ".strip().split(' ')"),
    ("def compact(s):return s.strip()", "def metric(s):return s.split('-')"),
)

pair(
    "zonecodes",
    P,
    "Resolve store locations.",
    "zone(table,code) In [prefix,name] pairs find the longest matching prefix for a case-sensitive string code. Choose the first if tied. Return null if absent.",
    """export function zone(t,c){let b=null;for(let a of t)if(c.startsWith(a[0])&&(!b||a[0].length>b[0].length))b=a;return b?b[1]:null}""",
    "resolve(table,queries) Find each zone independently. Give one result per query in the original order.",
    """import {zone} from './zone.mjs'
export function resolve(t,q){return q.map(c=>zone(t,c))}""",
    (1, [[["a", "east"], ["b", "west"]], ["a1", "b2"]], ["east", "west"]),
    [
        (0, [[["ab", "R"], ["a", "T"]], "abc"], "R"),
        (1, [[["a", "east"], ["b", "west"]], ["b2", "a1"]], ["west", "east"]),
        (1, [[], ["b"]], [None]),
    ],
    ("q.map", "[...q].sort().map"),
)

pair(
    "fractions",
    P,
    "Reconcile a rational representation.",
    "reducePair(p,q) Given signed integers with q nonzero return a reduced numerator and positive denominator as a list of two integers.",
    """from math import gcd
def reducePair(p,q):
    d=gcd(p,q)*(-1 if q<0 else 1)
    return [p//d,q//d]""",
    "render(p,q) uses reducePair. If the denominator becomes 1 output just the numerator as text. Otherwise render numerator/denominator.",
    """from reducePair import reducePair
def render(p,q):
    a,b=reducePair(p,q)
    return str(a) if b==1 else f'{a}/{b}'""",
    (1, [6, 4], "3/2"),
    [(0, [0, -7], [0, 1]), (1, [4, -6], "-2/3"), (1, [-9, 3], "-3")],
    ("*(-1 if q<0 else 1)", ""),
)

pair(
    "routecanon",
    P,
    "Decode a small escaped label format.",
    "parts(text) Split on pipe characters. A double pipe encodes one literal pipe and wins over a separator. Work left to right, preserving empty fields.",
    """export function parts(s){let a=[''];for(let i=0;i<s.length;i++){if(s[i]!='|')a[a.length-1]+=s[i];else if(s[i+1]=='|'){i++;a[a.length-1]+='|'}else a.push('')}return a}""",
    "fields(text) uses parts. Trim fields and count nonempty fields.",
    """import {parts} from './parts.mjs'
export function fields(s){return parts(s).filter(x=>x.trim()).length}""",
    (0, ["x|y|"], ["x", "y", ""]),
    [(0, ["a|||b"], ["a|", "b"]), (1, ["||"], 1), (1, [" | y"], 1), (0, [""], [""])],
    ("s[i+1]=='|'", "false"),
    (
        "export function parts(s){return s.split('|').filter(Boolean)}",
        "export function fields(s){return s.length}",
    ),
)

pair(
    "nights",
    P,
    "Summarize hostel stays.",
    "days(arrive,depart) Return occupied integer days, including arrival and excluding departure. Return [] if departure precedes arrival.",
    """def days(a,b):return list(range(a,b))""",
    "bill(stays,rate) uses days. Charge each occupied day only once across all [arrival,departure] pairs at the supplied rate.",
    """from days import days
def bill(s,r):return len({d for a,b in s for d in days(a,b)})*r""",
    (1, [[[2, 4], [5, 6]], 8], 24),
    [(0, [3, 1], []), (1, [[[0, 3], [1, 4]], 6], 24), (1, [[], 9], 0)],
    ("{d for a,b in s for d in days(a,b)}", "[d for a,b in s for d in days(a,b)]"),
    ("def days(a,b):return list(range(a,b+1))", "def bill(s,r):return len(s)*r"),
)

pair(
    "rangespec",
    P,
    "Compact a sparse set of page numbers.",
    "chunks(pages) Return maximal runs as inclusive [start,end] pairs. Sort and deduplicate integer pages first.",
    """export function chunks(p){let a=[];for(let x of [...new Set(p)].sort((x,y)=>x-y))if(a.length&&a.at(-1)[1]+1==x)a.at(-1)[1]=x;else a.push([x,x]);return a}""",
    "formatPages(pages) uses chunks. Format runs as start..end, singletons as numbers and join with commas without spaces.",
    """import {chunks} from './chunks.mjs'
export function formatPages(p){return chunks(p).map(([a,b])=>a==b?a:a+'..'+b).join(',')}""",
    (1, [[2, 1, 4]], "1..2,4"),
    [(0, [[4, 4, 5]], [[4, 5]]), (1, [[10, 2, 3, 2]], "2..3,10"), (1, [[]], "")],
    ("new Set(p)", "p"),
)

pair(
    "packetbits",
    P,
    "Inspect bit streams.",
    "runs(bits) Group adjacent equal characters of a binary string into [character,count] lists.",
    """from itertools import groupby
def runs(b):return [[x,len(list(g))] for x,g in groupby(b)]""",
    "longest(bits) uses runs. Return the maximum length of a run of ones, considering the string circular. Empty input gives 0.",
    """from runs import runs
def longest(b):return min(len(b),max([0]+[n for x,n in runs(b+b) if x=='1']))""",
    (1, ["01110"], 3),
    [(0, ["100"], [["1", 1], ["0", 2]]), (1, ["1011"], 3), (1, ["1111"], 4), (1, [""], 0)],
    ("runs(b+b)", "runs(b)"),
)

pair(
    "deltacode",
    P,
    "Reconstruct a telemetry trace from its deltas.",
    "decode(start,deltas) Return integer readings starting with start, then successive cumulative values after each signed delta.",
    """export function decode(s,d){return [s,...d.map(x=>s+=x)]}""",
    "movement(start,deltas) uses decode. Return the sum of absolute changes between successive readings.",
    """import {decode} from './decode.mjs'
export function movement(s,d){let a=decode(s,d);return a.slice(1).reduce((t,x,i)=>t+Math.abs(x-a[i]),0)}""",
    (1, [5, [2, 3]], 5),
    [(0, [1, [-1, 2]], [1, 0, 2]), (1, [4, [-1, 3]], 4), (1, [0, []], 0)],
    ("Math.abs(x-a[i])", "(x-a[i])"),
    ("export function decode(s,d){return d}", "export function movement(s,d){return s+d.length}"),
)

if __name__ == "__main__":
    decisions.main(TASKS, CONTROLS)
