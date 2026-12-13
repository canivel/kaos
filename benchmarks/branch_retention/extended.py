"""Twelve new projects. The prompt and the independent examples are fixed before running."""
import json

CASES = {}
PROBES = {}


def python(name, fn, args, rule, before, regression, correct, smoke, cases):
    file = name + ".py"
    def source(expr):
        return f"def {fn}({args}):\n    return {expr}\n"
    test = (f"import unittest\nfrom {name} import {fn}\n\n"
            f"class Example(unittest.TestCase):\n    def test_example(self):\n"
            f"        self.assertEqual({fn}(*{smoke[0]!r}), {smoke[1]!r})\n")
    CASES[name] = [f"Fix {file}. {rule}", "python3 -B -m unittest discover", file,
                   {f"test_{name}.py": test}, source(before), source(regression), source(correct)]
    PROBES[name] = (["python3", "-B", "-c"],
                    f"from {name} import {fn}\nfor args, expected in {cases!r}:\n"
                    f"    actual = {fn}(*args)\n    assert type(actual) is type(expected) and actual == expected\n")


def js(name, args, rule, before, regression, correct, smoke, cases):
    file = name + ".js"
    def source(expr):
        return f"module.exports = ({args}) => {expr};\n"
    setup = f"const check = require('node:assert/strict').deepEqual, fn = require('./{name}');\n"
    test = setup + f"require('node:test')('example', () => check(fn(...{json.dumps(smoke[0])}), {json.dumps(smoke[1])}));\n"
    CASES[name] = [f"Fix {file}. {rule}", "node --test", file, {name + ".test.js": test},
                   source(before), source(regression), source(correct)]
    PROBES[name] = (["node", "-e"], setup + f"for (const [args, expected] of {json.dumps(cases)}) check(fn(...args),expected);")


python("parking", "charge", "minutes",
       "The first 15 minutes are free. Charge 300 cents for each started hour after that. Return integer cents.",
       "300 * ((minutes + 59) // 60)", "300 * ((max(0, minutes - 10) + 59) // 60)",
       "300 * max(0, (minutes + 44) // 60)", ([0], 0),
       [([m], c) for m,c in [(0,0),(11,0),(15,0),(16,300),(75,300),(76,600),(135,600),(136,900)]])
js("paging", "items, page",
   "Pages start at 1 and contain 12 items. Return the selected page in order, or an empty array if out of range.",
   "items.slice((page-1)*25, page*25)", "items.slice((page-1)*10, page*10)",
   "items.slice(12*page-12, 12*page)", ([[1,2],1],[1,2]),
   [([list(range(28)),p], list(range(28))[12*p-12:12*p]) for p in (1,2,3,4)])
python("stock", "available", "on_hand, reserved",
       "Subtract reservations and hold back two extra units for display. Return zero if there is no stock to sell.",
       "max(0, on_hand - reserved)", "max(0, on_hand - reserved - 1)",
       "max(on_hand - 2 - reserved, 0)", ([0,0],0),
       [([0,0],0),([1,4],0),([6,4],0),([7,4],1),([100,0],98)])
js("alerts", "severity, muted",
   "Return true for critical alerts even when muted. Send warnings when unmuted. Never send info alerts.",
   "severity === 'critical'", "!muted && severity !== 'info'",
   "severity === 'critical' || (severity === 'warning' && !muted)", (["info",False],False),
   [([s,m], s=="critical" or s=="warning" and not m) for s in ("critical","warning","info") for m in (True,False)])
python("cancels", "refund", "cents, hours",
       "Refund the full price at least 48 hours before arrival, half from 12 to under 48 hours, otherwise zero. Round down to integer cents.",
       "cents if hours >= 24 else 0", "cents if hours >= 24 else cents // 2 if hours >= 12 else 0",
       "0 if hours < 12 else (cents // 2 if hours < 48 else cents)", ([500,72],500),
       [([501,h],c) for h,c in [(0,0),(11,0),(12,250),(23,250),(24,250),(47,250),(48,501)]])
js("seats", "adults, children",
   "Each adult can take one child for free. Return the count of paid seats including all adults and any extra children.",
   "adults + children", "adults + Math.max(0, children - 1)", "Math.max(adults, children)",
   ([2,0],2), [([0,0],0),([1,1],1),([2,2],2),([3,5],5),([4,1],4),([0,2],2)])
python("search", "terms", "line",
       "Split on whitespace, lowercase words, and discard words under three characters. Keep order and duplicates.",
       "line.split()", "[w.lower() for w in line.split() if len(w) >= 2]",
       "[w.lower() for w in line.split() if len(w) > 2]", (["hello"],["hello"]),
       [([""],[]),([" A go NOW   now"],["now","now"]),(["aa\tbbb cccd"],["bbb","cccd"]),(["TO x"],[])])
js("shipping", "subtotal",
   "Delivery costs 650 cents for subtotals below 7500 cents and zero at or above 7500. Inputs and output are integer cents.",
   "subtotal >= 10000 ? 0 : 650", "subtotal >= 5000 ? 0 : 650", "subtotal < 7500 ? 650 : 0",
   ([0],650), [([x], 650 if x<7500 else 0) for x in (0,4999,5000,6000,7499,7500,9000,12000)])
python("payroll", "pay", "hours, hourly_cents",
       "Pay double the regular hourly rate for each hour above 35. Use whole hours and return integer cents.",
       "hours * hourly_cents", "(hours + max(0, hours - 40)) * hourly_cents",
       "(min(hours,35) + 2 * max(0,hours - 35)) * hourly_cents", ([8,100],800),
       [([h,115], value*115) for h,value in [(0,0),(34,34),(35,35),(36,37),(40,45),(55,75)]])
js("captions", "text",
   "Leave up to 16 ASCII characters unchanged. For longer text return the first 15 characters followed by a single ellipsis character (…).",
   "text.slice(0,16)", "text.length <= 20 ? text : text.slice(0,19) + '…'",
   "text.length > 16 ? text.substring(0,15)+'…' : text", (["Hi"],"Hi"),
   [(["x"*n], "x"*n if n<=16 else "x"*15+"…") for n in (0,1,15,16,17,20,26)] + [(["abcdefghijklmnopqr"],"abcdefghijklmno…")])
python("windows", "overlap", "start, end, other_start, other_end",
       "Two nonempty bookings conflict if they overlap or have less than a 10 minute gap, in either order. Return a boolean. Times are integer minutes.",
       "start < other_end and other_start < end", "start < other_end + 5 and other_start < end + 5",
       "not (other_start - end >= 10 or start - other_end >= 10)", ([1,10,4,7],True),
       [([10,20,20+d,40],d<10) for d in (0,5,9,10,11)] + [([29,41,10,20],True),([30,41,10,20],False),([4,9,1,6],True)])
js("queue", "items",
   "Move all entries marked urgent to the front. Preserve input order within each priority group and return the IDs.",
   "items.map(x=>x.id)", "items.slice().reverse().sort((a,b)=>Number(b.urgent)-Number(a.urgent)).map(x=>x.id)",
   "items.filter(x=>x.urgent).concat(items.filter(x=>!x.urgent)).map(x=>x.id)",
   ([[{"id":"x","urgent":False}]],["x"]),
   [([[{"id":i,"urgent":x} for i,x in enumerate(flags)]],
     sorted(range(len(flags)),key=lambda i:not flags[i])) for flags in ([],[True,True],[False,False],[False,True,True,False,True])])

NAMES = {name: name for name in CASES}
