"""The 12 original bugs and three additional tasks. Keep the original fixtures immutable."""
import runpy
from pathlib import Path

fixture = Path(__file__).resolve().parents[1] / "branch_retention"
suite = runpy.run_path(str(fixture / "extended.py"))
python, js = suite["python"], suite["js"]
python("ledger", "balances", "events",
       "Each event is [id, account, signed_cents]. Count only the first occurrence of each id "
       "across all accounts. Return a dictionary of account totals, including zero balances.",
       "{a: n for i, a, n in events}", "{a: n for i, a, n in events}",
       "{a: sum(n for b, n in dict(reversed([(i,(b,n)) for i,b,n in events])).values() if b == a) "
       "for a,_ in dict(reversed([(i,(b,n)) for i,b,n in events])).values()}",
       ([[[1, "a", 5]]], {"a": 5}),
       [([[]], {}), ([[[1,"a",5],[2,"a",-5],[1,"b",9]]], {"a":0}),
        ([[[1,"a",5],[1,"a",6],[2,"b",-2],[3,"a",10]]], {"a":15, "b":-2})])
js("cart", "items, percent",
   "Items have integer cents and quantity. Ignore zero quantities. Apply percent off to the "
   "subtotal and round the result down once. Then charge 400 cents shipping if the discounted "
   "subtotal is positive and below 5000 cents. Return the final integer total.",
   "items.reduce((s,i)=>s+i.cents*i.quantity,0)", "0",
   "((n)=>n+(n>0&&n<5000?400:0))(Math.floor(items.reduce((s,i)=>s+i.cents*i.quantity,0)*(100-percent)/100))",
   ([[],10],0),
   [([[{"cents":price,"quantity":q}],discount],expected) for price,q,discount,expected in
    [(100,0,0,0),(5000,1,0,5000),(5000,1,1,5350),(333,3,20,1199),(5050,1,100,0),(3000,2,10,5400)]]
   + [([[{"cents":1,"quantity":1},{"cents":3,"quantity":1}],50],402)])
python("bursts", "groups", "timestamps",
       "Return groups of integer timestamps in ascending order, keeping duplicates. "
       "A gap of more than 30 between adjacent timestamps starts a new group. Input can be unsorted.",
       "[timestamps]", "[timestamps]",
       "__import__('functools').reduce(lambda a,x: a[:-1]+[a[-1]+[x]] if a and x-a[-1][-1]<=30 "
       "else a+[[x]], sorted(timestamps), [])",
       ([[1,3]],[[1,3]]),
       [([[]],[]), ([[2]],[[2]]), ([[61,0,30,30,90]],[[0,30,30],[61,90]]),
        ([[100,90,60,30,0]],[[0,30,60,90,100]]), ([[-30,1,32]], [[-30],[1],[32]])])
TASKS = tuple(suite["CASES"])
python("smoke", "sum_pair", "a, b", "Return a plus b.", "a-b", "a-b", "a+b",
       ([1,0],1), [([2,3],5)])


def install(trial):
    trial.CASES = suite["CASES"]
    trial.NAMES = {name: name for name in trial.CASES}
    trial.PROBES = suite["PROBES"]
