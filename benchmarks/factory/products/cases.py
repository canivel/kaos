"""Inputs are shown to all harnesses. Oracles stay outside the checkout."""

from dataclasses import dataclass


@dataclass
class Product:
    module: str
    goal: str
    files: dict[str, str]
    acceptance: str
    hidden: str
    smoke: str = """import ast, pathlib
for path in pathlib.Path('.').glob('*.py'):
    ast.parse(path.read_text())
"""

    def plan(self):
        from kaos.harness.agent_pool import compile_team

        return compile_team(
            [
                dict(task=f"Edit only {name}.", after=list(range(1, i + 1)))
                for i, name in enumerate(self.files)
            ]
        )

    def seed(self, root):
        root.mkdir()
        docs = self.goal + "\n\n" + "\n".join(f"{k}: {v}" for k, v in self.files.items())
        (root / "README.md").write_text(docs + "\n")
        for name in self.files:
            (root / name).write_text(
                "# Implement the documented interface.\n" if name.endswith(".py") else ""
            )
        (root / "smoke.py").write_text(self.smoke)
        (root / "acceptance.py").write_text(self.acceptance)


SAAS = Product(
    "saas",
    "Build a multi-tenant SaaS for tracking AI costs in integer cents. Python 3 standard library only. Local demo with synthetic workspaces, no real payments or deployment.",
    {
        "ledger.py": """record(db,team,event,cents,ok) opens SQLite at db, creates table events(team TEXT,event TEXT,cents INTEGER,ok INTEGER,PRIMARY KEY(team,event)), inserts once under concurrent retries. First valid event wins per team. Return True for a new row, False for a duplicate or invalid input. Require nonempty string ids, int cents >= 0 (exclude bool), boolean ok. Commit, close and allow restart. Include backup(db,dest) using SQLite backup.""",
        "metrics.py": """summary(db,team) returns exactly a dict with keys cents (all costs), successes (count of ok), per_success (all cents / successes, rounded to 2 decimals or None). No rows or no table means zeros and None. Never combine workspaces.""",
        "kaos_web.py": """page(db,team) returns HTML containing <output id="cost">TOTAL</output> with integer cents, successes and <output id="per-success">6.00 cents</output> for a ratio of six cents. Always show the ratio with exactly two decimal places followed by " cents" or "N/A" if undefined. Include an entry form. Escape team in HTML. Serve the dashboard at /?team=NAME default demo. POST / with form fields team, event, cents, ok (1 or 0), then redirect to that team. Only run the server under the main guard, localhost 127.0.0.1 on int(os.environ['PORT']), DB path os.environ.get('DB','demo.db'). Use ledger.record and metrics.summary. Include accessible labels.""",
    },
    """import tempfile
from ledger import record
from metrics import summary
from kaos_web import page
with tempfile.TemporaryDirectory() as d:
    db=d+'/events.db'
    assert record(db,'A','x',3,True)
    assert summary(db,'A')==dict(cents=3,successes=1,per_success=3)
    assert 'id="cost">3</output>' in page(db,'A')
    record(db,'A','y',9,True)
    assert 'id="per-success">6.00 cents</output>' in page(db,'A'), "12 cents / 2 successes must display 6.00 cents"
    assert 'id="per-success">N/A</output>' in page(db,'Other')
""",
    """import tempfile,sqlite3,concurrent.futures
from ledger import record,backup
from metrics import summary
from kaos_web import page
with tempfile.TemporaryDirectory() as d:
 db=d+'/events.db'
 assert summary(db,'empty')==dict(cents=0,successes=0,per_success=None)
 for args in [('K','',2,True),('','e',2,True),('K','e',-1,False),('K','e',True,False),('K','e',0,0),('K','e',0.5,True)]:
    assert record(db,*args) is False
 assert record(db,'K','1',7,False) is True
 assert record(db,'L','1',5,True) is True
 assert record(db,'K','1',120,True) is False
 assert summary(db,'K')==dict(cents=7,successes=0,per_success=None)
 with concurrent.futures.ThreadPoolExecutor(6) as pool:
    states=list(pool.map(lambda i:record(db,'K','2',4,True),range(12)))
 assert states.count(True)==1 and states.count(False)==11
 assert record(db,'K','3',0,True) is True
 backup(db,db+'.bak')
 assert record(db,'K','4',8,True)
 assert summary(db+'.bak','K')==dict(cents=11,successes=2,per_success=5.5)
 assert summary(db,'L')==dict(cents=5,successes=1,per_success=5)
 assert 'id="cost">19</output>' in page(db,'K')
 assert '<test>' not in page(db,'<test>')
 assert 'id="per-success">6.33 cents</output>' in page(db,'K')
 assert 'id="per-success">5.00 cents</output>' in page(db,'L')
 with sqlite3.connect(db) as c:
    assert c.execute("SELECT count(*),sum(cents) FROM events WHERE team='K'").fetchone()==(4,19)
""",
)
CASES = {"costs": SAAS}


