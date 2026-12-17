"""Private interaction benchmark. Each implementation gets only its project files."""

from functools import partial
import decisions
from project_cases import project

TASKS = {}
CONTROLS = {}
task = partial(project, TASKS, CONTROLS)
# First four tasks per section test documented relationships. The other six use ordinary descriptions.
task(
    "silo",
    "state",
    "Simulate a storage hopper with an overflow limit.",
    [
        (
            "hopper.py",
            "adjust(stock,change) adds signed integer change to stock, clamping to 0 through 12 inclusive.",
            """def adjust(stock,change):return min(12,max(0,stock+change))""",
        ),
        (
            "line.py",
            "feed(stock,changes) applies adjust(stock,change) to each change in changes in order. Return the final state.",
            """from hopper import adjust
def feed(stock,changes):
    for change in changes:stock=adjust(stock,change)
    return stock""",
        ),
    ],
    [(0, [9, 6], 12), (0, [12, -3], 9), (1, [1, [2]], 3)],
    [
        (0, [2, -5], 0),
        (1, [9, [6, -3]], 9),
        (1, [3, [-7, 2]], 2),
        (1, [6, []], 6),
        (1, [0, [5, 8, 0, -4]], 8),
    ],
    ("for change in changes:", "for change in changes[:1]:"),
    {
        "hopper.py": "def adjust(stock,change):return stock+change\n",
        "line.py": "def feed(stock,changes):return stock+sum(changes)\n",
    },
)

task(
    "backtrack",
    "state",
    "Handle interactive path edits on a virtual directory.",
    [
        (
            "nav.mjs",
            "nav(path,part) takes an array of names and one nonempty segment. '..' removes the last name if any, '.' has no effect, otherwise append the segment.",
            """export function nav(path,part){return part==='..'?path.slice(0,-1):part==='.'?[...path]:[...path,part]}""",
        ),
        (
            "journey.mjs",
            "travel(path,parts) applies nav(path,part) to each part in parts in order. Return the final state.",
            """import {nav} from './nav.mjs'
export function travel(path,parts){return parts.reduce((p,v)=>nav(p,v),path)}""",
        ),
    ],
    [(0, [["a"], "b"], ["a", "b"]), (0, [["a", "b"], ".."], ["a"]), (1, [[], ["c"]], ["c"])],
    [
        (0, [[], ".."], []),
        (1, [["a"], ["b", ".."]], ["a"]),
        (1, [["a"], ["..", "x", ".", "y"]], ["x", "y"]),
        (1, [["k"], []], ["k"]),
    ],
    ("nav(p,v)", "nav(path,v)"),
)

task(
    "airlock",
    "state",
    "Compute the mode of a two-door airlock.",
    [
        (
            "door.py",
            "transition(mode,event) returns the next mode. Modes are sealed, inner and outer. From sealed an inner or outer event opens that side. A close event always seals. All other events leave mode unchanged.",
            """def transition(mode,event):
    if event=='close':return 'sealed'
    return event if mode=='sealed' and event in ('inner','outer') else mode""",
        ),
        (
            "access.py",
            "simulate(mode,events) applies transition(mode,event) to each event in events in order. Return the final state.",
            """from door import transition
def simulate(mode,events):
    for event in events:mode=transition(mode,event)
    return mode""",
        ),
    ],
    [
        (0, ["inner", "close"], "sealed"),
        (0, ["sealed", "outer"], "outer"),
        (1, ["sealed", ["inner"]], "inner"),
    ],
    [
        (0, ["outer", "inner"], "outer"),
        (1, ["inner", ["close", "outer"]], "outer"),
        (1, ["sealed", ["outer", "x", "inner"]], "outer"),
        (1, ["inner", []], "inner"),
    ],
    ("for event in events:", "for event in reversed(events):"),
)

task(
    "ribbon",
    "state",
    "Implement a text editor with an end cursor.",
    [
        (
            "key.mjs",
            "press(text,key) interprets BS as deleting one trailing character if any, CLEAR as reset to empty, and any other ASCII string as literal append.",
            """export function press(text,key){return key==='BS'?text.slice(0,-1):key==='CLEAR'?'':text+key}""",
        ),
        (
            "edit.mjs",
            "typeKeys(text,keys) applies press(text,key) to each key in keys in order. Return the final state.",
            """import {press} from './key.mjs'
export function typeKeys(text,keys){let s=text;for(let k of keys)s=press(s,k);return s}""",
        ),
    ],
    [(0, ["Go", "CLEAR"], ""), (0, ["", "Hi"], "Hi"), (1, ["h", ["i"]], "hi")],
    [
        (0, ["", "BS"], ""),
        (1, ["Go", ["CLEAR", "Hi"]], "Hi"),
        (1, ["a", ["b", "BS", "c"]], "ac"),
        (1, ["x", []], "x"),
    ],
    ("press(s,k)", "press(text,k)"),
    {
        "key.mjs": "export function press(t,k){return t+k}\n",
        "edit.mjs": "export function typeKeys(t,k){return t+k.join('')}\n",
    },
)

