"""Turn-scoped checks for explicitly selected Python entry points."""

import ast
import asyncio
import json
import re
import shlex
from dataclasses import asdict, dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class StateProbe:
    """Trusted factory and JSON arguments. Dotted functions take state first."""

    factory: str
    setup: tuple
    steps: tuple
    queries: tuple
    # Explicit, trusted synthetic inputs only. Never infer a loader from project code.
    legacy: tuple = ()
    # (query, args, expected members) after setup and every transition, any order.
    membership: tuple = ()
    # Read-only queries required to agree on fresh and restored objects.
    equivalent: tuple = ()
    membership_sources: tuple = ()

    @classmethod
    def from_example(cls, text, *, factory, setup_names, step_names, queries, complete_queries=()):
        """Compile one literal example. Caller declares which operations and queries are safe."""
        lines = [line.strip() for line in text.splitlines() if line.strip().startswith("Example: ")]
        if len(lines) != 1 or len(lines[0]) > 2048:
            return None
        match = re.fullmatch(
            r"Example: (.+?) (all return (?:True|False)|return (?:True|False)(?:, (?:True|False))*)\.",
            lines[0],
        )
        if not match:
            return None
        try:
            tree = ast.parse("[" + match[1] + "]", mode="eval")
            if sum(1 for _ in ast.walk(tree)) > 160:
                return None
            calls = tree.body.elts
            outcomes = match[2].split("return ")[1].split(", ")
            if match[2].startswith("all "):
                outcomes *= len(calls)
            setup, steps = [], []
            for call, expected in zip(calls, outcomes, strict=True):
                if (
                    not isinstance(call, ast.Call)
                    or not isinstance(call.func, ast.Name)
                    or call.keywords
                ):
                    return None
                name = call.func.id
                args = [ast.literal_eval(arg) for arg in call.args]
                if json.loads(json.dumps(args, allow_nan=False)) != args:
                    return None
                if name in setup_names and not steps:
                    group = setup
                elif name in step_names:
                    group = steps
                else:
                    return None
                group.append((name, args, expected == "True"))
            # Only a host-declared invariant may turn example arguments into
            # expected membership. An arbitrary list may be filtered or paged.
            membership = []
            sources = []
            for query, operation, position in complete_queries:
                if type(position) is not int or position < 0:
                    return None
                values = [args[position] for name, args, ok in setup if name == operation and ok]
                if not values:
                    return None
                membership.append((query, (), tuple(values)))
                sources.append((operation, position))
            return cls(
                factory,
                tuple(setup),
                tuple(steps),
                queries,
                membership=tuple(membership),
                membership_sources=tuple(sources),
            )
        except (ValueError, SyntaxError, TypeError, RecursionError, AttributeError, IndexError):
            return None

    def reject_empty(self, operation, position):
        """Derive a negative case from an approved successful example.

        Use only for a declared nonempty string with False-on-rejection semantics.
        Replay the positive operation immediately after to catch consumed state.
        """
        if type(position) is not int or position < 0:
            raise ValueError("Expected a positional argument index")
        for i, (name, args, expected) in enumerate(self.steps):
            if name != operation or expected is not True or position >= len(args):
                continue
            if not isinstance(args[position], str) or not args[position]:
                continue
            mutated = list(args)
            mutated[position] = ""
            negative = (operation, mutated, False)
            return replace(self, steps=(*self.steps[:i], negative, *self.steps[i:]))
        raise ValueError("No positive example with that string argument")

    def guidance(self):
        """Summarize approved relations without copying fixture data or return values."""
        hints = []
        for (query, _, _), (setup, pos) in zip(self.membership, self.membership_sources):
            hints.append(
                f"{query} must list exactly the members registered by argument {pos + 1} of {setup}, even before any changes."
            )
        if self.legacy:
            hints.append(f"Check the same operations after {self.legacy[0]} reads an old snapshot.")
        return " ".join(hints)[:300]

    def __post_init__(self):
        if not re.fullmatch(r"[A-Za-z]\w*\.[A-Za-z]\w*", self.factory):
            raise ValueError("Expected module.factory")
        if (
            not 1 <= len(self.steps) <= 16
            or not 1 <= len(self.queries) <= 8
            or len(self.setup) > 16
        ):
            raise ValueError("Expected bounded actions and observations")
        for group, arity in [(self.setup, 3), (self.steps, 3), (self.queries, 2)]:
            for item in group:
                if (
                    len(item) != arity
                    or not re.fullmatch(r"(?:[A-Za-z]\w*\.)?[A-Za-z]\w*", item[0])
                    or not isinstance(item[1], (tuple, list))
                ):
                    raise ValueError("Expected public call with positional arguments")
        for name, pos in self.membership_sources:
            if (
                not re.fullmatch(r"(?:[A-Za-z]\w*\.)?[A-Za-z]\w*", name)
                or type(pos) is not int
                or pos < 0
            ):
                raise ValueError("Invalid membership origin")
        if self.legacy:
            if (
                len(self.legacy) != 2
                or not re.fullmatch(r"[A-Za-z]\w*", self.legacy[0])
                or len(json.dumps(self.legacy[1], allow_nan=False)) > 4096
            ):
                raise ValueError("Expected public restore method and bounded synthetic fixture")
        if self.equivalent and not self.legacy:
            raise ValueError("Comparison requires a legacy fixture")
        for group, arity in ((self.membership, 3), (self.equivalent, 2)):
            if len(group) > 8:
                raise ValueError("Too many state checks")
            for item in group:
                if (
                    len(item) != arity
                    or not re.fullmatch(r"(?:[A-Za-z]\w*\.)?[A-Za-z]\w*", item[0])
                    or not isinstance(item[1], (tuple, list))
                ):
                    raise ValueError("Expected public query with positional arguments")
                if arity == 3 and (not isinstance(item[2], (tuple, list)) or len(item[2]) > 64):
                    raise ValueError("Expected bounded membership list")
        json.dumps(asdict(self), allow_nan=False)


