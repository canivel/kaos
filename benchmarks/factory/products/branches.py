"""Private held-out two-module projects. Hand-written assertions stay outside the checkout."""

import json
import decisions

TASKS = {}
CONTROLS = {}


def task(key, area, goal, parts, visible, hidden, fault, repair=None):
    js = parts[0][0].endswith(".mjs")

    def assertions(rows):
        out = []
        for idx, (file, contract, _) in enumerate(parts):
            name = contract.split("(")[0]
            calls = [(args, answer) for target, args, answer in rows if target == idx]
            if not calls:
                continue
            out.append(
                f"import {{{name}}} from './{file}';" if js else f"from {file[:-3]} import {name}"
            )
            for args, answer in calls:
                data = json.dumps if js else repr
                call = f"{name}({','.join(map(data, args))})"
                if js:
                    out.extend(
                        [
                            f"assert.deepEqual({call},{data(answer)});",
                            f"{{const a={data(args)};{name}(...a);assert.deepEqual(a,{data(args)});}}",
                        ]
                    )
                else:
                    out.extend(
                        [
                            f"assert {call}=={answer!r}",
                            f"a={args!r}\n{name}(*a)\nassert a=={args!r}",
                        ]
                    )
        return "\n".join(out)

    decisions.add(
        key,
        area,
        goal + " Do not modify inputs.",
        parts,
        assertions([visible]),
        assertions(hidden),
        fault,
        repair,
        tasks=TASKS,
        controls=CONTROLS,
    )


task(
    "roster",
    "operations",
    "Compute simultaneous staffing for a shift.",
    [
        (
            "events.py",
            "events(shifts) takes integer [start,end] pairs. Ignore end<=start. Return sorted [time,net_change] pairs, +1 at start and -1 at end. Keep zero changes.",
            """def events(shifts):
    d={}
    for a,b in shifts:
        if b>a:
            d[a]=d.get(a,0)+1
            d[b]=d.get(b,0)-1
    return [[t,d[t]] for t in sorted(d)]""",
        ),
        (
            "staff.py",
            "peak(shifts) uses events. Return [highest concurrent count, earliest time reaching it] for half-open shifts, or [0,None] if none.",
            """from events import events
def peak(shifts):
    high=cur=0
    at=None
    for t,d in events(shifts):
        cur+=d
        if cur>high: high,at=cur,t
    return [high,at]""",
        ),
    ],
    (1, [[[0, 4], [2, 5]]], [2, 2]),
    [
        (0, [[[4, 6], [1, 4], [0, 0]]], [[1, 1], [4, 0], [6, -1]]),
        (1, [[[3, 6], [0, 3]]], [1, 0]),
        (1, [[]], [0, None]),
        (1, [[[1, 3], [1, 2], [2, 3]]], [2, 1]),
        (1, [[[4, 3], [-9, -3]]], [1, -9]),
    ],
    ("cur>high", "cur>=high"),
    {
        "events.py": "def events(shifts): return sorted(shifts)\n",
        "staff.py": "def peak(shifts): return [len(shifts),0]\n",
    },
)

task(
    "palette",
    "graphics",
    "Convert packed color codes and blend a pair.",
    [
        (
            "rgb.mjs",
            "rgb(hex) accepts a valid 3 or 6 digit hex string without #. Expand shorthand by doubling each digit. Return three integers in RGB order.",
            """export function rgb(hex){const h=hex.length===3?[...hex].map(x=>x+x).join(''):hex;return [0,2,4].map(i=>parseInt(h.slice(i,i+2),16))}""",
        ),
        (
            "paint.mjs",
            "blend(left,right,pct) uses rgb. Return a lowercase six-digit hex string. Linear interpolation from left to right with integer pct from 0 to 100. Round each channel to nearest integer with halves rounded up.",
            """import {rgb} from './rgb.mjs';
export function blend(left,right,pct){const b=rgb(right);return rgb(left).map((x,i)=>Math.round((x*(100-pct)+b[i]*pct)/100).toString(16).padStart(2,'0')).join('')}""",
        ),
    ],
    (1, ["000000", "646464", 25], "191919"),
    [
        (0, ["aF0"], [170, 255, 0]),
        (1, ["000", "fff", 50], "808080"),
        (1, ["a00", "000", 0], "aa0000"),
        (1, ["001f04", "FFF", 100], "ffffff"),
        (1, ["fe0200", "ff0301", 50], "ff0301"),
    ],
    ("Math.round", "Math.floor"),
)

