"""Derive small, typed counterexamples from independent project tests.

Only use a relation if the user declares it and a nontrivial owner assertion
exhibits it. These calls never grant write permission or become learned rules.
"""

from __future__ import annotations

import operator
import re
from dataclasses import dataclass

from kaos.harness import (
    acceptance_examples as checks,
    choice_contract,
    factory_inputs,
    interval_contract,
    owner_regression,
)


@dataclass(frozen=True)
class Probe:
    relation: str
    example: dict
    tuples: list


def _amounts(d):
    return isinstance(d, dict) and all(type(v) is int and 0 <= v <= 10**12 for v in d.values())


def resources(rule):
    return (
        re.search(
            r"\b(?:atomic(?:ally)?|all[ -]or[ -]nothing|skip (?:it |the \w+ )?entirely)\b", rule
        )
        and re.search(
            r"\b(?:unlisted|missing|unknown|absent|undeclared)\b[^.]{0,50}\b(?:zero|0)\b", rule
        )
        and re.search(
            r"\b(?:(?:never|do not) (?:add|create) (?:missing|new|unknown|absent|unlisted|undeclared)|no new (?:keys|entries|accounts))\b",
            rule,
        )
        and re.search(r"\b(?:non[ -]?negative|zero (?:is )?allowed)\b", rule)
        and not re.search(
            r"\b(?:fee|discount|partial|replenish|credit|reserve|minimum|except|unless|non-atomic|not atomic|not zero|rounding|(?<!non-)negative quantities|delete|remove|reject unknown|reject missing|invalid|raise)\w*\b",
            rule,
        )
    )


def latest(rule):
    return (
        re.search(r"\b(?:most recent|newest|latest|maximum timestamp)\b", rule)
        and re.search(r"\b(?:future|after (?:now|the cutoff))\b", rule)
        and re.search(r"\b(?:at least|older than|age (?:>=|greater))", rule)
        and re.search(
            r"\b(?:not when (?:choosing|selecting)|before (?:checking|filtering|evaluating) (?:the )?(?:age|eligibility)|including future|include future|even (?:if|when) (?:in the )?future)\b",
            rule,
        )
        and not re.search(
            r"\b(?:unless|except|absolute|clamp|fallback|fall back|most recent non[ -]future|do not include future|never include future|not including future|(?:exclud(?:e|ing)|discard(?:ing)?|skip(?:ping)?|omit(?:ting)?) future|ignore future(?![^.]{0,70}not when (?:choosing|selecting))|nonfuture|ties|earliest|oldest|reject|raise)\b",
            rule,
        )
    )


def guidance(goal):
    rule = " ".join(goal.lower().split())
    if len(rule) > 3200:
        return ""
    if spec := interval_contract.contract(rule):
        if spec[0] is min:
            return (
                "\nCheck every nonempty interval on short inputs. For a shortest exact sum, "
                "if using prefix sums, overwrite the stored index after every lookup, even after a match."
                if spec[1] is sum and spec[2] is operator.eq
                else "\nCheck every nonempty interval on short inputs. Compare against the shortest valid length."
            )
        return "\nCompare the longest valid length with all nonempty intervals on short inputs."
    if resources(rule) and not latest(rule):
        return (
            "\nAn absent key with quantity 0 satisfies the availability test, but indexing it raises an error. "
            "Validate the entire transaction. In the update loop guard each write with a key membership check."
        )
    if latest(rule) and not resources(rule):
        return (
            "\nCompute the maximum over ALL timestamps per key, including future values. "
            "Only then check age. An old record plus a future one for the same key must give no match, in either order."
        )
    return ""


