"""Private 24-project holdout. Keep solutions, tests and mutants outside the project."""

from functools import partial

import decisions
from project_cases import project

TASKS = {}
CONTROLS = {}
task = partial(project, TASKS, CONTROLS)

task(
    "stencil",
    "imaging",
    "Extract the brightest square from a rectangular grayscale image.",
    [
        (
            "light.py",
            "light(grid,r,c,k) returns sum of the k by k square at valid top left r,c. Pixel values are integers 0 to 255.",
            """def light(grid,r,c,k):
    return sum(sum(row[c:c+k]) for row in grid[r:r+k])""",
        ),
        (
            "patch.py",
            "patch(grid,k) uses light. Return [row,column,sum] of the brightest full k by k patch, breaking ties by smallest row then smallest column. k is positive. Return None if none fits.",
            """from light import light
def patch(grid,k):
    return min(([r,c,light(grid,r,c,k)] for r in range(len(grid)-k+1) for c in range(len(grid[0])-k+1)),key=lambda t:(-t[2],t[0],t[1]),default=None)""",
        ),
    ],
    (1, [[[1, 2, 6], [0, 1, 4]], 2], [0, 1, 13]),
    [
        (0, [[[1, 2], [3, 4]], 1, 1, 1], 4),
        (1, [[[1, 7], [7, 0]], 1], [0, 1, 7]),
        (1, [[[2, 3, 2], [5, 1, 5]], 2], [0, 0, 11]),
        (1, [[], 1], None),
        (1, [[[3]], 2], None),
    ],
    ("t[0],t[1]", "t[1],t[0]"),
    {
        "light.py": "def light(grid,r,c,k): return grid[r][c]\n",
        "patch.py": "from light import light\ndef patch(grid,k): return [0,0,light(grid,0,0,k)]\n",
    },
)

task(
    "transit",
    "transport",
    "Compute wait times for a daily shuttle service.",
    [
        (
            "clock.mjs",
            "minute(s) converts a valid 24 hour HH:MM string to minutes since midnight.",
            """export function minute(s){let [h,m]=s.split(':').map(Number);return h*60+m}""",
        ),
        (
            "bus.mjs",
            "nextBus(times,now) uses minute on departure strings and current time. Return [departure string,minutes to wait] for next service, including now. Wrap to tomorrow. Times may be unsorted. Return null for no service.",
            """import {minute} from './clock.mjs'
export function nextBus(times,now){let a=null;for(const t of times){let d=minute(t)-minute(now);if(d<0)d+=1440;if(!a||d<a[1])a=[t,d]}return a}""",
        ),
    ],
    (1, [["10:00", "12:00"], "11:45"], ["12:00", 15]),
    [
        (0, ["23:59"], 1439),
        (1, [["01:00", "00:10"], "23:50"], ["00:10", 20]),
        (1, [["10:01", "10:00"], "10:00"], ["10:00", 0]),
        (1, [[], "00:00"], None),
    ],
    ("d<0", "d<=0"),
)

task(
    "rangeset",
    "scheduling",
    "Find free time in a room reservation calendar.",
    [
        (
            "clip.py",
            "clip(spans,n) clips integer [start,end) intervals to [0,n). Drop empty or reversed spans. Return sorted pairs. n is positive.",
            """def clip(spans,n):
    return sorted([[max(0,a),min(n,b)] for a,b in spans if max(0,a)<min(n,b)])""",
        ),
        (
            "vacancy.py",
            "free(spans,n,k) uses clip. Return sorted maximal unreserved [start,end] pairs of length at least k inside [0,n). Reservations can overlap. k is a positive integer.",
            """from clip import clip
def free(spans,n,k):
    pos=0
    gaps=[]
    for a,b in clip(spans,n)+[[n,n]]:
        if a-pos>=k:gaps.append([pos,a])
        pos=max(pos,b)
    return gaps""",
        ),
    ],
    (1, [[[2, 4]], 8, 1], [[0, 2], [4, 8]]),
    [
        (0, [[[4, 9], [-3, 1], [2, 2], [1, 0]], 5], [[0, 1], [4, 5]]),
        (1, [[[1, 6], [2, 3], [8, 10]], 10, 2], [[6, 8]]),
        (1, [[], 4, 4], [[0, 4]]),
        (1, [[[-1, 9]], 7, 1], []),
    ],
    ("pos=max(pos,b)", "pos=b"),
)

