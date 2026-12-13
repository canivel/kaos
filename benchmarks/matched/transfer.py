"""Additional projects for a one-shot transfer check. Never include in tuning."""
import runpy

from tasks import fixture

suite = runpy.run_path(str(fixture / "extended.py"))
for key in ("CASES", "NAMES", "PROBES"):
    suite[key].clear()
python, js = suite["python"], suite["js"]

python("inventory", "summarize", "rows",
       "Rows are [warehouse, sku, count]. For each warehouse and SKU, the LAST row replaces "
       "earlier counts even if it says zero. Sum those current counts across warehouses per SKU. "
       "Keep SKUs with a zero total. Return a dictionary.",
       "{s:n for w,s,n in rows}", "{s:sum(n for _,k,n in rows if s==k) for _,s,_ in rows}",
       "{k:sum(v for (_,s),v in {(w,s):n for w,s,n in rows}.items() if k==s) for _,k,_ in rows}",
       ([[['east', 'x', 3]]], {'x': 3}),
       [([[]], {}), ([[['a','X',4],['b','X',7],['a','X',0],['c','Y',0]]], {'X':7,'Y':0}),
        ([[['a','x',5],['a','y',2],['b','x',6],['a','x',1]]], {'x':7,'y':2})])

js("rollout", "percent, buckets",
   "Return the indices of buckets strictly below the given percentage. Buckets are integers "
   "from 0 to 99. Clamp the percentage to 0 through 100. Preserve input order and repeats by index.",
   "buckets.map((b,i)=>i)", "buckets.flatMap((b,i)=>b<=percent?[i]:[])",
   "buckets.flatMap((b,i)=>b<Math.max(0, Math.min(percent,100))?[i]:[])",
   ([100,[1]], [0]), [([0,[0,2]],[]), ([-3,[1]],[]), ([30,[30,29,0,30,29]],[1,2,4]),
                       ([102,[99,0,99]],[0,1,2]), ([55,[]],[])])

python("schedule", "free_minutes", "busy, end",
       "Business hours are [0, end) in minutes. Return the number of free minutes after "
       "clipping busy intervals to business hours. Intervals are half-open [start, stop), can "
       "be unsorted, and may overlap. Do not count an occupied minute twice.",
       "end - sum(b-a for a,b in busy)", "end - sum(max(0,min(end,b)-max(0,a)) for a,b in busy)",
       "sum(not any(a<=i<b for a,b in busy) for i in range(end))",
       ([[[2,5]],10], 7), [([[],60],60), ([[[4,10],[2,8],[8,9]],15],7),
                            ([[[-4,2],[1,5],[9,15]],10],4), ([[[-5,-2],[14,20]],10],10),
                            ([[[0,5],[5,10],[0,8]],10],0)])

js("invoice", "lines, taxBp",
   "Each line is a nonnegative integer amount in cents. Round the tax on EACH line to the nearest "
   "cent with exact halves rounded up. taxBp is an integer number of basis points, 10000 per unit. "
   "Return the total including tax. All intermediate integers are safe.",
   "lines.reduce((a,b)=>a+b,0)", "Math.round(lines.reduce((a,b)=>a+b,0)*(10000+taxBp)/10000)",
   "lines.reduce((a,n)=>a+n+Math.floor((n*taxBp+5000)/10000),0)",
   ([[5],0],5), [([[],800],0), ([[5,5,5],1000],18), ([[1,1],5000],4), ([[49,50,51],100],152),
                 ([[499,200,1],825],758)])

python("pagination", "window", "ids, cursor, size",
       "Given ascending distinct integer IDs, return up to size IDs strictly greater than cursor. "
       "The cursor may be missing from ids. None means start at the beginning. Return an empty "
       "list for nonpositive size.",
       "ids[:size]", "[x for x in ids if cursor is None or x>=cursor][:max(0,size)]",
       "[x for x in ids if cursor is None or x>cursor][:max(0,size)]",
       ([[1,3],None,1],[1]), [([[],4,1],[]), ([[0,2,9],0,2],[2,9]), ([[1,3,7],2,1],[3]),
                             ([[1,2,5],None,-1],[]), ([[1,2],7,4],[]), ([[-2,-1,0],-1,1],[0])])

js("messages", "rows",
   "Rows have string fields id and channel, integer revision and boolean deleted. For each "
   "(channel, id) keep the highest revision, using the last row to break a tie. Then discard "
   "deleted winners. Return the remaining rows in their original input order.",
   "rows.filter(r=>!r.deleted)",
   "rows.filter((r,i)=>!r.deleted&&!rows.some((v,j)=>!v.deleted&&r.channel===v.channel&&r.id===v.id&&"
   "(v.revision>r.revision||v.revision===r.revision&&j>i)))",
   "rows.filter((r,i)=>!r.deleted&&!rows.some((v,j)=>r.channel===v.channel&&r.id===v.id&&"
   "(v.revision>r.revision||v.revision===r.revision&&j>i)))",
   ([[]],[]), [([[dict(id=i,channel=c,revision=n,deleted=d) for i,c,n,d in data]],
                 [dict(id=data[k][0],channel=data[k][1],revision=data[k][2],deleted=data[k][3])
                  for k in winners]) for data,winners in [
       ([("p","a",2,False),("p","a",3,True)],[]),
       ([("p","a",4,False),("p","b",1,False),("p","a",4,False)], [1,2]),
       ([("p","a",3,False),("q","a",1,True),("p","a",1,True),("q","a",2,False)], [0,3]),
       ([("p","a",1,False),("p","a",1,True)], [])]])