task(
    "throttle",
    "state",
    "Throttle repeat notifications independently per channel.",
    [
        (
            "permit.py",
            "ready(last,t,wait) returns True if no previous accepted time (last is None) or t is at least wait seconds after last. Integer times, positive wait.",
            """def ready(last,t,wait):return last is None or t-last>=wait""",
        ),
        (
            "notify.py",
            "send(rows,wait) uses ready. For chronological [time,channel] rows return indices of accepted alerts, zero based. Each string channel has independent state. Rejected events do not extend the wait.",
            """from permit import ready
def send(rows,wait):
    times={}
    out=[]
    for i,(t,key) in enumerate(rows):
        if ready(times.get(key),t,wait):out.append(i)
        if i in out:times[key]=t
    return out""",
        ),
    ],
    (1, [[[0, "a"], [1, "a"], [5, "b"]], 3], [0, 2]),
    [
        (0, [0, 2, 2], True),
        (0, [None, 0, 4], True),
        (1, [[[0, "a"], [2, "a"], [3, "a"]], 3], [0, 2]),
        (1, [[[1, "b"], [1, "a"], [2, "b"], [3, "a"]], 2], [0, 1, 3]),
        (1, [[], 2], []),
    ],
    ("if i in out:times", "times"),
    {
        "permit.py": "def ready(last,t,wait):return last is None or t>last\n",
        "notify.py": "def send(rows,wait):return list(range(len(rows)))\n",
    },
)

task(
    "powerbank",
    "state",
    "Track a battery through loss and recharge cycles.",
    [
        (
            "level.mjs",
            "level(p,d,cap) takes integer charge p in [0,cap] and signed integer delta d. Return [new charge,lost overflow,unserved demand], clipping charge to [0,cap]. cap is positive.",
            """export function level(p,d,cap){let x=p+d;return [Math.max(0,Math.min(cap,x)),Math.max(0,x-cap),Math.max(0,-x)]}""",
        ),
        (
            "trace.mjs",
            "trace(p,deltas,cap) uses level in order. Return [final charge,total lost overflow,total unserved demand]. Start at p. Count losses at each step.",
            """import {level} from './level.mjs'
export function trace(p,deltas,cap){let a=0,b=0;for(let d of deltas){let [v,l,u]=level(p,d,cap);p=v;a+=l;b+=u}return [p,a,b]}""",
        ),
    ],
    (1, [2, [4, -3], 5], [2, 1, 0]),
    [
        (0, [2, -4, 3], [0, 0, 2]),
        (1, [1, [-4, 2, -3], 4], [0, 0, 4]),
        (1, [0, [6, 6, -2], 5], [3, 7, 0]),
        (1, [4, [], 4], [4, 0, 0]),
    ],
    ("b+=u", "b=u"),
)

task(
    "undoqueue",
    "state",
    "Support undo and redo for a list of saved strings.",
    [
        (
            "history.py",
            "apply(state,action) takes [past,future] lists, each with its top at the end. UNDO moves the last past item to future. REDO moves the last future item to past. Ignore unavailable moves. Any other string appends to past and clears future. Return the new state.",
            """def apply(state,action):
    p,f=state
    if action=='UNDO':return [p[:-1],f+p[-1:]]
    if action=='REDO':return [p+f[-1:],f[:-1]]
    return [p+[action],[]]""",
        ),
        (
            "journal.py",
            "journal(actions) uses apply. Starting with empty lists, return the top past value after every action, using None when past is empty.",
            """from history import apply
def journal(actions):
    s=[[],[]];out=[]
    for a in actions:
        s=apply(s,a)
        out.append(s[0][-1] if s[0] else None)
    return out""",
        ),
    ],
    (1, [["a", "b", "UNDO", "REDO"]], ["a", "b", "a", "b"]),
    [
        (0, [[["c"], ["z"]], "x"], [["c", "x"], []]),
        (1, [["a", "UNDO", "b", "REDO"]], ["a", None, "b", "b"]),
        (1, [["UNDO", "REDO"]], [None, None]),
        (1, [[]], []),
    ],
    ("p+[action],[]", "p+[action],f"),
)

task(
    "devicecounts",
    "state",
    "Maintain per-device counters across restarts.",
    [
        (
            "gap.mjs",
            "gap(prev,next) returns the increase between two nonnegative integer counter readings. A decrease indicates reset to zero before the new reading. First reading (prev null) contributes zero.",
            """export function gap(prev,next){return prev===null?0:next<prev?next:next-prev}""",
        ),
        (
            "totals.mjs",
            "totals(rows) uses gap. For chronological [device,reading] rows, return [device,cumulative increase] rows in order of first appearance. Device is a string.",
            """import {gap} from './gap.mjs'
export function totals(rows){let totals=new Map,old=new Map;for(let [d,v] of rows){totals.set(d,(totals.get(d)||0)+gap(old.get(d)??null,v));old.set(d,v)}return [...totals]}""",
        ),
    ],
    (1, [[["s", 2], ["s", 5], ["t", 4]]], [["s", 3], ["t", 0]]),
    [
        (0, [4, 1], 1),
        (0, [4, 4], 0),
        (1, [[["a", 0], ["b", 5], ["a", 3], ["b", 2]]], [["a", 3], ["b", 2]]),
        (1, [[["a", 4], ["a", 2], ["a", 8]]], [["a", 8]]),
        (1, [[]], []),
    ],
    ("??null", "||null"),
    {
        "gap.mjs": "export function gap(a,b){return b-a}\n",
        "totals.mjs": "export function totals(rows){return [...new Map(rows)]}\n",
    },
)

