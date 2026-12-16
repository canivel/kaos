"""One trusted request, one isolated build. Only Kaos selects verification commands."""

import asyncio
import tempfile
from pathlib import Path

from kaos.harness import factory_environment, factory_modules, factory_patterns, verification_plan
from kaos.harness.factory import _dependencies, _valid_text


def _smoke(root):
    # Use a new file with a fixed command, never a command supplied by a planner.
    choices = [
        ("python3", "test_kaos_smoke.py", "-B "),
        ("python", "test_kaos_smoke.py", "-B "),
        ("node", "kaos-smoke.cjs", ""),
    ]
    for exe, filename, flags in choices:
        path = root / filename
        if (
            factory_environment.runner_available(exe)
            and not path.exists()
            and not path.is_symlink()
        ):
            return filename, f"{exe} {flags}{filename}"
    raise ValueError("No test target or available smoke test runner. Set a test in Advanced.")


def _planning_goal(db, root, goal):
    match = factory_patterns.discover(db, goal, root)["suggested"]
    if not match:
        return goal, None
    item = factory_patterns.preview(db, match)
    # Do not give the planner the old project, tests, model choices or approvals.
    steps = []
    for i, job in enumerate(item["assignments"], 1):
        label = job.get("label", "")
        steps.append(
            f"{i} {label} (after {job['after']}): {job['task']}" + factory_modules.brief(job)
        )
    prompt = (
        goal
        + "\n\nAdapt these suggestions to this request and project. Omit irrelevant work. Preserve the requested stack. {{goal}} means the request above.\n"
        + "\n".join(steps)
    )
    if len(prompt) > 4000:
        raise ValueError(
            "The goal and pattern exceed 4,000 characters. Shorten the goal or choose Advanced."
        )
    return prompt, item["name"]


def _with_smoke(jobs, filename, command):
    graph = _dependencies(jobs)
    sinks = set(graph).difference(n for deps in graph.values() for n in deps)
    owner = max(sinks)
    job = jobs[owner - 1]
    job["after"] = sorted(set(job["after"]) | (sinks - {owner}))
    job["task"] += (
        f"\nAlso create {filename}. Run it with {command}. Exercise the built behavior with "
        "meaningful assertions and exit nonzero on failure. Use only standard libraries. "
        "This file is part of your assignment."
    )
    _dependencies(jobs)


async def start(
    factory,
    cwd,
    goal,
    model,
    mode,
    ceiling=None,
    *,
    approved=False,
    preview_required=False,
    general=False,
    retry_acceptance=False,
):
    if approved is not True:
        raise ValueError("Approve planning and building in temporary copies first.")
    goal = _valid_text(goal, "a goal", 4000)
    model = _valid_text(model, "a connected model", 200)
    delivery = await asyncio.to_thread(factory_environment.plan, cwd, goal)
    if preview_required and not delivery["ready"]:
        raise ValueError(" ".join(m for item in delivery["targets"] for m in item["missing"]))
    if cwd is None or cwd == "":
        parent = Path.home() / "Kaos Projects"
        parent.mkdir(exist_ok=True)
        cwd = tempfile.mkdtemp(prefix="Project-", dir=parent)
    root = Path(_valid_text(cwd, "a project folder", 4096)).resolve()
    if not root.is_dir() or root in (Path(root.anchor), Path.home()):
        raise ValueError("Choose a trusted project folder in Advanced.")
    checks = verification_plan.suggestion(factory.afs, root, factory.config)
    verify = checks["verify"]
    if not verify and checks["reason"] == "Project verification is disabled":
        raise ValueError("Verification was disabled here. Choose a test in Advanced.")
    acceptance = checks["acceptance"]
    if not verify:
        filename, verify = _smoke(root)
        acceptance = next(
            (
                checks["choices"][k]
                for k in ("acceptance", "e2e", "integration", "smoke")
                if k in checks["choices"]
            ),
            "",
        )

    def selection():
        if general:
            return None
        choice = factory_patterns.discover(factory.afs, goal, root)
        return next(
            (item for item in choice["patterns"] if item["id"] == choice["suggested"]), None
        )

    selected = selection()
    prompt, pattern = _planning_goal(factory.afs, root, goal) if selected else (goal, None)
    try:
        result = await factory.plan(str(root), prompt, model, mode, ceiling, delivery)
    except ValueError as exc:
        if not str(exc).startswith("The planner could not separate the work"):
            raise
        result = {
            "assignments": [
                {
                    "task": _valid_text(
                        factory_environment.planning_goal(goal, delivery),
                        "a single assignment",
                        3000,
                    )
                }
            ]
        }
    jobs = [
        dict(
            task=_valid_text(job["task"], "an assignment", 3000),
            **{key: job[key] for key in ("label", "criteria", "deliverable") if job.get(key)},
            model=model,
            after=list(job.get("after", [])),
        )
        for job in result["assignments"]
    ]
    if not 1 <= len(jobs) <= 4:
        raise ValueError("Plan one to four assignments in Advanced.")
    if not checks["verify"]:
        _with_smoke(jobs, filename, verify)
    elif not general and result.get("file_agents"):
        jobs = factory_modules.auto_team(jobs, verify, acceptance)
        if mode != "off" and all(job.get("role") for job in jobs):
            from kaos.harness import evolution, evolution_policy

            settings = evolution_policy.read(factory, root)
            if settings["mode"] != "off" and settings["used"] + len(jobs) <= settings["limit"]:
                jobs = evolution.select(factory, root, jobs, verify, acceptance, settings["mode"])[
                    "assignments"
                ]
    await asyncio.sleep(0)  # Honor cancellation before starting workers.
    if selection() != selected:
        raise ValueError(
            "The selected pattern changed during planning. Review it before continuing."
        )
    if verification_plan.suggestion(factory.afs, root, factory.config) != checks:
        raise ValueError("Project checks changed during planning. Try again.")
    if await asyncio.to_thread(factory_environment.plan, root, goal) != delivery:
        raise ValueError(
            "The preview environment changed during planning. Check the new plan before continuing."
        )
    return factory.start(
        str(root),
        goal,
        jobs,
        verify,
        mode,
        ceiling,
        acceptance=acceptance,
        _simple={"pattern": pattern, "generated_test": not bool(checks["verify"])},
        _delivery=delivery,
        **({"retry_acceptance": True} if retry_acceptance else {}),
    )
