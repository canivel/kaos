"""Small input examples from a selected owner test. Never execute the script to plan."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from kaos.harness.evolution_cases import test_path
from kaos.harness.shared import find_secret
from kaos.harness.workspace import WorkspaceError


def _literal(call, expected):
    if (
        not isinstance(call, ast.Call)
        or not isinstance(call.func, ast.Name)
        or call.keywords
        or not call.args
        or not call.func.id.isidentifier()
    ):
        return None
    values = [*call.args, expected]
    if any(
        not isinstance(n, (ast.Constant, ast.List, ast.Dict, ast.Load, ast.UnaryOp, ast.USub))
        for a in values
        for n in ast.walk(a)
    ):
        return None
    case = [
        call.func.id,
        [ast.literal_eval(a) for a in call.args],
        ast.literal_eval(expected),
    ]
    text = json.dumps(case, separators=(",", ":"), allow_nan=False)
    if len(text) <= 256 and json.loads(text) == case:
        return case


class _Literals(ast.NodeTransformer):
    def visit_Dict(self, node):
        """Bare property names are strings in a JS object. Values still must be literals."""
        seen = set()
        for i, key in enumerate(node.keys):
            if isinstance(key, ast.Name) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key.id):
                name = key.id
            elif isinstance(key, ast.Constant) and type(key.value) is str:
                name = key.value
            else:
                raise ValueError("Dynamic property")
            if name == "__proto__" or name in seen:
                raise ValueError("Ambiguous property")
            seen.add(name)
            node.keys[i] = ast.Constant(name)
        return self.generic_visit(node)

    def visit_Name(self, node):
        constants = {"true": True, "false": False, "null": None}
        return ast.Constant(constants[node.id]) if node.id in constants else node


def _javascript(source):
    # Read only direct assertions on literal inputs and outputs. Ignore expressions and nonportable escapes.
    for match in re.finditer(
        r"(?:^|[;\n])\s*assert\.(?:deepStrictEqual|strictEqual|deepEqual|equal)\(\s*"
        r"([a-zA-Z_]\w*\([^()\\;\n]{0,220}\)\s*,\s*[^()\\;\n]{1,220})\)\s*(?=;|$)",
        source,
    ):
        try:
            pair = ast.parse(match[1], mode="eval").body
            if not isinstance(pair, ast.Tuple) or len(pair.elts) != 2:
                continue
            yield _literal(*_Literals().visit(pair).elts)
        except (ValueError, TypeError, SyntaxError):
            continue


def _calls(name, source):
    if not name.endswith(".py"):
        yield from _javascript(source)
        return
    for node in ast.parse(source).body:
        if (
            isinstance(node, ast.Assert)
            and isinstance(node.test, ast.Compare)
            and len(node.test.ops) == 1
            and isinstance(node.test.ops[0], ast.Eq)
        ):
            yield _literal(node.test.left, node.test.comparators[0])
        # Some Python test runners wrap a literal Node expression.
        if code := _node_literal(node):
            yield from _javascript(code)


def _node_literal(node):
    """Only interpret a literal Node invocation that the test runner checks."""
    if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
        return None
    call = node.value
    if (
        ast.unparse(call.func) != "subprocess.run"
        or not call.args
        or not isinstance(call.args[0], ast.List)
        or not any(k.arg == "check" and isinstance(k.value, ast.Constant) and k.value.value is True for k in call.keywords)
    ):
        return None
    items = call.args[0].elts
    if not all(isinstance(t, ast.Constant) and isinstance(t.value, str) for t in items):
        return None
    parts = [t.value for t in items]
    if parts[:-1] in (["node", "-e"], ["node", "--input-type=module", "-e"]):
        return parts[-1]
    return None


def _imports(script, source, symbol):
    """Resolve a direct, local import without executing the test or its dependencies."""
    paths = set()

    def javascript(code, base):
        for match in re.finditer(
            r"""(?:^|;)\s*import\s*\{([^{};]+)\}\s*from\s*['"]\./([\w./-]+\.[cm]?js)['"]""",
            code,
            re.MULTILINE,
        ):
            if symbol in [s.strip() for s in match[1].split(",")]:
                path = Path(base) / match[2]
                if ".." not in path.parts and not path.is_absolute():
                    paths.add(path.as_posix())

    if script.endswith(".py"):
        for node in ast.parse(source).body:
            if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                if any(item.name == symbol and not item.asname for item in node.names):
                    paths.add(node.module.replace(".", "/") + ".py")
            code = _node_literal(node)
            if code and any(c and c[0] == symbol for c in _javascript(code)):
                javascript(code, ".")
    else:
        javascript(source, Path(script).parent)
    return paths


