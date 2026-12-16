"""Trusted, versioned Data Science procedures for Factory workers.

The only executable instructions are the existing Factory worker and owner gates.
A project can never supply role definitions or increase permissions.
"""

from __future__ import annotations

import hashlib
import json
import re

VERSION = "science/1"
DIRECT = "science/2"
EVOLVED = "science/3"
ROLES = {
    "data": (
        "Data engineer",
        "Check schema, availability at decision time, missing rows, duplicates and the boundary between training and future observations.",
    ),
    "model": (
        "Model developer",
        "Fit only on eligible training rows. Preserve the declared units and prediction horizon. Consider a simple baseline and degenerate inputs.",
    ),
    "evaluation": (
        "Evaluation engineer",
        "Score the same eligible observations in both methods. Keep selection separate from test data. Check denominators, ties and important subgroups.",
    ),
    "serving": (
        "Serving engineer",
        "Match training transformations at inference. Check inputs, serialization, unavailable features, empty batches and safe failure.",
    ),
}
# One immutable initial profile per role. The matched benchmark also measures the
# effect of assigning only the title, holding task breakdown and models fixed.
FROZEN = "science/0"
# Only an explicit specialist draft uses these named roles. The full guidance
# missed its promotion threshold in the matched trial. Keep it opt-in via JSON.
DRAFT_VERSION = FROZEN


def profile(spec):
    if not isinstance(spec, dict):
        raise ValueError("Invalid worker.")
    role = spec.get("role")
    if not role:
        if (
            spec.get("evolution")
            or spec.get("procedure")
            or spec.get("outputs")
            or role not in (None, "")
        ):
            raise ValueError("Choose a specialist for these outputs.")
        return None
    if any(k in spec for k in ("guidance", "permissions", "tools", "hooks")):
        raise ValueError("Role procedures and permissions are built into Kaos.")
    version = spec.get("procedure", DRAFT_VERSION)
    custom = role == "component" and version in (DIRECT, EVOLVED)
    if (
        not isinstance(role, str)
        or (role not in ROLES and not custom)
        or version not in (VERSION, FROZEN, DIRECT, EVOLVED)
    ):
        raise ValueError("Unknown specialist or procedure version.")
    outputs = spec.get("outputs")
    if not isinstance(outputs, list) or not 1 <= len(outputs) <= 12:
        raise ValueError("List the relative output paths for each specialist.")
    for path in outputs:
        if (
            not isinstance(path, str)
            or len(path) > 240
            or not re.fullmatch(
                r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*", path
            )
            or any(part.endswith(".") for part in path.split("/"))
        ):
            raise ValueError("Specialist outputs must be plain relative file names.")
    from kaos.harness.plan_checks import single_target

    stated = single_target(spec.get("task") or "") if isinstance(spec.get("task"), str) else None
    if stated and outputs != [stated]:
        raise ValueError("Assignment and specialist output paths disagree.")
    if version == EVOLVED:
        from kaos.harness.evolution import MODES

        if "evolution_revision" in spec and (
            type(spec["evolution_revision"]) is not int or spec["evolution_revision"] < 0
        ):
            raise ValueError("Invalid specialist revision.")
        if len(outputs) != 1 or spec.get("evolution") not in MODES:
            raise ValueError("Choose a single output and an evolution mode.")
    elif spec.get("evolution"):
        raise ValueError("Only science/3 can evolve.")
    if custom:
        if len(outputs) != 1:
            raise ValueError("A component agent needs one output.")
        title, procedure = outputs[0].split("/")[-1] + " developer", ""
    else:
        title, procedure = ROLES[role]
    return dict(
        role=role,
        procedure=version,
        outputs=list(outputs),
        title=title,
        guidance=procedure if version == VERSION else "",
        **({"evolution": spec["evolution"]} if version == EVOLVED else {}),
        **(
            {"evolution_revision": spec["evolution_revision"]}
            if version == EVOLVED and "evolution_revision" in spec
            else {}
        ),
    )


def contracts(assignments):
    items = [profile(a) for a in assignments]
    if not any(items):
        return []
    if not all(items):
        raise ValueError("Use a specialist for every assignment or choose General.")
    paths = [p.casefold() for item in items for p in item["outputs"]]
    if len(set(paths)) != len(paths) or any(p.startswith(q + "/") for p in paths for q in paths):
        raise ValueError("Each output must belong to exactly one specialist.")
    return items


