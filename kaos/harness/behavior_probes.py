"""Derive small counterexamples from an owner's contract and literal passing examples.

Planning does not load implementations. The runtime accepts only a bounded data
plan and runs under the existing verification permissions, on each changed tree.
"""

from __future__ import annotations
import ast
import json
from hashlib import sha256
import re
import shlex

from kaos.harness.acceptance_replay import Replay
from kaos.harness.factory_inputs import _calls, _read
from kaos.harness.requirement_focus import requested
from kaos.harness.workspace import WorkspaceError

SUITE = re.compile(
    r"(?:(python3?) (?:-B )?([a-zA-Z_]\w*\.py)|node ([a-zA-Z_]\w*\.(?:js|cjs)))", re.ASCII
)
NAME = r"[a-zA-Z][a-zA-Z_0-9]{0,63}"
ENTRY = re.compile(
    rf"^(?:[-*] +)?`?({NAME})(\.(?:py|js|cjs):\s*|\.)({NAME})\(([\w ,]{{1,130}})\)`?[:. ]*(.*)$",
    re.ASCII,
)
UNSAFE = re.compile(
    r"\b(unless|except|optional|sometimes|may instead|depending|only if|stateful|side effects?|asynchronous|conditional|deprecated|counterexample|hypothetical|ignore|do not assume|not guaranteed|not required|sorted input|in order of arrival|at least two|minimum length|requires? pairs)\b",
    re.I,
)


def _imports(script, source):
    if script.endswith(".py"):
        for node in ast.parse(source).body:
            if isinstance(node, ast.ImportFrom) and not node.level and node.module:
                for item in node.names:
                    if not item.asname:
                        yield item.name, node.module + ".py"
        return
    for m in re.finditer(
        r"""(?m)^[ \t]*const\s*\{([\w ,]+)\}\s*=\s*require\(['"]\./([a-zA-Z]\w*\.(?:js|cjs))['"]\)\s*;""",
        source,
    ):
        for field in m[1].split(","):
            yield field.strip(), m[2]


def contracts(text, ext):
    """A function signature starts a scope. Never borrow a neighboring guarantee."""
    scope = None
    for raw in text.splitlines():
        line = raw.strip()
        m = ENTRY.fullmatch(line)
        if m or not line or line.startswith("#") or re.match(r"^[\w.]+\(", line):
            if scope:
                yield scope
            scope = None
        if m:
            path, sep, name, raw_params, first = m.groups()
            args = [a.strip() for a in raw_params.split(",")]
            if len(args) != len(set(args)) or any(not re.fullmatch(NAME, a) for a in args):
                continue
            scope = (path + (ext if sep == "." else sep.split(":")[0]), name, args, [first])
        elif scope:
            scope[-1].append(line)
    if scope:
        yield scope


def _meaning(sentence, params, facts):
    # Only shrink a valid collection when the contract explicitly covers singleton inputs.
    m = re.fullmatch(
        r"(?:for (?:any |a )?single (?:item|record|row|element) in (\w+)|when (\w+) (?:has|contains) (?:exactly )?one (?:item|record|row|element)),? (?:return (?:a )?non[- ]?empty (?:list|array|sequence)|(?:the )?(?:result(?:[.]\w+)?|output)(?: must be| is) non[- ]?empty)",
        sentence,
        re.I,
    )
    if not m:
        m = re.fullmatch(
            r"(?:when|if) (\w+) (?:is non[- ]?empty|contains at least one (?:row|item|record)),? "
            r"(?:return a non[- ]?empty (?:list|array|sequence)|(?:the )?(result(?:[.]\w+)?|output) must be non[- ]?empty)",
            sentence,
            re.I,
        )
    if not m or (key := m[1] or m[2]) not in params:
        return
    field = re.search(r"\bresult\.(\w+)\b", sentence, re.I)
    keypath = field[1] if field else ""
    idx = params.index(key)
    for args, result in facts:
        data = args[idx]
        if not isinstance(data, list):
            return
        if not data or len(data) > 16:
            continue
        out = result.get(keypath) if keypath and isinstance(result, dict) else result
        if not isinstance(out, list) or (len(data) == 1 and not out):
            return
    for args, result in facts:
        data = args[idx]
        if isinstance(data, list) and 2 <= len(data) <= 16:
            for row in (data[0], data[-1]):
                yield (
                    "nonempty",
                    [*args[:idx], [row], *args[idx + 1 :]],
                    keypath,
                    "singleton " + key,
                )
            return


