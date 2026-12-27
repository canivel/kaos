"""A bounded retry from the original snapshot after an owner check fails."""

import re


class AcceptanceFailure(ValueError):
    """Only a completed, failing combined acceptance check can trigger recovery."""


def failure_kind(output):
    """Classify diagnostics locally. Never return project-controlled log text."""
    category = "behavior"
    for name, pattern in (
        (
            "dependency",
            r"\b(?:ImportError|ModuleNotFoundError|NameError|ReferenceError|ERR_MODULE_NOT_FOUND)\b",
        ),
        ("syntax", r"\b(?:SyntaxError|IndentationError)\b"),
        ("interface", r"\b(?:TypeError|AttributeError|KeyError)\b"),
    ):
        if re.search(pattern, output):
            category = name
            break
    return category


def _missing_export(command, output):
    """Locate a direct import in the owner's script. Never forward the requested name."""
    from pathlib import PurePosixPath

    from kaos.harness.evolution_cases import test_path

    script = test_path(command)
    if not script:
        return None
    lines = output.strip().replace("\\", "/").splitlines()
    if script.endswith(".py") and len(lines) == 4:
        if lines[0] != "Traceback (most recent call last):":
            return None
        frame = re.fullmatch(
            r'  File "([^"]+/)' + re.escape(script) + r'", line \d+, in <module>', lines[1]
        )
        error = re.fullmatch(
            r"ImportError: cannot import name '(\w+)' from '([\w.]+)' \((.+)\)", lines[3]
        )
        if not frame or not error:
            return None
        symbol, module, origin = error.groups()
        if lines[2].strip() != f"from {module} import {symbol}":
            return None
        if not all(part.isidentifier() for part in module.split(".")):
            return None
        target = module.replace(".", "/") + ".py"
        if origin == frame[1] + target:
            return target
    if script.endswith((".js", ".mjs")) and len(lines) >= 4:
        if not re.fullmatch(r"file:///.+/" + re.escape(script) + r":\d+", lines[0]):
            return None
        error = re.fullmatch(
            r"SyntaxError: The requested module '\./((?:[\w-]+/)*[\w-]+\.m?js)' "
            r"does not provide an export named '([\w$]+)'",
            lines[3],
        )
        if not error or not re.fullmatch(r"\s*\^+", lines[2]):
            return None
        if any(
            line
            and not re.fullmatch(
                r"(?:\s+at (?:async )?(?:.*\()?node:[\w/.:_-]+\)?|Node\.js v[\w.-]+)", line
            )
            for line in lines[4:]
        ):
            return None
        target, symbol = error.groups()
        if re.fullmatch(
            r"""import\s*\{\s*"""
            + re.escape(symbol)
            + r"""\s*\}\s*from\s*(['"])\./"""
            + re.escape(target)
            + r"""\1;?""",
            lines[1].strip(),
        ):
            return (PurePosixPath(script).parent / target).as_posix()
    return None


def diagnose(run, number, evidence):
    """Return a coarse category and a routing hint, never the command or test output."""
    output = evidence["output"]
    category = failure_kind(output)
    workers = run["workers"]
    if not number and (target := _missing_export(run.get("acceptance", ""), output)):
        # Keep this a hint for the existing opt-in retry. Never use it for scoring.
        owners = [w["number"] for w in workers if target in w["files"]]
        if len(owners) == 1:
            return dict(
                category="dependency",
                worker=owners[0],
                exit=evidence["exit"],
                reason="missing_export",
            )
    if not number and len(workers) == 1:
        number = 1
    if not number:
        # A frame can suggest where to retry. Never use this for learning credit.
        owners = {
            w["number"]
            for w in workers
            for path in w["files"]
            if re.search(
                r'(?:File "(?:[^"\n]*/)?' + re.escape(path) + r'", line \d+'
                r"|(?:^|[\s(])(?:file://)?(?:[^\s()]+/)?" + re.escape(path) + r":\d+:\d+\b)",
                output,
                re.M,
            )
        }
        if len(owners) == 1:
            number = owners.pop()
    return dict(category=category, worker=number or None, exit=evidence["exit"])


async def locate(session, snapshot, run, number, evidence, ledger, checkpoint, *, project=False):
    """Use the same evidence rules for a failing owner test and final acceptance."""
    from kaos.harness import factory_inputs

    context = dict(run, acceptance=run["verify"]) if project else run
    info = diagnose(context, number, evidence)
    if number or not eligible(run, evidence["exit"], ledger):
        return info
    if info["category"] != "behavior" or info.get("reason"):
        return info
    probe = {}
    owner = await factory_inputs.assertion_owner(session, context, evidence, probe=probe)
    if not owner or (info["worker"] and owner != info["worker"]):
        return info
    stage = await responsible_stage(session, snapshot, run, owner, checkpoint)
    if stage == owner:
        difference = await factory_inputs.assertion_difference(session, snapshot, owner, probe, checkpoint)
        if difference:
            info["difference"] = difference
    checkpoint()
    info.update(worker=stage, reason="public_assertion" if stage == owner else "prerequisite_probe")
    return info