task(
    "cascade",
    "state",
    "Collapse consecutive equal tiles after each insertion.",
    [
        (
            "tileset.py",
            "push(stack,tile) appends one positive integer. While the last two values match, replace those two with their sum. Return the resulting stack.",
            """def push(stack,tile):
    s=stack+[tile]
    while len(s)>1 and s[-1]==s[-2]:s[-2:]=[s[-1]*2]
    return s""",
        ),
        (
            "game.py",
            "play(tiles) uses push. Starting empty, return [final stack,number of individual merges] after inserting tiles left to right.",
            """from tileset import push
def play(tiles):
    a=[]
    for t in tiles:a=push(a,t)
    return [a,len(tiles)-len(a)]""",
        ),
    ],
    (1, [[1, 1, 3]], [[2, 3], 1]),
    [
        (0, [[4, 2, 1], 1], [8]),
        (1, [[2, 1, 1]], [[4], 2]),
        (1, [[1, 1, 1, 1]], [[4], 3]),
        (1, [[]], [[], 0]),
    ],
    ("while len(s)", "if len(s)"),
    {
        "tileset.py": "def push(stack,tile):return stack+[tile]\n",
        "game.py": "def play(tiles):return [tiles,0]\n",
    },
)

task(
    "latches",
    "state",
    "Detect changes in a latched alarm.",
    [
        (
            "switcher.mjs",
            "switchOn(current,v,low,high) returns boolean state. At or above high turn on. At or below low turn off. Between thresholds retain current. A null reading also preserves current. All non-null measurements are integers. low < high.",
            """export function switchOn(current,v,low,high){return v===null?current:v>=high?true:v<=low?false:current}""",
        ),
        (
            "edges.mjs",
            "edges(values,low,high) uses switchOn, initially off. Return zero-based indices where the state changed.",
            """import {switchOn} from './switcher.mjs'
export function edges(values,low,high){let s=false,a=[];values.forEach((v,i)=>{let t=switchOn(s,v,low,high);if(t!==s)a.push(i);s=t});return a}""",
        ),
    ],
    (1, [[2, 9, 7, 0], 3, 8], [1, 3]),
    [
        (0, [True, None, 2, 6], True),
        (1, [[6, None, 4, 2], 2, 6], [0, 3]),
        (1, [[None, None], 1, 2], []),
        (1, [[9, 8, 1, 9], 1, 8], [0, 2, 3]),
    ],
    ("v===null?current", "v===null?false"),
)


task(
    "dock",
    "choice",
    "Select an eligible dock from a list of freight offers.",
    [
        (
            "offers.mjs",
            "eligible(offers,load) accepts [dock,capacity,fee] rows. Return [dock,fee] pairs for capacity at least load preserving order. Dock ids are strings and numbers are positive integers.",
            """export function eligible(offers,load){return offers.filter(r=>r[1]>=load).map(([d,c,f])=>[d,f])}""",
        ),
        (
            "dock.mjs",
            "book(rows) takes [dock,fee] pairs. Return the dock of the first row with the lowest fee.",
            """export function book(rows){return rows.reduce((a,b)=>a[1]<=b[1]?a:b)[0]}""",
        ),
    ],
    [(0, [[["X", 1, 7], ["Y", 3, 2]], 2], [["Y", 2]]), (1, [[["y", 3], ["x", 1]]], "x")],
    [
        (0, [[["Z", 2, 1], ["Y", 1, 2]], 2], [["Z", 1]]),
        (1, [[["y", 1], ["x", 1]]], "y"),
        (1, [[["a", 7], ["b", 2], ["c", 2]]], "b"),
        (1, [[["b", 2]]], "b"),
    ],
    ("a[1]<=b[1]", "a[1]<b[1]"),
)

task(
    "forecast",
    "choice",
    "Summarize the best weather observation for a balloon launch.",
    [
        (
            "samples.py",
            "valid(rows) takes [station,confidence,wind] triples with integer confidence and wind. Keep rows where 0 <= confidence <= 100 and wind is nonnegative. Preserve order.",
            """def valid(rows):return [r for r in rows if 0<=r[1]<=100 and r[2]>=0]""",
        ),
        (
            "forecast.py",
            "recommend(measures) accepts [station,confidence,wind] triples. Return the last row with the highest confidence.",
            """def recommend(measures):return max(reversed(measures),key=lambda r:r[1])""",
        ),
    ],
    [
        (0, [[["K", 104, 3], ["W", 90, 1]]], [["W", 90, 1]]),
        (1, [[["K", 20, 5], ["W", 10, 8]]], ["K", 20, 5]),
    ],
    [
        (0, [[["u", 100, 0], ["t", -1, 2], ["x", 50, -1]]], [["u", 100, 0]]),
        (1, [[["a", 10, 6], ["b", 10, 1]]], ["b", 10, 1]),
        (1, [[["c", 1, 3]]], ["c", 1, 3]),
    ],
    ("reversed(measures)", "measures"),
    {
        "samples.py": "def valid(rows):return list(rows)\n",
        "forecast.py": "def recommend(measures):return measures[-1]\n",
    },
)

