"""Local software factory commands. Only run and apply can execute a build."""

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
@click.argument("goal")
@click.option("--model", required=True)
@click.option("--verify", required=True)
@click.option(
    "--cwd", default=".", type=click.Path(exists=True, file_okay=False, resolve_path=True)
)
@click.pass_obj
def plan(obj, goal, model, verify, cwd):
    """Suggest assignments for GOAL. Review the JSON before running it."""
    service, mode = obj
    result = execute(lambda: asyncio.run(service.plan(cwd, goal, model, mode)))
    emit(dict(cwd=cwd, goal=goal, verify=verify, acceptance="", **result))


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
        record = service.start(
            data["cwd"],
            data["goal"],
            data["assignments"],
            data["verify"],
            mode,
            acceptance=data.get("acceptance", ""),
        )
        await service.wait(record["id"])
        return record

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
@click.pass_obj
def show(obj, run_id):
    """Read a build, including the patch, test output and evidence."""
    emit(execute(lambda: obj[0].get(run_id)))


@factory.command()
@click.argument("run_id")
@click.option(
    "--approve",
    is_flag=True,
    required=True,
    help="Write this reviewed patch to the original project.",
)
@click.pass_obj
def apply(obj, run_id, approve):
    """Apply one verified build after review."""
    service, mode = obj
    emit(execute(lambda: asyncio.run(service.apply(run_id, mode))))