task(
    "repeater",
    "communications",
    "Compress a stream of symbols into bounded runs.",
    [
        (
            "runs.mjs",
            "runs(text) returns [character,count] pairs for maximal consecutive runs in an ASCII string. Case sensitive.",
            """export function runs(text){const out=[];for(const c of text){if(out.at(-1)?.[0]===c)out.at(-1)[1]++;else out.push([c,1])}return out}""",
        ),
        (
            "chunks.mjs",
            "chunks(text,k) uses runs. Split each run longer than positive integer k into full groups of k and then any nonempty remainder. Return [character,count] pairs in original order.",
            """import {runs} from './runs.mjs'
export function chunks(text,k){let out=[];for(let [c,n] of runs(text)){while(n>k){out.push([c,k]);n-=k}if(n>0)out.push([c,n])}return out}""",
        ),
    ],
    (1, ["aaaab", 3], [["a", 3], ["a", 1], ["b", 1]]),
    [
        (0, ["aAa"], [["a", 1], ["A", 1], ["a", 1]]),
        (1, ["aaAAaaa", 2], [["a", 2], ["A", 2], ["a", 2], ["a", 1]]),
        (1, ["", 1], []),
        (1, ["xxxx", 1], [["x", 1]] * 4),
    ],
    ("?.[0]===c", "?.[0]?.toLowerCase()===c.toLowerCase()"),
    {
        "runs.mjs": "export function runs(t){return t.split('').map(c=>[c,1])}\n",
        "chunks.mjs": "import {runs} from './runs.mjs';export function chunks(t,k){return runs(t)}\n",
    },
)

task(
    "routecost",
    "routing",
    "Find the cheapest fare with at most a given number of flights.",
    [
        (
            "legs.py",
            "legs(routes) takes [source,destination,cost] rows with string cities and positive integer fares. Return dict from origin to dict of destination to lowest direct fare.",
            """def legs(routes):
    d={}
    for a,b,p in routes:
        v=d.setdefault(a,{})
        v[b]=min(v.get(b,p),p)
    return d""",
        ),
        (
            "fare.py",
            "fare(routes,start,end,n) uses legs. Return minimum total fare using at most n flights. Return None when unreachable. Zero flights cost 0 from a city to itself. n is an integer 0 to 20.",
            """from legs import legs
def fare(routes,start,end,n):
    best={start:0}
    adj=legs(routes)
    for _ in range(n):
        for a,p in list(best.items()):
            for b,v in adj.get(a,{}).items():best[b]=min(best.get(b,p+v),p+v)
    return best.get(end)""",
        ),
    ],
    (1, [[["a", "b", 5], ["b", "c", 2]], "a", "c", 2], 7),
    [
        (0, [[["x", "y", 3], ["x", "y", 5]]], {"x": {"y": 3}}),
        (1, [[["x", "y", 3], ["x", "y", 6]], "x", "y", 1], 3),
        (1, [[["a", "c", 8], ["a", "b", 2], ["b", "c", 3]], "a", "c", 1], 8),
        (1, [[], "x", "x", 0], 0),
        (1, [[], "x", "y", 4], None),
    ],
    ("min(v.get(b,p),p)", "p"),
    {
        "legs.py": "def legs(routes): return {a:{b:c} for a,b,c in routes}\n",
        "fare.py": "from legs import legs\ndef fare(routes,start,end,n):return legs(routes).get(start,{}).get(end)\n",
    },
)

task(
    "quartile",
    "statistics",
    "Report a nearest-rank percentile from weighted observations.",
    [
        (
            "hist.mjs",
            "hist(rows) takes [integer value,integer frequency] pairs. Ignore nonpositive frequencies, sum counts for repeated values. Return [value,count] pairs in ascending numeric order.",
            """export function hist(rows){let m=new Map;for(let [v,n] of rows)if(n>0)m.set(v,(m.get(v)||0)+n);return [...m].sort((a,b)=>a[0]-b[0])}""",
        ),
        (
            "quant.mjs",
            "quant(rows,p) uses hist. Return the smallest value whose cumulative count reaches at least p percent of the total. p is an integer from 1 to 100. Return null if empty.",
            """import {hist} from './hist.mjs'
export function quant(rows,p){let a=hist(rows),total=a.reduce((s,r)=>s+r[1],0),n=0;for(let [v,c] of a){n+=c;if(n*100>=total*p)return v}return null}""",
        ),
    ],
    (1, [[[3, 2], [1, 1]], 50], 3),
    [
        (0, [[[10, 2], [2, 1], [10, 3], [2, -1]]], [[2, 1], [10, 5]]),
        (1, [[[5, 2], [3, 2]], 50], 3),
        (1, [[[-2, 0]], 100], None),
        (1, [[[4, 1]], 100], 4),
    ],
    ("100>=total", "100>total"),
)

