"""New contracts for the single-file experiment. Keep acceptance out of prompts."""

from cases import Case, Part


def fresh():
    def repair(name, role, signature, brief, right, wrong, check):
        head = f"def {signature}:\n    "
        return Case(
            name,
            "repair",
            [Part(role, "core.py", signature + " " + brief, head + right, head + wrong)],
            "from core import *;" + check,
        )

    return [
        repair(
            "runs",
            "data",
            "lengths(xs)",
            "returns consecutive (value,count) pairs as a list. None is an ordinary value.",
            "from itertools import groupby\n    return [(k,len(list(g))) for k,g in groupby(xs)]",
            "return [(x,xs.count(x)) for x in xs]",
            "assert lengths([])==[] and lengths([None,None,1,None])==[(None,2),(1,1),(None,1)]",
        ),
        repair(
            "mad",
            "model",
            "spread(xs)",
            "returns median absolute deviation around the median, ignoring None. Return None without data.",
            "from statistics import median\n    x=[a for a in xs if a is not None]\n    if x:\n        m=median(x)\n        return median(abs(a-m) for a in x)",
            "return max(xs)-min(xs)",
            "assert spread([1,3,None,5,100])==2 and spread([0,0,0])==0 and spread([None]) is None",
        ),
        repair(
            "rank",
            "evaluation",
            "rr(xs,k)",
            "returns reciprocal one-based rank of first truthy value in the first k positions, zero for no hit or nonpositive k.",
            "return next((1/i for i,v in enumerate(xs[:max(k,0)],1) if v),0)",
            "return int(any(xs))",
            "assert rr([0,0,1],3)==1/3 and rr([0,0,1],2)==rr([1],-1)==rr([],2)==0",
        ),
        repair(
            "top",
            "serving",
            "best(scores,k)",
            "returns keys of k highest non-None values, ties in input order. Return an empty list if k is nonpositive.",
            "return sorted((a for a in scores if scores[a]!=None),key=scores.get,reverse=True)[:max(k,0)]",
            "return list(scores)[:k]",
            "d={'a':-1,'z':0,'b':0,'c':None};assert best(d,2)==['z','b'] and best(d,9)==['z','b','a'] and best(d,-1)==[]",
        ),
        repair(
            "fold",
            "data",
            "split(rows,n,gap)",
            "returns (train,test) lists using last n observations as test and excluding gap observations before test from train. n and gap are nonnegative. Clip at zero.",
            "i=max(0,len(rows)-n)\n    return rows[:max(0,i-gap)],rows[i:]",
            "return rows[:-n],rows[-n:]",
            "r=[1,2,3,4];assert split(r,2,1)==([1],[3,4]) and split(r,0,1)==([1,2,3],[]) and split(r,5,1)==([],r)",
        ),
        repair(
            "winsor",
            "model",
            "bound(xs,lo,hi)",
            "returns a new list with numbers clipped to [lo,hi] and None preserved. Raise ValueError if lo exceeds hi, even on empty input.",
            "if lo>hi:raise ValueError\n    return [None if a is None else max(lo,min(a,hi)) for a in xs]",
            "return xs",
            "x=[None,-1,0,5,6];assert bound(x,0,5)==[None,0,0,5,5] and x[1]==-1;exec('try:bound([],1,0)\\nexcept ValueError:pass\\nelse:assert False')",
        ),
        Case(
            "limits",
            "integration",
            [
                Part(
                    "data",
                    "bins.py",
                    "bucket(x,w) returns floor of x divided by positive integer w, or None for missing x.",
                    "def bucket(x,w):return x//w if x!=None else None",
                    "def bucket(x,w):return int(x/w)",
                ),
                Part(
                    "evaluation",
                    "counts.py",
                    "hist(xs,w) returns dict of bucket counts via bins.bucket excluding missing values.",
                    "from bins import bucket\ndef hist(xs,w):\n from collections import Counter\n return dict(Counter(bucket(x,w) for x in xs if x!=None))",
                    "def hist(xs,w):return {}",
                ),
            ],
            "from counts import hist;assert hist([-1,-2,None,0,1,2],2)=={-1:2,0:2,1:1} and hist([],3)=={}",
        ),
        Case(
            "smoothing",
            "integration",
            [
                Part(
                    "model",
                    "update.py",
                    "step(previous,x,a) returns previous for missing x, x for missing previous, else a*x+(1-a)*previous.",
                    "def step(previous,x,a):return previous if x==None else x if previous==None else a*x+(1-a)*previous",
                    "def step(previous,x,a):return x",
                ),
                Part(
                    "serving",
                    "online.py",
                    "series(xs,a) returns each state from update.step in sequence, starting with previous None.",
                    "from update import step\ndef series(xs,a):\n out=[];p=None\n for x in xs:p=step(p,x,a);out.append(p)\n return out",
                    "def series(xs,a):return list(xs)",
                ),
            ],
            "from online import series;assert series([None,4,None,0,6],.5)==[None,4,4,2,4] and series([0,2],0)==[0,0]",
        ),
        Case(
            "ratio",
            "integration",
            [
                Part(
                    "evaluation",
                    "ratio.py",
                    "smape(y,p) returns 2*abs(y-p)/(abs(y)+abs(p)), zero when both are zero.",
                    "def smape(y,p):return 2*abs(y-p)/(abs(y)+abs(p)) if y or p else 0",
                    "def smape(y,p):return abs(y-p)",
                ),
                Part(
                    "serving",
                    "metric.py",
                    "score(pairs) returns mean ratio.smape of complete (y,p) pairs or None if none are complete.",
                    "from ratio import smape\ndef score(pairs):\n v=[smape(*p) for p in pairs if None not in p];return sum(v)/len(v) if v else None",
                    "def score(pairs):return 0",
                ),
            ],
            "from metric import score;assert score([(0,0),(-1,1),(None,3)])==1 and score([]) is None and score([(3,1)])==1",
        ),
        Case(
            "streak",
            "new",
            [
                Part(
                    "data",
                    "streak.py",
                    "Create runs(xs) returning length of current streak of truthy values at each position in a list. Falsy resets to zero.",
                    "def runs(xs):\n n=0;out=[]\n for x in xs:n=n+1 if x else 0;out.append(n)\n return out",
                ),
                Part(
                    "serving",
                    "alarms.py",
                    "Create alarms(xs,k) using streak.runs to list zero-based indices when a streak first reaches k. k is positive.",
                    "from streak import runs\ndef alarms(xs,k):return [i for i,n in enumerate(runs(xs)) if n==k]",
                ),
            ],
            "from alarms import alarms;assert alarms([1,1,1,0,1,1],2)==[1,5] and alarms([],1)==[]",
        ),
        Case(
            "lags",
            "new",
            [
                Part(
                    "data",
                    "lags.py",
                    "Create lag(xs,k) returning same-length list shifted right by nonnegative k, padded on left with None.",
                    "def lag(xs,k):return ([None]*k+xs)[:len(xs)]",
                ),
                Part(
                    "model",
                    "delta.py",
                    "Create diff(xs,k) using lags.lag to return current minus lagged value per row, None if either missing.",
                    "from lags import lag\ndef diff(xs,k):return [x-y if x!=None and y!=None else None for x,y in zip(xs,lag(xs,k))]",
                ),
            ],
            "from delta import diff;assert diff([1,None,4,3],2)==[None,None,3,None] and diff([1],0)==[0] and diff([1],2)==[None]",
        ),
        Case(
            "classes",
            "new",
            [
                Part(
                    "model",
                    "vote.py",
                    "Create winner(xs) returning most common label, tie by first appearance. Return None for empty input.",
                    "def winner(xs):return max(xs,key=xs.count,default=None)",
                ),
                Part(
                    "evaluation",
                    "judge.py",
                    "Create correct(rows) returning count of vote.winner(votes) equal to truth across (votes,truth) rows. Exclude empty votes.",
                    "from vote import winner\ndef correct(rows):return sum(winner(xs)==y for xs,y in rows if xs)",
                ),
            ],
            "from judge import correct;assert correct([(['z','a'],'z'),([],None),([1,2,2],2),([0,1],1)])==2 and correct([])==0",
        ),
    ]