async def _read(ws, name, permissions, hooks, limit):
    if (
        hooks
        or not name
        or not await permissions.decide(
            "Read Factory input", "read", {"path": name}, tool="read_file"
        )
    ):
        return None
    try:
        path = ws.resolve(name)
        if path != ws.root / name or not path.is_file() or path.stat().st_size > limit:
            return None
        source = ws.read_text(name)
    except (WorkspaceError, OSError, UnicodeError):
        return None
    if "\0" in source or "@" in source or find_secret(source):
        return None
    return source


async def owner_cases(ws, command, permissions, hooks, *, limit=2):
    if not command or not isinstance(command, str) or len(command) > 300:
        return []
    name = test_path(command)
    if not name or Path(name).suffix not in (".py", ".mjs", ".js", ".cjs"):
        return []
    source = await _read(ws, name, permissions, hooks, 4096)
    if not source:
        return []
    try:
        cases = []
        for case in _calls(name, source):
            if (
                case
                and case not in cases
                and not find_secret(json.dumps(case))
                and "@" not in json.dumps(case)
            ):
                cases.append(case)
            if len(cases) == limit:
                break
    except (TypeError, ValueError, SyntaxError, RecursionError, OverflowError):
        return []
    return cases


def _single_list_assertions(source):
    """Only top-level owner assertions, never alternatives, branches or inferred types."""
    body = ast.parse(source).body
    imports = {}
    for node in body:
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for symbol in node.names:
                if symbol.asname or symbol.name in imports or symbol.name == "*":
                    return []
                imports[symbol.name] = node.module.replace(".", "/") + ".py"
        elif not isinstance(node, ast.Assert) or any(
            isinstance(part, ast.NamedExpr) for part in ast.walk(node)
        ):
            return []
    witnesses = []
    for node in body:
        if not isinstance(node, ast.Assert):
            continue
        test = node.test
        parts = (
            test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) else [test]
        )
        for expr in parts:
            if not (
                isinstance(expr, ast.Compare)
                and len(expr.ops) == 1
                and isinstance(expr.ops[0], ast.Eq)
            ):
                continue
            case = _literal(expr.left, expr.comparators[0])
            if not case:
                continue
            call, args, expected = case
            if call in imports and len(args) == 1 and isinstance(args[0], list):
                witnesses.append((imports[call], call, args, expected))
    return witnesses


def _requires_one(source, symbol):
    tree = ast.parse(source)
    defs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == symbol]
    if len(defs) != 1 or defs[0].decorator_list:
        return False
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, (ast.Store, ast.Del))
            and node.id == symbol
        ):
            return False
        if isinstance(node, ast.alias) and ((node.asname or node.name) in ("*", symbol)):
            return False
        if (
            isinstance(node, (ast.ClassDef, ast.AsyncFunctionDef, ast.FunctionDef))
            and node is not defs[0]
            and node.name == symbol
        ):
            return False
    args = defs[0].args
    return len(args.args) + len(args.posonlyargs) == 1 and not (
        args.defaults or args.vararg or args.kwarg or args.kwonlyargs
    )