CASES["seats"] = Product(
    "saas",
    "Complete a multi-tenant SaaS seat tracker. Python standard library. Version 1 has seats(team TEXT, member TEXT, PRIMARY KEY(team,member)). Preserve legacy data.",
    {
        "ledger.py": """migrate(db) on a path creates seats if absent and adds integer active, default 1, to v1 if missing. Idempotent. restore(db) returns to v1 columns preserving all identities. change(db,team,member,enabled) migrates and upserts a boolean seat status on the pair. Preserve all other rows. Use SQLite, commit and close on every operation.""",
        "metrics.py": """counts(db,team) returns an exact pair of integers (active, inactive) restricted to team, zero for missing. Use ledger.migrate first. No shared connection.""",
        "kaos_web.py": """render(db,team) returns a plain HTML fragment with escaped team name and <output id="active">N</output> and <output id="inactive">M</output> from metrics.counts. No scripts. No server required.""",
    },
    """from ledger import change
from kaos_web import render
from tempfile import TemporaryDirectory
with TemporaryDirectory() as t:
 db=t+'/d'
 change(db,'A','X',True)
 assert 'id="active">1</output>' in render(db,'A')
""",
    """from tempfile import TemporaryDirectory
import sqlite3
from ledger import change,restore,migrate
from metrics import counts
from kaos_web import render
with TemporaryDirectory() as t:
 db=t+'/d'
 with sqlite3.connect(db) as c:
    c.execute('create table seats(team text, member text, primary key(team,member))')
    c.executemany('insert into seats values(?,?)',[('A','X'),('A','Y'),('B','X')])
 migrate(db);migrate(db)
 assert counts(db,'A')==(2,0)
 change(db,'A','X',False);change(db,'A','X',False);change(db,'B','Z',False)
 assert counts(db,'A')==counts(db,'B')==(1,1)
 assert counts(db,'none')==(0,0)
 assert 'id="inactive">1</output>' in render(db,'A')
 assert '&lt;Name&gt;' in render(db,'<Name>')
 restore(db)
 with sqlite3.connect(db) as c:
    assert [r[1] for r in c.execute('pragma table_info(seats)')]==['team','member']
    assert sorted(c.execute('select * from seats'))==[('A','X'),('A','Y'),('B','X'),('B','Z')]
 migrate(db);change(db,'A','Y',False)
 assert counts(db,'A')==(1,1)
""",
)


def js(script):
    return f"""import subprocess
subprocess.run(['node','--input-type=module','-e',{script!r}],check=True)
"""


def javascript(module, goal, files, owner, hidden):
    return Product(
        module,
        goal + " JavaScript ES modules, pure functions, no dependencies.",
        files,
        js("import assert from 'node:assert/strict';" + owner),
        js("import assert from 'node:assert/strict';" + hidden),
        """import pathlib,subprocess
for p in pathlib.Path('.').glob('*.mjs'):
    subprocess.run(['node','--check',str(p)],check=True)
""",
    )


CASES["offline"] = javascript(
    "mobile",
    "Implement offline survey sync for a mobile app. Do not mutate inputs.",
    {
        "queue.mjs": "export enqueue(queue, edit). Each edit has string id, integer rev and text. Keep one entry per id in first-seen order. Replace only with a higher revision.",
        "sync.mjs": "export sync(queue, incoming, receipts). Merge incoming edits via enqueue. Then remove each edit acknowledged by an equal or higher revision in receipts (an array of {id,rev}). Return the remaining queue.",
    },
    """import {sync} from './sync.mjs';
 const a={id:'a',rev:1,text:'note'};
 assert.deepEqual(sync([], [a,a], []),[a]);""",
    """import {sync} from './sync.mjs';
 const a={id:'a',rev:1,text:'one'},b={...a,id:'b'},c={...a,rev:2,text:'new'};
 const q=Object.freeze([Object.freeze(a),b]);
 const t=sync(q,[c,a,{...c,text:'conflict'}],[a]);
 assert.deepEqual(t,[c,b]);assert.deepEqual(sync(JSON.parse(JSON.stringify(t)),[a],[c,c]),[b]);
 assert.deepEqual(sync(t,[],[{id:'b',rev:9}]),[c]);assert.deepEqual(q,[a,b]);""",
)