task(
    "segments",
    "analytics",
    "Find the strongest contiguous period in a series of daily integer margins.",
    [
        (
            "prefix.py",
            "prefix(values) returns running sums including a leading zero.",
            """def prefix(values):
    p=[0]
    for v in values:p.append(p[-1]+v)
    return p""",
        ),
        (
            "period.py",
            "best(values,k) uses prefix. Among windows of length at least positive integer k, return [start,end,total] with largest total. End exclusive. Prefer shorter then earlier on ties. Return None if no window fits. At most 100 values.",
            """from prefix import prefix
def best(values,k):
    p=prefix(values)
    options=[(p[j]-p[i],i-j,-i,i,j) for i in range(len(values)) for j in range(i+k,len(p))]
    if options:
        total,_,_,i,j=max(options)
        return [i,j,total]""",
        ),
    ],
    (1, [[1, -4, 3, 5], 2], [2, 4, 8]),
    [
        (0, [[]], [0]),
        (0, [[3, -2]], [0, 3, 1]),
        (1, [[0, 4, 0], 1], [1, 2, 4]),
        (1, [[-3, -1, -1], 1], [1, 2, -1]),
        (1, [[4], 2], None),
        (1, [[2, 5, -1, 4], 2], [0, 4, 10]),
    ],
    ("i-j,-i", "j-i,-i"),
)

task(
    "paths",
    "storage",
    "Normalize virtual folder paths and find the shared parent.",
    [
        (
            "parts.mjs",
            "parts(path) splits a slash path into a list of names. Skip empty segments and dot. Double dot pops the preceding name, stopping at root. Treat all paths as absolute.",
            """export function parts(path){let r=[];for(const s of path.split('/')){if(s==='..')r.pop();else if(s&&s!=='.')r.push(s)}return r}""",
        ),
        (
            "common.mjs",
            "common(paths) uses parts. Return the longest common component prefix of all normalized folders as an absolute path. Return / for empty input or no common names. Case sensitive.",
            """import {parts} from './parts.mjs';
export function common(paths){if(!paths.length)return '/';const p=paths.map(parts);let i=0;while(i<p[0].length&&p.every(v=>v[i]===p[0][i]))i++;return '/'+p[0].slice(0,i).join('/')}""",
        ),
    ],
    (1, [["/a/b", "/a/c"]], "/a"),
    [
        (0, ["/../foo//./a/../z/"], ["foo", "z"]),
        (1, [["/a", "/ab"]], "/"),
        (1, [[]], "/"),
        (1, [["/w/k/../a", "/w/a"]], "/w/a"),
        (1, [["/a/b", "/A/b"]], "/"),
        (1, [["x/y", "x/y/z", "x"]], "/x"),
    ],
    ("v[i]===p[0][i]", "v[i]?.toLowerCase()===p[0][i].toLowerCase()"),
    {
        "parts.mjs": "export function parts(s){return s.split('/')}",
        "common.mjs": "export function common(p){return p[0]}",
    },
)

task(
    "ledger_split",
    "payments",
    "Split cents fairly among integer weights.",
    [
        (
            "quotas.py",
            "quotas(cents,weights) takes nonnegative integer cents and a list of positive integer weights. Return [floor share,remainder numerator] for each exact proportional share. Use integer arithmetic.",
            """def quotas(cents,weights):
    s=sum(weights)
    return [list(divmod(cents*w,s)) for w in weights]""",
        ),
        (
            "settle.py",
            "split(cents,weights) uses quotas. Allocate remaining cents in descending remainder order. Earlier index wins ties. Return final amounts in original order, or [] for no weights.",
            """from quotas import quotas
def split(cents,weights):
    q=quotas(cents,weights)
    a=[n for n,r in q]
    for i in sorted(range(len(a)),key=lambda i:(-q[i][1],i))[:cents-sum(a)]:a[i]+=1
    return a""",
        ),
    ],
    (1, [10, [1, 2]], [3, 7]),
    [
        (0, [5, [2, 1]], [[3, 1], [1, 2]]),
        (1, [5, [1, 1]], [3, 2]),
        (1, [2, [1, 1, 1]], [1, 1, 0]),
        (1, [0, [2]], [0]),
        (1, [7, []], []),
        (1, [13, [6, 3, 1]], [8, 4, 1]),
    ],
    ("-q[i][1],i", "-q[i][1],-i"),
    {
        "quotas.py": "def quotas(cents,weights): return [[cents,0] for w in weights]\n",
        "settle.py": "def split(cents,weights): return [cents]*len(weights)\n",
    },
)

