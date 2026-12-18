"""Six first-attempt integration tasks with independent caller faults."""

import decisions
from project_cases import project

TASKS = {}
CONTROLS = {}


def add(key, kind, goal, parts, visible, hidden, mutation):
    project(TASKS, CONTROLS, key, kind, goal, parts, visible, hidden, mutation)


add(
    "luminance",
    "chain",
    "Classify light sensor readings.",
    [
        (
            "trimmed.py",
            "trimmed(raw) Remove surrounding whitespace from a decimal string.",
            "def trimmed(s): return s.strip()",
        ),
        (
            "level.py",
            "level(s) Convert a decimal string to an integer and clamp to 0..255.",
            "def level(s): return max(0,min(255,int(s)))",
        ),
        (
            "zone.py",
            "zone(n) Return 'low' if n < 100 and 'high' otherwise.",
            "def zone(n): return 'low' if n<100 else 'high'",
        ),
        (
            "display.py",
            "display(raw) Return zone(level(trimmed(raw))).",
            "from trimmed import trimmed\nfrom level import level\nfrom zone import zone\ndef display(s):return zone(level(trimmed(s)))",
        ),
    ],
    [(0, [" 100 "], "100"), (1, ["100"], 100), (2, [100], "high")],
    [
        (3, [" 100 "], "high"),
        (3, [" -5 "], "low"),
        (3, ["999"], "high"),
        (1, ["999"], 255),
        (1, ["-2"], 0),
    ],
    ("zone(level(trimmed(s)))", "zone(level(trimmed(s))-1)"),
)

add(
    "badgelist",
    "chain",
    "Create a stable display label for a conference badge.",
    [
        (
            "clean.mjs",
            "clean(t) Trim the ASCII string and lowercase it.",
            "export function clean(t){return t.trim().toLowerCase()}",
        ),
        (
            "shorten.mjs",
            "shorten(s) Keep the first three ASCII characters.",
            "export function shorten(s){return s.slice(0,3)}",
        ),
        (
            "frame.mjs",
            "frame(k) Put the string inside square brackets.",
            "export function frame(k){return '['+k+']'}",
        ),
        (
            "label.mjs",
            "label(t) Returns frame(shorten(clean(t))).",
            "import {clean} from './clean.mjs';import {shorten} from './shorten.mjs';import {frame} from './frame.mjs';export function label(t){return frame(shorten(clean(t)))}",
        ),
    ],
    [(0, [" MaRS "], "mars"), (1, ["mars"], "mar"), (2, ["mar"], "[mar]")],
    [(3, [" MaRS "], "[mar]"), (3, [" K "], "[k]"), (3, [""], "[]"), (1, ["tape"], "tap")],
    ("frame(shorten(clean(t)))", "frame(clean(t))"),
)

add(
    "runway",
    "branch",
    "Compute the span of a flight's altitude samples.",
    [
        (
            "floorval.py",
            "floorval(xs) Return the least integer in a nonempty list.",
            "def floorval(xs):return min(xs)",
        ),
        (
            "roofval.py",
            "roofval(xs) Return the greatest integer in a nonempty list.",
            "def roofval(xs):return max(xs)",
        ),
        ("gapval.py", "gapval(hi,lo) Subtract lo from hi.", "def gapval(hi,lo):return hi-lo"),
        (
            "span.py",
            "span(xs) Returns gapval(roofval(xs), floorval(xs)).",
            "from floorval import floorval\nfrom roofval import roofval\nfrom gapval import gapval\ndef span(xs):return gapval(roofval(xs),floorval(xs))",
        ),
    ],
    [(0, [[2, -5, 7]], -5), (1, [[2, -5, 7]], 7), (2, [7, -5], 12)],
    [(3, [[2, -5, 7]], 12), (3, [[0]], 0), (3, [[-5, -1]], 4), (2, [1, 2], -1)],
    ("gapval(roofval(xs),floorval(xs))", "gapval(floorval(xs),roofval(xs))"),
)

add(
    "signpost",
    "branch",
    "Identify a map grid cell in a region.",
    [
        (
            "east.mjs",
            "east(pt) Return the first coordinate of a two-integer point.",
            "export function east(p){return p[0]}",
        ),
        (
            "north.mjs",
            "north(pt) Return the second coordinate of a two-integer point.",
            "export function north(p){return p[1]}",
        ),
        (
            "stamp.mjs",
            "stamp(a,b,id) Return the string id:a,b using decimal integers.",
            "export function stamp(a,b,id){return id+':'+a+','+b}",
        ),
        (
            "cell.mjs",
            "cell(id,pt) Return stamp(east(pt),north(pt),id).",
            "import {east} from './east.mjs';import {north} from './north.mjs';import {stamp} from './stamp.mjs';export function cell(id,p){return stamp(east(p),north(p),id)}",
        ),
    ],
    [(0, [[3, -4]], 3), (1, [[3, -4]], -4), (2, [3, -4, "NE"], "NE:3,-4")],
    [(3, ["NE", [3, -4]], "NE:3,-4"), (3, ["X", [0, 1]], "X:0,1"), (2, [-1, 0, "Y"], "Y:-1,0")],
    ("stamp(east(p),north(p),id)", "stamp(north(p),east(p),id)"),
)

add(
    "tuner",
    "state",
    "Move around a circular radio dial.",
    [
        (
            "channel.py",
            "channel(s,d) Add a signed integer delta to channel s and wrap modulo 12 to 0..11.",
            "def channel(s,d):return (s+d)%12",
        ),
        (
            "listen.py",
            "listen(start,deltas) Applies channel(start,delta) to each delta in deltas in order. Return the final state.",
            "from channel import channel\ndef listen(s,ds):\n    for d in ds:s=channel(s,d)\n    return s",
        ),
    ],
    [(0, [11, 3], 2), (0, [2, -5], 9), (0, [9, 6], 3)],
    [(1, [11, [3, -5, 6]], 3), (1, [0, []], 0), (1, [0, [-25, 2]], 1), (0, [0, -25], 11)],
    ("in ds:", "in ds[:2]:"),
)

add(
    "stencil",
    "state",
    "Replay transformations on an ASCII string.",
    [
        (
            "change.mjs",
            "change(s,op) For 'flip' reverse the string, for 'drop' remove its first character if present, otherwise append op.",
            "export function change(s,o){return o==='flip'?[...s].reverse().join(''):o==='drop'?s.slice(1):s+o}",
        ),
        (
            "paint.mjs",
            "paint(text,ops) Applies change(text,op) to each op in ops in order. Return the final state.",
            "import {change} from './change.mjs';export function paint(s,ops){return ops.reduce(change,s)}",
        ),
    ],
    [(0, ["ab", "flip"], "ba"), (0, ["ba", "drop"], "a"), (0, ["a", "!"], "a!")],
    [
        (1, ["ab", ["flip", "drop", "!"]], "a!"),
        (1, ["", ["drop", "a"]], "a"),
        (1, ["ok", []], "ok"),
        (0, ["", "flip"], ""),
    ],
    ("ops.reduce", "ops.slice(0,2).reduce"),
)

if __name__ == "__main__":
    decisions.main(TASKS, CONTROLS)
