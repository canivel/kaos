"""Derive additional checks from explicit guarantees and existing Python examples.

The document supplies no executable code. Re-run the authorized local test on
the same revision with a small set of instrumented calls. Unknown cases abstain.
"""

import ast
from dataclasses import dataclass
from hashlib import sha256
import re
import shlex

from kaos.harness.requirement_focus import sections, requested
from kaos.harness.factory_inputs import _read

API = re.compile(r"(?<![.\w])([a-zA-Z]\w*\.[a-zA-Z]\w*)\(([\w, ]{1,160})\)")
SCRIPT = re.compile(r"(python3?) (?:-B )?([a-zA-Z0-9_][\w-]*\.py)")


def guarantees(text):
    result = {}
    ambiguous = set()
    for block in sections(text):
        if re.search(
            r"\b(?:unless|optional|may instead|need not|must not use|except when)\b", block, re.I
        ):
            continue
        calls = API.findall(block)
        if not calls:
            continue
        scopes = {s.split(".")[0] for s, _ in calls}
        if len(scopes) != 1:
            continue
        lock = bool(
            re.search(
                r"\bmust\b[^.\n]{0,100}\bBEGIN IMMEDIATE before (?:any |database )?reads\b",
                block,
                re.I,
            )
        )
        rollback = bool(re.search(r"\b(?:roll back|rollback) on (?:failure|error)\b", block, re.I))
        immutable = bool(
            re.search(
                r"\bmust not (?:modify|mutate) (?:its |their |the )?(?:inputs|arguments)\b",
                block,
                re.I,
            )
        )
        if len(calls) > 1 and not re.search(
            r"\b(?:both|all) (?:entry points|functions|operations) must\b", block, re.I
        ):
            continue
        for key, args in calls:
            database = args.split(",")[0].strip().lower() in {"db", "conn", "connection"}
            rules = tuple(
                name
                for name, ok in [
                    ("lock", database and lock),
                    ("rollback", database and rollback and lock),
                    ("immutable", immutable and not database),
                ]
                if ok
            )
            if key in result:
                ambiguous.add(key)
            if rules:
                result[key] = rules
    return {k: v for k, v in result.items() if k not in ambiguous}


@dataclass(frozen=True)
class Replay:
    script: str
    command: str
    names: tuple[str, ...]
    document: str


def derive(text, suite, source, document=""):
    match = SCRIPT.fullmatch(suite)
    if not match or not source or len(source) > 32000:
        return
    rules = guarantees(text)
    if not rules:
        return
    try:
        tree = ast.parse(source)
    except (SyntaxError, RecursionError, ValueError):
        return
    imported = {
        n.name
        for line in tree.body
        if isinstance(line, ast.Import)
        for n in line.names
        if not n.asname
    }
    used = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
        ):
            if node.func.value.id in imported:
                used.add(node.func.value.id + "." + node.func.attr)
    enabled = {k: v for k, v in rules.items() if k in used}
    if not 1 <= len(enabled) <= 8:
        return
    script = match[2]
    binding = (script, sha256(source.encode()).hexdigest(), enabled)
    command = match[1] + " -B -c " + shlex.quote("spec=" + repr(binding) + "\n" + _PROGRAM)
    return Replay(script, command, tuple(enabled), document)


async def prepare(session, request, suite):
    match = SCRIPT.fullmatch(suite)
    if not match:
        return
    doc = await requested(session, request)
    if not doc or not guarantees(doc[1]):
        return
    source = await _read(session.workspace, match[2], session.permissions, session.hooks, 32000)
    return derive(doc[1], suite, source, doc[0])


