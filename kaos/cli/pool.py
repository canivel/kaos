"""Self-hosted dispatch for dedicated Kaos workers."""

import asyncio
import json
from pathlib import Path
import sys

import click


@click.group()
def pool():
    """Coordinate preinstalled Factory plans on trusted runners."""


@pool.command()
@click.argument("project")
@click.option("--calls", type=click.IntRange(1, 100000), required=True)
def create(project, calls):
    """Create an isolated project with a total model-call allowance."""
    from kaos.harness.team_pool import Pool

    try:
        Pool().create(project, calls)
    except ValueError as e:
        raise click.ClickException(str(e)) from e


@pool.command()
@click.argument("project")
@click.argument("name")
@click.argument("role", type=click.Choice(["observer", "submitter", "reviewer", "runner"]))
def register(project, name, role):
    """Create a project-specific member token. Show it once in the host terminal."""
    from kaos.harness.team_pool import Pool

    if not sys.stdout.isatty():
        raise click.ClickException("Register members in a private interactive terminal.")
    try:
        click.echo(Pool().register(project, name, role))
    except ValueError as e:
        raise click.ClickException(str(e)) from e


@pool.command()
@click.argument("project")
@click.argument("name")
def revoke(project, name):
    """Remove a member and invalidate outstanding work tied to that identity."""
    from kaos.harness.team_pool import Pool

    try:
        Pool().revoke(project, name)
    except ValueError as e:
        raise click.ClickException(str(e)) from e


@pool.command()
@click.argument("destination")
def connect(destination):
    """Connect to the coordinator on a trusted SSH host."""
    from kaos.harness.companion_link import link

    try:
        link(destination, 48733, pool=True)
    except ValueError as e:
        raise click.ClickException(str(e)) from e


@pool.command()
def serve():
    """Start the self-hosted coordinator on 127.0.0.1 port 48733."""
    from kaos.harness.team_pool import Pool
    import uvicorn

    uvicorn.run(Pool().app(), host="127.0.0.1", port=48733, access_log=False, proxy_headers=False)


@pool.command()
@click.argument(
    "action",
    type=click.Choice(["submit", "approve", "run", "status", "stop", "audit", "policies", "pin"]),
)
@click.option("--spec", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--job")
@click.option("--version", type=click.IntRange(0), default=0, help="Reviewed check set version.")
@click.option("--digest", help="Exact local check set fingerprint to pin.")
@click.option("--calls", type=click.IntRange(1, 120))
@click.option("--max-jobs", type=click.IntRange(1, 100), default=1, show_default=True)
@click.option("--wait", is_flag=True, help="Poll for matching plans until the local job limit.")
@click.option("--approve", is_flag=True, help="Confirm the local recipe and per-job budget.")
@click.pass_obj
def client(obj, action, spec, job, version, digest, calls, max_jobs, wait, approve):
    """Use a member credential on a trusted computer. Only plan hashes leave the runner."""
    import httpx
    from kaos.harness.team_pool import dispatch, prepare

    service, mode = obj
    if action in ("approve", "run", "stop", "pin") and not approve:
        raise click.ClickException("Review the action and add --approve.")
    if action in ("approve", "stop") and not job:
        raise click.ClickException("Pass --job.")
    if action in ("submit", "approve", "run", "pin") and (not spec or not calls):
        raise click.ClickException("Pass a trusted local --spec and --calls.")
    if not sys.stdin.isatty():
        raise click.ClickException("Enter the member token in a private interactive session.")
    token = click.prompt("Member token", hide_input=True)

    async def run():
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:48733",
            trust_env=False,
            timeout=8,
            headers={"Authorization": "Bearer " + token},
        ) as client:

            async def send(**data):
                r = await client.post("/v1/pool", json=data)
                r.raise_for_status()
                return r.json()

            data = dict(action=action, job=job)
            if action in ("submit", "approve", "run", "pin"):
                plan = json.loads(spec.read_text(encoding="utf-8"))
                fingerprint, revision, policy = prepare(service, plan, mode, calls)
                data.update(manifest=fingerprint, calls=calls, checks=policy, version=version)
                if action == "pin" and (mode == "off" or digest != policy):
                    raise ValueError(
                        "Enable checks and supply the exact local fingerprint from pool inspect."
                    )
                if action == "run":
                    remaining = max_jobs
                    while remaining:
                        if prepare(service, plan, mode, calls) != (fingerprint, revision, policy):
                            raise ValueError("The local runner configuration or project changed.")
                        result = await dispatch(
                            service,
                            send,
                            plan,
                            mode,
                            calls,
                            approved=(fingerprint, revision, policy),
                            version=version,
                        )
                        if result:
                            click.echo(json.dumps(result))
                            remaining -= 1
                        if not wait:
                            break
                        if remaining:
                            await asyncio.sleep(15)
                    return
            click.echo(json.dumps(await send(**data), indent=2))

    try:
        asyncio.run(run())
    except httpx.HTTPError as exc:
        raise click.ClickException(
            "Coordinator unreachable or operation refused. Check access, job state and remaining calls."
        ) from exc
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc


@pool.command()
@click.argument("spec", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--calls", type=click.IntRange(1, 120), required=True)
@click.pass_obj
def inspect(obj, spec, calls):
    """Inspect the local checks without contacting a coordinator."""
    from kaos.harness.team_pool import prepare
    from kaos.harness import browser, checks
    from kaos.harness.workspace import scope_key

    service, mode = obj
    try:
        plan = json.loads(spec.read_text(encoding="utf-8"))
        manifest, _, policy = prepare(service, plan, mode, calls)
        scope = scope_key(plan["cwd"])
        rules = (
            [checks.describe(r, item) for r, item in checks.entries(service.bank, scope)]
            if mode != "off"
            else []
        )
        scenarios = (
            [x["spec"]["name"] for x in browser.library(service.afs, scope)]
            if mode != "off"
            else []
        )
        click.echo(
            json.dumps(
                dict(mode=mode, manifest=manifest, checks=policy, rules=rules, scenarios=scenarios),
                indent=2,
            )
        )
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
