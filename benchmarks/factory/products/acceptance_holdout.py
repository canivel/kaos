"""Second independent set. Evaluate once after choosing the screening protocol."""

from cases import Product, javascript

CASES = {}
REFERENCES = {}
FAULTS = {}


def case(key, file, spec, example, hidden, implementation, mutation):
    goal = "Implement the " + key + " calculation."
    if file.endswith(".py"):
        product = Product(key, goal + " Pure Python.", {file: spec}, example, hidden)
    else:
        product = javascript(key, goal, {file: spec}, example, hidden)
    CASES[key] = product
    REFERENCES[key] = (implementation + "\n",)
    FAULTS[key] = mutation


case(
    "stream",
    "pack.py",
    "runs(text) takes an ASCII string. Return a list of [character, count] pairs in order, "
    "one per maximal consecutive run of identical characters. Case sensitive.",
    "from pack import runs\nassert runs('xx')==[['x',2]]",
    "from pack import runs\nassert runs('aabA')==[['a',2],['b',1],['A',1]] and runs('')==[]",
    """def runs(text):
    out=[]
    for c in text:
        if out and out[-1][0]==c: out[-1][1]+=1
        else: out.append([c,1])
    return out""",
    ("out[-1][0]==c", "True"),
)

case(
    "meter",
    "rates.py",
    "charge(kwh,limit) takes nonnegative integer readings and a nonnegative integer threshold. "
    "Charge 3 cents per unit through the threshold, then 5 cents per additional unit. Return total integer cents.",
    "from rates import charge\nv=2\nassert charge(v,8)==6",
    "from rates import charge\nassert charge(7,4)==27 and charge(0,0)==0",
    "def charge(kwh,limit): return 3*min(kwh,limit)+5*max(0,kwh-limit)",
    ("5*max", "3*max"),
)

case(
    "telemetry",
    "reading.py",
    "fill(values) returns a new list. Replace each None with the most recent preceding integer. "
    "Keep leading None values. Every input element is None or an integer, including zero.",
    "from reading import fill\nassert fill([2,None])==[2,2]",
    "from reading import fill\nassert fill([None,3,0,None])==[None,3,0,0]",
    """def fill(values):
    out=[]
    last=None
    for v in values:
        if v is not None: last=v
        out.append(last)
    return out""",
    ("v is not None", "v"),
)

case(
    "alerts",
    "alerts.py",
    "first(values,threshold) returns the zero-based index of the first reading strictly above threshold. "
    "Return -1 when none qualifies. Readings and threshold are signed integers.",
    "from alerts import first\nxs=[2,8]\nassert first(xs,4)==1",
    "from alerts import first\nassert first([2,4,6],4)==2 and first([],0)==-1",
    "def first(values,threshold): return next((i for i,v in enumerate(values) if v>threshold),-1)",
    ("v>threshold", "v>=threshold"),
)

case(
    "calendar",
    "book.mjs",
    "export overlap(a,b) for two half-open time intervals [start,end) with integer endpoints, start <= end. "
    "Return the duration they share, or zero when disjoint.",
    "import {overlap} from './book.mjs';assert.equal(overlap([0,4],[2,5]),2);",
    "import {overlap} from './book.mjs';assert.equal(overlap([0,1],[4,5]),0);",
    "export const overlap=([a,b],[c,d])=>Math.max(0,Math.min(b,d)-Math.max(a,c))",
    ("Math.max(0,Math.min", "(Math.min"),
)

case(
    "inventory",
    "stock.mjs",
    "export stock(start,deltas) takes a nonnegative integer starting stock and an array of signed integer "
    "changes. Apply in order, clamping stock to zero after every change. Return the final stock.",
    "import {stock} from './stock.mjs';let s=4;assert.equal(stock(s,[-3,1]),2);",
    "import {stock} from './stock.mjs';assert.equal(stock(1,[-4,6]),6);",
    "export const stock=(start,deltas)=>deltas.reduce((n,d)=>Math.max(0,n+d),start)",
    ("Math.max(0,n+d)", "n+d"),
)

case(
    "pagination",
    "pages.mjs",
    "export pages(total,size) returns the number of pages needed for total items at size items per page. "
    "Total is a nonnegative integer and size is a positive integer. Return zero for no items.",
    "import {pages} from './pages.mjs';assert.equal(pages(6,3),2);",
    "import {pages} from './pages.mjs';assert.equal(pages(7,3),3);assert.equal(pages(0,1),0);",
    "export const pages=(total,size)=>Math.ceil(total/size)",
    ("ceil", "floor"),
)

case(
    "moderation",
    "terms.mjs",
    "export flagged(words,blocked) returns the words that match a blocked term, ignoring ASCII case. "
    "Inputs are arrays of ASCII words. Keep original spelling, order and repetitions. Match whole words only.",
    "import {flagged} from './terms.mjs';let b=['one'];assert.deepEqual(flagged(['one','two'],b),['one']);",
    "import {flagged} from './terms.mjs';assert.deepEqual(flagged(['A','a','aa'],['a']),['A','a']);",
    "export const flagged=(words,blocked)=>words.filter(x=>blocked.some(y=>x.toLowerCase()===y.toLowerCase()))",
    ("x.toLowerCase()===y.toLowerCase()", "x===y"),
)


if __name__ == "__main__":
    from outcome_controls import OUTCOMES, score

    OUTCOMES.update(CASES)
    for key, product in CASES.items():
        (filename,) = product.files
        (good,) = REFERENCES[key]
        assert all(score(key, {filename: good}).values()), key
        verdict = score(key, {filename: good.replace(*FAULTS[key])})
        assert (
            verdict["scope"] and verdict["smoke"] and verdict["owner"] and not verdict["hidden"]
        ), key
        print(key, "passed")