# Apply checks to observed calls only. Original tests are always run separately.
_PROGRAM = r"""
import ast,copy,hashlib,sqlite3,re
from pathlib import Path
script,digest,rules=spec
source=Path(script).read_text(encoding="utf-8")
if hashlib.sha256(source.encode()).hexdigest()!=digest:raise RuntimeError("Acceptance script changed")
counts=set()
class Wrap(ast.NodeTransformer):
    def visit_Call(self,n):
        self.generic_visit(n)
        f=n.func
        if isinstance(f,ast.Attribute) and isinstance(f.value,ast.Name):
            k=f.value.id+"."+f.attr
            if k in rules:
                n.args[:0]=[ast.Constant(k),f]
                n.func=ast.Name(id="_kaos_observe",ctx=ast.Load())
        return n
def observe(key,fn,/,*args,**kwargs):
    if key in counts or kwargs or not args:
        return fn(*args,**kwargs)
    if "immutable" in rules[key]:
        def plain(v):
            return (type(v) in (int,str,bool,type(None)) or
               (type(v) in (list,tuple) and all(plain(x) for x in v)) or
               (type(v)==dict and all(plain(k) and plain(x) for k,x in v.items())))
        if not plain(args):return fn(*args)
        before=copy.deepcopy(args)
        result=fn(*args)
        if before!=args:raise AssertionError(key+" mutated an input")
        counts.add(key)
        return result
    db=args[0]
    if type(db)!=sqlite3.Connection or db.in_transaction or not hasattr(db,"serialize"):
        return fn(*args)
    if db.execute("pragma database_list").fetchone()[2]:
        return fn(*args)
    try:
        snap=db.serialize()
        tail=copy.deepcopy(args[1:])
    except (TypeError,sqlite3.Error):
        return fn(*args)
    sql=[]
    db.set_trace_callback(sql.append)
    try:result=fn(*args)
    finally:db.set_trace_callback(None)
    statements=[" ".join(q.upper().split()) for q in sql]
    if not any(re.match(r"(INSERT|UPDATE|DELETE|REPLACE)\b",s) for s in statements):
        return result
    first=next((s for s in statements if re.match(r"(BEGIN|SELECT|WITH|INSERT|DELETE|UPDATE|REPLACE)\b",s)),"")
    if not re.match(r"BEGIN IMMEDIATE\b",first):
        raise AssertionError(key+" must acquire BEGIN IMMEDIATE before reading or writing")
    if "rollback" in rules[key]:
        shadow=sqlite3.connect(":memory:")
        try:
            shadow.deserialize(snap)
            tables=shadow.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'").fetchall()
            for i,(name,) in enumerate(tables):
                for op in ("INSERT","UPDATE","DELETE"):
                    shadow.execute('CREATE TEMP TRIGGER "__kaos_'+op+str(i)+'" AFTER '+op+' ON "'+name.replace('"','""')+'" BEGIN SELECT RAISE(ABORT, \'kaos simulated failure\'); END')
            try:fn(shadow,*tail)
            except sqlite3.Error as e:
                if "kaos simulated failure" not in str(e):return result
                if shadow.in_transaction:
                    raise AssertionError(key+" left transaction open on injected write failure; roll back before propagating") from None
            else:return result
        finally:shadow.close()
    counts.add(key)
    return result
tree=ast.fix_missing_locations(Wrap().visit(ast.parse(source)))
exec(compile(tree,script,"exec"),{"__name__":"__main__","__file__":script,"_kaos_observe":observe})
print("KAOS_OBSERVED",",".join(sorted(counts)))
"""


def observed(probe, output):
    last = output.rstrip().splitlines()[-1:] or [""]
    if not last[0].startswith("KAOS_OBSERVED "):
        return []
    return [name for name in probe.names if name in last[0].split(" ", 1)[1].split(",")]


async def verify_handoff(gate, probe, after, paths):
    """Rebuild evidence on the assembled snapshot. Never trust worker self-reports."""
    import asyncio
    from kaos.harness import regression

    if not probe:
        return
    if probe.document in paths or probe.script in paths:
        return dict(
            passed=False,
            reason="The source specification or test changed. Review before relying on generated checks.",
        )
    if not await regression._permit(
        gate, probe.command, "Replay acceptance against combined changes"
    ):
        return dict(passed=False, reason="Verification permission denied.")
    result = await asyncio.to_thread(regression._run, gate.workspace, after, probe.command)
    covered = observed(probe, result.output)
    ok = result.returncode == 0 and len(covered) == len(probe.names)
    return dict(
        passed=ok,
        expected=list(probe.names),
        covered=covered,
        reason=""
        if ok
        else "Missing or failed evidence for "
        + ", ".join(n for n in probe.names if n not in covered),
    )
