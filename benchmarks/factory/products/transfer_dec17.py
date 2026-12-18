"""Twelve private transfer contracts. Freeze before first inference."""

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


def task(name, domain, goal, components, visible, extra, mutation, initial=None):
    js = components[0][0].endswith(".mjs")

    def tests(rows):
        script = ""
        for i, (path, spec, _) in enumerate(components):
            fn = spec.split("(")[0]
            script += (
                f"import {{{fn}}} from './{path}';" if js else f"from {path[:-3]} import {fn}\n"
            )
            for idx, args, result in rows:
                if i != idx:
                    continue
                if js:
                    script += f"assert.deepEqual({fn}({','.join(map(json.dumps, args))}),{json.dumps(result)});"
                else:
                    script += f"assert {fn}({', '.join(map(repr, args))}) == {result!r}\n"
        return script

    add(
        name,
        domain,
        goal + " Do not mutate inputs.",
        components,
        tests([visible]),
        tests(extra),
        mutation,
        initial,
    )


task(
    "cohort",
    "analytics",
    "Build leave-one-group-out validation splits.",
    [
        (
            "groups.py",
            "groups(ids) returns distinct string group IDs in first appearance order.",
            """def groups(ids):
    return list(dict.fromkeys(ids))""",
        ),
        (
            "splits.py",
            "splits(ids,minimum) uses groups. Return [held_id,train_indices,test_indices] per group in that order. Test is every row in the group, train all other rows. Indices ascending from zero. Skip folds with fewer than minimum training rows.",
            """from groups import groups
def splits(ids,minimum):
    out=[]
    for k in groups(ids):
        train=[i for i,v in enumerate(ids) if v!=k]
        test=[i for i,v in enumerate(ids) if v==k]
        if len(train)>=minimum: out.append([k,train,test])
    return out""",
        ),
    ],
    (1, [["x", "y"], 0], [["x", [1], [0]], ["y", [0], [1]]]),
    [
        (0, [["z", "b", "z"]], ["z", "b"]),
        (1, [[], 0], []),
        (1, [["t"], 0], [["t", [], [0]]]),
        (1, [["y", "x", "y"], 2], [["x", [0, 2], [1]]]),
        (1, [["p", "q"], 2], []),
    ],
    (">=minimum", ">minimum"),
)

task(
    "quiet_hours",
    "messaging",
    "Delay notifications until outside the quiet period.",
    [
        (
            "quiet.mjs",
            "wait(minute,start,end) uses integer minutes 0..1439. The daily interval includes start and excludes end and may cross midnight. Equal endpoints mean disabled. Return minutes until allowed, zero if allowed now.",
            """export function wait(t,a,b){ return (t-a+1440)%1440 < (b-a+1440)%1440 ? (b-t+1440)%1440 : 0 }""",
        ),
        (
            "notify.mjs",
            "deliver(times,start,end) uses wait. Convert each nonnegative absolute minute to its first allowed absolute minute, return unique results sorted numerically ascending.",
            """import {wait} from './quiet.mjs'
export function deliver(times,a,b){return [...new Set(times.map(t=>t+wait(t%1440,a,b)))].sort((a,b)=>a-b)}""",
        ),
    ],
    (1, [[9, 12, 16], 10, 15], [9, 15, 16]),
    [
        (0, [1439, 1400, 20], 21),
        (0, [1400, 1400, 20], 60),
        (0, [15, 15, 15], 0),
        (1, [[1459, 1440, 1400, 1460, 2], 1400, 20], [20, 1460]),
        (1, [[100, 2, 2, 12], 0, 0], [2, 12, 100]),
        (1, [[], 4, 8], []),
    ],
    ("t+wait(t%1440,a,b)", "(t+wait(t%1440,a,b))%1440"),
    {
        "quiet.mjs": "export function wait(t,a,b){return t>=a&&t<b?b-t:0}\n",
        "notify.mjs": "export function deliver(times,a,b){return times.sort()}\n",
    },
)

task(
    "headings",
    "editor",
    "Turn structured headings into a navigation outline.",
    [
        (
            "anchor.py",
            "anchor(text) lowercases ASCII text, replaces each run of non-alphanumeric characters with one hyphen, trims hyphens, defaults to 'section' if empty.",
            """import re
def anchor(text):
    return re.sub('[^a-z0-9]+','-',text.lower()).strip('-') or 'section'""",
        ),
        (
            "outline.py",
            "outline(rows) takes [positive_level,text] pairs. Return [id,parent_id] pairs in input order. Use anchor for IDs. On collision append -2, -3 etc to the original base until unused globally. Parent is the nearest previous heading with a strictly smaller level or None.",
            """from anchor import anchor
def outline(rows):
    used=set()
    out=[]
    for i,(level,text) in enumerate(rows):
        base=k=anchor(text)
        n=1
        while k in used:
            n+=1
            k=base+'-'+str(n)
        used.add(k)
        parent=next((out[j][0] for j in range(i-1,-1,-1) if rows[j][0]<level),None)
        out.append([k,parent])
    return out""",
        ),
    ],
    (1, [[[1, "Hi"], [2, "hey"]]], [["hi", None], ["hey", "hi"]]),
    [
        (0, [" /AB-- 12 "], "ab-12"),
        (0, ["  "], "section"),
        (1, [[]], []),
        (
            1,
            [[[2, "A"], [4, "a-2"], [4, "a"], [3, "a"], [1, "a-2"]]],
            [["a", None], ["a-2", "a"], ["a-3", "a"], ["a-4", "a"], ["a-2-2", None]],
        ),
    ],
    ("<level", "<=level"),
)