def seal(assignments):
    items = contracts(assignments)
    if not items:
        return []
    plan = [
        dict(
            **item,
            after=sorted(set(a.get("after", []))),
            task=a["task"].strip(),
            **{k: a[k] for k in ("deliverable", "criteria") if a.get(k)},
            **({"label": a["label"]} if a.get("evolution") and a.get("label") else {}),
            acceptance=(a.get("acceptance") or "").strip(),
        )
        for a, item in zip(assignments, items)
    ]
    return [hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()]


def prompt(worker):
    item = profile(worker)
    if item is None:
        return ""
    return (
        f"\nRole: {item['title']} ({item['procedure']}). {item['guidance']}"
        f"\nDeliver only these files: {', '.join(item['outputs'])}. Do not edit other files."
    )


GUIDE = "Read README.md for the project interface."
VERIFY_ONCE = " Run the specified verification once. If it passes, finish."


def brief(worker):
    """Drop redundant tool directions only from unchanged, generated briefs."""
    task = worker["task"]
    for job in template(worker["model"], direct=True):
        if (
            worker["role"] == job["role"]
            and worker["outputs"] == job["outputs"]
            and task in (job["task"], job["task"] + VERIFY_ONCE)
        ):
            return job["task"].replace(GUIDE, "The project interface is in the supplied README.md.")
    return task


def template(model, *, direct=False):
    """An editable source-project plan, independent of the offline forecast replay."""
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Select a model to prepare a specialist plan.")
    stages = [
        (
            "data",
            "features.py",
            [],
            "Implement available(rows, cutoff). Keep (observed, arrived, kW) triples only when both times are at or before cutoff and kW is present. Sort by observed then arrived.",
        ),
        (
            "model",
            "model.py",
            [1],
            "Implement predict(rows, cutoff, hour) using features.available. Return (last_week, median) at the given target hour using the preceding seven days of hourly kW readings. Return None for unavailable estimates.",
        ),
        (
            "evaluation",
            "evaluate.py",
            [1],
            "Implement accept(pairs) on (hour, actual, baseline, candidate) rows. Compare paired, complete rows. Require lower mean absolute error overall and no increase for hours 17 through 21. Reject missing peak evidence.",
        ),
        (
            "serving",
            "serve.py",
            [2, 3],
            "Implement forecast(rows, cutoff, hours, pairs) using model.predict and evaluate.accept. Return predictions in input order, using the baseline if the candidate is rejected. Never use late arrivals.",
        ),
    ]
    return [
        dict(
            model=model,
            role=role,
            procedure=DIRECT if direct else DRAFT_VERSION,
            outputs=[path],
            after=after,
            task=f"Edit only {path}. {GUIDE} {task}" + ("" if direct else VERIFY_ONCE),
        )
        for role, path, after, task in stages
    ]


def catalog(*, direct=False):
    return [
        dict(id=k, title=v[0], description=v[1], procedure=DIRECT if direct else DRAFT_VERSION)
        for k, v in ROLES.items()
    ]


def plan(root, goal, model, verify, acceptance, *, direct=False):
    """Return an inert, editable plan. Commands come only from explicit caller choices."""
    from pathlib import Path

    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("Describe the prediction target, data and time horizon.")
    if (
        not all(
            isinstance(x, str) and x.strip() and len(x) <= 300 and "\n" not in x and "\r" not in x
            for x in (verify, acceptance)
        )
        or verify.strip() == acceptance.strip()
    ):
        raise ValueError("Use separate test and acceptance commands.")
    return dict(
        cwd=str(Path(root).resolve()),
        goal=goal,
        verify=verify,
        acceptance=acceptance,
        assignments=template(model, direct=direct),
    )


def evaluation_summary(worker):
    """Return stable categories without the underlying test diagnostics."""
    evidence = worker.get("evaluation") or {}
    verdict = evidence.get("verdict")
    if verdict not in ("verified", "failed", "inconclusive", "unattributed"):
        return {}
    summary = {"verdict": verdict}
    reason = evidence.get("reason")
    if verdict == "inconclusive" and reason in ("runner_capacity", "different_failures"):
        summary["reason"] = reason
    return summary


def receipt(worker):
    """Describe handoffs without returning paths, model instructions or prompts."""
    if not worker.get("role"):
        return {}
    summary = evaluation_summary(worker)
    return dict(
        **({"evaluation_reason": summary["reason"]} if "reason" in summary else {}),
        role=worker["role"],
        procedure=worker["procedure"],
        **({"evaluation": summary["verdict"]} if summary else {}),
        output_count=len(worker["outputs"]),
        verified_files=len(worker.get("files", [])),
        evidence=worker.get("artifacts", {}).get("digest"),
    )
