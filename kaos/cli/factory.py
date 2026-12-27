"""Local software factory commands. Execution and publication require explicit approval."""

import asyncio
import json
from pathlib import Path

import click


@click.group("factory")
@click.option("--db", type=click.Path())
@click.option("--config", type=click.Path(exists=True, dir_okay=False))
@click.pass_context
def factory(ctx, db, config):
    """Plan, run and review local builds. Output is JSON."""
    from kaos.cli.harness import _afs, get_router, load_config
    from kaos.harness.autopilot import settings
    from kaos.harness.factory import Factory
    from kaos.harness.session import make_backend

    cfg = load_config(config)
    afs = _afs(db)
    ctx.call_on_close(afs.close)

    def backend(name):
        agent = "native:" + name
        return make_backend(agent, config=cfg, router=get_router(cfg, agent))

    ctx.obj = Factory(afs, backend, cfg), settings(cfg)["mode"]


def emit(value):
    click.echo(json.dumps(value, indent=2, ensure_ascii=False))


def execute(action):
    try:
        return action()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        raise click.ClickException(str(exc)) from exc


@factory.command()
@click.argument("spec", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.pass_context
def preflight(ctx, spec):
    """Check protected test paths and suggest boundary cases. Runs no commands.

    A plan can include a goal of up to 4,000 characters and one to six tasks
    of up to 3,000 characters each. For a single task, Kaos also checks paths
    named for editing in the goal.
    """
    from kaos.harness.factory import preflight as inspect_assignments

    def inspect():
        data = json.loads(spec.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON plan object.")
        from kaos.harness.factory import current_assignments

        return inspect_assignments(data["cwd"], current_assignments(data["assignments"]), data.get("goal", ""))

    report = execute(inspect)
    emit(report)
    if not report["clear"]:
        ctx.exit(1)


@factory.command()
@click.argument("goal")
@click.option("--model", required=True)
@click.option("--verify", required=True)
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--acceptance", default="", help="Project acceptance command for planning and verification.")
@click.option("--review-examples", is_flag=True, help="Allow one additional blind prediction of proposed answers.")
@click.pass_obj
def plan(obj, goal, model, verify, cwd, acceptance, review_examples):
    """Let the model choose workers, tasks and dependencies. Review before running."""
    service, mode = obj
    result = execute(lambda: asyncio.run(service.plan(
        cwd, goal, model, mode, acceptance=acceptance, review_examples=review_examples)))
    emit(dict(cwd=cwd, goal=goal, verify=verify, acceptance=acceptance, **result))


@factory.command()
@click.argument("spec", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--approve",
    is_flag=True,
    required=True,
    help="Allow automatic edits and commands in temporary copies.",
)
@click.pass_context
def run(ctx, spec, approve):
    """Run a trusted JSON plan in the foreground. Leave changes for review."""
    service, mode = ctx.obj

    async def build():
        data = json.loads(spec.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON plan object.")
        from kaos.harness.factory import current_assignments

        record = service.start(
            data["cwd"],
            data["goal"],
            current_assignments(data["assignments"]),
            data["verify"],
            mode,
            acceptance=data.get("acceptance", ""),
            scenario=data.get("scenario"),
            issue=data.get("issue"),
            retry_acceptance=data.get("retry_acceptance") is True,
            full_turns=data.get("full_turns") is True,
        )
        await service.wait(record["id"])
        return record

    record = execute(lambda: asyncio.run(build()))
    emit(record)
    if record["state"] not in ("review", "paused"):
        ctx.exit(1)


@factory.command()
@click.argument("run_id")
@click.argument("number", type=int)
@click.argument("action", type=click.Choice(["cancel", "reassign"]))
@click.option("--attempt", required=True, help="Active attempt ID from factory show.")
@click.pass_obj
def worker(obj, run_id, number, action, attempt):
    """Discard a running assignment or switch to its approved fallback."""
    emit(execute(lambda: obj[0].intervene(run_id, number, action, attempt)))


@factory.command()
@click.argument("run_id")
@click.pass_obj
def pause(obj, run_id):
    """Allow running workers to finish and pause before dispatching more work."""
    run = execute(lambda: obj[0].pause(run_id))
    emit(dict(id=run["id"], pausing=True))


@factory.command()
@click.argument("run_id")
@click.option(
    "--approve", is_flag=True, required=True, help="Run remaining work in fresh project copies."
)
@click.pass_context
def resume(ctx, run_id, approve):
    """Reuse completed patches, then repeat verification."""
    service, mode = ctx.obj

    async def restart():
        service.resume(run_id, mode)
        return await service.wait(run_id)

    record = execute(lambda: asyncio.run(restart()))
    emit(record)
    if record["state"] not in ("review", "paused"):
        ctx.exit(1)


@factory.command()
@click.argument("task")
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--model", required=True)
@click.option("--fallback", required=True)
@click.option("--acceptance", required=True)
@click.pass_obj
def route(obj, task, cwd, model, fallback, acceptance):
    """Explain which of two models Kaos would choose. Runs no commands."""
    from kaos.harness.workspace import scope_key

    if obj[1] == "off":
        raise click.ClickException("Routing requires learning.")
    emit(execute(lambda: obj[0].route(scope_key(cwd), task, model, fallback, acceptance)))


@factory.command()
@click.argument("run_id")
@click.option("--approve", is_flag=True, required=True)
@click.option("--examples", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="Review failed examples with a JSON list per assignment, in order.")
@click.pass_context
def recheck(ctx, run_id, approve, examples):
    """Verify a saved patch against updated files, without new model calls."""
    service, mode = ctx.obj

    async def build():
        run = service.recheck(run_id, mode, revised_examples=json.loads(examples.read_text()) if examples else None)
        return await service.wait(run["id"])

    record = execute(lambda: asyncio.run(build()))
    emit(record)
    if record["state"] != "review":
        ctx.exit(1)


@factory.command("list")
@click.pass_obj
def history(obj):
    """List recent builds."""
    emit(execute(obj[0].history))


@factory.command()
@click.argument("run_id")
@click.option("--summary", is_flag=True, help="Show outputs, example results, cross-worker state checks, input changes and retry diagnostics without the patch or logs.")
@click.pass_obj
def show(obj, run_id, summary):
    """Read a build, including the patch, test output and evidence."""
    run = execute(lambda: obj[0].get(run_id))
    if summary:
        keys = ("id", "state", "cwd", "files", "delivery", "result", "verify", "exit", "error", "unconfirmed", "diagnosis", "recovery", "example_results", "example_audit", "disputed_examples", "state_checks", "input_checks", "pending_inputs")
        from kaos.harness.specialists import evaluation_summary
        from kaos.harness.acceptance_examples import proof_summary
        result = {k: run[k] for k in keys if k in run}
        result.update(proof_summary(run))
        result["workers"] = [
            dict(number=i, label=w.get("label", ""), after=w.get("after", []), state=w["state"])
            for i, w in enumerate(run.get("workers", []), 1)
        ]
        evaluations = [
            {"worker": number, **summary}
            for number, worker in enumerate(run.get("workers", []), 1)
            if (summary := evaluation_summary(worker))
        ]
        if evaluations:
            result["evaluations"] = evaluations
        emit(result)
    else:
        emit(run)


@factory.command()
@click.argument("run_id")
@click.option(
    "--approve",
    is_flag=True,
    required=True,
    help="Write this reviewed patch to the original project.",
)
@click.option("--accept-disputes", is_flag=True, help="Confirm reviewed observations or disputed predictions before applying.")
@click.pass_obj
def apply(obj, run_id, approve, accept_disputes):
    """Apply one verified build after review."""
    service, mode = obj
    emit(execute(lambda: asyncio.run(service.apply(run_id, mode, accept_disputes=accept_disputes))))


@factory.command("browser-install")
@click.option(
    "--approve",
    is_flag=True,
    required=True,
    help="Install the pinned Playwright Core package using npm.",
)
def browser_install(approve):
    """Set up the optional runner for trusted static projects. Requires Chrome."""
    from kaos.harness import browser

    emit(execute(browser.install))


@factory.command("browser-test")
@click.argument("scenario", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--approve", is_flag=True, required=True)
@click.pass_context
def browser_test(ctx, scenario, cwd, approve):
    """Replay an owner-supplied scenario in a fresh Chrome profile."""
    from kaos.harness import browser
    from kaos.harness.workspace import Workspace

    with Workspace(cwd) as ws:
        result = execute(
            lambda: browser.run(
                ws, ws.snapshot("browser test"), json.loads(scenario.read_text(encoding="utf-8"))
            )
        )
    emit(result)
    if not result["passed"]:
        ctx.exit(1)


@factory.command("scenarios")
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--enable", metavar="RUN_ID")
@click.option("--retire", metavar="RUN_ID")
@click.pass_obj
def scenarios(obj, cwd, enable, retire):
    """Review, enable or retire a saved scenario."""
    from kaos.harness import browser
    from kaos.harness.workspace import scope_key

    if enable and retire:
        raise click.UsageError("Choose one action.")
    scope = scope_key(cwd)
    if enable or retire:
        execute(
            lambda: browser.status(
                obj[0].afs, scope, enable or retire, "active" if enable else "retired"
            )
        )
    emit(browser.library(obj[0].afs, scope, False))


@factory.command("capture")
@click.argument("inputs", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True))
@click.option("--approve", is_flag=True, required=True, help="Run the current functions twice offline.")
@click.option("--strengthen", is_flag=True, help="Try nearby inputs and temporary source mutations offline.")
@click.pass_obj
def capture(obj, inputs, cwd, approve, strengthen):
    """Record JSON calls against known-good code. Review before enabling."""
    if inputs.stat().st_size > 16384:
        raise click.UsageError("Use up to three short JSON calls.")
    emit(execute(lambda: asyncio.run(obj[0].capture_examples(
        cwd, json.loads(inputs.read_text(encoding="utf-8")), approved=approve, strengthen=strengthen))))


@factory.command("examples")
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--enable", metavar="RUN_ID")
@click.option("--retire", metavar="RUN_ID")
@click.pass_obj
def examples(obj, cwd, enable, retire):
    """Review, enable or retire saved acceptance examples."""
    from kaos.harness import acceptance_examples
    from kaos.harness.workspace import scope_key

    if enable and retire:
        raise click.UsageError("Choose one action.")
    scope = scope_key(cwd)
    if enable or retire:
        execute(
            lambda: acceptance_examples.status(
                obj[0].afs, scope, enable or retire, "active" if enable else "retired"
            )
        )
    emit(acceptance_examples.library(obj[0].afs, scope, False))


@factory.command("issues")
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--linear", metavar="KEY", help="Read one Linear issue via Connectors, e.g. APP-123.")
def issues(cwd, linear):
    """List GitHub issues or look up one Linear ticket using the signed-in MCP connector."""
    from kaos.harness import intake

    emit(execute(lambda: intake.issues(cwd, linear)))


@factory.command("draft")
@click.argument("run_id")
@click.option(
    "--approve",
    is_flag=True,
    required=True,
    help="Publish reviewed files to a new GitHub branch and open a draft PR.",
)
@click.pass_obj
def draft(obj, run_id, approve):
    """Open a draft PR for a verified issue. Does not apply or merge."""
    from kaos.harness import intake

    emit(execute(lambda: intake.draft(obj[0], run_id)))


@factory.command("reuse")
@click.argument("entry_id")
@click.option(
    "--source", required=True, type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.pass_obj
def reuse(obj, entry_id, source, cwd):
    """Propose a data-only source check for review in a different project."""
    from kaos.harness import checks
    from kaos.harness.workspace import scope_key

    emit(execute(lambda: checks.reuse(obj[0].bank, scope_key(source), scope_key(cwd), entry_id)))


@factory.command("evidence")
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.pass_obj
def evidence(obj, cwd):
    """Show check history, pending conflicts including recovered tests and team evidence."""
    from kaos.harness import checks
    from kaos.harness.workspace import scope_key

    emit(execute(lambda: checks.timeline(obj[0].afs, scope_key(cwd), cwd)))


@factory.command()
@click.argument("spec", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--delay", type=click.IntRange(0, 43200), default=0, help="Minutes until first run.")
@click.option("--interval", type=click.IntRange(0, 43200), default=0, help="Minutes between runs.")
@click.option("--count", type=click.IntRange(1, 30), default=1, show_default=True)
@click.option("--budget", help="Per-build cap, required for repeats unless configured.")
@click.option("--approve", is_flag=True, required=True, help="Approve this exact local plan.")
@click.pass_obj
def schedule(obj, spec, delay, interval, count, budget, approve):
    """Schedule a trusted plan. Start a CLI runner with factory work."""
    from kaos.harness.factory_queue import Queue

    emit(
        execute(
            lambda: Queue(obj[0]).add(
                json.loads(spec.read_text(encoding="utf-8")),
                obj[1],
                budget,
                delay=delay,
                interval=interval,
                count=count,
            )
        )
    )


@factory.command()
@click.argument("action", type=click.Choice(["list", "pause", "resume", "cancel"]), default="list")
@click.argument("job", required=False)
@click.pass_obj
def queue(obj, action, job):
    """List schedules or change a waiting schedule by ID."""
    from kaos.harness.factory_queue import Queue

    service = Queue(obj[0])
    emit(execute(lambda: service.list() if action == "list" else service.change(job, action)))


@factory.command()
@click.option("--once", is_flag=True, help="Exit after checking once for a due job.")
@click.pass_obj
def work(obj, once):
    """Process previously approved CLI schedules. No changes are applied or published."""
    from kaos.harness.factory_queue import Queue

    async def listen():
        service = Queue(obj[0])
        while True:
            row = await service.tick(obj[1])
            if row or once:
                emit(row)
            if once:
                return
            if not row:
                await asyncio.sleep(5)

    execute(lambda: asyncio.run(listen()))


@factory.command("watch")
@click.argument("spec", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--label", help="One GitHub issue label chosen by a maintainer.")
@click.option(
    "--linear",
    "linear_keys",
    multiple=True,
    metavar="KEY",
    help="Watch an active, unassigned Linear issue through MCP. Repeat for more keys.",
)
@click.option("--budget", required=True, help="Limit for one issue, for example 12 calls.")
@click.option("--limit", type=click.IntRange(1, 30), default=1, show_default=True)
@click.option("--once", is_flag=True, help="Poll once, queue at most one issue and exit.")
@click.option("--approve", is_flag=True, required=True)
@click.pass_obj
def watch(obj, spec, label, linear_keys, budget, limit, once, approve):
    """Queue a fixed reproduction plan for GitHub or Linear revisions. Run factory work separately."""
    from kaos.harness.issue_queue import Watch

    watcher = execute(
        lambda: Watch(
            obj[0],
            json.loads(spec.read_text(encoding="utf-8")),
            label,
            obj[1],
            budget,
            linear_keys=linear_keys,
        )
    )

    async def poll():
        remaining = limit
        while remaining:
            item = watcher.poll()
            if item or once:
                emit(item)
            if once:
                break
            if item:
                remaining -= 1
            if remaining:
                await asyncio.sleep(60)

    execute(lambda: asyncio.run(poll()))


@factory.command()
@click.argument("run_id")
@click.option("--approve", is_flag=True, required=True)
@click.pass_obj
def stage(obj, run_id, approve):
    """Replay an applied build and stage its static browser assets locally."""
    from kaos.harness.rollout import Delivery

    emit(execute(lambda: Delivery(obj[0]).stage(run_id)))


@factory.command()
@click.argument("action", type=click.Choice(["status", "canary", "promote", "rollback", "serve"]))
@click.option(
    "--cwd", type=click.Path(exists=True, file_okay=False, resolve_path=True), default="."
)
@click.option("--revision", type=int)
@click.option("--bundle")
@click.option("--percent", type=click.IntRange(1, 25))
@click.option("--approve", is_flag=True)
@click.pass_obj
def rollout(obj, action, cwd, revision, bundle, percent, approve):
    """Control a local preview. Changes need a reviewed bundle ID and target revision."""
    from kaos.harness.rollout import Delivery
    from kaos.harness.workspace import scope_key

    delivery = Delivery(obj[0])
    scope = scope_key(cwd)
    if action == "status":
        return emit(execute(lambda: delivery.status(scope)))
    if not approve:
        raise click.ClickException("Review the static assets and pass --approve.")
    if action == "serve":
        import uvicorn

        uvicorn.run(
            delivery.app(scope), host="127.0.0.1", port=48732, proxy_headers=False, access_log=False
        )
        return
    if not bundle or revision is None:
        raise click.ClickException("Pass --bundle and --revision from stage or rollout status.")
    emit(execute(lambda: delivery.change(scope, revision, action, bundle, percent or 0)))


@factory.command("false-alarm")
@click.argument("entry_id")
@click.argument("event_id", type=int)
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--approve", is_flag=True, required=True)
@click.pass_obj
def false_alarm(obj, entry_id, event_id, cwd, approve):
    """Suspend a check after reviewing the most recent event from factory evidence."""
    from kaos.harness import checks
    from kaos.harness.workspace import scope_key

    emit(execute(lambda: checks.false_alarm(obj[0].afs, scope_key(cwd), entry_id, event_id)))


@factory.command()
@click.option("--cwd", type=click.Path(exists=True, file_okay=False), default=".")
@click.pass_obj
def patterns(obj, cwd):
    """Inspect recurring tools and skill pairs in scored project sessions."""
    from kaos.harness.patterns import history
    from kaos.harness.workspace import scope_key

    emit(execute(lambda: history(obj[0].afs.conn, scope_key(cwd))))


@factory.command()
@click.argument("goal")
@click.option("--cwd", default=".", type=click.Path(exists=True, file_okay=False))
@click.option("--choice", type=click.Choice(["auto", "general", "demand"]), default="auto")
def workflow(goal, cwd, choice):
    """Suggest a workflow without starting a build."""
    from kaos.harness.workflows import recommend

    emit(execute(lambda: recommend(goal, cwd, choice)))


@factory.command()
@click.option(
    "--project",
    type=click.Path(exists=True, file_okay=False),
    help="Read demand.csv here instead of the bundled UCI data.",
)
@click.option("--peak", is_flag=True, help="Replay the July window with worse evening accuracy.")
@click.option("--approve", metavar="LOCK", help="Run the exact reviewed plan.")
@click.option("--show", metavar="ID", help="Read an existing run with its evidence.")
@click.pass_context
def forecast(ctx, project, peak, approve, show):
    """Preview a day-ahead power forecast, approve its lock or inspect results."""
    from kaos.harness import workflows

    afs = ctx.obj[0].afs
    if show:
        emit(execute(lambda: workflows.get(afs, show)))
        return
    if project and peak:
        raise click.UsageError("Select either --project or --peak.")
    source, cwd = ("project", project) if project else ("peak" if peak else "sample", ".")
    if not approve:
        emit(execute(lambda: workflows.prepare(source, cwd)[0]))
        return
    run = execute(lambda: workflows.ForecastRun(afs, source, cwd, approve))
    while run.record["state"] == "running":
        execute(lambda: run.advance(len(run.record["steps"])))
    emit(run.record)
    if run.record["state"] != "review":
        ctx.exit(1)


@factory.command("forecast-predict")
@click.argument("run_id")
@click.argument("inputs", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.pass_context
def forecast_predict(ctx, run_id, inputs):
    """Predict from a reviewed run and a JSON object with weekday and week."""
    from kaos.harness.workflows import predict

    def infer():
        data = json.loads(inputs.read_text(encoding="utf-8"))
        return {"kw": predict(ctx.obj[0].afs, run_id, data["weekday"], data["week"])}

    emit(execute(infer))


@factory.command("checks")
@click.option("--cwd", default=".", type=click.Path(exists=True, file_okay=False))
@click.option("--change", multiple=True, help="Revise this draft in words. Repeat for more edits.")
@click.pass_context
def checks_draft(ctx, cwd, change):
    """Preview checks and timing. No command is run or scheduled."""
    from kaos.harness.verification_plan import revise

    service, mode = ctx.obj
    info = execute(lambda: service.inspect(cwd, mode))
    proposal = info["proposal"]
    result = dict(proposal)
    for message in change:
        result.update(
            execute(lambda: revise(proposal, message, bool(info["verify"]) and mode != "off"))
        )
    if result["verify"] and result["verify"] == result["acceptance"]:
        raise click.ClickException("Choose different main and final checks.")
    result["browser_replays"] = sum(x["status"] == "active" for x in info["scenarios"])
    emit(result)


@factory.command()
@click.argument("destination")
@click.option("--port", type=click.IntRange(1024, 65535), required=True)
def connect(destination, port):
    """Forward one Factory review over a trusted SSH account. Keep this open."""
    from kaos.harness.companion_link import link

    click.echo("Once SSH connects, open http://127.0.0.1:48731/ in a private window.")
    execute(lambda: link(destination, port))


@factory.command()
@click.argument("run_id")
@click.pass_obj
def audit(obj, run_id):
    """Read up to 100 recent remote review actions. No device secrets or notes."""
    from kaos.harness.companion_link import history

    service, _ = obj
    execute(lambda: service.get(run_id))
    emit(history(service.afs, run_id))


@factory.command("agents", hidden=True)
@click.option("--cwd", default=".", type=click.Path(exists=True, file_okay=False))
@click.option("--withdraw", required=True, metavar="BUILD_ID")
@click.pass_obj
def agents(obj, cwd, withdraw):
    """Withdraw a previously shared local template."""
    from kaos.harness import agent_pool

    emit(execute(lambda: agent_pool.share(obj[0].afs, cwd, withdraw, False)))


@factory.command("templates")
@click.option("--goal", default="")
@click.option("--cwd", default=".", type=click.Path(exists=True, file_okay=False))
@click.option("--plan", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--save", metavar="NAME")
@click.option("--match", multiple=True, help="Phrase for automatic suggestions. Repeat for alternatives.")
@click.option("--use", metavar="ID")
@click.option("--delete", metavar="ID")
@click.option("--approve", is_flag=True, help="Confirm a local save or deletion only.")
@click.pass_context
def templates(ctx, goal, cwd, plan, save, match, use, delete, approve):
    """Suggest patterns, preview one or save a reviewed JSON plan. Never runs a build."""
    from kaos.harness import factory_patterns as library

    db = ctx.obj[0].afs
    if sum(bool(v) for v in (save, use, delete)) > 1 or (plan and (use or delete)) or (match and not save):
        raise click.UsageError("Choose one action. --match requires --save.")
    if use:
        return emit(execute(lambda: library.preview(db, use, goal or None)))
    if delete:
        return emit(execute(lambda: library.delete(db, delete, approved=approve)))
    spec = execute(lambda: json.loads(plan.read_text(encoding="utf-8"))) if plan else {}
    if not isinstance(spec, dict) or (plan and "assignments" not in spec) or (save and not plan):
        raise click.UsageError("Choose a --plan with assignments.")
    steps = execute(lambda: library.extract(spec["assignments"])) if plan else []
    if save:
        return emit(execute(lambda: library.save(db, save, steps, list(match), approved=approve)))
    result = execute(lambda: library.discover(db, goal or spec.get("goal", ""), cwd,
                                              [s["task"] for s in steps]))
    if steps:
        result["preview"] = steps
    emit(result)


@factory.command("environment")
@click.argument("goal")
@click.option("--cwd",default=".",type=click.Path(exists=True,file_okay=False,resolve_path=True))
@click.option("--target",default="auto",help="auto, static, node, python-web, python, ios, android or manual")
def environment(goal,cwd,target):
    """Check preview requirements without a model call or installation. Use --target to override automatic detection."""
    from kaos.harness.factory_environment import plan

    emit(execute(lambda:plan(cwd,goal,target)))


@factory.command("simple")
@click.option(
    "--general", is_flag=True, help="Skip saved and built-in patterns for this build."
)
@click.argument("goal")
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--model", help="Override the configured model for this build.")
@click.option(
    "--approve",
    is_flag=True,
    required=True,
    help="Allow automatic edits and tests in temporary copies.",
)
@click.option("--retry-acceptance", is_flag=True, help="Allow one targeted rebuild within the current budget after a project or acceptance check fails.")
@click.pass_context
def simple(ctx, goal, cwd, model, approve, general, retry_acceptance):
    """Plan, build and verify a trusted project. Leave the result for review."""
    from kaos.harness import factory_simple, models

    service, mode = ctx.obj

    async def build():
        selected = model or next(iter(models.order(service.config)), None)
        record = await factory_simple.start(
            service, cwd, goal, selected, mode, approved=approve, general=general, retry_acceptance=retry_acceptance
        )
        await service.wait(record["id"])
        return record

    record = execute(lambda: asyncio.run(build()))
    emit(record)
    if record["state"] not in ("review", "paused"):
        ctx.exit(1)


@factory.command("modules")
@click.argument("module", required=False)
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.option("--pin", metavar="DIGEST", help="Pin the version you inspected for this folder.")
@click.option("--unpin", is_flag=True, help="Use automatic workflow selection again.")
@click.option("--approve", is_flag=True, help="Confirm a local preference change.")
@click.pass_context
def modules(ctx, module, cwd, pin, unpin, approve):
    """Inspect bundled and local patterns. No model or project commands run."""
    from kaos.harness import factory_modules as library

    db = ctx.obj[0].afs
    if unpin and (pin or module):
        raise click.UsageError("Use --unpin alone with --approve.")
    from kaos.harness import factory_patterns

    if pin is not None or unpin:
        return emit(
            execute(
                lambda: library.pin(db, cwd, "auto" if unpin else module, pin, approved=approve)
            )
        )
    items = factory_patterns.discover(db, cwd=cwd)["patterns"]
    if module is not None:
        items = [item for item in items if item["id"] == module]
        if not items:
            raise click.UsageError("Choose a pattern from the list.")
    emit(
        dict(
            pinned=library.preference(db, cwd),
            modules=[dict(id=item["id"], name=item["name"], **item["module"]) for item in items],
        )
    )
@factory.command("team-status")
@click.option("--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True))
def team_status(cwd):
    """Read aggregate runner usage for a locally linked project."""
    from kaos.harness.runner_report import report

    emit({"team": execute(lambda: report(cwd))})


@factory.command("message-status")
@click.option("--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True))
def message_status(cwd):
    """Read link counts, deadlines and reply states from the local messaging pilot."""
    from kaos.harness.message_report import report

    emit({"messaging": execute(lambda: report(cwd))})


@factory.command("relay-check")
def relay_check():
    """Test local encryption and revocation. List phone actions without pairing or model calls."""
    from kaos.harness.relay_host import check

    emit(execute(lambda: asyncio.run(check())))


@factory.command("message-listen")
@click.argument("run_id")
@click.option(
    "--provider", type=click.Choice(["slack", "whatsapp", "telegram", "discord"]), required=True
)
@click.option("--port", type=click.IntRange(1024, 65535), default=48732, show_default=True)
@click.option("--send", is_flag=True, help="Allow real HTTPS replies with build state and counts.")
@click.pass_obj
def message_listen(obj, run_id, provider, port, send):
    """Accept status and result for one private chat on 127.0.0.1/webhook."""
    import sqlite3
    import uvicorn

    from kaos.harness.message_gateway import PROVIDERS
    from kaos.harness.message_inbox import Inbox
    from kaos.harness.message_listener import Listener, sender_for
    from kaos.harness.message_report import mailbox

    service = obj[0]
    run = execute(lambda: service.get(run_id))
    folder = run["cwd"]
    app = click.prompt("App ID (WhatsApp phone number ID or Telegram bot ID)")
    sender = click.prompt("Private sender ID (Slack uses TEAM:USER)")
    channel = (
        click.prompt("Private channel or chat ID") if provider in ("discord", "slack") else sender
    )
    secret = click.prompt(
        "Discord public key in hex"
        if provider == "discord"
        else "Webhook signing secret or Telegram webhook secret",
        hide_input=True,
    )
    verify = (
        click.prompt("Webhook verification token", hide_input=True)
        if provider == "whatsapp"
        else None
    )
    transport = None
    if send:
        version = click.prompt("Graph API version") if provider == "whatsapp" else None
        token = click.prompt("Bot or API access token", hide_input=True)
        if provider == "telegram" and token.partition(":")[0] != app:
            raise click.ClickException("The Telegram bot ID must match its token.")
        transport = execute(lambda: sender_for(provider, token, version))
    click.echo(f"One hour · {folder} · {run_id} · {provider} · {app} · {sender} · {channel}")
    click.confirm(
        "Send real status replies to this conversation?"
        if send
        else "Accept local webhook tests without replies?",
        abort=True,
    )

    def current():
        result = service.get(run_id)
        if result.get("cwd") != folder or result.get("generation") != run.get("generation"):
            raise PermissionError("The build changed.")
        return result

    try:
        listener = execute(
            lambda: Listener(
                Inbox(mailbox()),
                PROVIDERS[provider],
                app,
                sender,
                channel,
                bytes.fromhex(secret) if provider == "discord" else secret.encode(),
                current=current,
                scope=dict(org="local", project=folder, host=run_id),
                approved=True,
                send=transport,
                verify_token=verify,
                folder=folder,
            )
        )
    except sqlite3.IntegrityError:
        raise click.ClickException(
            "This chat is already linked. End the previous link or wait for expiry."
        ) from None
    click.echo(f"Local webhook http://127.0.0.1:{port}/webhook · Ctrl+C unlinks this conversation.")
    uvicorn.run(
        listener.app(),
        host="127.0.0.1",
        port=port,
        proxy_headers=False,
        access_log=False,
        log_level="warning",
        ws="none",
        limit_concurrency=12,
    )


@factory.command("relay-serve")
@click.option("--workspaces", type=click.IntRange(1, 4), default=1, show_default=True)
def relay_serve(workspaces):
    """Run a separate loopback relay with temporary workspace grants on macOS or Linux."""
    from kaos.harness.relay import run_trial

    execute(lambda: asyncio.run(run_trial(workspaces, click.echo)))


@factory.command("slack-host")
@click.option(
    "--policy", type=click.Path(exists=True, dir_okay=False, path_type=Path), required=True
)
@click.option("--state", type=click.Path(file_okay=False, path_type=Path), required=True)
@click.option(
    "--serve",
    is_flag=True,
    help="Connect to Slack and answer authorized DMs. Default validates only.",
)
@click.pass_obj
def slack_host(obj, policy, state, serve):
    """Validate a Slack host policy or run the private single-host pilot."""
    from kaos.harness.slack_host import Hub, validate
    from kaos.harness.slack_factory import Engine
    from kaos.harness.slack_service import serve as listen
    from kaos.router.gepa import GEPARouter

    try:
        settings = json.loads(policy.read_text())
        validate(settings, state)
        config = obj[0].config
        model = settings["model"]
        if model not in config.get("models", {}):
            raise ValueError("Declare the host model in the supplied Kaos config.")
        if (config.get("harness") or {}).get("hooks") or config.get("hooks"):
            raise ValueError("Use a dedicated configuration without host hooks.")
        if obj[1] != "review":
            raise ValueError("Set harness.learning to review in the dedicated host config.")
        if not serve:
            emit(
                dict(
                    valid=True,
                    members=len(settings["members"]),
                    projects=len(settings.get("projects", {})),
                )
            )
            return
        selected = GEPARouter.from_config(config["_path"]).models[model]
        engine = Engine(state, config, model, GEPARouter({model: selected}, max_retries=1))
        hub = Hub(state, settings, engine)
        app = click.prompt("App token", hide_input=True)
        bot = click.prompt("Bot token", hide_input=True)
        asyncio.run(listen(hub, app, bot))
    except (ValueError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from None
    except Exception:
        raise click.ClickException(
            "Check the host policy, dedicated state, tokens and connection."
        ) from None


@factory.command("slack-access")
@click.option("--state", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--revoke", metavar="MEMBER_ID", help="Remove a member and cancel pending requests.")
@click.option("--approve", is_flag=True, help="Confirm revocation for this host.")
def slack_access(state, revoke, approve):
    """Show the last 50 host audit events or revoke a member locally."""
    import sqlite3

    from kaos.harness.slack_admin import administer

    if revoke is not None and (not revoke or not approve):
        raise click.UsageError("Supply a member ID and --approve to revoke access.")
    try:
        emit(administer(state, revoke=revoke))
    except (sqlite3.Error, ValueError) as exc:
        raise click.ClickException(str(exc)) from None


@factory.command("insights")
@click.option("--cwd",default=".",type=click.Path(exists=True,file_okay=False,resolve_path=True))
@click.pass_obj
def insights(obj,cwd):
    """Project usage and verification outcomes in the last 100 build records."""
    from kaos.harness.factory_insights import summary
    from kaos.harness.workspace import scope_key
    emit(summary(obj[0].afs,scope_key(cwd)))


@factory.command("station")
@click.argument("action",type=click.Choice(["enable","disable"]))
@click.argument("project")
@click.option("--cwd",type=click.Path(exists=True,file_okay=False,resolve_path=True))
@click.option("--model")
@click.option("--verify")
@click.option("--acceptance")
@click.option("--calls",default=12,type=click.IntRange(1,1000))
@click.option("--approve",is_flag=True,required=True)
def station(action,project,cwd,model,verify,acceptance,calls,approve):
    """Allow or remove a project on this trusted SSH account. Builds only, no apply."""
    from kaos.harness import machines
    if action=="disable":
        emit(execute(lambda: machines.remove(project,station=True)))
    elif not cwd:
        raise click.UsageError("Specify --cwd on the host.")
    else:
        emit(execute(lambda: machines.enable(project,cwd,model,verify,acceptance,calls)))


@factory.command("station-request", hidden=True)
@click.pass_obj
def station_request(obj):
    """One bounded request on the SSH account's standard input."""
    from kaos.harness import machines

    packet = click.get_binary_stream("stdin").readline(machines.MAX + 1)
    if len(packet) > machines.MAX:
        raise click.UsageError("Request too large.")
    value = execute(lambda: asyncio.run(machines.respond(obj[0], json.loads(packet))))
    click.echo(json.dumps(value))


@factory.command("machine")
@click.argument("action", type=click.Choice(["list", "register", "ping", "build", "forget"]))
@click.argument("name", required=False)
@click.option("--host")
@click.option("--project")
@click.option("--goal")
@click.option("--approve", is_flag=True)
def machine(action, name, host, project, goal, approve):
    """Register a known SSH host or request a build on its approved project."""
    from kaos.harness import machines

    def perform():
        if action == "list":
            return machines.directory()
        if action != "ping" and not approve:
            raise ValueError("Confirm with --approve.")
        if action == "forget":
            return machines.remove(name)
        if action == "register":
            if not host:
                raise ValueError("Supply --host and --project.")
            return asyncio.run(machines.register(name, host, project))
        return asyncio.run(
            machines.contact(name, machines.brief(goal) if action == "build" else None)
        )

    emit(execute(perform))