task(
    "soundtrack",
    "game",
    "Seek in a repeating level soundtrack.",
    [
        (
            "playlist.mjs",
            "tracks(rows) takes [id,length] pairs with integer lengths. Drop nonpositive lengths. Return [id,start,end] cumulative half-open spans in input order starting at zero, preserving duplicates.",
            """export function tracks(rows){let t=0;return rows.filter(r=>r[1]>0).map(([id,n])=>[id,t,t+=n])}""",
        ),
        (
            "seek.mjs",
            "seek(rows,tick) uses tracks. Wrap positive or negative integer ticks over total length. Return [id,offsetWithinTrack] or null if no playable tracks.",
            """import {tracks} from './playlist.mjs'
export function seek(rows,tick){let a=tracks(rows);if(!a.length)return null;let n=a.at(-1)[2],t=((tick%n)+n)%n;let [k,start]=a.find(r=>t<r[2]);return [k,t-start]}""",
        ),
    ],
    (1, [[["a", 3], ["b", 2]], 1], ["a", 1]),
    [
        (0, [[["a", 0], ["a", 2], ["a", 1]]], [["a", 0, 2], ["a", 2, 3]]),
        (1, [[["a", -1]], 2], None),
        (1, [[["a", 3], ["b", 2]], -1], ["b", 1]),
        (1, [[["a", 3], ["b", 2]], 8], ["b", 0]),
        (1, [[["a", 3]], 6], ["a", 0]),
    ],
    ("t<r[2]", "t<=r[2]"),
)

task(
    "stockroom",
    "logistics",
    "Fulfill demand from perishable inventory.",
    [
        (
            "lots.py",
            "lots(rows,day) takes [unique_string_id,expiry,qty] rows. Return positive-qty unexpired rows ordered by expiry then ID ascending. Expiry day is still valid.",
            """def lots(rows,day):
    return sorted((r for r in rows if r[1]>=day and r[2]>0), key=lambda r:(r[1],r[0]))""",
        ),
        (
            "pick.py",
            "pick(rows,day,need) uses lots. Consume in order up to nonnegative need. Return [positive_allocations,unfilled], each allocation [id,amount].",
            """from lots import lots
def pick(rows,day,need):
    out=[]
    for k,e,q in lots(rows,day):
        if not need: break
        n=min(q,need)
        out.append([k,n])
        need-=n
    return [out,need]""",
        ),
    ],
    (1, [[["x", 9, 4]], 5, 3], [[["x", 3]], 0]),
    [
        (0, [[["c", 3, 5], ["b", 3, 0], ["a", 3, 1]], 3], [["a", 3, 1], ["c", 3, 5]]),
        (1, [[], 2, 4], [[], 4]),
        (1, [[["y", 4, 2], ["x", 3, 4], ["b", 2, 9]], 3, 7], [[["x", 4], ["y", 2]], 1]),
        (1, [[["a", 4, 2]], 1, 0], [[], 0]),
    ],
    (">=day", ">day"),
    {
        "lots.py": "def lots(rows,day): return sorted(rows)\n",
        "pick.py": "def pick(rows,day,need): return [[],need]\n",
    },
)

task(
    "pixel_grid",
    "graphics",
    "Convert pointer coordinates to tiled selections.",
    [
        (
            "grid.mjs",
            "cell(point,step) returns the [column,row] for a numeric [x,y] point. Square tiles of positive size step start at origin, extend infinitely in both directions and own their lower bounds only.",
            """export function cell([x,y],step){return [Math.floor(x/step),Math.floor(y/step)]}""",
        ),
        (
            "stroke.mjs",
            "stroke(points,step) maps each sample via cell. Collapse adjacent duplicates only. Return coordinate pairs in order without interpolating.",
            """import {cell} from './grid.mjs'
export function stroke(points,step){let out=[];for(let p of points){let q=cell(p,step),z=out.at(-1);if(!z||z[0]!==q[0]||z[1]!==q[1])out.push(q)}return out}""",
        ),
    ],
    (1, [[[1, 1], [2, 2], [5, 2]], 4], [[0, 0], [1, 0]]),
    [
        (0, [[-1, -6], 5], [-1, -2]),
        (0, [[4, 0], 4], [1, 0]),
        (1, [[], 1], []),
        (1, [[[0, 0], [-1, 0], [0, 0], [0, 2], [0, 3]], 2], [[0, 0], [-1, 0], [0, 0], [0, 1]]),
    ],
    ("Math.floor(x/step)", "Math.trunc(x/step)"),
)