task(
    "sensor",
    "telemetry",
    "Smooth timestamped measurements before emitting alarms.",
    [
        (
            "series.mjs",
            "series(rows) accepts [integer time,integer reading] pairs. Keep the last row at each time. Return pairs in ascending time order.",
            """export function series(rows){return [...new Map(rows)].sort((a,b)=>a[0]-b[0])}""",
        ),
        (
            "spikes.mjs",
            "spikes(rows,span,limit) uses series. Return times where the maximum reading over the trailing window (time-span,time] is strictly greater than limit. span is a positive integer.",
            """import {series} from './series.mjs';
export function spikes(rows,span,limit){let v=series(rows);return v.filter(([t])=>v.some(([s,x])=>s>t-span&&s<=t&&x>limit)).map(([t])=>t)}""",
        ),
    ],
    (1, [[[1, 10], [2, 2]], 3, 6], [1, 2]),
    [
        (0, [[[8, 5], [2, 6], [8, 4]]], [[2, 6], [8, 4]]),
        (1, [[[1, 8], [4, 1]], 3, 5], [1]),
        (1, [[[4, 3], [1, 4]], 5, 4], []),
        (1, [[], 3, 0], []),
        (1, [[[2, 9], [1, 3], [2, 2]], 2, 4], []),
    ],
    ("s>t-span", "s>=t-span"),
)

task(
    "catalog",
    "search",
    "Search multiword product labels using token prefixes.",
    [
        (
            "words.py",
            "words(text) splits ASCII text on non-alphanumeric characters, lowercases and drops empty tokens. Keep repeated tokens.",
            """import re
def words(text):return re.findall('[a-z0-9]+',text.lower())""",
        ),
        (
            "find.py",
            "find(labels,query) uses words on each string. Return original indices where each query word is a prefix of a distinct label word in order. Words may be skipped. An empty query matches nothing.",
            """from words import words
def find(labels,query):
    q=words(query)
    def fits(label):
        it=iter(words(label))
        return all(any(t.startswith(w) for t in it) for w in q)
    return [i for i,label in enumerate(labels) if q and fits(label)]""",
        ),
    ],
    (1, [["blue chair", "blue table", "chair"], "b ch"], [0]),
    [
        (0, ["x_Y_2!!y"], ["x", "y", "2", "y"]),
        (1, [["A a", "a", "alpha apple"], "a A"], [0, 2]),
        (1, [["abc", "bc def"], "bc"], [1]),
        (1, [["A"], "--"], []),
        (1, [["red x box", "box red"], "r b"], [0]),
    ],
    ("t.startswith(w)", "w in t"),
)

task(
    "packing",
    "shipping",
    "Pack shipments into consecutive crates without reordering.",
    [
        (
            "boxes.mjs",
            "boxes(weights,cap) accepts positive integer weights and capacity cap. Fill one crate until adding the next would exceed cap. Return an array of crates, each an array of weights. Overweight items go alone. No empty crates.",
            """export function boxes(weights,cap){const a=[];let n=0;for(const x of weights){if(!a.length||n+x>cap){a.push([]);n=0}a.at(-1).push(x);n+=x}return a}""",
        ),
        (
            "bill.mjs",
            "bill(weights,cap,fee) uses boxes. Charge integer fee for each crate plus one extra fee per overweight crate. Return [crate_count,total_charge].",
            """import {boxes} from './boxes.mjs';
export function bill(w,c,f){let a=boxes(w,c);return [a.length,f*(a.length+a.filter(v=>v[0]>c).length)]}""",
        ),
    ],
    (1, [[1, 2, 4], 5, 3], [2, 6]),
    [
        (0, [[1, 3, 4, 9, 2], 4], [[1, 3], [4], [9], [2]]),
        (1, [[4, 4], 4, 3], [2, 6]),
        (1, [[8, 1], 3, 2], [2, 6]),
        (1, [[], 10, 3], [0, 0]),
        (1, [[2, 1, 1, 1], 4, 5], [2, 10]),
    ],
    ("n+x>cap", "n+x>=cap"),
    {
        "boxes.mjs": "export function boxes(a,c){return [a]}",
        "bill.mjs": "export function bill(a,c,f){return [1,f]}",
    },
)