task(
    "claims",
    "choice",
    "Choose a queue by its highest score after aggregating work.",
    [
        (
            "weights.mjs",
            "weights(rows) takes [queue,points] with string queue and signed integer points. Return [queue,total] pairs in order of first appearance.",
            """export function weights(rows){let m=new Map;for(let [q,p] of rows)m.set(q,(m.get(q)||0)+p);return [...m]}""",
        ),
        (
            "assign.mjs",
            "assign(rows) accepts [queue,total] pairs. Return the queue of the last pair with the largest total.",
            """export function assign(rows){let q=rows[0];for(let r of rows)if(r[1]>=q[1])q=r;return q[0]}""",
        ),
    ],
    [(0, [[["A", 4], ["A", 2]]], [["A", 6]]), (1, [[["Q", 1], ["M", 8]]], "M")],
    [
        (0, [[["T", 1], ["A", 4], ["T", -1]]], [["T", 0], ["A", 4]]),
        (1, [[["q", -2], ["b", -2]]], "b"),
        (1, [[["q", 9], ["m", 2], ["d", 9]]], "d"),
    ],
    ("r[1]>=q", "r[1]>q"),
    {
        "weights.mjs": "export function weights(r){return r}\n",
        "assign.mjs": "export function assign(r){return r[0][0]}\n",
    },
)

task(
    "runners",
    "choice",
    "Select the fastest valid result at a race.",
    [
        (
            "timesheet.py",
            "finish(entries) takes [runner,start,end] integer triples. Ignore end before start. Return [end minus start,runner] pairs in original order.",
            """def finish(entries):return [[b-a,r]for r,a,b in entries if b>=a]""",
        ),
        (
            "podium.py",
            "fastest(rows) takes [elapsed,runner] pairs. Return the first pair with the smallest elapsed.",
            """def fastest(rows):return min(rows,key=lambda r:r[0])""",
        ),
    ],
    [(0, [[[1, 1, 3], [2, 7, 4]]], [[2, 1]]), (1, [[[9, 2], [5, 1]]], [5, 1])],
    [
        (0, [[[9, 3, 3], [2, 5, 7]]], [[0, 9], [2, 2]]),
        (1, [[[4, 9], [4, 1]]], [4, 9]),
        (1, [[[8, 1], [5, 4], [5, 3]]], [5, 4]),
    ],
    ("key=lambda r:r[0]", "key=lambda r:(r[0],r[1])"),
)

task(
    "cinema",
    "choice",
    "Match adjacent seats in a theater.",
    [
        (
            "blocks.mjs",
            "blocks(row,k) returns every start index of k consecutive free seats, including overlaps. The seat string has . for free and # for occupied. k is positive.",
            """export function blocks(row,k){let a=[];for(let i=0;i+k<=row.length;i++)if(!row.slice(i,i+k).includes('#'))a.push(i);return a}""",
        ),
        (
            "reserve.mjs",
            "reserve(row,k) uses blocks. Return the start index of a free block of k seats with midpoint nearest the midpoint of the row. Prefer lower start on ties. Return null if none fit.",
            """import {blocks} from './blocks.mjs'
export function reserve(row,k){let a=blocks(row,k),d=i=>Math.abs(2*i+k-row.length);return a.sort((x,y)=>d(x)-d(y)||x-y)[0]??null}""",
        ),
    ],
    (1, ["#....#", 2], 2),
    [
        (0, ["....", 2], [0, 1, 2]),
        (1, ["..#..", 2], 0),
        (1, ["....", 1], 1),
        (1, ["##", 1], None),
        (1, ["...", 4], None),
    ],
    ("||x-y", "||y-x"),
    {
        "blocks.mjs": "export function blocks(row,k){return [row.indexOf('.'.repeat(k))]}\n",
        "reserve.mjs": "export function reserve(row,k){return row.indexOf('.'.repeat(k))}\n",
    },
)

