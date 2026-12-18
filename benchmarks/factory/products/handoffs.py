"""Private matched trial. Six unseen projects, ten hidden outputs per project."""

import decisions
from project_cases import project

TASKS = {}
CONTROLS = {}


def add(key, area, goal, first, second, visible, cases, fault, *, repair=False):
    parts = []
    initial = {} if repair else None
    js = first[1].startswith("export ")
    for spec, body in (first, second):
        name = spec.split("(")[0]
        file = name + (".mjs" if js else ".py")
        parts.append((file, spec, body))
        if repair:
            initial[file] = (
                f"export function {name}(items){{return items}}\n"
                if js
                else f"def {name}(items):return items\n"
            )
    assert len(cases) == 5
    hidden = [(idx, [events], pair[idx]) for events, *pair in cases for idx in (0, 1)]
    project(
        TASKS,
        CONTROLS,
        key,
        area,
        goal,
        parts,
        [(0, [a], b) for a, b in visible],
        hidden,
        fault,
        initial,
    )


add(
    "guestlist",
    "state",
    "Track a live event's waiting list.",
    (
        "waiting(events) Positive integers join the end if absent. A negative integer removes its positive counterpart if present. Zero admits the first guest if any. Return the final list.",
        """def waiting(events):
    q=[]
    for x in events:
        if x>0 and x not in q:q.append(x)
        elif x<0 and -x in q:q.remove(-x)
        elif x==0 and q:q.pop(0)
    return q""",
    ),
    (
        "sizes(events) Uses waiting. Return queue length after each event.",
        "from waiting import waiting\ndef sizes(events):return [len(waiting(events[:i+1])) for i in range(len(events))]",
    ),
    [([4], [4]), ([4, 3], [4, 3]), ([4, 3, -4], [3])],
    [
        ([], [], []),
        ([0, -3], [], [0, 0]),
        ([2, 2, 1], [2, 1], [1, 1, 2]),
        ([3, 5, 0], [5], [1, 2, 1]),
        ([1, 2, -1, 1], [2, 1], [1, 2, 1, 2]),
    ],
    ("q.pop(0)", "q.pop()"),
)

add(
    "songplays",
    "state",
    "Resume a playlist across restarts.",
    (
        "played(events) Positive integers append a track even on repeats. Zero removes the latest track if present. Minus one clears all tracks. Return the final list.",
        "export function played(events){let p=[];for(const x of events){if(x>0)p.push(x);else if(x===0)p.pop();else p=[]}return p}",
    ),
    (
        "unique(events) Calls played. Return distinct tracks in order of last occurrence, earliest last occurrence first.",
        "import {played} from './played.mjs'\nexport function unique(e){return [...new Set(played(e).reverse())].reverse()}",
    ),
    [([3, 8, 0], [3])],
    [
        ([], [], []),
        ([0, 1], [1], [1]),
        ([8, 4, 8], [8, 4, 8], [4, 8]),
        ([3, 5, -1, 4, 2, 0], [4], [4]),
        ([1, 2, 1, 2, 1], [1, 2, 1, 2, 1], [2, 1]),
    ],
    ("else p=[]", "else p.pop()"),
    repair=True,
)

add(
    "telemetry",
    "composition",
    "Compress repeated sensor readings.",
    (
        "bands(items) Split items into consecutive groups. Start a new group only when the value changes. Return lists of items. Inputs are integers.",
        """def bands(items):
    out=[]
    for x in items:
        if not out or out[-1][0]!=x:out.append([])
        out[-1].append(x)
    return out""",
    ),
    (
        "peakrun(items) Uses bands. Return the value in the longest group, latest group on ties or None if empty.",
        "from bands import bands\ndef peakrun(items):\n    b=bands(items)\n    return max(reversed(b),key=len)[0] if b else None",
    ),
    [([1, 1, 2], [[1, 1], [2]])],
    [
        ([], [], None),
        ([0], [[0]], 0),
        ([2, 3], [[2], [3]], 3),
        ([7, 7, 5, 7], [[7, 7], [5], [7]], 7),
        ([1, 1, -3, -3], [[1, 1], [-3, -3]], -3),
    ],
    ("max(reversed(b)", "max(b"),
    repair=True,
)

