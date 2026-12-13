"""Third cohort. Probes are computed from an independent specification before either run."""
import itertools
import random
import runpy

from tasks import fixture

suite = runpy.run_path(str(fixture / "extended.py"))
for key in ("CASES", "NAMES", "PROBES"):
    suite[key].clear()
python, js = suite["python"], suite["js"]
rng = random.Random(1083)


def limits(times, width, count):
    accepted = []
    for i, t in enumerate(times):
        if sum(t - width < times[j] for j in accepted) < count:
            accepted.append(i)
    return accepted


python("throttle", "accepted", "timestamps, width, count",
       "Process sorted integer timestamps in order. A request at t is accepted if fewer than "
       "count previously accepted requests are in (t-width,t]. Earlier requests at the same time count. "
       "Denied requests have no effect. Return the accepted zero-based indices. Width and count are positive integers.",
       "list(range(len(timestamps)))",
       "[i for i,t in enumerate(timestamps) if sum(x>t-width for x in timestamps[:i]) < count]",
       "__import__('functools').reduce(lambda a,i:a+[i] if len(a)<count or timestamps[i]-timestamps[a[-count]]>=width "
       "else a,range(len(timestamps)),[])",
       ([[5],3,1],[0]), [([a,w,k],limits(a,w,k)) for a,w,k in
       [([],1,1),([0,1,2,3],2,1),([1,1,1,2],1,2),([0,1,2,3,4],3,2)]
       + [(sorted(rng.choices(range(-5,12),k=12)),rng.randint(1,5),rng.randint(1,3)) for _ in range(12)]])

js("releases", "versions",
   "Return the largest stable version as its original string or null. Valid versions consist of "
   "three dot-separated nonnegative decimal integers, each 1 to 25 digits. No leading zeroes except "
   "zero itself. Ignore every other string. Compare components as exact integers left to right.",
   "versions.slice().sort().pop()??null",
   "versions.filter(v=>/^((0|[1-9][0-9]{0,24})\\.){2}(0|[1-9][0-9]{0,24})$/.test(v)).sort((a,b)=>"
   "a.split('.')[0]-b.split('.')[0]||a.split('.')[1]-b.split('.')[1]||a.split('.')[2]-b.split('.')[2]).pop()??null",
   "versions.filter(x=>x.split('.').length===3&&x.split('.').every(v=>/^(0|[1-9][0-9]{0,24})$/.test(v)))"
   ".sort((x,y)=>{let a=x.split('.'),b=y.split('.');for(let i=0;i<3;i++){if(a[i]!==b[i])"
   "return a[i].length-b[i].length||(a[i]<b[i]?-1:1)}return 0}).pop()??null",
   ([['1.0.0']],'1.0.0'), [([v],w) for v,w in [
       ([],None),(['1.02.0','v1.0.0','1.2.3-rc1','0.1','1.2.3.4'],None),
       (['1.2.20','1.2.9','1.2.03'],'1.2.20'),(['2.0.1','10.0.0','9.9.4'],'10.0.0'),
       (['1.9007199254740993.0','1.9007199254740992.5'],'1.9007199254740993.0'),
       (['0.0.0','1'*26+'.0.0'],'0.0.0'),(['2.3.9','2.11.0','2.11.1'],'2.11.1')]])


def bands(usage, tiers):
    return sum(next(price for end,price in tiers if i < end) for i in range(min(usage,tiers[-1][0])))


python("metering", "cost", "usage, tiers",
       "Calculate graduated pricing for nonnegative integer usage. Tiers are a nonempty ordered list "
       "of [cumulative limit, cents per unit] with strictly increasing positive limits. Each rate applies "
       "to units above the previous limit through this limit inclusive. Units beyond the final tier are free. "
       "Return integer cents.",
       "usage*tiers[0][1]", "min(usage,tiers[-1][0])*next((p for end,p in tiers if usage<=end),tiers[-1][1])",
       "sum(max(0,min(usage,end)-(tiers[i-1][0] if i else 0))*p for i,(end,p) in enumerate(tiers))",
       ([1,[[5,2]]],2), [([u,t],bands(u,t)) for t in [[[2,3],[5,1]],[[1,0],[7,2],[12,0],[14,1]],[[3,5]]]
                         for u in [0,1,2,3,4,5,7,12,14,15,42]])