task(
    "ordinal",
    "publishing",
    "Build a competition scoreboard with shared ranks.",
    [
        (
            "places.py",
            "places(scores) returns competition ranks for a list of integer scores in input order. Rank equals one plus number of strictly higher scores.",
            """def places(scores):
    return [1+sum(s>v for s in scores) for v in scores]""",
        ),
        (
            "board.py",
            "board(rows,k) uses places. From [name,score] rows with distinct ASCII names return [rank,name] pairs up to and including rank k, ordered by rank then name. k is nonnegative.",
            """from places import places
def board(rows,k):
    ranks=places([s for _,s in rows])
    return sorted([r,name] for r,(name,_) in zip(ranks,rows) if r<=k)""",
        ),
    ],
    (1, [[["x", 1], ["y", 3]], 2], [[1, "y"], [2, "x"]]),
    [
        (0, [[3, 3, -1, 0]], [1, 1, 4, 3]),
        (1, [[["z", 4], ["a", 4], ["b", 2]], 2], [[1, "a"], [1, "z"]]),
        (1, [[], 3], []),
        (1, [[["d", 0]], 0], []),
    ],
    ("for s in scores)", "for s in set(scores))"),
)

task(
    "balances",
    "inventory",
    "Reconcile inventory changes for a store.",
    [
        (
            "change.mjs",
            "change(rows) sums signed integer deltas per string SKU from [sku,delta] pairs. Return pairs in order of first appearance, including zero totals.",
            """export function change(rows){let m=new Map;for(let [id,d] of rows)m.set(id,(m.get(id)||0)+d);return [...m]}""",
        ),
        (
            "order.mjs",
            "order(rows,floor) uses change. For each SKU with final stock below integer floor return [sku,amount needed to reach floor]. Order by amount descending then ASCII SKU ascending.",
            """import {change} from './change.mjs'
export function order(rows,floor){return change(rows).filter(x=>x[1]<floor).map(([id,d])=>[id,floor-d]).sort((a,b)=>b[1]-a[1]||(a[0]<b[0]?-1:1))}""",
        ),
    ],
    (1, [[["A", 1], ["B", 3], ["A", 1]], 4], [["A", 2], ["B", 1]]),
    [
        (0, [[["z", 2], ["a", 0], ["z", -2]]], [["z", 0], ["a", 0]]),
        (1, [[["q", 2], ["x", 4], ["a", 2]], 4], [["a", 2], ["q", 2]]),
        (1, [[["k", -3]], 0], [["k", 3]]),
        (1, [[], 1], []),
    ],
    ("x[1]<floor", "x[1]<=floor"),
    {
        "change.mjs": "export function change(rows){return [...new Map(rows)]}\n",
        "order.mjs": "import {change} from './change.mjs';export function order(rows,n){return change(rows).map(([s,v])=>[s,n-v])}\n",
    },
)

task(
    "expression",
    "configuration",
    "Resolve chained variable references in a configuration file.",
    [
        (
            "refs.py",
            "refs(s) lists names of all dollar-prefixed variables in a string in appearance order, including repeats. Names consist of one or more ASCII uppercase letters. Use longest match. Other characters are literal.",
            """import re
def refs(s):return re.findall(r'\\$([A-Z]+)',s)""",
        ),
        (
            "expand.py",
            "expand(s,env) uses refs. Recursively replace each variable with its corresponding string in env, a dict keyed by names. Unknown variables remain unchanged. Return None if a reachable cycle exists. No rescanning across concatenated pieces.",
            """from refs import refs
def expand(s,env):
    def go(text,active):
        out=''
        for n in refs(text):
            if n in active:raise ValueError()
            lead,_,text=text.partition('$'+n)
            out+=lead+(go(env[n],active|{n}) if n in env else '$'+n)
        return out+text
    try:return go(s,set())
    except ValueError:return None""",
        ),
    ],
    (1, ["hi $A", {"A": "$B!", "B": "yo"}], "hi yo!"),
    [
        (0, ["$AB$A$AB$z"], ["AB", "A", "AB"]),
        (1, ["$A", {"A": "$B", "B": "$A"}], None),
        (1, ["$A/$X", {"A": "$B$B", "B": "z", "C": "$C"}], "zz/$X"),
        (1, ["$A", {"A": ""}], ""),
    ],
    ("else '$'+n", "else ''"),
    {
        "refs.py": "def refs(s): return [w[1:] for w in s.split() if w.startswith('$')]\n",
        "expand.py": "def expand(s,env):\n    for k,v in env.items(): s=s.replace('$'+k,v,1) if '$'+k in s and k=='A' else s\n    return s\n",
    },
)