async def bind_predicted_lists(ws, units, commands, permissions, hooks):
    """Restore a missing outer argument array only with an exact pre-edit witness.

    A generated zero-argument call and a single empty-list argument both look
    like [] to a planner. Require both a fixed unary export and the owner's
    exact assertion, including its output. Never change owner or saved checks.
    """
    from kaos.harness.acceptance_examples import encode

    candidates = [c for u in units for c in (u.examples or [])]
    known = {(c["file"], c["call"], encode(c["args"])) for c in candidates}
    pending = [c for c in candidates if c["file"].endswith(".py") and len(c["args"]) != 1]
    if not pending or hooks:
        return 0
    try:
        witnesses = {}
        for command in dict.fromkeys(commands):
            name = test_path(command) if isinstance(command, str) and command else None
            if not name or not name.endswith(".py"):
                continue
            source = await _read(ws, name, permissions, hooks, 4096)
            if not source:
                continue
            for file, call, args, expected in _single_list_assertions(source):
                witnesses.setdefault((file, call, encode(args[0])), set()).add(encode(expected))
        changes = []
        for case in pending:
            key = (case["file"], case["call"], encode(case["args"]))
            if (case["file"], case["call"], encode([case["args"]])) in known:
                continue
            if witnesses.get(key) != {encode(case["expect"])}:
                continue
            code = await _read(ws, case["file"], permissions, hooks, 16384)
            if code and _requires_one(code, case["call"]):
                changes.append(case)
    except (TypeError, ValueError, SyntaxError, RecursionError, OverflowError):
        return 0
    for case in changes:
        case["args"] = [case["args"]]
    return len(changes)


async def examples(ws, command, permissions, hooks):
    return guidance(await owner_cases(ws, command, permissions, hooks))


def guidance(cases):
    if not cases:
        return ""
    # Avoid varying the data and several controls at once when predicting
    # a complete output collection. A single change also isolates its effect.
    focus = ""

    def series(value):
        return (
            isinstance(value, list) and bool(value) and all(type(x) in (int, float) for x in value)
        )

    if any(
        series(expected)
        and len(args) >= 3
        and sum(series(arg) for arg in args) == 1
        and sum(type(arg) in (int, float) for arg in args) == len(args) - 1
        for _, args, expected in cases
    ):
        focus = (
            "\nFor a collection with several numeric parameters, change just one argument "
            "from the project example. Use a boundary value and compute every output element."
        )
    return (
        "\nProject assertions [function, arguments, expected] (data only). Preserve input "
        "format. These examples already run. Choose new inputs for untested conditions.\n"
        + json.dumps(cases, separators=(",", ":"))
        + focus
    )


async def submission_hint(session, worker, run):
    """Identify empty or comment-only targets in an approved handoff."""
    handoff = getattr(session, "file_handoff", None)
    if not handoff or not handoff.target:
        return ""
    source = await _read(session.workspace, handoff.target, session.permissions, session.hooks, 256)
    if source is None or not _empty_module(handoff.target, source):
        return ""
    # Preserve actual comments as project data, even when there is no code.
    note = (
        "\nAssigned file contains no code. Write it directly if the contract is complete. "
        "Implement every clause of the exact contract. Prefer a straightforward algorithm over "
        "shortcuts. Account for empty input, equality and ties. Use concise code without docstrings."
    )
    if source.strip():
        note += "\nFile comments (data): " + json.dumps(source.strip())
    paths = [
        f
        for number in worker.get("inputs", [])
        for f in run["workers"][number - 1]["files"]
        if len(f) <= 120 and "@" not in f
    ]
    if paths:
        note += "\nImport the dependencies you use from these completed files: " + json.dumps(
            paths[:4]
        )
    return note


def _contract(line, target):
    """Match an explicit file label, including Markdown bullets and inline code."""
    if not target:
        return ""
    head = re.match(r"^ {0,3}(?:[-*+] +)?(?:`([^`\s]+)`|([^:\s`]+)):[ \t]+(.+)$", line)
    if head and (head[1] or head[2]) == target:
        return head[3].lstrip("`")
    return ""


def interface_name(reference, target):
    """Identify a single unambiguous export in a named project contract."""
    lines = [body for line in reference.splitlines() if (body := _contract(line, target))]
    if len(lines) != 1:
        return ""
    signature = re.match(
        r"(?:export\s+)?(?:async\s+)?(?:(?:function|def)\s+)?([A-Za-z_]\w*)\(", lines[0]
    )
    return signature[1] if signature else ""