task(
    "walk",
    "robotics",
    "Trace a robot across a rectangular toroidal board.",
    [
        (
            "motion.py",
            "move(pos,step,w,h) returns new [x,y] after one N,E,S,W step on a board of positive integer width and height. N subtracts one from y. Both coordinates wrap around at edges.",
            """def move(pos,step,w,h):
    dx,dy={'N':(0,-1),'S':(0,1),'W':(-1,0),'E':(1,0)}[step]
    return [(pos[0]+dx)%w,(pos[1]+dy)%h]""",
        ),
        (
            "tour.py",
            "tour(pos,steps,w,h) uses move for each character in a string of directions. Return [final_position,distinct_cell_count,first_revisit_step]. Include the start. Steps are numbered from 1. Use None for no revisit. Continue after a revisit.",
            """from motion import move
def tour(pos,steps,w,h):
    seen={tuple(pos)}
    first=None
    for i,d in enumerate(steps,1):
        pos=move(pos,d,w,h)
        if tuple(pos) in seen and first is None:first=i
        seen.add(tuple(pos))
    return [pos,len(seen),first]""",
        ),
    ],
    (1, [[0, 0], "ES", 3, 2], [[1, 1], 3, None]),
    [
        (0, [[0, 0], "N", 4, 3], [0, 2]),
        (1, [[0, 0], "WEWE", 3, 2], [[0, 0], 2, 2]),
        (1, [[0, 0], "EEE", 1, 3], [[0, 0], 1, 1]),
        (1, [[2, 1], "", 4, 2], [[2, 1], 1, None]),
        (1, [[1, 1], "NNW", 3, 2], [[0, 1], 3, 2]),
    ],
    ("and first is None", ""),
    {
        "motion.py": "def move(pos,step,w,h): return pos\n",
        "tour.py": "def tour(pos,steps,w,h): return [pos,1,None]\n",
    },
)

task(
    "deduction",
    "benefits",
    "Account for a monthly allowance across invoices.",
    [
        (
            "charge.mjs",
            "charge(amount,left) consumes as much remaining allowance left as possible. Return [billable amount,remaining allowance]. All amounts are nonnegative integers.",
            """export function charge(amount,left){return [Math.max(0,amount-left),Math.max(0,left-amount)]}""",
        ),
        (
            "cycle.mjs",
            "cycle(rows,budget) uses charge on chronological [month,amount] rows. Each integer month starts with budget, unused allowance expires. Return [month,billed total] per month in input order. Include zero totals.",
            """import {charge} from './charge.mjs';
export function cycle(rows,budget){let left=0,a=[];for(let [m,x] of rows){if(a.at(-1)?.[0]!==m){left=budget;a.push([m,0])}let [b,l]=charge(x,left);left=l;a.at(-1)[1]+=b}return a}""",
        ),
    ],
    (1, [[[1, 4], [1, 6]], 7], [[1, 3]]),
    [
        (0, [7, 7], [0, 0]),
        (1, [[[1, 1], [3, 7]], 4], [[1, 0], [3, 3]]),
        (1, [[[0, 0], [0, 4], [1, 9]], 0], [[0, 4], [1, 9]]),
        (1, [[], 5], []),
        (1, [[[1, 7], [1, 1], [2, 1]], 7], [[1, 1], [2, 0]]),
    ],
    ("left=budget", "left+=budget"),
)