task(
    "sessionslot",
    "choice",
    "Select the most valuable non-overlapping talks for one stage.",
    [
        (
            "schedule.py",
            "fits(a,b) takes two [start,end,value] triples, each end after start. Return True when they do not overlap. Touching endpoints allowed.",
            """def fits(a,b):return a[1]<=b[0] or b[1]<=a[0]""",
        ),
        (
            "stage.py",
            "stage(talks) uses fits. Return highest possible total value of mutually compatible talks, optionally none. Integer values may be negative. At most 15 unsorted talks.",
            """from schedule import fits
def stage(talks):
    if not talks:return 0
    a,*rest=talks
    return max(stage(rest),a[2]+stage([b for b in rest if fits(a,b)]))""",
        ),
    ],
    (1, [[[1, 5, 8], [2, 4, 3], [6, 7, 5]]], 13),
    [
        (0, [[1, 3, 5], [3, 9, 1]], True),
        (1, [[[0, 6, 9], [0, 3, 5], [3, 6, 5]]], 10),
        (1, [[[4, 9, 6], [1, 4, 4], [7, 11, 3]]], 10),
        (1, [[[0, 1, -1]]], 0),
        (1, [[]], 0),
    ],
    ("a[1]<=b", "a[1]<b"),
)

task(
    "translations",
    "choice",
    "Resolve language preferences against installed voice packs.",
    [
        (
            "tags.mjs",
            "tags(tag) lowercases a nonempty ASCII locale string split by single hyphens. Return successively less specific tags by dropping the rightmost part until one part remains, including the full tag first.",
            """export function tags(tag){let a=tag.toLowerCase().split('-'),out=[];while(a.length){out.push(a.join('-'));a.pop()}return out}""",
        ),
        (
            "match.mjs",
            "match(wanted,available) uses tags. For each preference in order try each fallback in order before moving to the next preference. Match available strings case-insensitively and return first matching available string in its original spelling. Return null if none.",
            """import {tags} from './tags.mjs'
export function match(wanted,available){for(let t of wanted)for(let k of tags(t)){let hit=available.find(s=>s.toLowerCase()===k);if(hit)return hit}return null}""",
        ),
    ],
    (1, [["en-GB", "fr"], ["en", "es"]], "en"),
    [
        (0, ["ZH-Hant-Tw"], ["zh-hant-tw", "zh-hant", "zh"]),
        (1, [["ES-mx", "de"], ["DE", "es"]], "es"),
        (1, [["en"], ["EN", "En"]], "EN"),
        (1, [[], ["uk"]], None),
        (1, [["fr"], ["fr-CA"]], None),
    ],
    ("available.find(", "available.findLast("),
)

task(
    "panels",
    "choice",
    "Cut stock panels into sizes to maximize resale value.",
    [
        (
            "prices.py",
            "prices(offers) takes [size,value] integer pairs. Ignore nonpositive sizes. Return [size,highest value] per distinct size sorted by size.",
            """def prices(offers):
    d={}
    for n,p in offers:
        if n>0:d[n]=max(d.get(n,p),p)
    return [[k,d[k]] for k in sorted(d)]""",
        ),
        (
            "cut.py",
            "profit(offers,length) uses prices. Choose any number of pieces of any offered sizes with total size at most length. Reuse sizes and allow scrap. Return maximum total value. Integer length 0 through 200.",
            """from prices import prices
def profit(offers,length):
    p=prices(offers)
    dp=[0]
    for x in range(1,length+1):dp.append(max([0]+[v+dp[x-n]for n,v in p if n<=x]))
    return dp[-1]""",
        ),
    ],
    (1, [[[2, 3], [3, 5]], 6], 10),
    [
        (0, [[[2, 1], [1, 9], [1, 2], [0, 4]]], [[1, 9], [2, 1]]),
        (1, [[[3, 4], [3, 1], [5, 6]], 6], 8),
        (1, [[[2, -1]], 3], 0),
        (1, [[[3, 5], [4, 7]], 6], 10),
        (1, [[], 0], 0),
    ],
    ("max(d.get(n,p),p)", "p"),
    {
        "prices.py": "def prices(offers):return offers\n",
        "cut.py": "def profit(offers,length):return max([0]+[p for n,p in offers if n<=length])\n",
    },
)

task(
    "modes",
    "choice",
    "Find the most frequent nonblank label in a stream.",
    [
        (
            "votes.mjs",
            "votes(items) trims and lowercases ASCII strings, skipping blanks. Return [label,count,first original index] rows in first appearance order.",
            """export function votes(items){let m=new Map;items.forEach((s,i)=>{let k=s.trim().toLowerCase();if(k){if(!m.has(k))m.set(k,[k,0,i]);m.get(k)[1]++}});return [...m.values()]}""",
        ),
        (
            "popular.mjs",
            "popular(items) uses votes. Return the label with most votes. Break ties by earliest original index. Return null when no valid labels.",
            """import {votes} from './votes.mjs'
export function popular(items){return votes(items).sort((a,b)=>b[1]-a[1]||a[2]-b[2])[0]?.[0]??null}""",
        ),
    ],
    (1, [["B", " a ", "b"]], "b"),
    [
        (0, [["", " z ", "Z", "a"]], [["z", 2, 1], ["a", 1, 3]]),
        (1, [["B", "a"]], "b"),
        (1, [[" a", "B", "B", "a"]], "a"),
        (1, [["  "]], None),
    ],
    ("a[2]-b[2]", "b[2]-a[2]"),
)