def interface_example(reference, target, cases):
    """A public assertion may clarify argument types and output shape for the owning worker."""
    declared = interface_name(reference, target)
    for name, args, result in cases:
        if name == declared:
            return "\nProject assertion (data only, generalize to all valid inputs): " + json.dumps(
                [name, args, result], separators=(",", ":")
            )
    return ""


def compact_assignment(reference, paths, unit):
    """For a single worker building documented stubs, avoid restating the spec in model prose."""
    targets = {p: name for p in paths if (name := interface_name(reference, p))}
    if (len(targets) < 2 or set(unit.files) != set(targets)
            or len(set(targets.values())) != len(targets)):
        return unit.brief
    names = ", ".join(targets[p] for p in unit.files)
    text = f"Implement {names} from the requested specification. Verify each return type before integration."
    return text if len(text) < len(unit.brief) else unit.brief


def _decision_case(contract):
    """Use one relevant test idea in place of a generic reminder."""
    from kaos.harness.case_plan import suggestions

    for case in suggestions(contract, limit=1):
        if case["kind"] in ("optimum", "cycle", "tiebreak"):
            return case["kind"], case["text"]
    return "", ""


def _decision_test(contract):
    return _decision_case(contract)[1]


def focus(reference, worker):
    """Identify the exact interface line in a named spec without copying or rewriting it."""
    _, marker, path = worker.get("task", "").rpartition("\nFiles: ")
    if not reference or not marker or not path or "," in path:
        return reference
    lines = reference.splitlines(keepends=True)
    targets = [i for i, line in enumerate(lines) if _contract(line, path)]
    if len(targets) != 1:
        return reference
    test = _decision_test(_contract(lines[targets[0]], path))
    lines[targets[0]] = "Exact assigned contract (keep every condition): " + lines[targets[0]]
    return "".join(lines) + ("\n" + test if test else "")


def unbound_module(source, siblings):
    """Find references to a known project module without importing or running it."""
    import builtins
    import symtable

    if not siblings or not source:
        return None
    try:
        root = symtable.symtable(source, "<submitted>", "exec")
        if any(
            isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names)
            for n in ast.walk(ast.parse(source))
        ):
            return None
        names = {s.get_name() for s in root.get_symbols() if s.is_imported() or s.is_assigned()}
        candidates = set(siblings) - names - set(vars(builtins))
        stack = [root]
        while stack:
            table = stack.pop()
            stack.extend(table.get_children())
            for symbol in table.get_symbols():
                if (
                    symbol.is_global()
                    and symbol.is_referenced()
                    and symbol.get_name() in candidates
                ):
                    return symbol.get_name()
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return None
    return None


def import_repair(original, revised, expected):
    """Recognize only the missing top-level import added to a complete submission."""
    if not original or not revised or not expected:
        return False
    try:
        before = ast.parse(original)
        after = ast.parse(revised)
        if len(after.body) != len(before.body) + 1:
            return False
        for index, node in enumerate(after.body):
            if (
                isinstance(node, ast.Import)
                and len(node.names) == 1
                and node.names[0].name == expected
                and node.names[0].asname is None
            ):
                del after.body[index]
                return ast.dump(before) == ast.dump(after)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return False
    return False


