"""Optional executable diagnostics for explicitly unrestricted sequences.

Exercise ordinary values first. Instrumented counts are evidence about a finite
workload only. Neither probe can certify complexity or satisfy a required gate.
"""

from __future__ import annotations

import asyncio
import json
import re
import shlex
import subprocess
from dataclasses import dataclass

from kaos.harness.evolution_cases import test_path
from kaos.harness.factory_inputs import _imports, _read
from kaos.harness.workspace import WorkspaceError


@dataclass(frozen=True)
class Rule:
    symbol: str
    strings: bool
    linear: bool


def extract(request):
    if not request or len(request) > 12000:
        return None
    rules = []
    for sentence in re.split(r"[.!?\n]", request):
        m = re.fullmatch(
            r"\s*([A-Za-z_]\w*)\(\w+\)\s+(?:accepts|takes|receives) any "
            r"(?:list|array|sequence) of (integers|strings)(?:,? including (?:duplicates|empty inputs|empty lists|the empty list)(?: and duplicates)?)?\s*",
            sentence,
            re.I | re.ASCII,
        )
        if m:
            rules.append((m[1], m[2].lower() == "strings"))
    if len(rules) != 1:
        return
    linear = bool(re.search(r"\b(?:linear (?:expected )?|O\(n\) )time\b", request, re.I))
    return Rule(*rules[0], linear)


# Multiple input distributions make scans at both ends observable. The
# comparison wrappers maintain value-based hashing for maps and sets.
_PY = """
import sys,json
sys.path.insert(0,'.')
from MODULE import SYMBOL as run
T=str if STRINGS else int
for a in [[],[T(0)],[T(1),T(1)],[T(2),T(1),T(2)]]:
    result=run(a)
    if hasattr(result,"__next__") or hasattr(result,"__await__"): raise TypeError
class Counted(T):
    __hash__=T.__hash__
    def __eq__(self,other):
        global hits
        hits+=1
        return T.__eq__(self,other)
    def __ne__(self,other):
        global hits
        hits+=1
        return T.__ne__(self,other)
def trace(frame,event,arg):
    global steps
    if event=='line' and frame.f_code.co_filename.startswith(base):
        steps+=1
    return trace
import os
base=os.getcwd()+os.sep
def measure(n,repeat):
    global hits,steps
    hits=steps=0
    a=[T(i%7 if repeat else n-i) for i in range(n)]
    sys.settrace(trace)
    try: run(a)
    finally: sys.settrace(None)
    run(list(map(Counted,a)))
    return [steps,hits]
print(json.dumps([[measure(n,r) for n in (64,256)] for r in (False,True)] if LINEAR else []))
"""

_JS = """
const run = require('./MODULE').SYMBOL;
const value = STRINGS ? String : Number;
function call(a) {
  const out=run(a);
  if(out && (typeof out.then==='function'||typeof out.next==='function'))throw Error();
}
for (const a of [[],[0],[1,1],[2,1,2]]) call(a.map(value));
function measure(n,repeat) {
  let reads=0;
  const a=Array.from({length:n},(_,i)=>value(repeat?i%7:n-i));
  call(new Proxy(a,{get(t,k,r){ if(typeof k==='string' && /^\\d+$/.test(k)) reads++;
    return Reflect.get(t,k,r); }}));
  return [reads];
}
console.log(JSON.stringify(LINEAR ? [false,true].map(r=>[64,256].map(n=>measure(n,r))) : []));
"""


def assess(raw, rule, python):
    """Return a bounded, host-authored observation without forwarding any stdout."""
    if len(raw) > 256:
        return
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return
    if not rule.linear:
        return "sampled" if data == [] else None
    names = ("line events", "key comparisons") if python else ("indexed reads",)
    if not isinstance(data, list) or len(data) != 2:
        return
    issue = None
    for pair in data:
        if not isinstance(pair, list) or len(pair) != 2:
            return
        for row in pair:
            if (
                not isinstance(row, list)
                or len(row) != len(names)
                or not all(type(v) is int and 0 <= v <= 10**10 for v in row)
            ):
                return
        for label, x, y in zip(names, *pair):
            if y > max(2048, x * 9):
                issue = f"Possible repeated scan. For 64 then 256 items, {label} grew from {x} to {y}. Review the requested linear bound."
    return issue or "sampled"