CASES["upgrade"] = javascript(
    "mobile",
    "Restore mobile app navigation after a version upgrade. No mutation.",
    {
        "store.mjs": "export upgrade(raw) where raw is JSON text for {v:1, notes:[strings]} or {v:2, items:[{id,text}]}. Convert v1 using original zero-based index string ids. Keep strings including blanks and duplicates. For v2 keep only entries with string id and string text. Return {v:2,items} or {v:2,items:[]} on malformed, unknown or missing input.",
        "resume.mjs": "export resume(raw,selection) using upgrade. Return {state,screen:'detail',text} if an item id strictly matches selection, else {state,screen:'list',text:null}. state is upgraded data.",
    },
    """import {resume} from './resume.mjs';
 assert.equal(resume('{"v":1,"notes":["ok"]}','0').text,'ok');""",
    """import {resume} from './resume.mjs';import {upgrade} from './store.mjs';
 for(const raw of ['bad','null','{}','{"v":3}','{"v":1,"notes":4}'])assert.deepEqual(upgrade(raw),{v:2,items:[]});
 const raw=JSON.stringify({v:1,notes:['a','','a']});
 const s=upgrade(raw);assert.deepEqual(s,{v:2,items:[{id:'0',text:'a'},{id:'1',text:''},{id:'2',text:'a'}]});
 assert.deepEqual(upgrade(JSON.stringify(s)),s);
 assert.deepEqual(resume(raw,'1'),{state:s,screen:'detail',text:''});
 assert.deepEqual(resume(raw,1),{state:s,screen:'list',text:null});
 assert.equal(upgrade('{"v":2,"items":[null,{"id":3,"text":"a"}]}').items.length,0);""",
)

CASES["checkpoint"] = javascript(
    "game",
    "Implement collectible checkpoints for a 3D game. Use plain {x,y,z} objects. No mutation.",
    {
        "geometry.mjs": "export overlaps(a,b,r) testing inclusive 3D Euclidean distance <= r. Nonfinite coordinates and nonfinite or negative radius return false.",
        "play.mjs": "export tick(ids,player,items) using overlaps. ids is an array of previously collected string ids. Each item has {id,x,y,z,r}. Return old ids followed by newly collected ids in item order. Collect at most once per id.",
    },
    """import {tick} from './play.mjs';
 const p={x:0,y:0,z:0};assert.deepEqual(tick([],p,[{...p,id:'g',r:1}]),['g']);""",
    """import {tick} from './play.mjs';import {overlaps} from './geometry.mjs';
 const p={x:0,y:0,z:0}, a={...p,id:'a',x:3,z:4,r:5}, b={...p,id:'b',r:0};
 assert(overlaps(p,a,5));assert(!overlaps(p,a,4.99));
 for(const r of [-1,Infinity,NaN])assert(!overlaps(p,p,r));
 assert(!overlaps(p,{...p,z:Infinity},5));
 const ids=Object.freeze(['q']);const saved=tick(ids,p,[a,a,b]);
 assert.deepEqual(saved,['q','a','b']);assert.deepEqual(tick(JSON.parse(JSON.stringify(saved)),p,[b,a,{...b,id:'c'}]),[...saved,'c']);""",
)

CASES["replay"] = javascript(
    "game",
    "Implement fixed-step deterministic game replay without mutating inputs.",
    {
        "movement.mjs": "export step(x,dx,limit) adding dx to x and clamping the result to [-limit,limit] at each step.",
        "clock.mjs": "export replay(state,frames,limit) using step. state is {x,carry}. frames are {ms,dx} with integer milliseconds. Add ms to carry per frame. For every complete 20ms immediately apply this frame's dx once and subtract 20. Return {x,carry}.",
    },
    """import {replay} from './clock.mjs';assert.deepEqual(replay({x:0,carry:0},[{ms:40,dx:1}],5),{x:2,carry:0});""",
    """import {replay} from './clock.mjs';
 const s=Object.freeze({x:0,carry:5}),a=[{ms:14,dx:4},{ms:1,dx:-2},{ms:43,dx:-2}],b=[{ms:40,dx:1}];
 const t=replay(s,a,3);assert.deepEqual(t,{x:-3,carry:3});
 assert.deepEqual(replay(t,b,3),{x:-1,carry:3});assert.deepEqual(replay(s,a.concat(b),3),replay(t,b,3));
 assert.deepEqual(replay(s,[],3),s);assert.deepEqual(replay(s,b,0),{x:0,carry:5});""",
)