task(
    "shelves",
    "caching",
    "Simulate a least-recently-used cache.",
    [
        (
            "touch.mjs",
            "touch(keys,key,cap) returns new list of unique string keys ordered least to most recently used after accessing key. Starting keys are unique and fit nonnegative integer cap. Evict the least recent on overflow.",
            """export function touch(keys,key,cap){if(!cap)return [];return keys.filter(k=>k!==key).concat(key).slice(-cap)}""",
        ),
        (
            "cache.mjs",
            "cache(requests,cap) uses touch. Starting empty, return [hit count,final keys] after accesses in order. Repeated access updates recency.",
            """import {touch} from './touch.mjs'
export function cache(requests,cap){let h=0,a=[];for(const k of requests){if(a.includes(k))h++;a=touch(a,k,cap)}return [h,a]}""",
        ),
    ],
    (1, [["r", "s", "t", "t"], 2], [1, ["s", "t"]]),
    [
        (0, [["x", "y"], "x", 2], ["y", "x"]),
        (1, [["a", "b", "a", "c", "a"], 2], [2, ["c", "a"]]),
        (1, [["z", "z"], 0], [0, []]),
        (1, [[], 1], [0, []]),
    ],
    ("if(!cap)", "if(keys.includes(key))return keys;if(!cap)"),
)

task(
    "anagrams",
    "language",
    "Group dictionary entries into anagram families.",
    [
        (
            "letters.py",
            "letters(word) returns sorted lowercase ASCII letters of word as a string. Ignore all other characters.",
            """def letters(word):return ''.join(sorted(c.lower() for c in word if c.isascii() and c.isalpha()))""",
        ),
        (
            "families.py",
            "families(words) uses letters. Group words by identical nonempty letter key. Return only groups containing at least two distinct original strings. Preserve first appearance of groups and of distinct strings in each group.",
            """from letters import letters
def families(words):
    groups={}
    for w in dict.fromkeys(words):
        k=letters(w)
        if k:groups.setdefault(k,[]).append(w)
    return [v for v in groups.values() if len(v)>=2]""",
        ),
    ],
    (1, [["tea", "dog", "Eat"]], [["tea", "Eat"]]),
    [
        (0, ["3Z-aé3A"], "aaz"),
        (1, [["ba", "ba", "xy", "yx", "ab", "ba"]], [["ba", "ab"], ["xy", "yx"]]),
        (1, [["!", "?", "b", "b"]], []),
        (1, [["C", "c"]], [["C", "c"]]),
    ],
    ("dict.fromkeys(words)", "words"),
)

task(
    "dial",
    "robotics",
    "Move a rotary dial between integer positions using shortest moves.",
    [
        (
            "delta.mjs",
            "delta(a,b,n) returns signed shortest rotation from position a to b on a circular dial with n positions 0 to n-1. Positive is increasing. Use positive on ties. n is a positive integer.",
            """export function delta(a,b,n){let d=(b-a+n)%n;return 2*d>n?d-n:d}""",
        ),
        (
            "turns.mjs",
            "turns(points,n) uses delta for consecutive positions. Return [list of signed rotations,total absolute distance]. Empty or single point gives no rotations.",
            """import {delta} from './delta.mjs'
export function turns(points,n){let a=points.slice(1).map((v,i)=>delta(points[i],v,n));return [a,a.reduce((s,d)=>s+Math.abs(d),0)]}""",
        ),
    ],
    (1, [[1, 4, 0], 5], [[-2, 1], 3]),
    [
        (0, [4, 1, 6], 3),
        (1, [[0, 2, 0, 0], 4], [[2, 2, 0], 4]),
        (1, [[], 1], [[], 0]),
        (1, [[0, 4, 3], 5], [[-1, -1], 2]),
    ],
    ("2*d>n", "2*d>=n"),
    {
        "delta.mjs": "export function delta(a,b,n){return b-a}\n",
        "turns.mjs": "import {delta} from './delta.mjs';export function turns(a,n){let moves=a.slice(1).map((v,i)=>delta(a[i],v,n));return [moves,moves.reduce((s,x)=>s+x,0)]}\n",
    },
)