def variants(goal, case, tuples):
    rule = " ".join(goal.lower().split())
    args, out = case["args"], case["expect"]
    if not guidance(goal):
        return []
    if len(args) == 2 and resources(rule) and not tuples:
        # A single witnessed debit anchors neutral elements and all-or-nothing rejection.
        initial, events = args
        if not (
            _amounts(initial)
            and _amounts(out)
            and isinstance(events, list)
            and len(events) == 1
            and _amounts(events[0])
        ):
            return []
        event = events[0]
        if not (
            event.keys() <= initial.keys()
            and any(event.values())
            and out == {k: n - event.get(k, 0) for k, n in initial.items()}
        ):
            return []
        new = next((k for k in "abcdefghijklmnopqrstuvwxyz" if k not in initial), None)
        if not new:
            return []
        return [
            Probe("zero on an absent key", dict(case, args=[initial, [{**event, new: 0}]]), []),
            Probe(
                "atomic rejection",
                dict(case, args=[initial, [{**event, new: 1}]], expect=initial),
                [],
            ),
            Probe(
                "unchanged state after rejection",
                dict(case, args=[initial, [{**event, new: 1}, event]]),
                [],
            ),
        ]
    if len(args) == 3 and latest(rule):
        records, clock, age = args
        if not (
            type(clock) is int
            and type(age) is int
            and age >= 0
            and isinstance(records, list)
            and len(records) == 1
            and isinstance(records[0], list)
            and len(records[0]) == 2
            and tuples in ([], [[0, 0]])
            and isinstance(out, list)
        ):
            return []
        key, stamp = records[0]
        if (
            type(key) not in (int, str)
            or type(stamp) is not int
            or clock - stamp < age
            or max(abs(clock), abs(stamp), age) > 10**12
            or not checks.equal(out, [key])
        ):
            return []
        # Dominance is independent of insertion order. Preserve the owner's container type.
        future = [key, clock + max(1, age)]
        shapes = [[0, 0], [0, 1]] if tuples else []
        return [
            Probe(
                "selection before filtering", dict(case, args=[pair, clock, age], expect=[]), shapes
            )
            for pair in ([records[0], future], [future, records[0]])
        ]
    return []


def choice_rule(run):
    if (run.get("simple") or {}).get("project_context"):
        return
    inputs = (run.get("simple") or {}).get("input_plan")
    if isinstance(inputs, list) and inputs and isinstance(inputs[0], dict):
        name = inputs[0].get("call")
        return choice_contract.contract(run["goal"], name) or interval_contract.bounds(
            run["goal"], name
        )


def applicable(run):
    simple = run.get("simple")
    return bool(
        simple
        and not simple.get("generated_test")
        and not run.get("issue")
        and run.get("acceptance")
        and run["acceptance"] != run.get("verify")
        and (choice_rule(run) or guidance(run["goal"]))
    )


def exact_probes(run, cases):
    """Compute exact answers before seeing the patch, without model predictions."""
    if (run.get("simple") or {}).get("project_context"):
        return []
    plan = (run.get("simple") or {}).get("input_plan")
    if not cases or not isinstance(plan, list) or not 1 <= len(plan) <= 3:
        return []
    owner = cases[0][0]
    interface = (owner["file"], owner["call"])
    if any(paths or (c["file"], c["call"]) != interface for c, paths in cases):
        return []
    if bounds := interval_contract.bounds(run["goal"], owner["call"]):
        relation = "range endpoints and tie order"
        solve = bounds.answer
        confirmed = False
        for c, _ in cases:
            pair = solve(c["args"])
            if pair is None or not checks.equal(pair, c["expect"]):
                return []
            confirmed |= bool(pair)
        if not confirmed:
            return []
    elif any(len(c["args"]) != 1 for c, _ in cases):
        return []
    elif selection := choice_contract.grounded(run["goal"], cases):
        relation = "selection and tie order"
        solve = selection.answer
    elif spec := interval_contract.contract(" ".join(run["goal"].lower().split()), owner["call"]):
        relation = "optimal length across all contiguous intervals"

        def solve(args):
            return interval_contract.length(spec, args)

        confirmed = False
        for c, _ in cases:
            length = solve(c["args"])
            if length is not None:
                if type(c["expect"]) is not int or length != c["expect"]:
                    return []
                confirmed = True
        if not confirmed:
            return []
    else:
        return []
    probes = []
    for call in plan:
        if (
            not isinstance(call, dict)
            or set(call) != {"file", "call", "args"}
            or not isinstance(call["args"], list)
        ):
            return []
        if (call["file"], call["call"]) != interface:
            return []
        result = solve(call["args"])
        if result is not None:
            probes.append(Probe(relation, dict(call, expect=result), []))
    return probes