@dataclass(frozen=True)
class Probe:
    rule: Rule
    module: str
    script: str
    original: str
    argv: tuple[str, ...]

    async def observe(self, gate):
        s = gate.s
        first = None
        for attempt in range(2):
            if self.original != await _read(s.workspace, self.script, s.permissions, s.hooks, 8192):
                return ""
            if not await _read(s.workspace, self.module, s.permissions, s.hooks, 64000):
                return ""
            if not await s._decide(
                "Sample sequence boundaries and operation counts",
                "execute",
                {"command": shlex.join(self.argv)},
                tool="bash",
            ):
                return ""
            try:
                r = await asyncio.to_thread(
                    s.workspace.run_argv, list(self.argv), timeout=min(5, gate.policy.timeout)
                )
            except (WorkspaceError, OSError, subprocess.SubprocessError):
                return ""
            if r.returncode or r.timed_out or r.interrupted:
                return "Extra sample inconclusive. Check uncovered boundary behavior."
            result = assess(r.output, self.rule, self.module.endswith(".py"))
            if not result:
                return ""
            if result == "sampled":
                if attempt:
                    return "Operation counts varied on replay. Review complexity."
                return "Empty, singleton and repeated inputs ran without errors. Outputs still need review."
            if attempt:
                return (
                    result
                    if result == first
                    else "Operation counts varied on replay. Review complexity."
                )
            first = result
        return ""


def derive(rule, command, source):
    script = test_path(command)
    if not script or not re.fullmatch(r"\w+\.(py|js|cjs)", script, re.ASCII):
        return
    runner = shlex.split(command)[0]
    python = script.endswith(".py")
    fn = rule.symbol
    if python and runner in {"python", "python3"}:
        try:
            paths = _imports(script, source, fn)
        except (SyntaxError, ValueError, RecursionError):
            return
        if len(paths) != 1 or not re.search(r"\bassert\s+" + re.escape(fn) + r"\(\s*\[", source):
            return
        module = paths.pop()
        if not re.fullmatch(r"[A-Za-z_]\w*\.py", module, re.ASCII):
            return
        args = ("-I", "-B", "-c")
    elif not python and runner == "node":
        imports = re.findall(
            r"""(?m)^\s*const\s*\{([^}]+)\}\s*=\s*require\(['"]\./([\w-]+(?:\.[cj]*js)?)['"]\)""",
            source,
            re.ASCII,
        )
        matches = [m for names, m in imports if fn in [s.strip() for s in names.split(",")]]
        if len(matches) != 1 or not re.search(r"\b" + re.escape(fn) + r"\(\s*\[", source):
            return
        module = matches[0] if "." in matches[0] else matches[0] + ".js"
        args = ("-e",)
    else:
        return
    fields = {
        "MODULE": module[:-3] if python else module,
        "SYMBOL": fn,
        "STRINGS": rule.strings,
        "LINEAR": rule.linear,
    }
    program = re.sub(
        r"\b(MODULE|SYMBOL|STRINGS|LINEAR)\b",
        lambda m: (
            str(fields[m[0]])
            if python
            else (json.dumps(fields[m[0]]) if type(fields[m[0]]) is bool else fields[m[0]])
        ),
        _PY if python else _JS,
    )
    return Probe(rule, module, script, source, (runner, *args, program))


async def prepare(session, command, rule):
    script = test_path(command)
    if not script or not re.fullmatch(r"\w+\.(py|js|cjs)", script, re.ASCII):
        return
    source = await _read(session.workspace, script, session.permissions, session.hooks, 8192)
    if source:
        return derive(rule, command, source)