@dataclass(frozen=True)
class Contracts:
    script: str = ""
    targets: tuple[str, ...] = ()
    preserve: bool = False
    python: str = "python3"
    exact_fields: tuple[str, ...] = ()
    transitions: tuple[StateProbe, ...] = ()
    definition_files: tuple[str, ...] = ()
    # Caller attests no dependencies on HEAD, ignored files, environment or time.
    reuse_unchanged: bool = False
    json_returns: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.json_returns, tuple) or any(
            not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z]\w*)+", name) for name in self.json_returns
        ):
            raise ValueError("Expected qualified JSON return targets")
        if self.script and not re.fullmatch(r"[A-Za-z_]\w*\.py", self.script):
            raise ValueError("Expected a root-level Python script")
        if any(not re.fullmatch(r"[A-Za-z]\w*\.[A-Za-z]\w*", t) for t in self.targets):
            raise ValueError("Expected public module.function targets")
        if not isinstance(self.exact_fields, tuple) or any(
            not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", name) for name in self.exact_fields
        ):
            raise ValueError("Specify qualified names for exact field comparison")
        if any(not re.fullmatch(r"[A-Za-z_]\w*\.py", p) for p in self.definition_files):
            raise ValueError("Expected root-level Python sources")
        if (
            not self.script
            and not self.targets
            and not self.transitions
            and not self.definition_files
        ):
            raise ValueError("Select a script or boundary targets")


_RULE = re.compile(
    r"(?:In (?P<file>[A-Za-z]\w*)\.py, |(?P<module>[A-Za-z]\w*)\.)"
    r"(?P<name>[A-Za-z]\w*)\((?P<arg>[a-zA-Z_]\w*)\) returns (?P<yes>true|false|null|-?\d{1,9}) "
    r"(?:if|when) (?-i:(?P=arg)) is (?P<op>at least|above|under|below|at most|less than|greater than) "
    r"(?P<limit>-?\d{1,9}), otherwise (?P<no>true|false|null|-?\d{1,9})\.?",
    re.I | re.ASCII,
)


def boundaries(text, targets):
    """Only full, unambiguous scalar rules for caller-approved functions."""
    rules = {}
    for line in text.splitlines():
        m = _RULE.fullmatch(line.strip().removeprefix("- "))
        if not m:
            continue
        module = m["file"] or m["module"]
        target = module + "." + m["name"]
        if target not in targets:
            continue
        n = int(m["limit"])
        cases = []
        for x in (n - 1, n, n + 1):
            yes = {
                "at least": x >= n,
                "above": x > n,
                "greater than": x > n,
                "at most": x <= n,
                "below": x < n,
                "under": x < n,
                "less than": x < n,
            }[m["op"].lower()]
            literal = m["yes" if yes else "no"].lower()
            value = int(literal) if literal.lstrip("-").isdigit() else json.loads(literal)
            cases.append((module, m["name"], x, value))
        if target in rules:
            rules[target] = []
        else:
            rules[target] = cases
    return [case for group in rules.values() for case in group][:48]


def shape_change(before, after):
    """Describe changed containers without exposing dictionary keys or live values."""

    def shapes(records):
        result = {}
        for item in records:
            path, _, kind = item.partition(":")
            if kind == "dict" or kind.startswith("list:"):
                result[path] = kind.split(":")[0]
        return result

    original, current = shapes(before), shapes(after)
    for path in sorted(original.keys() & current.keys()):
        if original[path] != current[path]:
            return f" (expected {original[path]}, got {current[path]})"
    return ""