js("clip", "text, limit",
   "Clip text to at most limit UTF-8 bytes. If it fits return it unchanged. Otherwise return the longest "
   "prefix followed by a single … that fits in the budget including that character. Return an empty "
   "string if the ellipsis cannot fit. Preserve whole Unicode code points. Input is valid Unicode "
   "and limit is a nonnegative integer.",
   "text.slice(0,limit)", "Buffer.byteLength(text)<=limit?text:limit<3?'':text.slice(0,limit-3)+'…'",
   "Buffer.byteLength(text)<=limit?text:limit<3?'':Array.from(text).reduce((a,c,i,v)=>"
   "Buffer.byteLength(v.slice(0,i+1).join(''))<=limit-3?a+c:a,'')+'…'",
   (['ok',2],'ok'), [([t,n], t if len(t.encode())<=n else '' if n<3 else t.encode()[:n-3].decode('utf8','ignore')+'…')
                     for t in ['','世界','a🎉bcdef','é😃你好a','abcdef','😀😀😀😀'] for n in range(16)])


def merge(changes):
    result = {}
    for key, value in changes:
        if value is None:
            result.pop(key,None)
        else:
            result[key] = value
    return list(result.items())


edits = [[rng.choice('abcd'),rng.choice([None,'',0,False,'ok',5])] for _ in range(20)]
python("overrides", "effective", "changes",
       "Apply [string key, value] changes in order. None deletes the key if present. All other values "
       "including False, zero and empty strings are valid. Replacing a live value preserves its position. "
       "Reinserting a deleted key puts it last. Return a list of two-element lists in that order.",
       "changes", "[[k,v] for k,v in dict(changes).items() if v is not None]",
       "[[k,v] for k,v in sorted(dict(changes).items(),key=lambda kv:next(i for i,(x,y) in enumerate(changes) "
       "if x==kv[0] and y is not None and [x,None] not in changes[i:]) if kv[1] is not None else -1) if v is not None]",
       ([[['a',1]]],[['a',1]]), [([a],[list(p) for p in merge(a)]) for a in
       [[['x',1],['y',2],['x',None],['x',0]],[['z',False],['y',''],['z','']]] + [edits[:i] for i in range(21)]])


def unique_pairs(records):
    seen = set()
    return [i for i,p in enumerate(records) if (k:=tuple(p)) not in seen and not seen.add(k)]


js("sessions", "pairs",
   "Return the zero-based indices of the first occurrence of each distinct [tenant, user] pair in input order. "
   "Both components are arbitrary case-sensitive strings. Either can be empty or contain any punctuation "
   "including separators. Equality requires both components to match exactly.",
   "pairs.map((_,i)=>i)",
   "pairs.flatMap(([a,b],i)=>pairs.findIndex(([x,y])=>x+':'+y===a+':'+b)===i?[i]:[])",
   "pairs.flatMap(([a,b],i)=>pairs.findIndex(([x,y])=>x===a&&y===b)===i?[i]:[])",
   ([[['a','b']]],[0]), [([a],unique_pairs(a)) for a in [[],[['a','b'],['a','b'],['b','a']],
       [['',''],['a',''],['','A'],['','a'],['','']]]+[[['a'+c+'b','c'],['a','b'+c+'c'],['a'+c+'b','c']]
       for c in [':','|',',','/','-','_','\0','::','@','#']]])