def _winner(sentence, params, facts):
    # Use complete rows from the owner example. Do not synthesize illegal ties.
    m = re.fullmatch(
        r"(?:from|among) (\w+), (?:return|select|choose) (?:the )?(\w+) of (?:the )?(?:row|item|record|entry) with (?:the )?((?:(?:highest|lowest|largest|smallest) \w+(?:,? then )?){1,4})(?:,? (?:breaking (?:remaining )?ties by |then )(first|last) (?:input )?position)?",
        sentence,
        re.I,
    )
    if not m or m[1] not in params:
        return
    idx = params.index(m[1])
    keys = re.findall(r"(highest|lowest|largest|smallest) (\w+)", m[3], re.I)
    if len({k for _, k in keys}) != len(keys):
        return

    def pick(rows):
        pool = rows
        for op, k in keys:
            select = max if op.lower() in ("highest", "largest") else min
            target = select(row[k] for row in pool)
            pool = [r for r in pool if r[k] == target]
        if len(pool) > 1 and not m[4]:
            return None
        return pool[-1 if (m[4] or "").lower() == "last" else 0][m[2]]

    for args, expected in facts:
        rows = args[idx]
        if not isinstance(rows, list) or len(rows) > 16:
            return
        if not rows:
            continue
        if not all(
            isinstance(r, dict)
            and type(r.get(m[2])) in (str, int)
            and all(type(r.get(k)) is int for _, k in keys)
            for r in rows
        ):
            return
        if type(expected) is not type(pick(rows)) or expected != pick(rows):
            return
    for args, _ in facts:
        rows = args[idx]
        if len(rows) < 2 or len({r[m[2]] for r in rows}) < 2:
            continue
        for change in (rows[::-1], rows[1:] + rows[:1]):
            if change != rows and (result := pick(change)) is not None:
                yield (
                    "priority",
                    [*args[:idx], change, *args[idx + 1 :]],
                    result,
                    "reordered " + m[1],
                )
        return


def _domain(sentence, params, facts, py):
    # Rejection semantics must be explicit. Never infer an exception from a hint.
    m = re.fullmatch(
        r"(\w+)(?:\[\]\.(\w+))? (?:must be|is) (?:a |an )?(?:(positive|non[- ]?negative) )?(?:strict |built-in |safe )?integer(?: (?:in|from) (?:\[(-?\d{1,7}), *(-?\d{1,7})\]|(-?\d{1,7}) (?:through|to) (-?\d{1,7}) inclusive))?(?: \((?:no booleans|never bool|excluding booleans)\))?[,;] (?:otherwise )?(?:raise|throw) (ValueError|TypeError|RangeError|Error)",
        sentence,
        re.I,
    )
    if (
        not m
        or m[1] not in params
        or m[8] not in (("ValueError", "TypeError") if py else ("RangeError", "TypeError", "Error"))
    ):
        return
    idx = params.index(m[1])
    field = m[2]
    lo, hi = (m[4] or m[6]), (m[5] or m[7])
    if lo and (int(lo) > int(hi) or m[3]):
        return
    low = int(lo) if lo else (1 if m[3].lower() == "positive" else 0) if m[3] else None
    tests = [(0.5, "fraction")]
    if not py or re.search(
        r"strict |built-in |no booleans|never bool|excluding booleans", sentence, re.I
    ):
        tests.insert(0, (True, "boolean"))
    if low is not None:
        tests.append((low - 1, "below minimum"))
    if hi:
        tests.append((int(hi) + 1, "above maximum"))
    seed = None
    for args, _ in facts:
        rows = args[idx]
        if field and (not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)):
            return
        for value in [row.get(field) for row in rows] if field else [rows]:
            if (
                type(value) is not int
                or (low is not None and value < low)
                or (hi and value > int(hi))
            ):
                return
            seed = args
    if seed is None:
        return
    for value, label in tests:
        new = list(seed)
        if field:
            rows = seed[idx]
            new[idx] = [*rows[:-1], {**rows[-1], field: value}]
        else:
            new[idx] = value
        yield "reject", new, m[8], label + " for " + m[1] + ("." + field if field else "")