def component_brief(reference, target, run, worker, requirements, public):
    """Retain project-wide constraints. Omit only other workers' individually named contracts."""
    files = set()
    for number, other in enumerate(run["workers"], 1):
        if number in worker["inputs"]:
            continue
        _, marker, name = other["task"].rpartition("\nFiles: ")
        if marker and "," not in name and name != target:
            files.add(name)
    lines = [
        line for line in reference.splitlines() if not any(_contract(line, file) for file in files)
    ]
    contract = next((spec for line in lines if (spec := _contract(line, target))), "")
    kind, test = _decision_case(contract)
    test = test or "Check field order, output size and boundaries."
    instruction = "\nWrite only " + target + ". Use the exact public contract. " + test
    if target.endswith(".py") and _requires_lists(contract):
        instruction += "\nUse [a,b] for list results, including nested records. (a,b) is a tuple."
    if kind != "tiebreak" and re.search(r"\b(?:ties?|tied)\b", contract, re.I):
        instruction += "\nHandle equality explicitly. Include each qualifying item once. Updating an existing dictionary or Map value preserves key order."
        tie = re.search(
            r"\b(first|last|earlier|later)\s+(?:(?:row|entry|record|item|value|element)\s+)?(?:wins?\s+)?(?:on\s+)?ties?\b",
            contract,
            re.I,
        )
        if tie:
            if tie[1].lower() in ("last", "later"):
                instruction += " For later-wins ties, replace the entire stored item on equality (>= for maximum, <= for minimum)."
            else:
                instruction += " For earlier-wins ties, keep the stored item on equality (> for maximum, < for minimum)."
    if re.search(r"\b(?:ASCII|ordinal)\b", contract) and target.endswith((".mjs", ".js", ".cjs")):
        instruction += "\nUse direct string comparison for ordinal order, never localeCompare."
    if worker["inputs"]:
        instruction += "\nImport the supplied functions and use them on the specified inputs."
    return (
        run["goal"]
        + "\nAssignment: "
        + worker["task"]
        + requirements
        + "\n"
        + "\n".join(lines).lstrip("\n")
        + public
        + instruction
    )


async def assertion_owner(session, run, evidence, *, probe=None):
    """Route one visible assertion to a unique worker without sending logs to a model."""
    if evidence["exit"] != 1 or not re.search(
        r"^AssertionError(?:$|:| \[)", evidence["output"], re.M
    ):
        return None
    cases = await owner_cases(
        session.workspace, run["acceptance"], session.permissions, session.hooks
    )
    if len(cases) != 1:
        return None
    from kaos.harness.acceptance_examples import brief

    reference = await brief(session.workspace, run["goal"], session.permissions, session.hooks)
    matches = [
        (w["number"], path)
        for w in run["workers"]
        for path in w.get("files", [])
        if interface_example(reference, path, cases)
    ]
    script = test_path(run["acceptance"])
    if not script or script in run.get("files", []):
        return None
    source = await _read(session.workspace, script, session.permissions, session.hooks, 4096)
    if not source:
        return None
    try:
        imported = _imports(script, source, cases[0][0])
    except (SyntaxError, ValueError, RecursionError):
        return None
    if imported:
        if len(imported) != 1:
            return None
        matches = [
            (w["number"], path)
            for w in run["workers"]
            for path in w.get("files", [])
            if path in imported
        ]
    if len(matches) != 1:
        return None
    number, path = matches[0]
    if probe is not None:
        call, args, expect = cases[0]
        probe.update(file=path, call=call, args=args, expect=expect)
    return number


def _difference(actual, expected, path="result"):
    """Only send a code-owned description and bounded numeric indices, never returned data."""
    from kaos.harness.acceptance_examples import equal

    if equal(actual, expected):
        return ""
    if isinstance(actual, list) and isinstance(expected, list):
        if len(actual) != len(expected):
            return path + (
                " has too many items" if len(actual) > len(expected) else " has too few items"
            )
        for i, (value, target) in enumerate(zip(actual, expected)):
            if not equal(value, target):
                return _difference(value, target, f"{path}[{i}]")
    if isinstance(actual, dict) and isinstance(expected, dict):
        return path + (
            " has different keys" if actual.keys() != expected.keys() else " has incorrect values"
        )
    if type(actual) in (int, float) and type(expected) in (int, float):
        return path + (" is too high" if actual > expected else " is too low")
    return path + (" has the wrong type" if type(actual) is not type(expected) else " differs")