task(
    "islands",
    "mapping",
    "Measure contiguous land masses in a binary map.",
    [
        (
            "adjacent.py",
            "neighbors(grid,r,c) takes a rectangular list of strings of 0 and 1 and a valid coordinate. Return orthogonally adjacent land coordinates [row,column] in row-major order. No wrapping.",
            """def neighbors(grid,r,c):
    return [[y,x] for y,x in [(r-1,c),(r,c-1),(r,c+1),(r+1,c)] if 0<=y<len(grid) and 0<=x<len(grid[y]) and grid[y][x]=='1']""",
        ),
        (
            "terrain.py",
            "areas(grid) uses neighbors. Return all land component sizes in descending order, including repeated sizes. Empty grid is allowed.",
            """from adjacent import neighbors
def areas(grid):
    todo={(i,j) for i,row in enumerate(grid) for j,v in enumerate(row) if v=='1'}
    sizes=[]
    while todo:
        work=[todo.pop()]
        n=0
        while work:
            n+=1
            for cell in neighbors(grid,*work.pop()):
                t=tuple(cell)
                if t in todo:todo.remove(t);work.append(t)
        sizes.append(n)
    return sorted(sizes,reverse=True)""",
        ),
    ],
    (1, [["110", "000", "001"]], [2, 1]),
    [
        (0, [["111", "111", "101"], 1, 1], [[0, 1], [1, 0], [1, 2]]),
        (1, [["10", "01"]], [1, 1]),
        (1, [[]], []),
        (1, [["000"]], []),
        (1, [["10101"]], [1, 1, 1]),
        (1, [["111", "101", "111"]], [8]),
    ],
    ("sorted(sizes,", "sorted(set(sizes),"),
)

task(
    "quotes",
    "text",
    "Decode one line of delimited fields with escapes.",
    [
        (
            "decode.mjs",
            "decode(text) splits on unescaped |. Backslash escapes the next character literally. Keep a trailing unpaired backslash as data. Keep empty fields, even at both ends.",
            r"""export function decode(text){let a=[''];for(let i=0;i<text.length;i++){let c=text[i];if(c==='|')a.push('');else{if(c==='\\'&&i+1<text.length)c=text[++i];a[a.length-1]+=c}}return a}""",
        ),
        (
            "pick.mjs",
            "pick(text,indices) uses decode. Return fields for integer indices in requested order. Negative indices count from the end. Return null for each missing field.",
            """import {decode} from './decode.mjs';
export function pick(text,indices){let v=decode(text);return indices.map(i=>v.at(i)??null)}""",
        ),
    ],
    (1, ["a|bc|d", [1, 0]], ["bc", "a"]),
    [
        (0, ["a\\|b||c\\"], ["a|b", "", "c\\"]),
        (0, ["|"], ["", ""]),
        (1, ["|b|", [-1, -2, -3, -4, 3]], ["", "b", "", None, None]),
        (1, ["", [0]], [""]),
        (1, ["a\\\\|b", [1, 0]], ["b", "a\\"]),
    ],
    ("??null", "||null"),
    {
        "decode.mjs": "export function decode(s){return s.split('|')}",
        "pick.mjs": "export function pick(s,i){return []}",
    },
)

task(
    "bundler",
    "build tools",
    "Group build steps into dependency waves.",
    [
        (
            "deps.py",
            "deps(edges) takes [task,prerequisite] pairs of strings. Return a dict mapping every mentioned task including prerequisite-only names to its sorted distinct direct prerequisites.",
            """def deps(edges):
    d={}
    for t,p in edges:
        d.setdefault(t,set()).add(p)
        d.setdefault(p,set())
    return {k:sorted(v) for k,v in d.items()}""",
        ),
        (
            "waves.py",
            "waves(edges) uses deps. Return a list of parallel waves. Each wave is the sorted list of all remaining tasks whose prerequisites were completed in earlier waves. Return None on any cycle, including self dependency.",
            """from deps import deps
def waves(edges):
    left=deps(edges)
    a=[]
    while left:
        ready=sorted(k for k,v in left.items() if not set(v).intersection(left))
        if not ready:return None
        a.append(ready)
        for k in ready:del left[k]
    return a""",
        ),
    ],
    (1, [[["b", "a"]]], [["a"], ["b"]]),
    [
        (0, [[["t", "x"], ["t", "x"], ["t", "a"]]], {"a": [], "x": [], "t": ["a", "x"]}),
        (1, [[["z", "x"], ["x", "y"], ["y", "x"], ["b", "a"]]], None),
        (1, [[["t", "t"]]], None),
        (1, [[]], []),
        (1, [[["d", "b"], ["d", "c"], ["c", "a"], ["b", "a"]]], [["a"], ["b", "c"], ["d"]]),
    ],
    ("if not ready:return None", "if not ready:return a"),
    {
        "deps.py": "def deps(edges): return dict(edges)\n",
        "waves.py": "def waves(edges): return [sorted(dict(edges))]\n",
    },
)