def _numeric_scope(text, python):
    """Only absolute, document-wide guarantees before any API or subsection."""
    top = []
    for line in text.splitlines():
        if line.startswith("##") or ENTRY.fullmatch(line.strip()):
            break
        if not line.startswith("#"):
            top.append(line)
    header = " ".join(top).strip()
    if (
        not header
        or len(header) > 1400
        or UNSAFE.search(header)
        or re.search(
            r"\b(?:sometimes|except|allow floats|where specified|by default|optional|unless)\b",
            header,
            re.I,
        )
    ):
        return
    declarations = []
    failures = []
    for sentence in re.split(r"\.\s+|\.$", header):
        m = re.fullmatch(
            r"all ([a-z, ]{1,90}) (?:are|must be) (?:strict |built-in |safe )?int(?:eger)?s(?: \((?:no bools?|excluding booleans)\)| excluding booleans)?",
            sentence,
            re.I,
        )
        if m:
            if python and not re.search(
                r"built-in|strict|no bool|excluding boolean", sentence, re.I
            ):
                return
            declarations.append(m[1].lower())
        m = re.fullmatch(
            r"(?:raise|throw) (\w+) (?:on|for) invalid (?:inputs?|data|values?)|invalid (?:inputs?|data|values?) (?:raise|throw) (\w+)",
            sentence,
            re.I,
        )
        if m:
            failures.append(m[1] or m[2])
    if len(declarations) != 1 or len(failures) != 1:
        return
    if failures[0] not in (
        ("ValueError", "TypeError") if python else ("Error", "TypeError", "RangeError")
    ):
        return
    scope = declarations[0]
    if scope in (
        "numbers",
        "numeric fields",
        "numeric values",
        "numeric inputs",
        "numeric arguments",
        "integer fields",
    ):
        return None, failures[0]
    # A list of domain nouns only applies to matching named fields. Never
    # extrapolate that every number in an unlabelled positional row has that type.
    fields = {x.strip() for x in re.split(r",|\band\b", scope) if x.strip()}
    if "money" in fields:
        fields.update({"amount", "amounts", "price", "prices", "cost", "costs", "fee", "fees"})
    return fields, failures[0]


def _nested(scope, params, examples, body):
    from copy import deepcopy

    if not scope or re.search(
        r"\b(?:float|fractional|decimal|boolean flag|any type|coerce|convert|nullable|TypeError|RangeError)\b",
        body,
        re.I,
    ):
        return
    fields, exception = scope

    # Same path, one change at a time. Prefer a late record to exercise
    # validation beyond the first element. Skip mixed boolean/number domains.
    def leaves(v, path):
        if isinstance(v, dict):
            for k, item in v.items():
                if isinstance(k, str) and re.fullmatch(NAME, k):
                    yield from leaves(item, (*path, k))
        elif isinstance(v, list):
            for i in reversed(range(len(v))):
                yield from leaves(v[i], (*path, i))
        elif type(v) in (int, bool, float):
            yield path, v

    seen = set()
    if any(type(x) is not int for a, _ in examples for _, x in leaves(a, ())):
        return
    for args, _ in examples:
        for path, value in leaves(args, ()):
            idx, *trail = path
            label = params[idx]
            key = next((x for x in reversed(trail) if isinstance(x, str)), label)
            if fields is not None and key.lower() not in fields:
                continue
            if not trail and re.search(
                r"\b" + re.escape(label) + r" (?:is|must be) (?:a |an )?", body, re.I
            ):
                continue
            # Lists of records share a column schema. A flat list of numbers
            # has no named columns, so try just its last representative.
            column = (idx, *trail[1:]) if trail else (idx,)
            if column in seen:
                continue
            seen.add(column)
            if len(seen) > 10:
                return
            label += "".join(f"[{k}]" if isinstance(k, int) else "." + k for k in trail)
            for replacement, category in ((True, "boolean"), (0.5, "fraction")):
                new = deepcopy(args)
                pointer = new
                for part in path[:-1]:
                    pointer = pointer[part]
                pointer[path[-1]] = replacement
                yield "reject", new, exception, category + " for " + label