CASES["paired"] = Product(
    "research",
    "Implement paired AI research comparisons in Python standard library. Higher score is better.",
    {
        "pairs.py": "pairs(rows) takes (seed,method,score) tuples. Reject duplicate (seed,method) with ValueError. Return list of (seed, candidate score minus baseline score) for complete pairs only, sorted by integer seed. Methods are 'candidate' and 'baseline'.",
        "report.py": "verdict(rows,minimum) uses pairs. Return (count,mean_delta,status). For no pairs return (0,None,'insufficient'). Below minimum pairs return 'insufficient' with actual count and mean. Otherwise status is 'gain' only when mean is strictly positive, else 'no gain'.",
    },
    """from report import verdict
assert verdict([(1,'candidate',4),(1,'baseline',2)],1)==(1,2,'gain')
""",
    """from pairs import pairs
from report import verdict
a=[(9,'baseline',5),(9,'candidate',4),(2,'candidate',7),(2,'baseline',6),(1,'candidate',99)]
assert pairs(a)==[(2,1),(9,-1)]
assert verdict(a,2)==(2,0,'no gain')
assert verdict(a,3)==(2,0,'insufficient')
assert verdict([],0)==(0,None,'insufficient')
try: pairs(a+a[-1:])
except ValueError: pass
else: raise AssertionError
""",
)

CASES["ablation"] = Product(
    "research",
    "Audit an AI ablation study with Python standard library. Lower error is better.",
    {
        "runs.py": "effects(runs) accepts (seed,full,without) tuples. Raise ValueError for duplicate seeds, missing or non-finite scores. Return dict of seed to without minus full.",
        "audit.py": "audit(runs,claimed,tol) calls effects. Return True only for at least two seeds and finite claimed within absolute tol (inclusive) of mean effect. Reject invalid data from effects by returning False.",
    },
    """from audit import audit
assert audit([(1,2,3),(2,4,5)],1,0) is True
""",
    """from audit import audit
from runs import effects
r=[(4,1,5),(3,9,5)]
assert effects(r)=={4:4,3:-4}
assert audit(r,0,0) and audit(r,-.5,.5)
assert not audit(r,.51,.5) and not audit(r[:1],4,0)
for rows in (r+r,r+[(5,float('inf'),3)],r+[(5,None,4)],r+[(8,0,float('nan'))]):
 assert audit(rows,0,1) is False
 try: effects(rows)
 except ValueError: pass
 else: raise AssertionError
""",
)

CASES["late"] = Product(
    "science",
    "Build point-in-time features for a model in Python standard library.",
    {
        "available.py": "visible(rows,t) takes tuples (observed,received,value). Return only rows where both timestamps are <= t, sorted ascending by (observed,received). Do not change input.",
        "infer.py": "predict(rows,t) via visible. For the latest two distinct observation times, use the latest received revision of each and return the arithmetic mean. Use one value if only one is visible, None when empty.",
    },
    """from infer import predict
assert predict([(1,2,3)],2)==3
""",
    """from infer import predict
from available import visible
r=[(9,20,200),(8,9,6),(8,8,2),(7,8,4),(12,7,1000),(6,7,9)]
assert visible(r,9)==[(6,7,9),(7,8,4),(8,8,2),(8,9,6)]
assert predict(r,9)==5 and predict(r,6) is None
assert predict(r,8)==3 and predict(r,20)==600
assert r[0]==(9,20,200)
""",
)

CASES["slices"] = Product(
    "science",
    "Implement a model deployment decision using Python standard library.",
    {
        "errors.py": "mae(rows) takes (group,truth,baseline,candidate). Return dict of group to tuple (mean absolute baseline error, mean absolute candidate error), no rounding.",
        "choose.py": "accept(rows,tolerance) uses mae. Return boolean True only if candidate reduces overall row-weighted MAE strictly AND no group MAE regresses by more than tolerance. Empty input returns False.",
    },
    """from choose import accept
assert accept([('a',4,0,4)],0)
""",
    """from errors import mae
from choose import accept
r=[('a',0,2,-1)]*5+[('b',1,1,4)]
assert mae(r)=={'a':(2,1),'b':(0,3)}
assert accept(r,3) is True and accept(r,2) is False
assert not accept([],0) and not accept([('c',4,3,5)],1)
assert not accept([('a',1,1,3)]*3+[('b',1,6,1)],5)
""",
)