class Review:
    def __init__(self, policy, text):
        self.policy = policy
        self.cases = boundaries(text, policy.targets)
        self.stable = {}
        self.script_hash = None
        self.original_defs = {}
        self.initial_states = []
        self.warning = ""

    async def run(self, check, baseline=False):
        script = self.policy.script
        cases = [] if baseline else self.cases
        self.warning = ""
        probes = [asdict(p) for p in self.policy.transitions]
        files = self.policy.definition_files
        if not script and not cases and not probes and not files:
            return ""
        try:
            source = Path(__file__).with_name("contract_probe.py").read_text()
            source += "\nimport json\nprint(json.dumps(execute(*json.loads(sys.argv[1]))))"

            for attempt in range(2 if baseline else 1):
                argv = [
                    self.policy.python,
                    "-I",
                    "-B",
                    "-c",
                    source,
                    json.dumps(
                        [
                            script,
                            cases,
                            self.script_hash,
                            probes,
                            files,
                            baseline,
                            self.policy.json_returns,
                        ]
                    ),
                ]
                if not await check.s._decide(
                    "Verify project contracts",
                    "execute",
                    {"command": shlex.join(argv)},
                    tool="bash",
                ):
                    check.blocked = True
                    return "Contract verification permission denied."
                result = await asyncio.to_thread(
                    check.s.workspace.run_argv, argv, timeout=check.policy.timeout
                )
                if result.timed_out or result.interrupted or result.returncode:
                    return "Contract verification failed. Run the original tests and check the interpreter."
                data = json.loads(result.output)
                if script and self.script_hash and data["script"] != self.script_hash:
                    return "Original compatibility script changed."
                observed = data.get("observations", {})
                if script and (not observed or not isinstance(observed, dict)):
                    return "No observable legacy calls."
                states = [entry["before"] for entry in data["states"]]
                if baseline and attempt == 0:
                    self.initial_states = states
                    self.original_defs = data["duplicates"]
                    self.script_hash = data.get("script")
                    first = observed
            if baseline:
                self.stable = {k: set(v) for k, v in first.items() if observed.get(k) == v}
                if self.initial_states != states:
                    return "Unstable state observations on baseline."
                return "" if self.stable or not script else "No stable legacy calls."
            changed = []
            for key, before in self.stable.items():
                # Scope exact shapes to named interfaces. A storage snapshot
                # may legitimately gain fields while a public result cannot.
                _, source, symbol, _ = key.split(":")
                exact = f"{source.removesuffix('.py')}.{symbol}" in self.policy.exact_fields
                after = set(observed.get(key, ()))
                if not before.issubset(after) or (exact and before != after):
                    line = data.get("locations", {}).get(key)
                    site = f"{source}:{line}" if type(line) is int and line > 0 else source
                    delta = shape_change(before, after)
                    if not after:
                        delta = " (call missing)"
                    elif not delta:
                        delta = " (extra fields)" if before < after else " (value or fields differ)"
                    changed.append(f"{site} {symbol} from {script}:{key.split(':')[0]}{delta}")
            failures = [
                f"{mod}.{fn}({x}) expected {json.dumps(y)}"
                for mod, fn, x, y in (cases[i] for i in data["failed"])
            ]
            if states != self.initial_states:
                failures.append("Initial state observations changed.")
            duplicates = 0
            for symbol, lines in data["duplicates"].items():
                if len(lines) > len(self.original_defs.get(symbol, ())):
                    duplicates += 1
                    failures.append(f"Duplicate definition {symbol} on lines {lines[:4]}.")
            state_errors = 0
            for probe, trace in zip(self.policy.transitions, data["states"], strict=True):
                for index, issue in trace["issues"]:
                    state_errors += 1
                    action = probe.steps[index][0] if index >= 0 else "setup"
                    label = (
                        issue if isinstance(issue, str) else probe.queries[issue][0] + " changed"
                    )
                    if issue in ("return", "legacy return") and index >= 0:
                        expected = probe.steps[index][2]
                        if type(expected) is bool:
                            label = f"{issue} mismatch, expected {expected}"
                        if expected is False:
                            for number, value in enumerate(probe.steps[index][1], 1):
                                if value == "":
                                    label += f" with empty argument {number}"
                        earlier = (*probe.setup, *probe.steps[:index])
                        if earlier:
                            label += " after " + " -> ".join(step[0][:48] for step in earlier[-4:])
                    stage = f"step {index + 1} {action}" if index >= 0 else "after setup"
                    failures.append(f"State check {stage}: {label}.")
            check.s._journal(
                "contract_review",
                dict(
                    transitions=len(probes),
                    state_errors=state_errors,
                    duplicates=duplicates,
                    stable=len(self.stable),
                    changed=len(changed),
                    cases=len(cases),
                    failed=len(failures),
                ),
            )
            if changed:
                self.warning = (
                    "Legacy return changed (untrusted call sites): "
                    + json.dumps(changed[:4])[:250]
                    + ". Compare the original caller and return shape. Keep new state separate from existing fields."
                )
                if self.policy.preserve:
                    failures.append(self.warning)
            return " ".join(failures[:4])
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            IndexError,
            RecursionError,
        ):
            return "Contract verification unavailable or output invalid."