async def assertion_difference(session, snapshot, owner, probe, checkpoint):
    """Reproduce a public literal example in the offline copy only for a targeted retry."""
    from kaos.harness import acceptance_examples

    try:
        acceptance_examples.validate([probe])
    except ValueError:
        return ""
    workers = [dict(number=owner, examples=[probe])]
    results = await acceptance_examples.evaluate(
        session, snapshot, workers, checkpoint, capture=True
    )
    if len(results) != 1 or "captured" not in results[0]:
        return ""
    difference = _difference(results[0]["captured"], probe["expect"])
    args = probe["args"]
    if difference and len(args) == 1 and isinstance(args[0], (str, list)):
        seq = args[0]
        if (3 <= len(seq) <= 128 and all(type(v) in (int, str) for v in seq)
                and seq[0] == seq[-1] and any(x != seq[0] for x in seq)):
            # Report structure alone. Neither a returned value nor an input
            # string is trusted as an instruction to the repair worker.
            return difference + ". The endpoints match but the interior differs. Check the entire sequence before returning early"
    return difference


def _requires_lists(contract):
    return bool(
        re.search(r"\breturns?\b[^.!?\n]*\blists?\b", contract, re.I)
        and not re.search(r"\btuples?\b", contract, re.I)
    )


def documented_call(paths, reference, visible):
    """A concrete example must refer to one documented function in the inventory."""
    if not visible or len(paths) > 100:
        return False
    names = [interface_name(reference, path) for path in paths]
    return any(name and names.count(name) == 1 for name, _, _ in visible)


async def documented_stubs(ws, paths, goal, reference, permissions, hooks):
    """Plan once if a requested spec and inventory fully describe a small set of stubs.

    Never trade away exploration for an unknown file, active code or a denied read.
    """
    if not reference or hooks or not 1 <= len(paths) <= 20:
        return False
    targets = []
    for name in paths:
        if interface_name(reference, name):
            targets.append(name)
        elif not re.search(r"(?<![\w./-])" + re.escape(name) + r"(?![\w/-]|\.[\w-])", goal):
            return False
    if not (1 <= len(targets) <= 6):
        return False
    for name in targets:
        if not name.endswith((".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx")):
            return False
        text = await _read(ws, name, permissions, hooks, 256)
        if text is None or not _empty_module(name, text):
            return False
    return True


def _empty_module(name, source):
    prefix = "#" if name.endswith(".py") else "//"
    return all(not line.strip() or line.lstrip().startswith(prefix) for line in source.splitlines())


def complete_scope(goal, reference, paths, units):
    """Close a partial one-worker plan only for an explicit, exhaustive request."""
    if len(units) != 1 or not units[0].files or not reference:
        return
    selected = re.findall(
        r"(?:^|[.!?]\s+)(?:implement|build) all (?:contracts|requirements|interfaces) "
        r"(?:in|from) [`\x22']?([\w.-]+)[`\x22']?\.\s+"
        r"(?:edit|modify|change) only ([\w./-]+(?:, +[\w./-]+){1,5})\.(?=\s|$)",
        goal, re.I,
    )
    if len(selected) != 1 or re.search(
        r"\b(?:except|exclude|skip|leave|read.only|unless|untouched|unchanged)\b"
        r"|\b(?:do not|don't|never|avoid|must not|cannot|no)\b"
        r"(?! (?:modify|edit|change) tests\.(?:\s|$))"
        r"(?! (?:modify|mutate|change) (?:the )?inputs\.(?:\s|$))"
        r"(?! (?:external |new )?dependencies\.(?:\s|$))", goal, re.I,
    ):
        return
    spec, names = selected[0]
    targets = re.split(", +", names)
    if not reference.startswith(f"\n{spec} (project data,") or len(set(targets)) != len(targets):
        return
    if not set(units[0].files) < set(targets) or not set(targets) <= set(paths):
        return
    if any(not re.fullmatch(r"[a-zA-Z_]\w*\.(?:py|[cm]?js)", f) for f in targets):
        return
    from kaos.harness.decision_inputs import interfaces

    catalog = interfaces(reference)
    if set(targets) != {row[0] for row in catalog.values()} or len(catalog) != len(targets):
        return
    if not all(interface_name(reference, path) for path in targets):
        return
    missing = [p for p in targets if p not in units[0].files]
    suffix = " Also implement the requested interfaces in " + ", ".join(missing) + "."
    if len(units[0].brief + suffix + "\nFiles: " + names) <= 3000:
        units[0].brief += suffix
        units[0].files.extend(missing)
