"""Independent contracts and valid controls. Only briefs and starters enter worker copies."""

import random
from dataclasses import dataclass


@dataclass
class Part:
    role: str
    path: str
    spec: str
    solution: str
    starter: str = ""


@dataclass
class Case:
    name: str
    kind: str
    parts: list
    check: str


def cases(seed):
    rng = random.Random(2000 + seed)
    n = rng.randint(23, 98)
    v = rng.randint(3, 19)
    data, model, evaluation, serving = "data", "model", "evaluation", "serving"

    def fix(name, role, brief, signature, wrong, right, check):
        prefix = "def " + signature + ":\n    "
        return Case(
            name,
            "repair",
            [Part(role, "core.py", brief, prefix + right, prefix + wrong)],
            "from core import *;" + check,
        )

    def pair(name, kind, a, b, check):
        return Case(name, kind, [a, b], check)

    return [
        fix(
            "asof",
            data,
            "latest(rows,t) returns the value of the newest (event, arrival, value) with BOTH times <= t, ties by arrival. Return None if absent.",
            "latest(rows,t)",
            "return max(rows)[2]",
            "return max((r for r in rows if max(r[:2])<=t),default=(0,0,None))[2]",
            f"r=[(1,2,7),(2,{n + 1},9),(1,{n},5)];assert latest(r,{n})==5 and latest([],{n}) is None and latest(r,1) is None",
        ),
        fix(
            "duration",
            evaluation,
            "weighted(rows) computes MAE over (actual,predicted,duration). Skip missing values and nonpositive durations. Return None without valid weight.",
            "weighted(rows)",
            "return sum(abs(x-y) for x,y,w in rows)/len(rows)",
            "z=[(abs(x-y)*w,w) for x,y,w in rows if None not in (x,y,w) and w>0];return sum(t for t,w in z)/sum(w for t,w in z) if z else None",
            f"assert weighted([(None,2,8),(0,2,1),(1,1,{v}),(1,8,-1)])==2/{v + 1} and weighted([]) is None",
        ),
        fix(
            "scaler",
            model,
            "scale(train,x) returns x standardized with training mean and population standard deviation. For constant training return 0.0. Train is nonempty.",
            "scale(train,x)",
            "return x/max(train)",
            "import statistics as s;d=s.pstdev(train);return (x-s.mean(train))/d if d else 0.",
            f"assert scale([0,{2 * v}],{3 * v})==2 and scale([{n},{n}],3)==0 and scale([0,2],-1)==-2",
        ),
        fix(
            "invalid",
            serving,
            "clean(xs) keeps only finite nonnegative Python numbers in original order. Exclude booleans and strings. Do not mutate input.",
            "clean(xs)",
            "return [x for x in xs if x]",
            "import math;return [x for x in xs if type(x) in (int,float) and math.isfinite(x) and x>=0]",
            f"x=[0,True,{n},None,'2',-1,float('inf'),float('nan')];assert clean(x)==[0,{n}] and len(x)==8",
        ),
        pair(
            "buckets",
            "integration",
            Part(
                data,
                "slots.py",
                "Implement pairs(rows) for (timestamp,value), keeping only nonmissing values, sorted by timestamp. Return a list of tuples.",
                "def pairs(rows):return sorted((t,x) for t,x in rows if x is not None)",
                "def pairs(rows):return rows",
            ),
            Part(
                model,
                "predict.py",
                "Implement forecast(rows, origin) using slots.pairs. Return the last value strictly before origin or None.",
                "from slots import pairs\ndef forecast(rows,origin):return next((v for t,v in reversed(pairs(rows)) if t<origin),None)",
                "def forecast(rows,origin):return 0",
            ),
            f"from predict import forecast; r=[({n},9),(2,None),(1,{v})];assert forecast(r,{n})=={v} and forecast(r,1) is None",
        ),
        pair(
            "segments",
            "integration",
            Part(
                data,
                "group.py",
                "Implement groups(rows) mapping each string region to a list of errors in input order for (region,error) pairs, skipping None errors.",
                "def groups(rows):\n d={}\n for k,x in rows:\n  if x is not None:d.setdefault(k,[]).append(x)\n return d",
                "def groups(rows):return {}",
            ),
            Part(
                evaluation,
                "worst.py",
                "Implement worst(rows) using group.groups. Return the region with highest mean absolute error, breaking ties alphabetically, None if empty.",
                "def worst(rows):\n from group import groups\n d=groups(rows)\n return min(d,key=lambda k:(-sum(map(abs,d[k]))/len(d[k]),k),default=None)",
                "def worst(rows):return None",
            ),
            f"from worst import worst;assert worst([('z',-{n}),('a',None),('b',{n}),('b',0)])=='z' and worst([]) is None and worst([('b',2),('a',-2)])=='a'",
        ),
        pair(
            "threshold",
            "integration",
            Part(
                model,
                "decision.py",
                "flag(p, t) returns None for missing p, otherwise whether p is at least t.",
                "def flag(p,t):return None if p is None else p>=t",
                "def flag(p,t):return p>t",
            ),
            Part(
                serving,
                "batch.py",
                "labels(xs,t) maps decision.flag to each probability, preserving None and order. Return a list.",
                "from decision import flag\ndef labels(xs,t):return [flag(x,t) for x in xs]",
                "def labels(xs,t):return []",
            ),
            f"from batch import labels;assert labels([None,0,.{n},1],.{n})==[None,False,True,True] and labels([],0)==[]",
        ),
        pair(
            "quality",
            "integration",
            Part(
                evaluation,
                "errors.py",
                "Implement mae(rows) over (actual,prediction) pairs with neither value None. Return None for no pairs.",
                "def mae(rows):\n x=[abs(a-b) for a,b in rows if a!=None and b!=None]\n return sum(x)/len(x) if x else None",
                "def mae(rows):return 0",
            ),
            Part(
                serving,
                "monitor.py",
                "Implement alert(rows, limit) using errors.mae. Alert if MAE is unavailable or strictly above limit.",
                "from errors import mae\ndef alert(rows,limit):\n x=mae(rows)\n return x is None or x>limit",
                "def alert(rows,limit):return False",
            ),
            f"from monitor import alert;assert alert([],1) and not alert([(None,1),(0,{n})],{n}) and alert([(0,{n})],{n - 1})",
        ),
        pair(
            "fleet",
            "new",
            Part(
                data,
                "telemetry.py",
                "Create changes(xs) that returns consecutive meter deltas for cumulative integer readings. On reset use the new value as delta.",
                "def changes(xs):return [b-a if b>=a else b for a,b in zip(xs,xs[1:])]",
            ),
            Part(
                serving,
                "fleet.py",
                "Create totals(streams) using telemetry.changes to return a dictionary of total consumption for each meter in a dictionary of readings.",
                "from telemetry import changes\ndef totals(streams):return {k:sum(changes(x)) for k,x in streams.items()}",
            ),
            f"from fleet import totals;assert totals({{'a':[1,{n},2,{v}],'b':[]}})=={{'a':{n - 1 + v},'b':0}}",
        ),
        pair(
            "demand",
            "new",
            Part(
                model,
                "season.py",
                "Create naive(history,period). Forecast one value using history[-period]. Return None for nonpositive period or short history.",
                "def naive(history,period):return history[-period] if 0<period<=len(history) else None",
            ),
            Part(
                evaluation,
                "backtest.py",
                "Create replay(xs, period) using season.naive on each strict past prefix of xs. Return same-length list, including None for warmup.",
                "from season import naive\ndef replay(xs,period):return [naive(xs[:i],period) for i in range(len(xs))]",
            ),
            f"from backtest import replay;assert replay([{v},0,{n},3],2)==[None,None,{v},0] and replay([1],0)==[None]",
        ),
        pair(
            "calibration",
            "new",
            Part(
                model,
                "smooth.py",
                "Create rate(wins, trials) returning a Laplace-smoothed proportion with one pseudo-win and one pseudo-loss.",
                "def rate(wins,trials):return (wins+1)/(trials+2)",
            ),
            Part(
                serving,
                "scores.py",
                "Create score(rows) using smooth.rate on each (wins,trials). Output a list, with None for negative wins or wins exceeding trials.",
                "from smooth import rate\ndef score(rows):return [rate(w,t) if 0<=w<=t else None for w,t in rows]",
            ),
            f"from scores import score;assert score([(0,0),({v},{n}),(-1,1),(4,2)])==[.5,{v + 1}/{n + 2},None,None]",
        ),
        pair(
            "sensor",
            "new",
            Part(
                data,
                "align.py",
                "Create matched(a,b) returning (actual,predicted) tuples sorted by shared key from two dictionaries. Exclude missing values and unshared keys.",
                "def matched(a,b):return [(a[k],b[k]) for k in sorted(a.keys()&b.keys()) if None not in (a[k],b[k])]",
            ),
            Part(
                evaluation,
                "bias.py",
                "Create bias(a,b) using align.matched. Return mean prediction minus actual on shared valid pairs. Return None without matches.",
                "from align import matched\ndef bias(a,b):\n x=matched(a,b)\n return sum(p-y for y,p in x)/len(x) if x else None",
            ),
            f"from bias import bias;assert bias({{1:{n},2:None,3:0}},{{3:{v},2:2,1:0,4:1}})=={v - n}/2 and bias({{}},{{}}) is None",
        ),
    ]
