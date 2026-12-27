"""Separate proposed arguments from project-backed expected values.

An observation is never a passing assertion. Only the project, a previously
approved example, or a witnessed relation can provide a check. Unresolved
values require an explicit local decision and cannot become learned answers.
"""

from __future__ import annotations

from kaos.harness import acceptance_examples as checks
from kaos.harness import factory_inputs, output_constraints, owner_regression
from kaos.harness.shared import find_secret


def _safe(value):
    text = checks.encode(value)
    return len(text) <= 1024 and "@" not in text and not find_secret(text)


def _fits(value, samples):
    """Check only uniform container boundaries, never infer scalar types or array length."""
    if not samples:
        return True
    kinds = {
        list if isinstance(x, list) else dict if isinstance(x, dict) else None for x in samples
    }
    if len(kinds) != 1:
        return True  # Heterogeneous data is not a schema.
    kind = kinds.pop()
    if kind is None:
        return not isinstance(value, (dict, list))
    if not isinstance(value, kind):
        return False
    if kind is list:
        items = [v for xs in samples for v in xs]
        return all(_fits(x, items) for x in value)
    return True


def proposals(focus, inputs, covered):
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 3:
        return []
    try:
        if any(not isinstance(a, list) or len(a) != len(focus.parameters) for a in inputs):
            return []
        witnesses = [
            a for n, a, _ in covered if n == focus.symbol and len(a) == len(focus.parameters)
        ]
        if any(
            not _fits(v, [a[i] for a in witnesses]) for args in inputs for i, v in enumerate(args)
        ):
            # Return to ordinary planning before any test runs. Never reshape an
            # argument or discard a failure after observing the implementation.
            return []
        calls = checks.validate(
            [dict(file=focus.path, call=focus.symbol, args=a, expect=None) for a in inputs]
        )
        if not _safe(calls):
            return []
        return [
            {k: v for k, v in c.items() if k != "expect"}
            for c in calls
            if not any(n == focus.symbol and checks.equal(a, c["args"]) for n, a, _ in covered)
        ]
    except (ValueError, TypeError, OverflowError, RecursionError):
        return []


def tuple_paths(call, examples):
    """Only replicate a witnessed uniform record shape. No coercion of scalar values."""
    paths = []
    for index, items in enumerate(call["args"]):
        if not isinstance(items, list) or not items:
            continue
        shapes = set()
        for c, t in examples:
            sample = c["args"][index]
            if not isinstance(sample, list) or not sample:
                continue
            if [index] in t:
                shapes.add(("tuple", len(sample)))
            elif all(
                isinstance(v, list) and [index, j] in t and len(v) == len(sample[0])
                for j, v in enumerate(sample)
            ):
                shapes.add(("rows", len(sample[0])))
            elif any(p and p[0] == index for p in t):
                raise ValueError("Use a project assertion for nested tuple inputs.")
            else:
                shapes.add(("list", 0))
        if len(shapes) > 1:
            raise ValueError("Ambiguous argument type. Confirm the input in a project test.")
        if not shapes:
            continue
        kind, n = shapes.pop()
        if kind == "tuple":
            if len(items) != n:
                raise ValueError("Input differs from the project's positional tuple.")
            paths.append([index])
        elif kind == "rows":
            if any(not isinstance(v, list) or len(v) != n for v in items):
                raise ValueError("Input differs from the project's record shape.")
            paths.extend([index, i] for i in range(len(items)))
    return paths