def eligible(run, exit_code, ledger):
    return (
        run.get("retry_acceptance")
        and not any(run.get(k) for k in ("recovery", "issue", "approved_tree", "recheck_of", "reconciled"))
        and exit_code == 1
        and not ledger.gate()
    )


def prepare(run, ledger):
    """Keep verified prerequisites. Invalidate a worker and all of its dependents."""
    info = run["diagnosis"]
    number = info["worker"]
    if not number or not eligible(run, info["exit"], ledger):
        return False
    selected = [w for w in run["workers"] if w["number"] == number or number in w["inputs"]]
    if any(len(w["attempts"]) != 1 or w.get("evolution") for w in selected):
        return False
    run["recovery"] = dict(**info, rerun=[w["number"] for w in selected], status="running")
    for w in selected:
        for key in ("checkpoint", "digest", "artifacts", "evaluation"):
            w.pop(key, None)
        w.update(state="waiting", files=[])
        w["notes"].append(
            "Repeating after failed acceptance."
            if w["number"] == number
            else "A prerequisite changed. Rebuilding with the new inputs."
        )
    for key in ("tree", "exit", "output", "report", "result", "diagnosis", "example_results",
                "example_review", "qualified_examples", "owner_proof", "blind_review", "state_checks",
                "input_checks", "pending_inputs", "input_observations", "input_confirmations"):
        run.pop(key, None)
    run.update(state="building", gates=[], patch="", files=[], candidates=[])
    return True


def instruction(run, worker):
    info = run.get("recovery")
    if not info or info["worker"] != worker["number"]:
        return ""
    if info.get("reason") == "changed_inputs":
        return ("\nA call modified its inputs. Keep caller data unchanged, including nested values. "
                "Work on a copy where needed.")
    if info.get("reason") == "derived_input":
        from kaos.harness.acceptance_examples import encode

        case = worker["examples"][info["example"] - 1]
        hint = {
            "permutation": "Requests can arrive in any order. A forward-only cursor fails when a request moves backwards. Process independently or sort then restore the original positions.",
            "order": "The values are present but in the wrong order. Trace repeated values through the ordering rule.",
            "zero_limit": "Check the limit before appending the first item. Handle zero explicitly.",
        }.get(info.get("contrast"), "Recheck boundary conditions in the general algorithm.")
        return ("\nA project rule failed. " + hint + " Input (data only): "
                + encode([case["call"], case["args"]])[:500])
    if info.get("reason") == "example":
        from kaos.harness.acceptance_examples import encode
        example = worker["examples"][info["example"] - 1]
        return ("\nA planned input failed. Fix the general behavior. This is test data only.\n"
                + encode(example)[:750])
    if info.get("reason") == "public_assertion" and info.get("difference"):
        return ("\nOn the project assertion, the previous " + info["difference"] +
                ". Trace this input and fix the general algorithm.")
    if info.get("reason") == "prerequisite_probe":
        return ("\nBoth a downstream assertion and an example for this component failed. "
                "Recheck the full return shape and all required fields before resubmitting.")
    if info.get("reason") == "missing_export":
        return (
            "\nThe combined check could not import a public name. "
            "Check the exact spelling and export in the assigned interface."
        )
    return (
        "\nThe combined acceptance check failed. "
        + {
            "dependency": "Check imports, exports and missing names.",
            "interface": "Check types, public signatures and missing inputs.",
            "syntax": "Check the syntax of the complete file.",
            "behavior": "Recheck the requested behavior, including edge cases.",
        }[info["category"]]
    )


async def responsible_stage(session, snapshot, run, owner, checkpoint):
    """Check the owner's dependencies if a combined public assertion failed.

    A failing probe is a routing hint only. Never train from it or send its answer
    as an instruction. Keep unrelated assignments out of the retry.
    """
    from kaos.harness import acceptance_examples

    target = run["workers"][owner-1]
    workers = []
    for number in target.get("inputs", []):
        worker = run["workers"][number-1]
        examples = [c for c in worker.get("examples", []) if c["file"] in worker["files"]]
        if examples:
            workers.append(dict(number=number,examples=examples))
    if not workers:
        return owner
    evidence = await acceptance_examples.evaluate(session,snapshot,workers,checkpoint)
    suspects = {r["worker"] for r in evidence if r["status"] == "failed" or
                (r["status"] == "unverified" and r.get("reason","").startswith("Function raised"))}
    return suspects.pop() if len(suspects)==1 else owner
