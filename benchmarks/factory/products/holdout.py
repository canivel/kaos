"""Two single-module follow-up contracts. Run all three arms with the same 16-call ceiling."""
from cases import CASES, Product, javascript

HOLDOUT = {
    "outage": Product(
        "saas", "Calculate how long the device fleet was unavailable. Pure Python, no dependency.",
        {"uptime.py": "downtime(windows, start, end) returns the integer duration covered by at least one outage inside [start,end). Windows are unsorted [a,b] pairs of integers covering [a,b). Ignore reversed or empty windows. Return zero when end<=start. Do not modify inputs or iterate over every time unit."},
        """from uptime import downtime
assert downtime([[0,3],[2,4]],0,9)==4""",
        """from uptime import downtime
x=[[8,13],[1,4],[2,5],[2,2],[3,-3],[1,4],[6,7]]
assert downtime(x,3,10)==5 and x[0]==[8,13]
assert downtime([[-8,-1],[-1,0]],-10,1)==8
assert downtime([],3,2)==0 and downtime([[1,5]],5,5)==0
assert downtime([[-10**9,10**9],[3,7]],0,10**9)==10**9""",
    ),
    "inbox": javascript(
        "mobile", "Rebuild the offline notification badge for a selected workspace.",
        {"badge.mjs": "export unread(rows,team) returning a sorted array of unread message IDs. Inputs are [team,id,sequence,read] rows, two strings, an integer, and a boolean. For this team only, the largest sequence per id determines read state. Last input wins equal sequences. Sort by ascending default JS string order. Never mutate rows."},
        """import {unread} from './badge.mjs';
assert.deepEqual(unread([['a','n',1,false],['a','n',2,true]],'a'),[]);""",
        """import {unread} from './badge.mjs';
const x=Object.freeze([['a','x',3,false],['b','x',4,true],['a','a',4,true],['a','a',4,false],['a','a',3,true],['a','__proto__',2,false],['a','x',2,true]].map(Object.freeze));
assert.deepEqual(unread(x,'a'),['__proto__','a','x']);assert.deepEqual(unread(x,'b'),[]);
assert.deepEqual(unread([],''),[]);assert.deepEqual(unread([['t','1',-3,false],['t','1',-3,true]],'t'),[]);""",
    ),
}

if __name__ == "__main__":
    import sys
    import compare

    CASES.update(HOLDOUT)
    compare.LIMIT = 16
    compare.SECONDS = 180
    if len(sys.argv) == 2:
        sys.argv.extend([*HOLDOUT, "--arms", "adaptive", "opencode", "openhands"])
    compare.main()