task(
    "strip",
    "document processing",
    "Render a compact paragraph in a fixed width column.",
    [
        (
            "tokens.py",
            "tokens(text,width) splits text on whitespace. Break each word longer than positive integer width into consecutive pieces of at most width, filling each piece before the next. Return list of pieces.",
            """def tokens(text,width):return [word[i:i+width] for word in text.split() for i in range(0,len(word),width)]""",
        ),
        (
            "layout.py",
            "layout(text,width) uses tokens. Greedily fit as many consecutive pieces per line as possible separated by one space, never exceeding width. Return list of lines, no padding.",
            """from tokens import tokens
def layout(text,width):
    out=[]
    for w in tokens(text,width):
        if out and len(out[-1])+1+len(w)<=width:out[-1]+=' '+w
        else:out.append(w)
    return out""",
        ),
    ],
    (1, ["a bcd ef", 6], ["a bcd", "ef"]),
    [
        (0, ["  abcdefg  d", 3], ["abc", "def", "g", "d"]),
        (1, ["a bb c", 4], ["a bb", "c"]),
        (1, ["abcd e", 3], ["abc", "d e"]),
        (1, ["  ", 1], []),
    ],
    ("len(w)<=width", "len(w)<width"),
    {
        "tokens.py": "def tokens(text,width): return text.split(' ')\n",
        "layout.py": "from tokens import tokens\ndef layout(text,width): return tokens(text,width)\n",
    },
)

task(
    "roller",
    "finance",
    "Calculate rolling drawdown for account balances.",
    [
        (
            "loss.mjs",
            "loss(prices) takes nonnegative integer balances. Return a list of current shortfalls from the highest balance seen so far, including the current one.",
            """export function loss(prices){let p=0;return prices.map(n=>{p=Math.max(p,n);return p-n})}""",
        ),
        (
            "depth.mjs",
            "depth(prices) uses loss. Return [maximum shortfall,first index with that shortfall,first later index back at or above the corresponding peak]. Indices are zero based, use null for missing recovery. If no positive shortfall return null.",
            """import {loss} from './loss.mjs'
export function depth(prices){let a=loss(prices),m=Math.max(...a);if(!(m>0))return null;let i=a.indexOf(m),j=prices.findIndex((p,k)=>k>i&&p>=prices[i]+m);return [m,i,j<0?null:j]}""",
        ),
    ],
    (1, [[2, 8, 3, 9]], [5, 2, 3]),
    [
        (0, [[5, 1, 6, 3]], [0, 4, 0, 3]),
        (1, [[5, 1, 1, 5]], [4, 1, 3]),
        (1, [[2, 1]], [1, 1, None]),
        (1, [[1, 2, 2]], None),
        (1, [[]], None),
    ],
    ("p>=prices", "p>prices"),
)

task(
    "edits",
    "versioning",
    "Summarize file changes compared with an original directory.",
    [
        (
            "diffmap.py",
            "diffmap(old,new) takes dicts from file paths to string content. Return sorted [path,status] pairs for changed paths only. Status is add, remove or edit. Empty string is valid content.",
            """def diffmap(old,new):
    return [[p,'add' if p not in old else 'remove' if p not in new else 'edit'] for p in sorted(old.keys()|new.keys()) if old.get(p)!=new.get(p)]""",
        ),
        (
            "folders.py",
            "folders(old,new) uses diffmap. Count changes by top level folder. Paths have slash separators and no leading slash. Use . for files at root. Return dict mapping changed folders to [add count,remove count,edit count].",
            """from diffmap import diffmap
def folders(old,new):
    out={}
    for p,kind in diffmap(old,new):
        row=out.setdefault(p.split('/')[0] if '/' in p else '.',[0,0,0])
        row[['add','remove','edit'].index(kind)]+=1
    return out""",
        ),
    ],
    (1, [{"a/o": "x"}, {"a/o": "z", "b/t": "1"}], {"a": [0, 0, 1], "b": [1, 0, 0]}),
    [
        (0, [{"b": "", "a": "ok"}, {"c": "", "a": "ok"}], [["b", "remove"], ["c", "add"]]),
        (
            1,
            [{"o": "z", "d/f": ""}, {"o": "", "d/f": "z", "d/q/t": "s"}],
            {".": [0, 0, 1], "d": [1, 0, 1]},
        ),
        (1, [{}, {}], {}),
    ],
    ("old.get(p)!=new.get(p)", "old.get(p,'')!=new.get(p,'')"),
)