task(
    "route_cost",
    "navigation",
    "Compute minimum journey costs with limited transfers.",
    [
        (
            "routes.py",
            "edges(rows) takes [from,to,nonnegative_price] directed routes with string stops. Return nested dict from origin to destination to cheapest direct fare. Keep self connections.",
            """def edges(rows):
    out={}
    for a,b,v in rows:
        d=out.setdefault(a,{})
        d[b]=min(v,d.get(b,v))
    return out""",
        ),
        (
            "fare.py",
            "fare(rows,start,end,limit) uses edges. Return minimum cost using at most limit legs or None if impossible. Nonnegative integer limit. Staying at the start costs zero.",
            """from routes import edges
def fare(rows,start,end,limit):
    d={start:0}
    graph=edges(rows)
    for _ in range(limit):
        for a,c in list(d.items()):
            for b,v in graph.get(a,{}).items():
                d[b]=min(c+v,d.get(b,c+v))
    return d.get(end)""",
        ),
    ],
    (1, [[["x", "y", 5]], "x", "y", 1], 5),
    [
        (0, [[["a", "b", 0], ["a", "b", 1], ["a", "a", 2]]], {"a": {"b": 0, "a": 2}}),
        (1, [[], "z", "z", 0], 0),
        (1, [[["s", "t", 9], ["s", "a", 1], ["a", "t", 1]], "s", "t", 1], 9),
        (1, [[["s", "t", 9], ["s", "a", 1], ["a", "t", 1]], "s", "t", 2], 2),
        (1, [[["s", "t", 1]], "t", "s", 3], None),
    ],
    ("range(limit)", "range(limit+1)"),
)

task(
    "settings_stack",
    "configuration",
    "Resolve layered application configuration.",
    [
        (
            "combine.mjs",
            "combine(base,patch) merges two plain JSON objects. Recurse into object values starting with {} for absent or non-object base values. Null patch values delete keys, arrays replace whole, false and zero are values. Keys are simple letters.",
            """export function combine(base,patch){let d={...base};for(let [k,v] of Object.entries(patch)){if(v===null)delete d[k];else if(typeof v==='object'&&!Array.isArray(v))d[k]=combine(d[k]&&typeof d[k]==='object'&&!Array.isArray(d[k])?d[k]:{},v);else d[k]=v}return d}""",
        ),
        (
            "resolve.mjs",
            "resolve(layers) folds combine left to right starting at {} and returns snapshots after each layer in an array. Earlier snapshots must remain unchanged.",
            """import {combine} from './combine.mjs'
export function resolve(layers){let d={};return layers.map(p=>d=combine(d,p))}""",
        ),
    ],
    (1, [[{"a": 1}, {"b": 2}]], [{"a": 1}, {"a": 1, "b": 2}]),
    [
        (0, [{"a": 3}, {"a": False, "b": 0}], {"a": False, "b": 0}),
        (0, [{"a": [1, 2]}, {"a": [4]}], {"a": [4]}),
        (1, [[]], []),
        (
            1,
            [[{"a": {"k": 1}}, {"a": {"k": None, "z": 0}}, {"a": None}]],
            [{"a": {"k": 1}}, {"a": {"z": 0}}, {}],
        ),
    ],
    ("v===null", "!v"),
    {
        "combine.mjs": "export function combine(a,b){return Object.assign(a,b)}\n",
        "resolve.mjs": "export function resolve(layers){return layers}\n",
    },
)

task(
    "auction",
    "marketplace",
    "Close a sealed second-price auction.",
    [
        (
            "bids.py",
            "best(rows) takes [string_bidder,nonnegative_bid] in time order. Return each bidder's highest [bidder,bid] in decreasing bid order. Break ties by earliest time reaching that bid.",
            """def best(rows):
    out=[]
    for k,m in sorted(rows,key=lambda r:-r[1]):
        if not any(k==x for x,_ in out): out.append([k,m])
    return out""",
        ),
        (
            "close.py",
            "close(rows,reserve) uses best. Return None without a bid meeting reserve, else [winner,price] where price is max(reserve, second distinct bidder's best bid) or reserve alone.",
            """from bids import best
def close(rows,reserve):
    b=best(rows)
    if not b or b[0][1]<reserve: return None
    return [b[0][0],max(reserve,b[1][1]) if len(b)>1 else reserve]""",
        ),
    ],
    (1, [[["m", 7], ["x", 9]], 4], ["x", 7]),
    [
        (0, [[["m", 1], ["x", 3], ["m", 3], ["x", 1]]], [["x", 3], ["m", 3]]),
        (1, [[], 4], None),
        (1, [[["a", 1]], 2], None),
        (1, [[["a", 4], ["a", 5]], 5], ["a", 5]),
        (1, [[["a", 8], ["b", 1]], 4], ["a", 4]),
    ],
    ("<reserve", "<=reserve"),
    {
        "bids.py": "def best(rows): return sorted(rows, reverse=True)\n",
        "close.py": "def close(rows,reserve): return None\n",
    },
)