task(
    "timeline",
    "audio",
    "Map elapsed time into a looping playlist.",
    [
        (
            "tracks.mjs",
            "tracks(items) takes [name,integer duration] pairs. Ignore nonpositive durations. Return [name,start,end] triples in original order with consecutive times starting at zero.",
            """export function tracks(items){let t=0;return items.filter(x=>x[1]>0).map(([s,d])=>[s,t,t+=d])}""",
        ),
        (
            "player.mjs",
            "locate(items,time) uses tracks. For any signed integer time wrap around total duration and return [track name,offset within track]. End is exclusive. Return null if no playable tracks.",
            """import {tracks} from './tracks.mjs';
export function locate(items,time){let a=tracks(items);if(!a.length)return null;let t=a.at(-1)[2],u=(time%t+t)%t;for(let [s,l,h] of a)if(u<h)return [s,u-l]}""",
        ),
    ],
    (1, [[["a", 2], ["b", 3]], 1], ["a", 1]),
    [
        (0, [[["c", -1], ["d", 3], ["a", 1]]], [["d", 0, 3], ["a", 3, 4]]),
        (1, [[["s", 2], ["t", 3]], 2], ["t", 0]),
        (1, [[["a", 2], ["a", 3]], -6], ["a", 2]),
        (1, [[["x", 0]], 2], None),
        (1, [[["a", 3]], 6], ["a", 0]),
    ],
    ("u<h", "u<=h"),
)

task(
    "resample",
    "forecasting",
    "Interpolate missing integer timestamp observations.",
    [
        (
            "knots.py",
            "knots(points) takes [time,value] integer pairs. For repeated times keep the highest value. Return time-sorted unique points.",
            """def knots(points):
    m={}
    for t,x in points:m[t]=max(x,m.get(t,x))
    return [[t,m[t]] for t in sorted(m)]""",
        ),
        (
            "line.py",
            "sample(points,times) uses knots. For each requested integer time return an exact value if present or the floor of the linear interpolation between adjacent knots. No extrapolation. Use None outside. Preserve query order.",
            """from knots import knots
def sample(points,times):
    p=knots(points)
    d=dict(p)
    def at(t):
        if t in d:return d[t]
        for (a,x),(b,y) in zip(p,p[1:]):
            if a<t<b:return (x*(b-t)+y*(t-a))//(b-a)
    return [at(t) for t in times]""",
        ),
    ],
    (1, [[[0, 2], [2, 8]], [1, 2]], [5, 8]),
    [
        (0, [[[3, 9], [2, 3], [3, 4]]], [[2, 3], [3, 9]]),
        (1, [[[2, -1], [0, -2]], [-1, 0, 1, 2, 3]], [None, -2, -2, -1, None]),
        (1, [[[4, 8], [4, 1]], [4, 2, 4]], [8, None, 8]),
        (1, [[], [1]], [None]),
        (1, [[[0, 1], [3, 9], [7, 3]], [5, 1, 3]], [6, 3, 9]),
    ],
    ("max(x,m.get(t,x))", "x"),
)

task(
    "revision",
    "collaboration",
    "Resolve client changes to a shared notes collection.",
    [
        (
            "winner.mjs",
            "winner(rows) takes [id,revision,author,text] rows. IDs, authors and text are ASCII strings. For each id select largest integer revision, then lexicographically smallest author, then last row for a complete tie. Return winning rows sorted by id.",
            """export function winner(rows){let m=new Map;for(let r of rows){let p=m.get(r[0]);if(!p||r[1]>p[1]||r[1]===p[1]&&r[2]<=p[2])m.set(r[0],r)}return [...m.keys()].sort().map(k=>m.get(k))}""",
        ),
        (
            "notes.mjs",
            "notes(rows) uses winner. Return [id,text] pairs from the winning rows in that order. Empty text deletes the note.",
            """import {winner} from './winner.mjs';
export function notes(rows){return winner(rows).filter(r=>r[3]).map(r=>[r[0],r[3]])}""",
        ),
    ],
    (1, [[["q", 1, "k", "x"], ["q", 2, "m", "y"]]], [["q", "y"]]),
    [
        (0, [[["v", 1, "b", "x"], ["v", 1, "a", "y"]]], [["v", 1, "a", "y"]]),
        (1, [[["k", 1, "j", "x"], ["k", 1, "j", ""]]], []),
        (
            1,
            [[["z", 2, "f", "old"], ["A", 1, "r", "a"], ["z", 1, "g", ""]]],
            [["A", "a"], ["z", "old"]],
        ),
        (1, [[]], []),
    ],
    ("r[2]<=p[2]", "r[2]<p[2]"),
    {
        "winner.mjs": "export function winner(a){return a}",
        "notes.mjs": "export function notes(a){return a.map(r=>[r[0],r[3]])}",
    },
)