task(
    "postfix",
    "calculators",
    "Evaluate arithmetic in reverse Polish notation.",
    [
        (
            "apply.mjs",
            "apply(op,a,b) accepts +, -, * or / and integer operands. Return a op b. Integer division truncates toward zero. Return null for division by zero. Normalize negative zero to zero.",
            """export function apply(op,a,b){if(op==='/')return b===0?null:Math.trunc(a/b)||0;return (op==='+'?a+b:op==='-'?a-b:a*b)||0}""",
        ),
        (
            "evalr.mjs",
            "calc(tokens) uses apply. Tokens are integers or operator strings. Return final integer, or null for invalid operator, division by zero, missing operands or final stack size other than one. Values fit safe integer range.",
            """import {apply} from './apply.mjs'
export function calc(tokens){let s=[];for(let t of tokens){if(Number.isInteger(t)){s.push(t);continue}if(!['+','-','*','/'].includes(t)||s.length<2)return null;let b=s.pop(),v=apply(t,s.pop(),b);if(v===null)return null;s.push(v)}return s.length===1?s[0]:null}""",
        ),
    ],
    (1, [[2, 5, "+", 2, "*"]], 14),
    [
        (0, ["/", -5, 2], -2),
        (1, [[1, 6, "-", 2, "/"]], -2),
        (1, [[3, 0, "/"]], None),
        (1, [[1, 1]], None),
        (1, [["-"]], None),
        (1, [[2, 3, "bad"]], None),
    ],
    ("Math.trunc", "Math.floor"),
    {
        "apply.mjs": "export function apply(op,a,b){return op==='+'?a+b:a-b}\n",
        "evalr.mjs": "import {apply} from './apply.mjs';export function calc(t){return apply(t[2],t[0],t[1])}\n",
    },
)

task(
    "buffering",
    "monitoring",
    "Group activity timestamps into sessions.",
    [
        (
            "sessions.py",
            "sessions(points,gap) accepts unsorted integer timestamps and a nonnegative integer gap. A new session starts only if the gap from previous timestamp exceeds gap. Return sorted [first,last,count] triples, counting repeated points.",
            """def sessions(points,gap):
    out=[]
    for t in sorted(points):
        if not out or t-out[-1][1]>gap:out.append([t,t,1])
        else:out[-1][1:]=[t,out[-1][2]+1]
    return out""",
        ),
        (
            "spent.py",
            "spent(points,gap,minimum) uses sessions. Return [number of qualifying sessions,sum of their durations]. Require at least minimum points per session. Duration is last minus first. minimum is a positive integer.",
            """from sessions import sessions
def spent(points,gap,minimum):
    d=[b-a for a,b,n in sessions(points,gap) if n>=minimum]
    return [len(d),sum(d)]""",
        ),
    ],
    (1, [[1, 2, 10, 11], 3, 2], [2, 2]),
    [
        (0, [[4, 0, 2, 2], 2], [[0, 4, 4]]),
        (1, [[3, 3, 5, 7], 2, 4], [1, 4]),
        (1, [[1, 1], 0, 2], [1, 0]),
        (1, [[], 0, 1], [0, 0]),
    ],
    ("][1]>gap", "][1]>=gap"),
    {
        "sessions.py": "def sessions(points,gap): return [[min(points),max(points),len(points)]] if points else []\n",
        "spent.py": "from sessions import sessions\ndef spent(points,gap,minimum):return [len(sessions(points,gap)),len(points)]\n",
    },
)

task(
    "mirrors",
    "text processing",
    "Compare mirrored symbol strings under a fixed substitution.",
    [
        (
            "mirror.mjs",
            "mirror(s) reverses an ASCII string and swaps each L with R and each U with D, leaving all other characters unchanged.",
            """export function mirror(s){return [...s].reverse().map(c=>({L:'R',R:'L',U:'D',D:'U'})[c]??c).join('')}""",
        ),
        (
            "groups.mjs",
            "classes(values) uses mirror. Map each string to the lexicographically smaller of itself and its mirror. Return [representative,total count] pairs sorted by representative in ASCII order. Include every occurrence.",
            """import {mirror} from './mirror.mjs'
export function classes(values){let m=new Map;for(let v of values){let t=mirror(v);let k=t<v?t:v;m.set(k,(m.get(k)||0)+1)}return [...m.keys()].sort().map(k=>[k,m.get(k)])}""",
        ),
    ],
    (1, [["L", "R", "X"]], [["L", 2], ["X", 1]]),
    [
        (0, ["LUDx"], "xUDR"),
        (1, [["LU", "DR", "DR", ""]], [["", 1], ["DR", 3]]),
        (1, [["LR", "RL"]], [["LR", 1], ["RL", 1]]),
        (1, [[]], []),
    ],
    (".reverse()", ""),
)