task(
    "counters",
    "observability",
    "Compute totals from resetting device counters.",
    [
        (
            "steps.mjs",
            "deltas(readings) returns increases between consecutive nonnegative integer readings. A decrease means reset to zero before the current reading, so use the current value for that interval. Exclude the first reading.",
            """export function deltas(a){return a.slice(1).map((v,i)=>v<a[i]?v:v-a[i])}""",
        ),
        (
            "usage.mjs",
            "usage(rows) takes [string_device,reading] samples in time order. Use deltas per device. Return [device,total] per device in appearance order including zero totals.",
            """import {deltas} from './steps.mjs'
export function usage(rows){let d=new Map();for(let [k,v] of rows){if(!d.has(k))d.set(k,[]);d.get(k).push(v)}return [...d].map(([k,a])=>[k,deltas(a).reduce((x,y)=>x+y,0)])}""",
        ),
    ],
    (1, [[["x", 5], ["x", 7]]], [["x", 2]]),
    [
        (0, [[4, 4, 2, 3, 0]], [0, 2, 1, 0]),
        (0, [[]], []),
        (
            1,
            [[["z", 8], ["b", 1], ["z", 3], ["c", 2], ["b", 1], ["z", 6]]],
            [["z", 6], ["b", 0], ["c", 0]],
        ),
        (1, [[]], []),
    ],
    ("v<a[i]", "v<=a[i]"),
)

task(
    "geofence",
    "maps",
    "Count arrivals in a rectangular region.",
    [
        (
            "region.py",
            "inside(box,point) returns bool. Box [x1,y1,x2,y2] corners may be reversed on either axis. Include smaller coordinates and exclude larger ones. Empty boxes contain nothing. Point is [x,y].",
            """def inside(box,point):
    a,b,c,d=box
    x,y=point
    return min(a,c)<=x<max(a,c) and min(b,d)<=y<max(b,d)""",
        ),
        (
            "visits.py",
            "arrivals(box,points) uses inside. Return zero-based indices of the first sample of each consecutive inside run. A None sample breaks a run.",
            """from region import inside
def arrivals(box,points):
    state=[p is not None and inside(box,p) for p in points]
    return [i for i,v in enumerate(state) if v and (i==0 or not state[i-1])]""",
        ),
    ],
    (1, [[0, 0, 5, 5], [[1, 2], [3, 3], [6, 6]]], [0]),
    [
        (0, [[4, 3, 1, -1], [1, -1]], True),
        (0, [[0, 0, 0, 4], [0, 1]], False),
        (1, [[4, 0, 0, 4], [[0, 0], [4, 0], [1, 1], None, [1, 1], [1, 4], [0, 1]]], [0, 2, 4, 6]),
        (1, [[1, 1, 2, 2], []], []),
    ],
    ("x<max", "x<=max"),
)

task(
    "breakpoints",
    "design",
    "Choose the active responsive layout.",
    [
        (
            "rules.mjs",
            "normalize(rows) takes [minWidth,layoutName] pairs, nonnegative integer widths. Keep last value at each width and return pairs sorted by width numerically ascending.",
            """export function normalize(rows){return [...new Map(rows)].sort((a,b)=>a[0]-b[0])}""",
        ),
        (
            "layout.mjs",
            "layouts(rows,widths) uses normalize. In query order return layout name for greatest threshold at or below each width. Return null for no match.",
            """import {normalize} from './rules.mjs'
export function layouts(rows,widths){let a=normalize(rows);return widths.map(x=>a.filter(r=>r[0]<=x).at(-1)?.[1]??null)}""",
        ),
    ],
    (1, [[[0, "s"], [8, "m"]], [1, 10]], ["s", "m"]),
    [
        (0, [[[10, "a"], [2, "b"], [10, "c"]]], [[2, "b"], [10, "c"]]),
        (1, [[[10, "a"], [2, "b"], [10, "c"]], [10, 1, 2, 20, 2]], ["c", None, "b", "c", "b"]),
        (1, [[], [4]], [None]),
        (1, [[[0, ""]], [0]], [""]),
    ],
    ("<=x", "<x"),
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