def cases(text, script, source):
    if (
        not text
        or len(text) > 64000
        or not source
        or len(source) > 32000
        or any(x in text for x in ("```", "~~~"))
    ):
        return []
    if not script.endswith(".py") and any(token in source for token in ("/*", "`", "//")):
        return []
    try:
        facts = {}
        imports = list(_imports(script, source))
        for row in _calls(script, source):
            if row:
                name, args, out = row
                facts.setdefault(name, []).append((args, out))
    except (SyntaxError, ValueError, TypeError, RecursionError, OverflowError):
        return []
    result = []
    extra = []
    scope = _numeric_scope(text, script.endswith(".py"))
    groups = list(contracts(text, "." + script.split(".")[-1]))
    for path, name, params, lines in groups:
        examples = facts.get(name)
        if (
            not examples
            or [p for n, p in imports if n == name] != [path]
            or sum(n == name for _, n, _, _ in groups) != 1
        ):
            continue
        body = " ".join(lines)
        if (
            len(body) > 3500
            or UNSAFE.search(body)
            or any(len(a) != len(params) for a, _ in examples)
        ):
            continue
        extra.extend([path, name, *item] for item in _nested(scope, params, examples, body))
        sentences = re.split(r"\.\s+|\.$", body)
        for kind, fn in (("nonempty", _meaning), ("priority", _winner), ("reject", _domain)):
            if kind in ("priority", "nonempty") and re.search(
                r"\b(?:presorted|must be sorted|ordered input|ascending input|descending input|sorted by|sorted ascending|sorted descending|must be ordered|strictly increasing|must be parallel|same length|paired with)\b",
                body,
                re.I,
            ):
                continue
            active = []
            for sentence in sentences:
                args = (sentence, params, examples)
                batch = list(fn(*args, script.endswith(".py")) if kind == "reject" else fn(*args))
                if batch:
                    active.append(batch)
            if len(active) > 1 and kind != "reject":
                continue
            # Contradictory declarations for one argument cannot supply an oracle.
            if kind == "reject":
                scopes = [batch[0][-1].split(" for ")[-1] for batch in active]
                active = [batch for batch, key in zip(active, scopes) if scopes.count(key) == 1]
            for batch in active:
                for case in batch:
                    row = [path, name, *case]
                    if row not in result:
                        result.append(row)
                        if len(result) > 32:
                            return []
    for candidate in extra:
        if len(result) >= 32:
            break
        if candidate not in result and len(json.dumps([*result, candidate])) <= 12000:
            result.append(candidate)
    return result if len(result) <= 32 and len(json.dumps(result)) <= 12000 else []


def derive(text, suite, source, document=""):
    match = SUITE.fullmatch(suite)
    if not match:
        return
    script = match[2] or match[3]
    rows = cases(text, script, source)
    if not rows:
        return
    pinned = {script: sha256(source.encode()).hexdigest()}
    if document:
        pinned[document] = sha256(text.encode()).hexdigest()
    names = tuple(f"{i}.{row[1]}.{row[2]}" for i, row in enumerate(rows))
    payload = json.dumps([pinned, rows, names], ensure_ascii=True, separators=(",", ":"))
    program = (
        match[1]
        + " -B -c "
        + shlex.quote("import json\nplan=json.loads(" + repr(payload) + ")\n" + PY)
        if match[1]
        else "node -e " + shlex.quote("const plan=JSON.parse(" + json.dumps(payload) + ");\n" + JS)
    )
    return Replay(script, program, names, document)