task(
    "taxbands",
    "billing",
    "Compute cumulative usage charges using marginal price tiers.",
    [
        (
            "tiers.py",
            "tiers(units,edges) takes a nonnegative integer and strictly increasing positive integer tier endpoints. Return number of units in each tier and final unbounded tier, including zeros.",
            """def tiers(units,edges):
    a=[0]+edges
    return [max(0,min(units,b)-s) for s,b in zip(a,edges+[units])]""",
        ),
        (
            "invoice.py",
            "invoice(usages,edges,rates) uses tiers. Each entry of usages is nonnegative additional units. Return incremental cost for each entry using cumulative consumption. rates are integer cents per unit, one per tier including last.",
            """from tiers import tiers
def invoice(usages,edges,rates):
    total=prior=0
    out=[]
    for u in usages:
        total+=u
        price=sum(x*r for x,r in zip(tiers(total,edges),rates))
        out.append(price-prior)
        prior=price
    return out""",
        ),
    ],
    (1, [[6], [4], [2, 1]], [10]),
    [
        (0, [5, [3, 5, 9]], [3, 2, 0, 0]),
        (1, [[2, 2, 2, 0], [3], [1, 3]], [2, 4, 6, 0]),
        (1, [[0, 1, 2], [], [5]], [0, 5, 10]),
        (1, [[], [5], [1, 0]], []),
    ],
    ("prior=price", "prior=0"),
)

task(
    "linelog",
    "data ingestion",
    "Merge event logs from two collectors.",
    [
        (
            "merge.mjs",
            "merge(a,b) takes two sorted lists of [integer timestamp,string id] pairs. Merge in ascending timestamp order. On ties emit all entries from a first. Preserve order within each source.",
            """export function merge(a,b){return [...a,...b].sort((x,y)=>x[0]-y[0])}""",
        ),
        (
            "recent.mjs",
            "recent(a,b,n) uses merge. Keep the last occurrence of each ID, then return the final n surviving pairs in merged order. n is a nonnegative integer.",
            """import {merge} from './merge.mjs'
export function recent(a,b,n){let m=new Map;for(let r of merge(a,b)){m.delete(r[1]);m.set(r[1],r)}return n?[...m.values()].slice(-n):[]}""",
        ),
    ],
    (1, [[[1, "x"]], [[2, "y"]], 2], [[1, "x"], [2, "y"]]),
    [
        (0, [[[1, "b"], [1, "c"]], [[1, "a"]]], [[1, "b"], [1, "c"], [1, "a"]]),
        (1, [[[1, "x"], [4, "x"]], [[3, "y"]], 1], [[4, "x"]]),
        (1, [[[1, "x"]], [], 0], []),
        (1, [[], [], 4], []),
    ],
    ("m.delete(r[1]);", ""),
    {
        "merge.mjs": "export function merge(a,b){return b.concat(a)}\n",
        "recent.mjs": "import {merge} from './merge.mjs';export function recent(a,b,n){return merge(a,b).slice(0,n)}\n",
    },
)

task(
    "tally",
    "quality assurance",
    "Calculate the longest streak of passing measurements.",
    [
        (
            "flags.py",
            "flags(data,lo,hi) classifies each integer as True when lo <= value <= hi and False otherwise. Missing measurements are None and remain None.",
            """def flags(data,lo,hi):return [None if x is None else lo<=x<=hi for x in data]""",
        ),
        (
            "streak.py",
            "streak(data,lo,hi) uses flags. Return [start index,count] for longest sequence of passes ignoring missing entries. Failing entries reset the streak. Use earliest first pass on ties. Count only passes. Return None for no passes.",
            """from flags import flags
def streak(data,lo,hi):
    best=None
    n=0
    for i,v in enumerate(flags(data,lo,hi)):
        if v is False:n=0
        if v is True:
            if not n:s=i
            n+=1
            if not best or n>best[1]:best=[s,n]
    return best""",
        ),
    ],
    (1, [[0, 3, 4, 9], 1, 5], [1, 2]),
    [
        (0, [[0, 1, None, 5, 6], 1, 5], [False, True, None, True, False]),
        (1, [[None, 1, None, 5, 6, 4, 5], 1, 5], [1, 2]),
        (1, [[5, 5], 5, 5], [0, 2]),
        (1, [[None, 9], 1, 3], None),
    ],
    ("if v is False", "if not v"),
    {
        "flags.py": "def flags(data,lo,hi):return [v>lo for v in data]\n",
        "streak.py": "from flags import flags\ndef streak(data,lo,hi): return [0,sum(flags(data,lo,hi))]\n",
    },
)