task(
    "visitors",
    "choice",
    "Allocate scarce tickets to the longest-waiting customer in each round.",
    [
        (
            "waitlist.py",
            "rank(rows) sorts [name,joined,priority] records by integer priority descending then integer joined ascending. Preserve input order for exact ties.",
            """def rank(rows):return sorted(rows,key=lambda r:(-r[2],r[1]))""",
        ),
        (
            "issue.py",
            "issue(rows,n) uses rank. Give tickets to the first n distinct names, skipping repeat requests. Return a list of names. n is nonnegative.",
            """from waitlist import rank
def issue(rows,n):
    return list(dict.fromkeys(r[0]for r in rank(rows)))[:n]""",
        ),
    ],
    (1, [[["b", 0, 1], ["x", 2, 3]], 1], ["x"]),
    [
        (0, [[["a", 4, 3], ["b", 1, 3], ["c", 1, 3]]], [["b", 1, 3], ["c", 1, 3], ["a", 4, 3]]),
        (1, [[["a", 1, 3], ["a", 2, 2], ["b", 0, 1]], 2], ["a", "b"]),
        (1, [[["z", 1, 4], ["a", 1, 4]], 1], ["z"]),
        (1, [[], 4], []),
    ],
    ("(-r[2],r[1])", "(-r[2],r[1],r[0])"),
    {
        "waitlist.py": "def rank(rows):return sorted(rows)\n",
        "issue.py": "def issue(rows,n):return [r[0]for r in rows[:n]]\n",
    },
)


task(
    "labelsafe",
    "pipeline",
    "Build a printer-safe item label from a raw title.",
    [
        (
            "clean.py",
            "clean(raw) strips surrounding whitespace, lowercases ASCII and replaces every run of whitespace with one dash.",
            """def clean(raw):return '-'.join(raw.lower().split())""",
        ),
        (
            "shorten.py",
            "shorten(text) keeps the first six characters and removes trailing dashes from that prefix.",
            """def shorten(text):return text[:6].rstrip('-')""",
        ),
        (
            "label.py",
            "label(raw) returns shorten(clean(raw)).",
            """from shorten import shorten
from clean import clean
def label(raw):return shorten(clean(raw))""",
        ),
    ],
    [(0, ["  BLUE   tea "], "blue-tea"), (1, ["blue-tea"], "blue-t"), (2, ["mint"], "mint")],
    [
        (0, [" A\t  B "], "a-b"),
        (1, ["abcde-xyz"], "abcde"),
        (2, ["  BLUE   tea "], "blue-t"),
        (2, ["  PEAR   TART "], "pear-t"),
        (2, ["  "], ""),
    ],
    ("shorten(clean(raw))", "clean(shorten(raw))"),
    {
        "clean.py": "def clean(raw):return raw.lower()\n",
        "shorten.py": "def shorten(text):return text[:6]\n",
        "label.py": "def label(raw):return raw\n",
    },
)

task(
    "unitprice",
    "pipeline",
    "Show a whole cent fee after converting seconds into started minutes.",
    [
        (
            "minutes.mjs",
            "minutes(seconds) returns number of started minutes for nonnegative integer seconds, rounded up.",
            """export function minutes(seconds){return Math.ceil(seconds/60)}""",
        ),
        (
            "tariff.mjs",
            "tariff(n) returns total cents for n minutes. First 2 minutes are free. Each further minute costs 3 cents.",
            """export function tariff(n){return Math.max(0,n-2)*3}""",
        ),
        (
            "fee.mjs",
            "fee(seconds) returns tariff(minutes(seconds)).",
            """import {minutes} from './minutes.mjs'
import {tariff} from './tariff.mjs'
export function fee(seconds){return tariff(minutes(seconds))}""",
        ),
    ],
    [(0, [121], 3), (1, [3], 3), (2, [0], 0)],
    [(0, [60], 1), (1, [1], 0), (2, [121], 3), (2, [180], 3), (2, [61], 0), (2, [241], 9)],
    ("tariff(minutes(seconds))", "minutes(tariff(seconds))"),
)

task(
    "stops",
    "pipeline",
    "Calculate a train's time in motion from a route log.",
    [
        (
            "deltas.py",
            "durations(times) returns signed consecutive differences of integer timestamps. Empty or singleton input returns an empty list.",
            """def durations(times):return [y-x for x,y in zip(times,times[1:])]""",
        ),
        (
            "active.py",
            "active(deltas) returns the sum of strictly positive deltas no greater than 10.",
            """def active(deltas):return sum(x for x in deltas if 0<x<=10)""",
        ),
        (
            "motion.py",
            "motion(times) returns active(durations(times)).",
            """from deltas import durations
from active import active
def motion(times):return active(durations(times))""",
        ),
    ],
    [(0, [[4, 9, 7, 11]], [5, -2, 4]), (1, [[5, -2, 4]], 9), (2, [[0, 3]], 3)],
    [
        (0, [[3]], []),
        (1, [[10, 11, 0, -1]], 10),
        (2, [[4, 9, 7, 11]], 9),
        (2, [[10, 20, 99]], 10),
        (2, [[]], 0),
    ],
    ("active(durations(times))", "active(times)"),
)