async def anchored(session, run, calls):
    from kaos.harness.factory_review import skipped

    target = run["simple"]["planning_target"]
    if (
        session.hooks
        or run.get("issue")
        or run["simple"].get("generated_test")
        or run["files"] != [target]
        or len(run["workers"]) != 1
        or skipped(run)
        or run.get("exit") != 0
        or run["report"]["problems"]
        or not any(g["worker"] == 0 and g["passed"] and g["exit"] == 0 for g in run["gates"])
    ):
        raise ValueError("Input checks need independent verification of the requested file.")
    scripts = [factory_inputs.test_path(run[k]) for k in ("verify", "acceptance")]
    if None in scripts or len(set(scripts)) != 2 or target in scripts:
        raise ValueError("The project checks must be separate and unchanged.")
    examples = []
    for name in scripts:
        source = await factory_inputs._read(
            session.workspace, name, session.permissions, session.hooks, 4096
        )
        candidates = (
            owner_regression.candidates(name, source, [target], limit=None) if source else []
        )
        if not candidates or not all(
            c["file"] == a["file"] and c["call"] == a["call"] and len(c["args"]) == len(a["args"])
            for c, _ in candidates
            for a in calls
        ):
            raise ValueError("Cannot bind these inputs to the project's test assertions.")
        examples.extend(candidates)
    return examples


def equivalent(goal, args):
    """A single unconditional user-declared identity, on compatible JSON data."""
    import re

    text = " ".join(goal.lower().split())
    if output_constraints.ambiguous(text) or re.search(
        r"\b(?:except|sometimes|only when|however|provided that)\b", text
    ):
        return None
    sentences = {s.strip() for s in re.split(r"[.!?]", text)}
    if len(args) == 2 and sentences.intersection(
        {"this function is commutative", "swapping the arguments does not change the result"}
    ):
        return args[::-1] if type(args[0]) is type(args[1]) else None
    if len(args) != 1:
        return None
    x = args[0]
    if isinstance(x, list) and x:
        if sentences.intersection(
            {"input order does not matter", "input order does not affect the result"}
        ):
            return [x[::-1]]
        if "duplicate entries do not affect the result" in sentences:
            return [[x[0], *x]]
    if isinstance(x, str) and x.isascii() and "this function is case insensitive" in sentences:
        return [x.swapcase()]


def bind(goal, calls, examples, saved):
    known = {}
    evidence = {}
    needed = {checks._key(c) for c in calls}
    for call in calls:
        other = equivalent(goal, call["args"])
        if other is not None:
            needed.add(checks._key(dict(call, args=other)))
    assertions = list(examples)
    for group in saved:
        shapes = (group.get("owner_proof") or {}).get("tuples")
        for i, case in enumerate(group["examples"]):
            if checks._key(case) in needed:
                assertions.append((case, shapes[i] if shapes is not None else []))
    for c, paths in assertions:
        # JSON keys alone conflate Python tuples and lists. A saved list test
        # still runs independently but cannot approve a tuple observation.
        if paths != tuple_paths(c, examples):
            continue
        key = checks._key(c)
        if key in known and not checks.equal(c["expect"], known[key]):
            raise ValueError("The project and saved checks disagree. Review them first.")
        known[key] = c["expect"]
        evidence[key] = "assertion"
    # Equivalent calls inherit an answer only from an explicit assertion.
    # No observation, guess, or inferred result may provide a new answer.
    for c in calls:
        key = checks._key(c)
        alt = equivalent(goal, c["args"])
        if alt is None:
            continue
        origin = checks._key(dict(c, args=alt))
        if evidence.get(origin) != "assertion":
            continue
        if key in known:
            if not checks.equal(known[key], known[origin]):
                raise ValueError("The stated property conflicts with a project or saved check.")
            continue
        known[key] = known[origin]
        evidence[key] = "equivalence"
    return known, evidence


def contrasts(goal, calls):
    pairs = []
    for n, c in enumerate(calls):
        alt = equivalent(goal, c["args"])
        if alt is None or checks.equal(alt, c["args"]):
            continue
        variant = dict(c, args=alt)
        if _safe(variant):
            pairs.append((n, variant))
    return pairs