task(
    "vending",
    "optimization",
    "Find a minimum coin payment with unlimited coins.",
    [
        (
            "coins.mjs",
            "coins(values) takes integer denominations. Return distinct positive denominations sorted numerically from largest to smallest.",
            """export function coins(values){return [...new Set(values.filter(v=>v>0))].sort((a,b)=>b-a)}""",
        ),
        (
            "pay.mjs",
            "pay(values,n) uses coins. Return fewest coins summing exactly to n as a descending array. Reuse allowed. Prefer the lexicographically largest numeric array on ties. n is an integer from 0 to 500. Return null if impossible.",
            """import {coins} from './coins.mjs'
export function pay(values,n){let a=coins(values),d=[[]];for(let i=1;i<=n;i++){let best=null;for(let c of a)if(d[i-c]&&(!best||1+d[i-c].length<best.length))best=[c,...d[i-c]];d.push(best)}return d[n]}""",
        ),
    ],
    (1, [[3, 1], 6], [3, 3]),
    [
        (0, [[3, 10, 0, -2, 3]], [10, 3]),
        (1, [[1, 3, 4], 6], [3, 3]),
        (1, [[1, 2, 3], 4], [3, 1]),
        (1, [[4, 6], 5], None),
        (1, [[], 0], []),
    ],
    ("length<best", "length<=best"),
)

task(
    "ownership",
    "graph search",
    "Follow chains of task delegation.",
    [
        (
            "links.py",
            "links(rows) takes [employee,delegate] string pairs. Last row per employee wins. An empty delegate cancels that employee's delegation. Return dict of active links.",
            """def links(rows):return {a:b for a,b in dict(rows).items() if b}""",
        ),
        (
            "resolve.py",
            "resolve(rows,starts) uses links. For each employee in starts return final owner with no active link, or None on any cycle along that path. Preserve input order and repetitions.",
            """from links import links
def resolve(rows,starts):
    d=links(rows)
    out=[]
    for s in starts:
        seen=set()
        while s in d and s not in seen:
            seen.add(s)
            s=d[s]
        out.append(None if s in seen else s)
    return out""",
        ),
    ],
    (1, [[["x", "y"], ["y", "z"]], ["x", "z"]], ["z", "z"]),
    [
        (0, [[["a", "b"], ["a", ""], ["b", "c"]]], {"b": "c"}),
        (1, [[["x", "y"], ["y", "x"], ["a", "x"]], ["a", "b", "x", "b"]], [None, "b", None, "b"]),
        (1, [[["a", "b"], ["a", ""]], ["a"]], ["a"]),
        (1, [[["a", "a"]], ["a"]], [None]),
    ],
    ("dict(rows).items()", "rows"),
)

task(
    "canvas",
    "graphics",
    "Composite colored integer spans with later paint covering earlier paint.",
    [
        (
            "paint.mjs",
            "paint(n,rows) returns an array of n pixels initially null. Each [start,end,color] paints integer indices start inclusive to end exclusive, clipped to the array. Later rows overwrite earlier paint. Colors are strings including empty. n is nonnegative.",
            """export function paint(n,rows){let a=Array(n).fill(null);for(let [l,r,v] of rows)for(let i=Math.max(0,l);i<Math.min(n,r);i++)a[i]=v;return a}""",
        ),
        (
            "regions.mjs",
            "regions(n,rows) uses paint. Return maximal contiguous non-null single-color spans as [start,end,color] with end exclusive in left to right order. Skip unpainted pixels.",
            """import {paint} from './paint.mjs'
export function regions(n,rows){let pixels=paint(n,rows),out=[];for(let i=0;i<n;){let v=pixels[i],j=i+1;while(j<n&&pixels[j]===v)j++;if(v!==null)out.push([i,j,v]);i=j}return out}""",
        ),
    ],
    (1, [4, [[0, 3, "x"], [2, 4, "y"]]], [[0, 2, "x"], [2, 4, "y"]]),
    [
        (0, [3, [[-4, 1, "r"], [2, 9, "b"]]], ["r", None, "b"]),
        (1, [4, [[0, 2, ""], [1, 3, ""]]], [[0, 3, ""]]),
        (1, [5, [[0, 5, "a"], [2, 3, "b"]]], [[0, 2, "a"], [2, 3, "b"], [3, 5, "a"]]),
        (1, [0, []], []),
    ],
    ("v!==null", "v"),
    {
        "paint.mjs": "export function paint(n,rows){let a=Array(n).fill(null);for(let [l,r,v] of rows)a.fill(v,l,r);return a}\n",
        "regions.mjs": "export function regions(n,rows){return rows.map(r=>r.slice())}\n",
    },
)

if __name__ == "__main__":
    decisions.main(TASKS, CONTROLS)