python("allocations", "split", "cents, weights",
       "Allocate nonnegative integer cents in proportion to a list of nonnegative integer weights. "
       "First round every share down, then give remaining cents one apiece in descending order of "
       "fractional remainder. Lower index wins ties. Return zeros for all-zero weights and [] for [].",
       "[cents*w//sum(weights) for w in weights]",
       "[cents*w//sum(weights) for w in weights] if sum(weights) else [0]*len(weights)",
       "[cents*w//sum(weights)+int(i in sorted(range(len(weights)),key=lambda j:-(cents*weights[j]"
       "%sum(weights)))[:cents-sum(cents*v//sum(weights) for v in weights)]) for i,w in enumerate(weights)] "
       "if sum(weights) else [0]*len(weights)",
       ([10,[1,1]],[5,5]), [([9,[]],[]), ([7,[0,0]],[0,0]), ([5,[1,1,1]],[2,2,1]),
                             ([10,[1,2,3]],[2,3,5]), ([7,[0,2,1]],[0,5,2]), ([1,[1,4,4]],[0,1,0])])

js("expiry", "entries, now",
   "An entry has an id and may have created and ttl in seconds. If ttl is null or absent it never "
   "expires. Otherwise created is present. An entry expires at created + ttl, including ttl zero. "
   "Return unexpired IDs in input order.",
   "entries.map(e=>e.id)", "entries.filter(e=>!e.ttl||e.created+e.ttl>now).map(e=>e.id)",
   "entries.flatMap(e=>e.ttl==null||e.created+e.ttl>now?[e.id]:[])",
   ([[dict(id='a')],0],['a']),
   [([[dict(id='x',created=0,ttl=0),dict(id='v',ttl=None),dict(id='s',created=1,ttl=1)],1],['v','s']),
    ([[dict(id='a',created=10,ttl=8),dict(id='b'),dict(id='c',created=10,ttl=9)],18],['b','c']),
    ([[],0],[])])

python("dispatch", "next_jobs", "jobs, limit",
       "Jobs are [id, tenant, priority]. Sort by descending integer priority, preserving input order "
       "on ties. Return up to limit IDs from distinct tenants, using the first job for each tenant "
       "in this sorted order. A nonpositive limit returns [].",
       "[j[0] for j in jobs[:limit]]",
       "[j[0] for j in sorted(jobs,key=lambda j:-j[2])[:max(limit,0)]]",
       "[i for k,(i,t,p) in enumerate(sorted(jobs,key=lambda j:-j[2])) if t not in "
       "[v[1] for v in sorted(jobs,key=lambda j:-j[2])[:k]]][:max(limit,0)]",
       ([[[1,'x',2]],1],[1]), [([[],2],[]), ([[[1,'x',1],[2,'x',8],[3,'b',0]],2],[2,3]),
                                ([[[1,'a',2],[2,'b',2],[3,'a',2]],4],[1,2]),
                                ([[[1,'a',3],[2,'b',4]],-1],[])])

js("slugs", "names",
   "Given nonempty ASCII names made of lowercase letters, digits and hyphens, return unique names in order. Keep a name when it is still "
   "available. On collision append the smallest free suffix -2, -3, and so on to the input name. "
   "Previously generated names also occupy slots. Do not reserve future names.",
   "names.slice()", "names.map((s,i)=>names.indexOf(s)<i?s+'-'+(1+names.slice(0,i).filter(t=>t===s).length):s)",
   "names.reduce((out,s)=>{let n=s;for(let i=2;out.includes(n);i++)n=s+'-'+i;return out.concat(n)},[])",
   ([['a']],['a']), [([[]],[]), ([['a','a','a-2','a']],['a','a-2','a-2-2','a-3']),
                     ([['a-2','a','a','a-3']],['a-2','a','a-3','a-3-2']),
                     ([['tostring']*3],['tostring','tostring-2','tostring-3'])])

python("plans", "months", "start, end, hold",
       "start and end are integer month numbers. Bill months in [start, end), except month numbers "
       "in hold. Hold may contain duplicates and months outside the range. Return the count, zero "
       "for an empty or reversed range.",
       "end-start-len(hold)", "max(0,end-start-len(set(hold)))",
       "len(set(range(start,end))-set(hold))",
       ([2,6,[4]],3), [([2,6,[1,2,2,6]],3), ([9,1,[]],0), ([-1,2,[2,2]],3), ([3,3,[3]],0)])

js("routing", "routes, path",
   "Each route is a prefix starting with / and has no trailing slash except the root /. Return "
   "the longest matching prefix or null. Matching is case sensitive and must end on a path segment "
   "boundary. Root matches any absolute path. Paths are absolute with no query.",
   "routes.find(x=>path.startsWith(x))??null",
   "routes.slice().sort((a,b)=>b.length-a.length).find(x=>path.startsWith(x))??null",
   "routes.reduce((v,r)=>(r==='/'||r===path||path.startsWith(r+'/'))&&(!v||r.length>v.length)?r:v,null)",
   ([['/'],'/home'],'/'), [([['/','/a','/ab'],'/abc'],'/'), ([['/a','/a/b'],'/a/b/c'],'/a/b'),
                            ([['/a'],'/A'],None), ([['/foo'],'/foo'],'/foo'), ([['/foo'],'/foobar'],None),
                            ([[],'/'],None)])

TASKS = tuple(suite["CASES"])


def install(trial):
    trial.CASES.update(suite["CASES"])
    trial.NAMES.update({task: task for task in TASKS})
    trial.PROBES.update(suite["PROBES"])