async def derive(session, run, changed):
    if session.hooks or not applicable(run):
        return []
    name = factory_inputs.test_path(run["acceptance"])
    if not name or name in changed or not name.endswith((".py", ".mjs", ".js")):
        return []
    source = await factory_inputs._read(
        session.workspace, name, session.permissions, session.hooks, 4096
    )
    if not source:
        return []
    cases = owner_regression.candidates(name, source, changed, limit=None)
    if len({(c["file"], c["call"]) for c, _ in cases}) != 1:
        return []
    if choice_rule(run) or interval_contract.contract(" ".join(run["goal"].lower().split())):
        probes = exact_probes(run, cases)
    else:
        probes = next((p for c, t in cases if (p := variants(run["goal"], c, t))), [])
    if not probes:
        return []
    # Explicit owner and saved tests always outrank a generated relation.
    existing = [c for c, _ in cases] + [
        c for row in run.get("saved_examples", []) for c in row["examples"]
    ]
    if any(
        checks._key(c) == checks._key(p.example)
        and not checks.equal(c["expect"], p.example["expect"])
        for c in existing
        for p in probes
    ):
        return []
    return probes


async def exercise(session, run, snapshot, checkpoint, probes):
    workers = [
        dict(
            number=-i,
            examples=[p.example],
            tuple_paths=p.tuples,
            preserve_inputs=checks.preserves_inputs(run["goal"]),
        )
        for i, p in enumerate(probes, 1)
    ]
    checks.preflight(session.workspace, workers, session.permissions.rules()["deny"])
    results = await checks.evaluate(session, snapshot, workers, checkpoint)
    if len(results) != len(probes):
        raise ValueError("Incomplete state verification.")
    return [
        dict(
            relation=p.relation,
            status=r["status"],
            file=p.example["file"],
            reason=r.get("reason", ""),
        )
        for p, r in zip(probes, results, strict=True)
    ]


async def verify(session, run, snapshot, checkpoint):
    from kaos.harness.factory_review import skipped

    if skipped(run) or not any(
        g["worker"] == 0 and g["passed"] and g["exit"] == 0 for g in run.get("gates", [])
    ):
        return
    probes = await derive(session, run, run["files"])
    if not probes:
        return
    run["state_checks"] = await exercise(session, run, snapshot, checkpoint, probes)
    for item in run["state_checks"]:
        if item["status"] != "passed":
            raise ValueError(
                "Check the state transition in "
                + item["file"]
                + " ("
                + item["relation"]
                + "). "
                + (
                    item["reason"]
                    or (
                        "The behavior differs from the project requirement."
                        if item["status"] == "failed"
                        else "The isolated check could not confirm this case. Inspect errors and permissions."
                    )
                )
            )


class CheckSubmission:
    """Return one local counterexample inside the existing worker turn and budget."""

    def __init__(self, delegate):
        self.delegate = delegate
        self.checked = False

    async def ready(self, backend, calls, results):
        s = backend._session
        if s.permissions.last_refusal or backend._cancelled:
            return False
        if (
            not self.checked
            and len(calls) == len(results) == 1
            and calls[0].name in ("edit_file", "write_file")
            and results[0].get("content", "").startswith(("edited ", "wrote "))
            and not s.hooks
        ):
            path = calls[0].input.get("path")
            ws = s.workspace
            if path and set(ws.changed_files(s.start_snapshot)) == {path}:
                self.checked = True
                probes = await derive(s, s.run, [path])
                if s.permissions.last_refusal or backend._cancelled:
                    return False
                if probes:
                    snapshot = ws.snapshot("check submitted behavior")
                    rows = await exercise(s, s.run, snapshot, s.factory._checkpoint, probes)
                    if (
                        s.permissions.last_refusal
                        or backend._cancelled
                        or ws.changed_files(snapshot)
                    ):
                        return False
                    bad = next((r for r in rows if r["status"] != "passed"), None)
                    if bad:
                        results[0]["content"] += (
                            "\n[Kaos] Local check did not pass: "
                            + bad["relation"]
                            + ". "
                            + bad["reason"]
                            + (
                                " " + rule.hint
                                if (rule := choice_rule(s.run))
                                else guidance(s.run["goal"])
                            )
                            + " Correct this implementation and resubmit. Keep tests unchanged."
                        )
                        return False
        return bool(self.delegate and await self.delegate.ready(backend, calls, results))

    def complete(self, backend):
        return self.delegate.complete(backend)
