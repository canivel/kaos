"""Post-freeze confirmation. Six unchanged legacy prompts and six new problems."""

import runpy

from tasks import fixture

legacy = runpy.run_path(str(fixture / "trial.py"))
legacy["use_followup"]()
suite = runpy.run_path(str(fixture / "extended.py"))
for key in ("CASES", "NAMES", "PROBES"):
    suite[key].clear()

# Give the existing Python invoice a distinct archive key. The project, task
# text, command, and tests are unchanged. The transfer set has invoice.js.
for alias, name in (
    ("delivery", "delivery"),
    ("backoff", "backoff"),
    ("discount", "invoice"),
    ("labels", "labels"),
    ("playlist", "playlist"),
    ("calendar", "calendar"),
):
    suite["CASES"][alias] = legacy["CASES"][legacy["NAMES"][name]]
    suite["PROBES"][alias] = legacy["PROBES"][name]

python, js = suite["python"], suite["js"]

python(
    "builds",
    "order",
    "jobs",
    "The input is a dictionary from build name to a list of prerequisite names. Every prerequisite "
    "exists. Return a valid build order by repeatedly choosing the alphabetically smallest currently "
    "available job. On any cycle return None, even if some jobs can run.",
    "sorted(jobs)",
    "sorted(jobs,key=lambda k:(len(jobs[k]),k))",
    "next((list(p) for p in __import__('itertools').permutations(sorted(jobs)) if "
    "all(p.index(x)<p.index(k) for k in jobs for x in jobs[k])),None)",
    ([{"a": []}], ["a"]),
    [
        ([{}], []),
        ([{"c": [], "a": ["b"], "b": []}], ["b", "a", "c"]),
        ([{"c": [], "a": ["b"], "b": ["a"]}], None),
        ([{"a": ["a"]}], None),
        ([{"d": ["a", "b"], "a": ["z"], "b": ["a"], "z": []}], ["z", "a", "b", "d"]),
        ([{"a": ["b", "b"], "b": []}], ["b", "a"]),
    ],
)

js(
    "counters",
    "samples, ceiling",
    "A device reports an integer counter from zero through ceiling inclusive. Each sample is an integer or "
    "null. Ignore null readings. Count the total increments between successive valid samples assuming a "
    "single wrap from ceiling to zero whenever a reading decreases. The first valid sample adds nothing.",
    "samples.at(-1)-samples[0]||0",
    "samples.filter(x=>x!=null).reduce((s,n,i,a)=>i?s+(n-a[i-1]+ceiling)%ceiling:s,0)",
    "samples.filter(x=>x!==null).reduce((s,n,i,a)=>i?s+n-a[i-1]+(n<a[i-1]?ceiling+1:0):0,0)",
    ([[0, 1], 9], 1),
    [
        ([[8, 9, 0, 1], 9], 3),
        ([[], 9], 0),
        ([[None, 5, None, 2, 2, 0], 5], 7),
        ([[1, None, 0], 1], 1),
        ([[None], 7], 0),
        ([[0, 9, 0, 9, 1], 9], 21),
    ],
)

python(
    "versions",
    "visible",
    "rows, as_of",
    "Each row is [document, timestamp, value]. Timestamps are integer seconds. Return a dictionary "
    "of the latest value per document at or before as_of. Rows may be out of order. Later input wins "
    "when timestamps match. Exclude documents whose winning value is None.",
    "{d:v for d,t,v in rows if t<=as_of and v is not None}",
    "{d:v for d,t,v in sorted(rows,key=lambda r:r[1]) if t<=as_of and v is not None}",
    "{k:v for k,v in {d:v for d,t,v in sorted(rows,key=lambda r:r[1]) if t<=as_of}.items() if v is not None}",
    ([[["x", 2, 3]], 2], {"x": 3}),
    [
        ([[], 8], {}),
        ([[["x", 3, 1], ["x", 2, 2], ["x", 4, 3]], 3], {"x": 1}),
        ([[["a", 0, 5], ["a", 0, None], ["b", 0, 0]], 0], {"b": 0}),
        ([[["d", 5, None], ["d", 7, "yes"], ["c", 2, False]], 7], {"d": "yes", "c": False}),
        ([[["p", 2, "yes"], ["p", 3, None]], 4], {}),
    ],
)

js(
    "percentile",
    "samples, p",
    "Return the nearest-rank percentile of a list of finite integers. Sort ascending numerically. "
    "Rank is ceil(p times sample count divided by 100), counting from one, with a minimum rank of one. "
    "p is an integer from 0 through 100. Return null for an empty list.",
    "samples[0]??null",
    "samples.slice().sort()[Math.max(0,Math.ceil(p*samples.length/100)-1)]??null",
    "samples.slice().sort((a,b)=>a-b)[Math.max(0,Math.ceil(p*samples.length/100)-1)]??null",
    ([[4], 80], 4),
    [
        ([[], 0], None),
        ([[8, 10, 2, 20], 50], 8),
        ([[8, 10, 2, 20], 51], 10),
        ([[8, 10, 2, 20], 0], 2),
        ([[-4, -2, 4, 2, 22], 100], 22),
        ([[3, 2, 2, 1], 75], 2),
    ],
)

python(
    "cutoff",
    "deadline",
    "day, delay, closed",
    "Days are nonnegative integers. Day zero is Monday. Saturday, Sunday and days listed in closed "
    "are nonworking days. Return the day after advancing delay working days, starting the count on the "
    "day following day. For delay zero, return day even on a nonworking day. Delay is nonnegative.",
    "day+delay",
    "day if not delay else [i for i in range(day+1,day+100) if i%7<5][delay-1]",
    "day if not delay else [i for i in range(day+1,day+8*(delay+len(closed)+1)) "
    "if i%7<5 and i not in closed][delay-1]",
    ([0, 1, []], 1),
    [
        ([4, 1, []], 7),
        ([4, 1, [7, 8]], 9),
        ([5, 0, [5]], 5),
        ([5, 1, []], 7),
        ([0, 5, [2, 2, 5]], 8),
        ([6, 2, [7, 9]], 10),
        ([7, 1, [7]], 8),
    ],
)

js(
    "patches",
    "base, edits",
    "Apply edits [start, end, replacement] to an ASCII string. Offsets are half-open and refer to the "
    "original string. Edits may be unsorted. All have 0 <= start < end <= base length. Return null for "
    "overlapping edits. Adjacent edits are valid. Return the edited string otherwise.",
    "base",
    "{let p=0,s='';for(let [a,b,x] of edits.slice().sort((a,b)=>a[0]-b[0])){if(p&&a<=p)return null;"
    "s+=base.slice(p,a)+x;p=b}return s+base.slice(p)}",
    "{let p=base.length,s='';for(let [a,b,x] of edits.slice().sort((a,b)=>b[0]-a[0])){if(b>p)return null;"
    "s=x+base.slice(b,p)+s;p=a}return base.slice(0,p)+s}",
    (["abc", []], "abc"),
    [
        (["abcdef", [[3, 5, "X"], [0, 2, "123"]]], "123cXf"),
        (["abc", [[0, 1, "x"], [1, 3, "y"]]], "xy"),
        (["", []], ""),
        (["abc", [[0, 2, ""], [1, 3, ""]]], None),
        (["abcd", [[1, 2, ""], [1, 4, "z"]]], None),
        (["ab", [[0, 2, ""]]], ""),
    ],
)

TASKS = tuple(suite["CASES"])


def install(trial):
    trial.CASES.update(suite["CASES"])
    trial.NAMES.update({task: task for task in TASKS})
    trial.PROBES.update(suite["PROBES"])
