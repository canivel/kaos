"""Four-stage data products. Only the brief and broken stubs enter each source tree."""

from cases import Case, Part


def pipeline(name, stages, owner, samples):
    parts = []
    for role, signature, spec, source in zip(
        ("data", "model", "evaluation", "serving"),
        ("clean(rows,t)", "predict(rows)", "score(rows,p)", "serve(rows,t)"),
        *[iter(stages)] * 2,
    ):
        path = role + ".py"
        code = (
            (
                "from data import clean\nfrom model import predict\nfrom evaluation import score\n"
                if role == "serving"
                else ""
            )
            + "def "
            + signature
            + ":\n"
        )
        parts.append(
            Part(
                role,
                path,
                signature + ". " + spec,
                code + "    " + source.replace("\n", "\n    "),
                code + "    return None",
            )
        )
    case = Case(name, "pipeline", parts, "from serving import serve;" + owner)
    case.samples = samples
    return case


SERVE = "Use data.clean(rows,t), then model.predict(cleaned), then evaluation.score(cleaned,p). Return (p,score)."


def pipelines():
    yield pipeline(
        "demand",
        [
            "Input (day,units) pairs. Keep day < t and nonnegative units, last valid value per day. Return sorted (day,units) tuples.",
            "return sorted({d:y for d,y in rows if d<t and y>=0}.items())",
            "Rows are sorted (day,units). Weighted mean of last three units, weights 1..k oldest first, 0 if empty.",
            "a=[y for _,y in rows[-3:]];return sum(i*y for i,y in enumerate(a,1))/(len(a)*(len(a)+1)/2) if a else 0",
            "Return mean absolute error of p versus units in all (day,units) rows, rounded to 4 places, None for empty.",
            "return round(sum(abs(y-p) for d,y in rows)/len(rows),4) if rows else None",
            SERVE,
            "a=clean(rows,t);p=predict(a);return p,score(a,p)",
        ],
        "assert serve([(2,4),(1,1),(3,99)],3)==(3,1.5)",
        [
            ([(d, (d * k) % 13) for d in reversed(range(7))] + [(3, 11), (3, -1)], k)
            for k in range(10)
        ],
    )
    yield pipeline(
        "fraud",
        [
            "Rows (id,day,label) with label 0,1 or None. For day <= t keep latest labeled per id, later input wins ties. Return list of (id,label) sorted by id.",
            "a={}\nfor i,d,y in rows:\n    if d<=t and y is not None and (i not in a or d>=a[i][0]):a[i]=(d,y)\nreturn sorted((i,y) for i,(d,y) in a.items())",
            "Return Laplace-smoothed positive rate (positives+1)/(N+2) for (id,label) rows.",
            "return (sum(y for i,y in rows)+1)/(len(rows)+2)",
            "Return mean squared error of probability p against all (id,label) rows rounded to five decimals, None if empty.",
            "return round(sum((y-p)**2 for i,y in rows)/len(rows),5) if rows else None",
            SERVE,
            "a=clean(rows,t);p=predict(a);return p,score(a,p)",
        ],
        "assert serve([('a',1,1),('b',2,0)],2)==(0.5,0.25)",
        [
            (
                [("a", k, 0), ("b", 2, 1), ("a", 1, 1), ("a", 1, 0), ("c", 4, 0), ("b", 3, None)],
                k - 1,
            )
            for k in range(10)
        ],
    )
    yield pipeline(
        "latency",
        [
            "Rows (timestamp,ms). Return sorted list of all nonnegative, non-None latency values in open-left window (t-5,t]. Keep duplicates.",
            "return sorted(x for d,x in rows if t-5<d<=t and x is not None and x>=0)",
            "Return nearest-rank 90th percentile for sorted numbers, None for empty.",
            "return rows[(9*len(rows)-1)//10] if rows else None",
            "For sorted latencies and threshold p, return count strictly above p. Empty returns 0 even if p is None.",
            "return sum(x>p for x in rows)",
            SERVE,
            "a=clean(rows,t);p=predict(a);return p,score(a,p)",
        ],
        "assert serve([(1,5),(2,9),(3,17)],2)==(9,0)",
        [([(i % 6, i * k % 17) for i in range(22)] + [(3, -1), (1, None)], k) for k in range(10)],
    )
    yield pipeline(
        "uplift",
        [
            "Rows (day,group,value), group A or B. Keep day<t and non-None values. Return paired daily (A_mean,B_mean) tuples in day order, omitting days without both groups.",
            "from statistics import mean\na={}\nfor d,g,x in rows:\n    if d<t and x is not None:a.setdefault(d,{'A':[],'B':[]})[g].append(x)\nreturn [(mean(a[d]['A']),mean(a[d]['B'])) for d in sorted(a) if all(a[d].values())]",
            "Mean paired difference B minus A on (A_mean,B_mean) rows. None if empty.",
            "return sum(b-a for a,b in rows)/len(rows) if rows else None",
            "Return fraction of (A_mean,B_mean) pairs with B-A strictly greater than p rounded to 3 decimals. None for no pairs.",
            "return round(sum(b-a>p for a,b in rows)/len(rows),3) if rows else None",
            SERVE,
            "a=clean(rows,t);p=predict(a);return p,score(a,p)",
        ],
        "assert serve([(1,'A',2),(1,'B',5)],2)==(3,0)",
        [
            (
                [(i // 3, "AB"[i % 2], i * k % 8) for i in reversed(range(17))]
                + [(2, "A", None), (7, "B", 19)],
                k,
            )
            for k in range(10)
        ],
    )
    yield pipeline(
        "inventory",
        [
            "Input (sku,day,stock) rows. Sum signed stock by sku over day <= t. Return (sku,total) tuples sorted by sku including zero totals.",
            "a={}\nfor s,d,x in rows:\n    if d<=t:a[s]=a.get(s,0)+x\nreturn sorted(a.items())",
            "Return median of strictly positive totals from (sku,total) rows. If no positives return 0.",
            "from statistics import median\nx=[y for s,y in rows if y>0];return median(x) if x else 0",
            "Return total units needed to bring each (sku,total) up to p, rounding up separately per sku. Include negative totals.",
            "import math\nreturn sum(max(0,math.ceil(p-x)) for s,x in rows)",
            SERVE,
            "a=clean(rows,t);p=predict(a);return p,score(a,p)",
        ],
        "assert serve([('x',1,5),('y',2,-1)],2)==(5,6)",
        [([(i % 5, i // 3, (i * k) % 15 - 6) for i in range(21)], k - 1) for k in range(10)],
    )
    yield pipeline(
        "retention",
        [
            "Input (user,signup,last_active) rows with unique users. For signup+7 <= t return list of 0/1 labels (1 iff signup+7 <= last_active <= t), preserving order.",
            "return [int(s+7<=d<=t) for i,s,d in rows if s+7<=t]",
            "Return fraction of 1s in list of binary labels. None for empty.",
            "return sum(rows)/len(rows) if rows else None",
            "Return (true_positives,false_positives,false_negatives) using one probability p for every binary label (positive when p >= .5). Empty with None returns (0,0,0).",
            "a=sum(rows);return (a,len(rows)-a,0) if rows and p>=.5 else (0,0,a)",
            SERVE,
            "a=clean(rows,t);p=predict(a);return p,score(a,p)",
        ],
        "assert serve([('a',1,8),('b',1,6)],9)==(0.5,(1,1,0))",
        [([(i, i, i + (k * i) % 12) for i in range(12)], k + 6) for k in range(10)],
    )


def oracle(case):
    # Only trusted fixture code executes in this process. Candidate code runs offline.
    trusted = {}
    for part in case.parts[:3]:
        exec(part.solution, trusted)
    lines = [
        "from data import clean",
        "from model import predict",
        "from evaluation import score",
        "from serving import serve",
    ]
    for rows, t in case.samples:
        a = trusted["clean"](rows, t)
        p = trusted["predict"](a)
        s = trusted["score"](a, p)
        lines.extend(
            [
                f"assert clean({rows!r},{t})=={a!r}",
                f"assert predict({a!r})=={p!r}",
                f"assert score({a!r},{p!r})=={s!r}",
                f"assert serve({rows!r},{t})=={(p, s)!r}",
            ]
        )
    return "python3 -B -c " + __import__("shlex").quote("\n".join(lines))