python("streak", "longest", "days, gap",
       "Given unsorted integer day numbers, return the greatest number of distinct recorded days in any "
       "interval with at most gap missing days in total. Gap is a nonnegative integer. Duplicate days count "
       "once. Empty input returns zero.",
       "len(set(days))", "max((sum(a<=x<=a+gap+1 for x in set(days)) for a in days),default=0)",
       "max((j-i+1 for i,a in enumerate(sorted(set(days))) for j,b in enumerate(sorted(set(days))) "
       "if j>=i and b-a-j+i<=gap),default=0)",
       ([[3],0],1), [([d,g],max([0]+[len(h) for n in range(1,len(set(d))+1)
                         for h in itertools.combinations(set(d),n) if max(h)-min(h)+1-n<=g]))
       for d in [[],[0,1,2,3],[2,0,4,4,6],[-1,8,4,5,1,0,3],[9,1,3,7,4,5,7,5]] for g in [0,1,2,4]])

js("retries", "values, threshold",
   "Return the first zero-based index where the running sum of values reaches or exceeds the integer threshold. "
   "Return null if it never does. Check after adding each value, never before the first. Values and threshold "
   "can be negative. Inputs are safe integers but running totals can exceed JavaScript safe integer range. "
   "Compute exact sums.",
   "values.findIndex(v=>v>=threshold)",
   "{let s=0;for(let i=0;i<values.length;i++){s+=values[i];if(s>=threshold)return i}return null}",
   "{let s=0n;for(let i=0;i<values.length;i++)if((s+=BigInt(values[i]))>=BigInt(threshold))return i;return null}",
   ([[3],3],0), [([v,t],next((i for i,x in enumerate(itertools.accumulate(v)) if x>=t),None))
                 for v,t in [([],0),([1,2,3],3),([-2,1],-1),([0],1),([-9007199254740991,-2,9007199254740991,1],0),
                             ([-3,-5,8,8],0),([-2,-2],0),([1,2,-9,1,9],4)]])

python("pool", "capacity", "windows",
       "Each row is [start, end, units] with integer start <= end and positive integer units. "
       "Return peak simultaneous units across all windows. Endpoints are half-open [start,end). "
       "Ignore zero-length windows. Rows can be unsorted, repeated and overlapping. Empty input returns zero.",
       "sum(r[2] for r in windows)", "max((sum(n for a,b,n in windows if a<=t<=b) for t,_,_ in windows),default=0)",
       "max((sum(n for a,b,n in windows if a<=t<b) for t,_,_ in windows),default=0)",
       ([[[1,2,3]]],3), [([w],max(sum(n for a,b,n in w if i in range(a,b)) for i in range(-5,12)))
       for w in [[],[[0,2,3],[2,5,5]],[[0,0,9]],[[2,6,2],[1,3,8],[2,6,2]],[[1,4,8],[-3,-2,9],[2,2,4]]]])

js("batching", "sizes, limit",
   "Group positive integer item sizes in order into batches. Each item goes in the current batch if the sum "
   "would stay at or below the positive limit. Otherwise start a new batch. Oversized items each get their own "
   "batch. Return the array of arrays of sizes. Empty input gives an empty array. No empty batches.",
   "sizes.length?[sizes]:[]", "{let out=[];for(let n of sizes){let b=out.at(-1);if(!b||b.reduce((a,x)=>a+x,0)+n>=limit)"
   "out.push([n]);else b.push(n)}return out}",
   "{let out=[],s=0;for(let n of sizes){if(!out.length||s+n>limit){out.push([]);s=0}out.at(-1).push(n);s+=n}return out}",
   ([[2],5],[[2]]), [([v,k],ans) for v,k,ans in [
       ([],1,[]),([2,3,5,7,1,4],5,[[2,3],[5],[7],[1,4]]),([6,6,6],4,[[6],[6],[6]]),
       ([1,1,1,1],2,[[1,1],[1,1]]),([3,4,5,1],6,[[3],[4],[5,1]])]])

TASKS = tuple(suite["CASES"])


def install(trial):
    trial.CASES.update(suite["CASES"])
    trial.NAMES.update({task: task for task in TASKS})
    trial.PROBES.update(suite["PROBES"])