async def verify(session, before, after, run, checkpoint):
    plan = run["simple"]["input_plan"]
    if (
        not isinstance(plan, list)
        or not plan
        or not _safe(plan)
        or any(not isinstance(x, dict) or set(x) != {"file", "call", "args"} for x in plan)
    ):
        raise ValueError("Invalid input-only plan.")
    calls = checks.validate([dict(x, expect=None) for x in plan])
    examples = await anchored(session, run, calls)
    known, evidence = bind(run["goal"], calls, examples, run.get("saved_examples", []))
    # Recompute with both unchanged scripts. Never use a state-check status,
    # a planner value or a sampled output as the answer key.
    from kaos.harness import state_contracts

    probes = state_contracts.exact_probes(run, examples)
    passed = run.get("state_checks") or []
    if (
        probes
        and len(passed) == len(probes)
        and all(
            row["status"] == "passed"
            and row["relation"] == probe.relation
            and row["file"] == probe.example["file"]
            and not row.get("reason")
            for probe, row in zip(probes, passed, strict=True)
        )
    ):
        for probe in probes:
            key = checks._key(probe.example)
            if key not in known:
                known[key] = probe.example["expect"]
                evidence[key] = "requirement"
    extras = contrasts(run["goal"], calls)
    all_calls = calls + [other for _, other in extras]
    groups = [
        dict(number=-i, examples=[call], tuple_paths=tuple_paths(call, examples))
        for i, call in enumerate(all_calls, 1)
    ]
    checks.preflight(session.workspace, groups, session.permissions.rules()["deny"])

    async def observe():
        return await checks.evaluate(
            session, after, groups, checkpoint, capture=True, protect=True, observe_only=True
        )

    rows = await observe()
    if len(rows) != len(all_calls) or any(
        r.get("status") != "observed"
        or "captured" not in r
        or r.get("reason")
        or r.get("inputs_changed")
        for r in rows
    ):
        raise ValueError(
            "Input check failed. Check for an exception, input mutation, unsupported output or denied permission."
        )
    if checks.encode(rows) != checks.encode(await observe()):
        raise ValueError("The same input produced inconsistent results. Review before continuing.")

    validated = set()
    for (index, _), other in zip(extras, rows[len(calls) :], strict=True):
        if not checks.equal(rows[index]["captured"], other["captured"]):
            raise ValueError(
                "Equivalent inputs produced different outputs. Check the requested property."
            )
        validated.add(index)
    rows = rows[: len(calls)]
    names = output_constraints.signature(run["goal"], calls[0])
    rule = " ".join(run["goal"].lower().split())
    supported = [
        (reason, pred)
        for reason, pred in output_constraints.relations(rule, names or [])
        if all(pred(c["args"], c["expect"]) is True for c, _ in examples)
    ]
    pending = []
    confirmations = []
    summary = []
    for n, (c, r) in enumerate(zip(calls, rows, strict=True), 1):
        key = checks._key(c)
        actual = r["captured"]
        exact = key in known
        if exact and not checks.equal(known[key], actual):
            if evidence[key] == "requirement":
                raise ValueError(
                    "Observed output conflicts with the independently calculated result."
                )
            raise ValueError("Observed output conflicts with a project or saved assertion.")
        if evidence.get(key) == "requirement" and _safe(actual):
            confirmations.append(dict(number=n, result=actual))
        satisfied = int(n - 1 in validated)
        if not exact:
            for reason, pred in supported:
                valid = pred(c["args"], actual)
                if valid is False:
                    raise ValueError("Output violates the stated requirement. " + reason + ".")
                satisfied += int(valid is True)
            if not _safe(actual):
                raise ValueError(
                    "An observation is sensitive or too large to display. Use a project test."
                )
            pending.append(dict(number=n, observed=actual))
        summary.append(
            dict(
                number=n,
                status="confirmed" if exact else "review",
                properties=satisfied,
                source=evidence.get(key, "observation"),
            )
        )
    if pending or any(row["source"] == "requirement" for row in summary):
        # Project tests must demonstrably distinguish the patch from the baseline.
        evidence = (
            run
            if run.get("owner_proof")
            else await owner_regression.witness(session, before, after, run, checkpoint)
        )
        if not evidence or not any(
            c["file"] == calls[0]["file"] and c["call"] == calls[0]["call"]
            for c in evidence["qualified_examples"]
        ):
            raise ValueError(
                "No repeated before-and-after evidence for this function. Add an independent acceptance assertion."
            )
    run.update(
        input_checks=summary,
        pending_inputs=len(pending),
        input_observations=pending,
        input_confirmations=confirmations,
    )