task(
    "recode",
    "pipeline",
    "Convert packed symbols to a canonical identifier.",
    [
        (
            "digits.mjs",
            "digits(code) parses a string of decimal digits into an array of integers, retaining leading zeros. Empty string allowed.",
            """export function digits(code){return [...code].map(Number)}""",
        ),
        (
            "rotate.mjs",
            "rotate(values) moves the last element of an integer array to the front. Empty remains empty.",
            """export function rotate(values){return [...values.slice(-1),...values.slice(0,-1)]}""",
        ),
        (
            "identifier.mjs",
            "identifier(code) returns rotate(digits(code)).",
            """import {digits} from './digits.mjs'
import {rotate} from './rotate.mjs'
export function identifier(code){return rotate(digits(code))}""",
        ),
    ],
    [(0, ["028"], [0, 2, 8]), (1, [[0, 2, 8]], [8, 0, 2]), (2, ["7"], [7])],
    [
        (0, ["001"], [0, 0, 1]),
        (1, [[]], []),
        (2, ["028"], [8, 0, 2]),
        (2, ["3210"], [0, 3, 2, 1]),
        (2, [""], []),
    ],
    ("rotate(digits(code))", "digits(code)"),
    {
        "digits.mjs": "export function digits(s){return s.split('')}\n",
        "rotate.mjs": "export function rotate(a){return a}\n",
        "identifier.mjs": "export function identifier(s){return s}\n",
    },
)

task(
    "watermark",
    "pipeline",
    "Merge sparse updates into per-key snapshots at requested times.",
    [
        (
            "timeline.py",
            "timeline(rows) takes unsorted [time,key,value] records. Return a stable list sorted by integer time. Keys and values are strings. Empty values are deletions.",
            """def timeline(rows):return sorted(rows,key=lambda r:r[0])""",
        ),
        (
            "snapshots.py",
            "snapshots(rows,times) uses timeline. At each requested integer time return a dict of live values after all updates up to and including that time. Last update per key wins. Preserve query order.",
            """from timeline import timeline
def snapshots(rows,times):
    data=timeline(rows)
    out=[]
    for t in times:
        state={}
        for s,k,v in data:
            if s<=t:
                if v:state[k]=v
                else:state.pop(k,None)
        out.append(state)
    return out""",
        ),
    ],
    (1, [[[5, "a", "v"], [2, "b", "x"]], [3, 6]], [{"b": "x"}, {"b": "x", "a": "v"}]),
    [
        (0, [[[2, "z", "b"], [2, "a", "k"]]], [[2, "z", "b"], [2, "a", "k"]]),
        (
            1,
            [[[1, "k", "v"], [2, "k", ""], [3, "k", "b"]], [3, 2, 1, 0]],
            [{"k": "b"}, {}, {"k": "v"}, {}],
        ),
        (1, [[[2, "k", "a"], [2, "k", "b"]], [2]], [{"k": "b"}]),
        (1, [[], [1]], [{}]),
    ],
    ("s<=t", "s<t"),
    {
        "timeline.py": "def timeline(rows):return sorted(rows)\n",
        "snapshots.py": "def snapshots(rows,times):return [{}for t in times]\n",
    },
)

task(
    "chip",
    "pipeline",
    "Translate one-based spreadsheet columns into inclusive ranges.",
    [
        (
            "column.mjs",
            "column(text) converts a nonempty ASCII letter label, case insensitive. A is 1, Z is 26, AA is 27. Up to four letters.",
            """export function column(text){return [...text.toUpperCase()].reduce((n,c)=>n*26+c.charCodeAt(0)-64,0)}""",
        ),
        (
            "span.mjs",
            "span(a,b) uses column. Return all column numbers from a through b inclusive in the direction requested. Inputs differ by at most 100 columns.",
            """import {column} from './column.mjs'
export function span(a,b){let x=column(a),y=column(b);let d=x<=y?1:-1;return Array.from({length:Math.abs(x-y)+1},(_,i)=>x+i*d)}""",
        ),
    ],
    (1, ["C", "F"], [3, 4, 5, 6]),
    [
        (0, ["AA"], 27),
        (0, ["zz"], 702),
        (1, ["Z", "ab"], [26, 27, 28]),
        (1, ["AB", "Z"], [28, 27, 26]),
        (1, ["b", "B"], [2]),
    ],
    ("text.toUpperCase()", "text"),
)