task(
    "lexicon",
    "localization",
    "Segment a word into a minimum number of dictionary tokens.",
    [
        (
            "starts.py",
            "starts(text,words,i) returns sorted distinct nonempty words matching at index i of text. ASCII strings. Case sensitive.",
            """def starts(text,words,i):return sorted({w for w in words if w and text.startswith(w,i)})""",
        ),
        (
            "splitter.py",
            "pieces(text,words) uses starts to split all of text. Return the shortest list of matching words. Prefer lexicographically smallest list on ties. Return None when impossible and [] for empty text. Words reusable. Text length up to 80.",
            """from starts import starts
def pieces(text,words):
    d={len(text):[]}
    for i in range(len(text)-1,-1,-1):
        opts=[[w]+d[i+len(w)] for w in starts(text,words,i) if i+len(w) in d]
        if opts:d[i]=min(opts,key=lambda v:(len(v),v))
    return d.get(0)""",
        ),
    ],
    (1, ["ab", ["a", "b", "ab"]], ["ab"]),
    [
        (0, ["xabb", ["ab", "a", "ab", "A", ""], 1], ["a", "ab"]),
        (1, ["aaa", ["a", "aa"]], ["a", "aa"]),
        (1, ["abc", ["ab", "a", "bc"]], ["a", "bc"]),
        (1, ["x", [""]], None),
        (1, ["", []], []),
        (1, ["aaaa", ["a", "aa"]], ["aa", "aa"]),
    ],
    ("len(v),v", "len(v),-len(v[0])"),
    {
        "starts.py": "def starts(text,words,i): return list(words)\n",
        "splitter.py": "def pieces(text,words): return list(text)\n",
    },
)

task(
    "streams",
    "networking",
    "Process numbered messages received out of order.",
    [
        (
            "buffer.mjs",
            "buffer(packets,start) takes [integer sequence,string data] pairs. Discard sequence numbers below start. Keep the first packet per sequence number. Return pairs sorted numerically.",
            """export function buffer(packets,start){let m=new Map;for(let [s,d] of packets)if(s>=start&&!m.has(s))m.set(s,d);return [...m].sort((a,b)=>a[0]-b[0])}""",
        ),
        (
            "drain.mjs",
            "drain(packets,start) uses buffer. Consume the contiguous prefix beginning at start. Return [next expected sequence,concatenated data,remaining sorted pairs].",
            """import {buffer} from './buffer.mjs';
export function drain(packets,start){let a=buffer(packets,start),i=0,s='';while(i<a.length&&a[i][0]===start+i){s+=a[i][1];i++}return [start+i,s,a.slice(i)]}""",
        ),
    ],
    (1, [[[2, "b"], [1, "a"]], 1], [3, "ab", []]),
    [
        (0, [[[10, "a"], [3, "b"], [3, "c"], [1, "d"]], 3], [[3, "b"], [10, "a"]]),
        (1, [[[1, ""], [1, "x"], [3, "a"]], 1], [2, "", [[3, "a"]]]),
        (1, [[], 5], [5, "", []]),
        (1, [[[8, "a"], [3, "z"]], 5], [5, "", [[8, "a"]]]),
        (1, [[[0, "a"], [2, "b"], [1, "c"]], 0], [3, "acb", []]),
    ],
    ("&&!m.has(s)", ""),
)

if __name__ == "__main__":
    decisions.main(TASKS, CONTROLS)