add(
    "relayrace",
    "composition",
    "Find the handoff that made the largest improvement.",
    (
        "splits(times) Given nondecreasing cumulative integer times, return durations between consecutive times. Exclude the first timestamp itself.",
        "export function splits(t){return t.slice(1).map((x,i)=>x-t[i])}",
    ),
    (
        "gain(times) Uses splits. Return the largest positive decrease between adjacent durations, or zero if none.",
        "import {splits} from './splits.mjs'\nexport function gain(t){let d=splits(t);return Math.max(0,...d.slice(1).map((x,i)=>d[i]-x))}",
    ),
    [([8, 13, 17], [5, 4])],
    [
        ([], [], 0),
        ([7], [], 0),
        ([2, 2, 6], [0, 4], 0),
        ([1, 8, 12, 12], [7, 4, 0], 4),
        ([1, 3, 10, 16, 17], [2, 7, 6, 1], 5),
    ],
    ("d[i]-x", "x-d[i]"),
)

add(
    "stocktake",
    "transfer",
    "Reconcile corrections to warehouse counts.",
    (
        "counts(rows) Given [integer id, signed delta] rows, sum deltas per id. Keep negative totals, drop zero totals. Return [id,total] pairs ordered by ascending numeric id.",
        """def counts(rows):
    d={}
    for i,v in rows:d[i]=d.get(i,0)+v
    return [[i,d[i]] for i in sorted(d) if d[i]]""",
    ),
    (
        "restock(rows) Uses counts. Return ids with negative totals, most negative first and smaller id first on ties.",
        "from counts import counts\ndef restock(rows):return [i for i,v in sorted(counts(rows),key=lambda r:r[1]) if v<0]",
    ),
    [([[3, 5], [3, -2]], [[3, 3]])],
    [
        ([], [], []),
        ([[9, 1], [9, -1]], [], []),
        ([[11, -1], [2, -1]], [[2, -1], [11, -1]], [2, 11]),
        ([[4, -1], [8, -3]], [[4, -1], [8, -3]], [8, 4]),
        ([[1, -5], [1, 6]], [[1, 1]], []),
    ],
    ("if d[i]]", "if d[i]>0]"),
)

add(
    "airtime",
    "transfer",
    "Merge radio transmission windows.",
    (
        "merged(rows) Input is unsorted integer [start,end] intervals with start < end. Merge overlapping or touching intervals transitively. Return disjoint intervals in ascending start order.",
        "export function merged(rows){let o=[];for(let [s,e] of [...rows].sort((a,b)=>a[0]-b[0])){let p=o.at(-1);if(p&&s<=p[1])p[1]=Math.max(p[1],e);else o.push([s,e])}return o}",
    ),
    (
        "silence(rows) Uses merged. Return the sum of gaps between merged intervals. No gaps means zero.",
        "import {merged} from './merged.mjs'\nexport function silence(r){let a=merged(r);return a.slice(1).reduce((s,v,i)=>s+v[0]-a[i][1],0)}",
    ),
    [([[4, 7], [2, 5]], [[2, 7]])],
    [
        ([], [], 0),
        ([[2, 5], [5, 9]], [[2, 9]], 0),
        ([[1, 9], [2, 4]], [[1, 9]], 0),
        ([[8, 9], [2, 4], [3, 8]], [[2, 9]], 0),
        ([[8, 9], [1, 2], [4, 5]], [[1, 2], [4, 5], [8, 9]], 5),
    ],
    ("s<=p[1]", "s<p[1]"),
    repair=True,
)

if __name__ == "__main__":
    decisions.main(TASKS, CONTROLS)