task(
    "coverage",
    "pipeline",
    "Track requirements satisfied by optional bundles.",
    [
        (
            "catalogue.py",
            "expand(names,catalogue) maps a list of bundle names to a sorted unique list of their capabilities. catalogue maps names to lists of strings. Ignore unknown names.",
            """def expand(names,catalogue):
    return sorted({c for n in names for c in catalogue.get(n,[])})""",
        ),
        (
            "gaps.py",
            "gaps(required,names,catalogue) uses expand. Return missing capability strings once each in first appearance order from required. Case sensitive.",
            """from catalogue import expand
def gaps(required,names,catalogue):
    have=expand(names,catalogue)
    return [c for c in dict.fromkeys(required) if c not in have]""",
        ),
    ],
    (1, [["a", "b"], ["x"], {"x": ["b"]}], ["a"]),
    [
        (0, [["X", "A", "A"], {"A": ["b", "b", "a"]}], ["a", "b"]),
        (1, [["z", "a", "z", "B"], ["x"], {"x": ["b"]}], ["z", "a", "B"]),
        (1, [["p", "q"], ["missing"], {}], ["p", "q"]),
        (1, [[], [], {}], []),
    ],
    ("dict.fromkeys(required)", "required"),
)

task(
    "marquee",
    "pipeline",
    "Display a rolling window of repeatable text.",
    [
        (
            "ring.mjs",
            "ring(s,gap) returns the ASCII text followed by gap spaces. If s is empty return an empty string. gap is a nonnegative integer.",
            """export function ring(s,gap){return s?s+' '.repeat(gap):''}""",
        ),
        (
            "frame.mjs",
            "windowText(s,gap,offset,width) uses ring. Return width characters from the repeated ring starting at any signed integer offset. Empty ring yields width spaces. Width is nonnegative.",
            """import {ring} from './ring.mjs'
export function windowText(s,gap,offset,width){let r=ring(s,gap)||' ';let n=r.length;return Array.from({length:width},(_,i)=>r[((offset+i)%n+n)%n]).join('')}""",
        ),
    ],
    (1, ["abc", 1, 1, 4], "bc a"),
    [
        (0, ["a", 2], "a  "),
        (0, ["", 2], ""),
        (1, ["ab", 1, -1, 5], " ab a"),
        (1, ["", 0, 9, 3], "   "),
        (1, ["a", 0, 2, 0], ""),
    ],
    ("((offset+i)%n+n)%n", "(offset+i)%n"),
    {
        "ring.mjs": "export function ring(s,gap){return s}\n",
        "frame.mjs": "export function windowText(s,g,o,n){return s.slice(o,o+n)}\n",
    },
)

task(
    "signals",
    "pipeline",
    "Measure time spent in each status between transitions.",
    [
        (
            "changes.py",
            "changes(rows) takes [time,status] rows in arbitrary order. Keep only the last status per integer time then return [time,status] rows sorted by time. Statuses are strings.",
            """def changes(rows):return [[k,v]for k,v in sorted(dict(rows).items())]""",
        ),
        (
            "elapsed.py",
            "elapsed(rows,until) uses changes. Each status applies from its time until the next change or integer until, whichever is earlier. Return dict of total positive duration per status. Exclude entries at or after until.",
            """from changes import changes
def elapsed(rows,until):
    a=changes(rows)
    out={}
    for (t,k),(u,_) in zip(a,a[1:]+[[until,None]]):
        if t<until:out[k]=out.get(k,0)+min(until,u)-t
    return out""",
        ),
    ],
    (1, [[[1, "x"], [3, "y"]], 6], {"x": 2, "y": 3}),
    [
        (0, [[[2, "b"], [1, "t"], [2, "a"]]], [[1, "t"], [2, "a"]]),
        (1, [[[0, "x"], [1, "y"], [2, "x"], [10, "z"]], 5], {"x": 4, "y": 1}),
        (1, [[[3, "a"], [3, "b"]], 4], {"b": 1}),
        (1, [[], 2], {}),
    ],
    ("out.get(k,0)+", ""),
    {
        "changes.py": "def changes(rows):return sorted(rows)\n",
        "elapsed.py": "def elapsed(rows,until):return {s:until-t for t,s in rows}\n",
    },
)

task(
    "blanks",
    "pipeline",
    "Apply default values after normalizing option names.",
    [
        (
            "keys.mjs",
            "normalize(key) trims an ASCII string, lowercases it and converts underscores to hyphens.",
            """export function normalize(key){return key.trim().toLowerCase().replaceAll('_','-')}""",
        ),
        (
            "options.mjs",
            "options(rows,keys,fallback) uses normalize on both [name,value] rows and requested keys. Values and fallback are strings. Later rows overwrite earlier ones. Return values in requested order, substituting fallback only when missing.",
            """import {normalize} from './keys.mjs'
export function options(rows,keys,fallback){let m=new Map(rows.map(([k,v])=>[normalize(k),v]));return keys.map(k=>m.get(normalize(k))??fallback)}""",
        ),
    ],
    (1, [[[" Foo_Id ", "x"]], ["foo-id", "z"], "d"], ["x", "d"]),
    [
        (0, [" A_B_C "], "a-b-c"),
        (1, [[["a", "v"], ["A", ""]], ["a", "A", "z"], "d"], ["", "", "d"]),
        (1, [[], ["z", "y"], "?"], ["?", "?"]),
        (1, [[["x", " "]], ["x"], "d"], [" "]),
    ],
    ("??fallback", "||fallback"),
)

if __name__ == "__main__":
    decisions.main(TASKS, CONTROLS)