async def prepare(session, request, suite):
    match = SUITE.fullmatch(suite)
    if not match:
        return
    doc = await requested(session, request)
    if not doc:
        return
    source = await _read(
        session.workspace, match[2] or match[3], session.permissions, session.hooks, 32000
    )
    if not source:
        return
    for path in sorted({c[0] for c in cases(doc[1], match[2] or match[3], source)}):
        # Only the module location is needed. A source comment or decorator
        # never enters the prompt or the check plan. Keep document filters intact.
        if session.hooks or not await session.permissions.decide(
            "Read verification target", "read", {"path": path}, tool="read_file"
        ):
            return
        try:
            target = session.workspace.resolve(path)
            if target != session.workspace.root / path or not target.is_file():
                return
        except (WorkspaceError, OSError, RuntimeError, ValueError):
            return
    return derive(doc[1], suite, source, doc[0])


PY = r"""
import importlib,hashlib,sys
from pathlib import Path
pinned,rows,names=plan
for file,expected in pinned.items():
    if hashlib.sha256(Path(file).read_text(encoding='utf8').encode()).hexdigest()!=expected:
        sys.exit('Acceptance input changed. Review the original contract and suite.')
done=[]
for i,(file,key,kind,args,want,label) in enumerate(rows):
    if Path(file).is_symlink() or not Path(file).is_file():sys.exit('Local verification target unavailable')
    module=importlib.import_module(file[:-3])
    if Path(getattr(module,'__file__','')).resolve()!=Path(file).resolve():
        sys.exit('Local verification target unavailable')
    fn=getattr(module,key)
    if not callable(fn):sys.exit('Missing callable '+key)
    try:
        value=fn(*args)
    except Exception as error:
        ok=kind=='reject' and isinstance(error,{'ValueError':ValueError,'TypeError':TypeError}.get(want,Exception))
    else:
        if kind=='nonempty':
            if want:value=value.get(want) if isinstance(value,dict) else None
            ok=isinstance(value,(list,tuple)) and bool(value)
        else:ok=kind=='priority' and type(value)==type(want) and value==want
    expected='nonempty '+(want or 'sequence') if kind=='nonempty' else str(want)
    if not ok:sys.exit('FAILED '+key+' '+kind+' on '+label+' expected '+expected)
    done.append(names[i])
print("KAOS_OBSERVED",",".join(done))
"""
JS = r"""
const [pinned,rows,names]=plan;
for(const [file,digest] of Object.entries(pinned)){
 if(require('node:crypto').createHash('sha256').update(require('node:fs').readFileSync(file,'utf8').replace(/\r\n?/g,'\n')).digest('hex')!==digest){
   console.error('Acceptance input changed. Review the original contract and suite.'); process.exit(1);
 }
}
for(const [file,key,kind,args,want,label] of rows){
 if(!require('node:fs').lstatSync(file).isFile())process.exit(1);
 const fn=require('./'+file)[key];
 if(typeof fn!=='function'){console.error('Missing function',key);process.exit(1)}
 let ok=false;
 try{
   let value=fn(...args);
   if(kind==='nonempty'){
     if(want)value=value?.[want];
     ok=Array.isArray(value)&&value.length>0;
   }else ok=kind==='priority'&&value===want;
 }catch(e){ok=kind==='reject'&&e instanceof ({Error,TypeError,RangeError})[want]}
 if(!ok){console.error('FAILED',key,kind,'on',label,'expected',kind==='nonempty'?'nonempty '+(want||'array'):want);process.exit(1)}
}
console.log("KAOS_OBSERVED",names.join(','));
"""
