"""KAOS CLI — command-line interface for the Kernel for Agent Orchestration & Sandboxing."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path

# Fix Windows cp1252 encoding crash — force UTF-8 for stdout/stderr
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import click
from rich.console import Console
from rich.table import Table
from rich.text import Text

from kaos import __version__ as _kaos_version
from kaos.buildinfo import stamp as _build_stamp
from kaos.core import Kaos

console = Console()

DEFAULT_DB = os.environ.get("KAOS_DB", "./kaos.db")
DEFAULT_CONFIG = os.environ.get("KAOS_CONFIG", "./kaos.yaml")


def _no_db_message(db: str) -> str:
    init_cmd = "kaos init" if db == DEFAULT_DB else f"kaos init --db {db}"
    return f"No KAOS database at {db} — create one with: {init_cmd}"


def _require_db(db: str) -> None:
    """Stop with a one-line hint when ``db`` does not exist yet.

    Commands that only look at things must not leave an empty database
    behind just because they were run in the wrong directory."""
    if db == ":memory:" or Path(db).exists():
        return
    ctx = click.get_current_context(silent=True)
    msg = _no_db_message(db)
    if ctx is not None and ctx.obj and ctx.obj.get("json"):
        click.echo(json.dumps({"error": msg}))
    else:
        click.echo(msg, err=True)
    raise SystemExit(1)


def _get_afs(db: str, create: bool = True) -> Kaos:
    """Open the database. ``create=False`` (read-only commands) refuses to
    create a missing one and says how to make it instead."""
    if not create:
        _require_db(db)
    return Kaos(db_path=db)


def _fail(ctx, msg: str) -> None:
    """One line saying what happened and what to do next, then exit 1."""
    if ctx is not None and ctx.obj and ctx.obj.get("json"):
        click.echo(json.dumps({"error": msg}))
    else:
        click.echo(f"Error: {msg}", err=True)
    raise SystemExit(1)


def _resolve_agent(ctx, afs: Kaos, ref: str) -> str:
    """Agent id from an id, a unique id prefix, or a name — or exit 1."""
    try:
        return afs.resolve_agent(ref)
    except ValueError as e:
        afs.close()
        _fail(ctx, str(e))


def _json_out(ctx, data):
    """Output data as JSON if --json is set, otherwise return False."""
    if ctx.obj.get("json"):
        click.echo(json.dumps(data, indent=2, default=str))
        return True
    return False


def _json_err(ctx, msg: str):
    """Output error as JSON if --json is set, otherwise return False."""
    if ctx.obj.get("json"):
        click.echo(json.dumps({"error": msg}))
        ctx.exit(1)
        return True
    return False


# `kaos --help`: commands by what you are trying to do, not one flat list.
# name -> the short line shown (commands keep their own full help text).
# A command registered elsewhere and not listed here shows up under "More".
HELP_GROUPS: list[tuple[str, dict[str, str]]] = [
    ("Start", {
        "init": "Create a database (kaos.db) in this folder",
        "setup": "Guided setup: pick models, write kaos.yaml",
        "doctor": "Check this machine and database (offline)",
        "up": "Which agents, logins and sandbox you have",
        "demo": "See it work on sample data, no model needed",
        "connect": "Wire KAOS into a tool you already use",
    }),
    ("Agents", {
        "run": "Give an agent a task and run it",
        "parallel": "Run several agents at once",
        "spawn": "Create an empty agent (no model needed)",
        "ls": "List agents and what each used",
        "budget": "See or set an agent's spending ceiling",
        "status": "Details of one agent",
        "logs": "What an agent said and did",
        "kill": "Stop an agent",
        "checkpoint": "Save an agent's state",
        "checkpoints": "List an agent's saved states",
        "restore": "Go back to a saved state",
        "diff": "Compare two saved states",
    }),
    ("Files", {
        "files": "List an agent's files",
        "read": "Print one of an agent's files",
        "write": "Write a file into an agent",
        "cp": "Copy files in or out of an agent",
        "search": "Search inside every agent's files",
        "index": "Build an index.md of an agent's files",
        "query": "Ask the database in SQL (read-only)",
        "export": "Save one agent to its own file",
        "import": "Load agents from an exported file",
    }),
    ("Learning & eval", {
        "memory": "Notes agents share: write, search",
        "skills": "Reusable how-tos agents save and find",
        "lessons": "What KAOS learned in this repository",
        "dream": "Review past runs and learn from them",
        "bench": "Validated learning shared across a team",
        "mh": "Search for a better agent harness",
        "eval": "Pre-registered, falsifiable probes",
        "experiment": "Journal of probe and benchmark runs",
        "ideal-state": "Say what 'done' means, then check it",
        "log": "Shared log agents coordinate through",
        "journal": "Record events from other tools",
    }),
    ("Harness", {
        "chat": "Code with your own agent, journaled",
        "app": "Open the desktop app",
        "consensus": "Several agents, one task, best result",
        "sessions": "Past sessions and the improvement curve",
        "usage": "Tokens and calls: today, by project, by model",
        "studio": "What was learned, and the evidence",
        "connectors": "MCP servers your agent can use",
        "models": "Which models the agent uses, in order",
        "team": "Your team: shared memory, who is changing what",
        "project": "This folder's project: name, folders, team",
        "acp": "Run KAOS as an agent inside your editor",
    }),
    ("Admin", {
        "serve": "Start the MCP server",
        "ui": "Open the web dashboard",
        "dashboard": "Live terminal dashboard",
        "gc": "Free disk space (dry run by default)",
        "obsidian": "Export to an Obsidian vault",
        "plugins": "List installed plugins",
    }),
]


class GroupedHelp(click.Group):
    """A click group whose --help lists commands under named headings."""

    def format_commands(self, ctx, formatter):
        commands = {}
        for name in self.list_commands(ctx):
            cmd = self.get_command(ctx, name)
            if cmd is not None and not cmd.hidden:
                commands[name] = cmd
        if not commands:
            return
        width = max(len(n) for n in commands)
        limit = max(formatter.width - 6 - width, 30)
        shown: set[str] = set()
        for title, entries in HELP_GROUPS:
            rows = [(n, text) for n, text in entries.items() if n in commands]
            shown.update(n for n, _ in rows)
            if rows:
                with formatter.section(title):
                    formatter.write_dl(rows)
        rest = [(n, c.get_short_help_str(limit)) for n, c in commands.items()
                if n not in shown]
        if rest:
            with formatter.section("More"):
                formatter.write_dl(rest)

    def format_epilog(self, ctx, formatter):
        formatter.write_paragraph()
        formatter.write_text(
            "New here? Try:  kaos demo --print   then   kaos init && kaos doctor")
        formatter.write_text("Help for one command:  kaos COMMAND --help")


@click.group(cls=GroupedHelp)
@click.version_option(version=_build_stamp(), prog_name="kaos")
@click.option("--json", "json_output", is_flag=True, default=False,
              help="Output structured JSON (auto-enabled when piped)")
@click.pass_context
def cli(ctx, json_output):
    """KAOS — run AI agents on your machine, with everything on the record.

    Each agent gets its own files, history and checkpoints in one SQLite
    file (kaos.db). Most commands take --db PATH; all support --json.
    """
    ctx.ensure_object(dict)
    ctx.obj["json"] = json_output or not sys.stdout.isatty()


@cli.command()
@click.option("--db", default=DEFAULT_DB, help="Database file path")
def init(db: str):
    """Initialize a new Kaos database."""
    if Path(db).exists():
        console.print(f"[yellow]Database already exists:[/yellow] {db}")
        return

    afs = _get_afs(db)
    afs.close()
    console.print(f"[green]Initialized KAOS database:[/green] {db}")


@cli.command()
@click.option("-o", "--output", default="./kaos.yaml", help="Output config file path")
def setup(output: str):
    """Interactive setup wizard — configure KAOS for your project."""
    from kaos.cli.setup import run_setup
    run_setup(output_path=output)


DOCTOR_EXTRAS = [
    # (extra, modules it needs, what it is for)
    ("router", ["httpx"], "model providers (kaos run)"),
    ("mcp", ["mcp"], "MCP server (kaos serve)"),
    ("ui", ["starlette", "uvicorn", "textual"], "web UI and dashboards"),
    ("agent-sdk", ["claude_agent_sdk"], "Claude Agent SDK provider"),
    ("desktop", ["webview"], "desktop app window (kaos app)"),
]
DOCTOR_MODEL_CLIS = ["claude", "codex", "gemini"]


def _doctor_checks(db: str, config_file: str) -> list[dict]:
    """Offline health checks. Reads only; never creates or migrates anything."""
    import importlib.util
    import shutil

    from kaos.schema import SCHEMA_VERSION

    checks: list[dict] = []

    def add(name, status, detail, fix=None, **extra):
        checks.append({"name": name, "status": status, "detail": detail,
                       "fix": fix, **extra})

    v = sys.version_info
    py = f"{v.major}.{v.minor}.{v.micro}"
    if (v.major, v.minor) >= (3, 11):
        add("python", "ok", py)
    else:
        add("python", "fail", f"{py} is too old", "Install Python 3.11 or newer")
    add("kaos", "ok", f"{_kaos_version} ({Path(__file__).resolve().parents[1]})")

    for extra, modules, purpose in DOCTOR_EXTRAS:
        missing = [m for m in modules if importlib.util.find_spec(m) is None]
        if not missing:
            add(f"extra: {extra}", "ok", f"installed — {purpose}")
        else:
            add(f"extra: {extra}", "warn",
                f"not installed ({', '.join(missing)}) — needed for {purpose}",
                f"pip install 'kaos-harness[{extra}]'")

    if not Path(db).exists():
        add("database", "warn", f"none at {db}",
            "kaos init" if db == DEFAULT_DB else f"kaos init --db {db}")
    else:
        conn = None
        try:
            conn = sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)
            version = conn.execute(
                "SELECT MAX(version) FROM schema_version").fetchone()[0]
            agents = conn.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
            size = Path(db).stat().st_size
            add("database", "ok", f"{db} — {agents} agent(s), {_human_bytes(size)}")
            if version == SCHEMA_VERSION:
                add("schema", "ok", f"v{version} (current)", version=version)
            elif version is not None and version < SCHEMA_VERSION:
                add("schema", "warn",
                    f"v{version}; this KAOS uses v{SCHEMA_VERSION} and will upgrade "
                    "it the next time a command writes to it",
                    "Back up the file first if you want the old version kept",
                    version=version)
            else:
                add("schema", "fail",
                    f"v{version} is newer than this KAOS (v{SCHEMA_VERSION})",
                    "Upgrade: pip install -U kaos-harness", version=version)
            problems = [r[0] for r in conn.execute("PRAGMA integrity_check(10)")]
            if problems == ["ok"]:
                add("integrity", "ok", "SQLite integrity check passed")
            else:
                add("integrity", "fail", "; ".join(problems)[:300],
                    "Restore from a backup, or salvage with: sqlite3 "
                    f"{db} .recover")
        except sqlite3.DatabaseError as e:
            add("database", "fail", f"{db} cannot be read as a KAOS database ({e})",
                "Point --db at a KAOS database, or create one with: kaos init")
        finally:
            if conn is not None:
                conn.close()

    if Path(config_file).exists():
        add("config", "ok", config_file)
    else:
        add("config", "warn", f"no {config_file} (only `kaos run` and `kaos mh` need it)",
            "kaos setup")

    found = {c: shutil.which(c) for c in DOCTOR_MODEL_CLIS}
    have = [c for c, path in found.items() if path]
    if have:
        missing = [c for c in DOCTOR_MODEL_CLIS if c not in have]
        add("model CLIs", "ok",
            "on PATH: " + ", ".join(have)
            + (f" (not found: {', '.join(missing)})" if missing else ""),
            clis=found)
    else:
        add("model CLIs", "warn",
            f"none of {', '.join(DOCTOR_MODEL_CLIS)} is on PATH",
            "Install one (e.g. Claude Code), or configure an API model with: kaos setup",
            clis=found)

    try:
        from kaos.harness.workspace import detect_sandbox
        sandbox = detect_sandbox()
    except Exception:  # noqa: BLE001
        sandbox = "none"
    if sandbox != "none":
        add("sandbox", "ok", f"{sandbox} — agent-run commands can only write "
                             "inside their working directory", sandbox=sandbox)
    else:
        add("sandbox", "warn", "none — commands an agent runs are not confined",
            "macOS has sandbox-exec built in; on Linux install bubblewrap (bwrap)",
            sandbox=sandbox)

    try:
        from kaos.harness import lsp
        servers = lsp.available()
    except Exception:  # noqa: BLE001
        servers = {}
    if servers:
        add("diagnostics", "ok",
            "the KAOS agent sees errors after each edit from: "
            + ", ".join(f"{name} ({language})" for language, name in servers.items()),
            servers=servers)
    else:
        add("diagnostics", "warn",
            "no language server on PATH — the KAOS agent will not see type errors "
            "right after an edit",
            "Optional: put one on PATH (pyright, ruff, typescript-language-server, "
            "gopls, rust-analyzer); KAOS never installs one", servers=servers)
    return checks


@cli.group("doctor", invoke_without_command=True)
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="Config file path")
@click.pass_context
def doctor_group(ctx, db: str, config_file: str):
    """Check this machine and database. Offline: nothing is sent or changed.

    One line per check: ok, warn (works, with a limit) or fail (fix this
    first), each with what to do next. Exits 1 if anything failed.
    `kaos doctor proposer` additionally calls your configured models.
    """
    if ctx.invoked_subcommand is not None:
        return
    checks = _doctor_checks(db, config_file)
    failed = [c for c in checks if c["status"] == "fail"]
    warned = [c for c in checks if c["status"] == "warn"]
    if ctx.obj.get("json"):
        click.echo(json.dumps({"ok": not failed, "failed": len(failed),
                               "warnings": len(warned), "checks": checks},
                              indent=2, default=str))
    else:
        marks = {"ok": "[green]ok  [/green]", "warn": "[yellow]warn[/yellow]",
                 "fail": "[red]fail[/red]"}
        from rich.markup import escape
        for c in checks:
            line = f"{marks[c['status']]}  {c['name']:<16} {escape(str(c['detail']))}"
            if c["fix"] and c["status"] != "ok":
                line += f"  [dim]→ {escape(c['fix'])}[/dim]"
            console.print(line, soft_wrap=True)
        if failed:
            console.print(f"\n[red]{len(failed)} problem(s) to fix[/red]"
                          + (f", {len(warned)} warning(s)" if warned else ""))
        elif warned:
            console.print(f"\n[green]Ready.[/green] {len(warned)} optional item(s) above.")
        else:
            console.print("\n[green]Everything looks good.[/green]")
    if failed:
        raise SystemExit(1)


@doctor_group.command("proposer")
@click.option("--config-file", default=DEFAULT_CONFIG,
              help="Config file path")
@click.option("--wall-timeout", default=30.0, type=float,
              help="Hard wall timeout per provider (seconds)")
@click.option("--idle-timeout", default=10.0, type=float,
              help="Idle (no-new-bytes) timeout per provider (seconds)")
@click.pass_context
def doctor_proposer(ctx, config_file: str, wall_timeout: float,
                    idle_timeout: float):
    """Send a tiny prompt to every configured provider and report
    latency + stream health. Catches the P0 #11 failure mode early.

    Exits non-zero if ANY provider fails to respond within the bounds.
    """
    import asyncio
    import time as _time
    from kaos.router.providers import ProposerStalled

    if not Path(config_file).exists():
        msg = f"Config not found: {config_file}"
        if _json_err(ctx, msg):
            return
        console.print(f"[red]{msg}[/red]")
        ctx.exit(1)
        return

    from kaos.router.gepa import GEPARouter
    router = GEPARouter.from_config(config_file)

    async def _smoke_one(name: str):
        client = router.clients.get(name)
        if client is None:
            return {"model": name, "status": "no-client", "ms": None,
                    "detail": "no LLMProvider/VLLMClient resolved"}
        # Override provider-level timeouts where supported so the smoke
        # check fails fast rather than inheriting the production wall.
        for attr, val in (("timeout", wall_timeout),
                          ("idle_timeout", idle_timeout)):
            if hasattr(client, attr):
                try:
                    setattr(client, attr, val)
                except Exception:
                    pass
        prompt = "Reply with the single word: OK"
        msgs = [{"role": "user", "content": prompt}]
        model_id = router.models[name].model_id or name
        t0 = _time.perf_counter()
        try:
            r = await client.chat(model=model_id, messages=msgs,
                                  temperature=0.0, max_tokens=8)
            ms = (_time.perf_counter() - t0) * 1000
            text = ""
            try:
                text = (r.choices[0].message.content or "").strip()
            except Exception:
                pass
            return {"model": name, "status": "ok", "ms": round(ms, 1),
                    "detail": text[:60]}
        except ProposerStalled as e:
            ms = (_time.perf_counter() - t0) * 1000
            return {"model": name, "status": "stalled",
                    "ms": round(ms, 1), "detail": str(e)}
        except TimeoutError as e:
            ms = (_time.perf_counter() - t0) * 1000
            return {"model": name, "status": "wall-timeout",
                    "ms": round(ms, 1), "detail": str(e)}
        except Exception as e:
            ms = (_time.perf_counter() - t0) * 1000
            return {"model": name, "status": "error",
                    "ms": round(ms, 1), "detail": f"{type(e).__name__}: {e}"}

    async def _smoke_all():
        return await asyncio.gather(*[_smoke_one(n) for n in router.models])

    rows = asyncio.run(_smoke_all())
    bad = [r for r in rows if r["status"] != "ok"]

    if _json_out(ctx, {"results": rows,
                       "failed": [r["model"] for r in bad]}):
        return

    console.print(f"[bold]Proposer smoke — {len(rows)} provider(s)[/bold] "
                  f"(wall={wall_timeout}s, idle={idle_timeout}s)")
    for r in rows:
        c = {"ok": "green", "stalled": "yellow",
             "wall-timeout": "red", "error": "red",
             "no-client": "yellow"}.get(r["status"], "white")
        ms = f"{r['ms']:.1f} ms" if r["ms"] is not None else "—"
        console.print(f"  [{c}]{r['status']:13}[/{c}] {r['model']:24} "
                      f"{ms:>10}   [dim]{r['detail']}[/dim]")
    if bad:
        ctx.exit(1)


@cli.group("eval")
def eval_group():
    """Falsifiable-eval primitive (kaos.eval.harness)."""


@eval_group.command("verify-numerics")
@click.argument("artifact", type=click.Path(exists=True))
@click.option("--db", default=DEFAULT_DB, help="kaos.db path (measurement corpus)")
@click.option("--results", multiple=True,
              help="results.json path(s) to add to the corpus (repeatable)")
@click.pass_context
def eval_verify_numerics(ctx, artifact: str, db: str, results: tuple[str, ...]):
    """Trace every measurement-shaped number in ARTIFACT to a recorded measurement.

    Numbers that resolve to the experiments journal or a given results.json are
    'verified'; measurement-shaped numbers with no trace are 'unverifiable' and
    listed. Semver, dates, years, file:line refs, URLs, hashes and #-ordinals are
    allowlisted. Exits non-zero if any number is unverifiable (CI-gate friendly).
    """
    from kaos.eval.verify_numerics import verify_text

    text = Path(artifact).read_text(encoding="utf-8")
    report = verify_text(text, db_path=db, results_paths=list(results))

    if _json_out(ctx, report.to_dict()):
        ctx.exit(0 if report.ok else 1)
        return

    console.print(
        f"[bold]{artifact}[/bold] — {len(report.verified)} verified, "
        f"[{'green' if report.ok else 'red'}]{len(report.unverifiable)} unverifiable[/] "
        f"(corpus: {report.corpus_size} recorded numbers)"
    )
    for c in report.unverifiable:
        console.print(f"  [red]✗[/red] {c.raw}  [dim]…{c.context}…[/dim]")
    if not report.ok:
        ctx.exit(1)


@eval_group.group("probe")
def eval_probe_group():
    """Run / verify / falsify a Probe subclass."""


def _load_probe_class(spec: str):
    """spec = ``pkg.module:ClassName``."""
    import importlib
    if ":" not in spec:
        raise click.UsageError(
            f"--probe must be 'pkg.module:ClassName', got {spec!r}"
        )
    mod_name, cls_name = spec.split(":", 1)
    from kaos.plugins import ensure_probe_paths
    ensure_probe_paths()
    mod = importlib.import_module(mod_name)
    try:
        return getattr(mod, cls_name)
    except AttributeError as e:
        raise click.UsageError(
            f"module {mod_name!r} has no attribute {cls_name!r}"
        ) from e


@eval_probe_group.command("run")
@click.option("--probe", "probe_spec", required=True,
              help="Probe class as 'pkg.module:ClassName'")
@click.option("--out-dir", required=True,
              help="Directory to write results.json + per-arm artefacts")
@click.pass_context
def eval_probe_run(ctx, probe_spec: str, out_dir: str):
    """Execute the probe end-to-end. Writes results.json with the
    binding verdict. Exits non-zero on REJECT/VOID."""
    cls = _load_probe_class(probe_spec)
    probe = cls()
    result = probe.run(out_dir=out_dir)
    verdict = result.get("verdict", "?")

    if _json_out(ctx, {"probe": probe_spec, "out_dir": out_dir,
                       "verdict": verdict,
                       "judge_kappa": result.get("judge_kappa"),
                       "gates": result.get("gates", [])}):
        if not verdict.startswith("ACCEPT"):
            ctx.exit(1)
        return

    console.print(f"[bold]Probe[/bold]: {probe_spec}")
    console.print(f"[bold]Verdict[/bold]: {verdict}")
    if not verdict.startswith("ACCEPT"):
        ctx.exit(1)


@eval_probe_group.command("verify")
@click.option("--probe", "probe_spec", required=True,
              help="Probe class as 'pkg.module:ClassName'")
@click.option("--results", "results_path", required=True,
              help="Path to results.json produced by 'probe run'")
@click.pass_context
def eval_probe_verify(ctx, probe_spec: str, results_path: str):
    """Re-compute the verdict from a saved results.json. Confirms
    the on-disk verdict matches the gate code at HEAD."""
    cls = _load_probe_class(probe_spec)
    probe = cls()
    verdict = probe.verify(results_path)

    if _json_out(ctx, {"probe": probe_spec, "results": results_path,
                       "verdict": verdict}):
        if not verdict.startswith("ACCEPT"):
            ctx.exit(1)
        return

    console.print(f"[bold]Verify[/bold]: {results_path}")
    console.print(f"[bold]Verdict[/bold]: {verdict}")
    if not verdict.startswith("ACCEPT"):
        ctx.exit(1)


@eval_probe_group.command("falsify")
@click.option("--probe", "probe_spec", required=True,
              help="Probe class as 'pkg.module:ClassName'")
@click.pass_context
def eval_probe_falsify(ctx, probe_spec: str):
    """Gate-first self-test: substitute the feature arm by a baseline
    and prove a kill-gate fires. A harness that cannot lose is
    INADMISSIBLE; exits non-zero in that case."""
    cls = _load_probe_class(probe_spec)
    probe = cls()
    outcomes, verdict = probe.falsify()
    admissible = verdict.startswith("REJECT")

    if _json_out(ctx, {"probe": probe_spec, "verdict": verdict,
                       "admissible": admissible,
                       "outcomes": [
                           {"gate": o.gate, "name": o.name,
                            "passed": o.passed, "kill": o.kill,
                            "detail": o.detail}
                           for o in outcomes
                       ]}):
        if not admissible:
            ctx.exit(1)
        return

    console.print(f"[bold]Falsify[/bold]: {probe_spec}")
    for o in outcomes:
        flag = "PASS" if o.passed else ("FAIL-KILL" if o.kill else "FAIL")
        c = "green" if o.passed else ("red" if o.kill else "yellow")
        console.print(f"  [{c}][{flag:9}][/{c}] {o.gate}  {o.name}")
        if o.detail:
            console.print(f"             [dim]{o.detail}[/dim]")
    console.print(f"[bold]Verdict[/bold]: {verdict}")
    if not admissible:
        console.print("[red]BROKEN HARNESS — feature cannot lose. "
                      "Inadmissible per gate-first invariant.[/red]")
        ctx.exit(1)
    else:
        console.print("[green]Harness is ADMISSIBLE.[/green]")


@cli.group("experiment")
def experiment_group():
    """Append-only journal of probe / mh_search / benchmark runs."""


@experiment_group.command("log")
@click.option("--name", required=True, help="Free label (e.g. probe name)")
@click.option("--family", default=None,
              help="probe | mh_search | benchmark | ...")
@click.option("--verdict", default=None,
              help="ACCEPT | REJECT: ... | VOID: ...")
@click.option("--judge-kappa", default=None, type=float)
@click.option("--lock-sha256", default=None)
@click.option("--git-sha", default=None,
              help="HEAD sha; empty string suppresses auto-fill")
@click.option("--arms-json", default=None,
              help="Path to JSON file with per-arm aggregates")
@click.option("--gates-json", default=None,
              help="Path to JSON file with list of gate outcomes")
@click.option("--metadata-json", default=None,
              help="Path to JSON file with caller-defined metadata")
@click.option("--results-path", default=None,
              help="On-disk results.json (recorded as a pointer)")
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.pass_context
def experiment_log(ctx, name: str, family: str | None,
                   verdict: str | None, judge_kappa: float | None,
                   lock_sha256: str | None, git_sha: str | None,
                   arms_json: str | None, gates_json: str | None,
                   metadata_json: str | None, results_path: str | None,
                   db: str):
    """Insert one experiment row. Echoes the new exp_id."""
    from kaos.experiments import ExperimentStore

    def _load_json(path: str | None, default):
        if not path:
            return default
        return json.loads(Path(path).read_text())

    with ExperimentStore(db) as store:
        exp_id = store.log_run(
            name=name, family=family, verdict=verdict,
            judge_kappa=judge_kappa, lock_sha256=lock_sha256,
            git_sha=git_sha,
            arms=_load_json(arms_json, {}),
            gates=_load_json(gates_json, []),
            metadata=_load_json(metadata_json, {}),
            results_path=results_path,
        )

    if _json_out(ctx, {"exp_id": exp_id, "name": name}):
        return
    console.print(f"[green]exp_id={exp_id}[/green]  {name}")


@experiment_group.command("list")
@click.option("--name", default=None)
@click.option("--family", default=None)
@click.option("--verdict-prefix", default=None,
              help="Filter to verdicts starting with this prefix "
                   "(e.g. REJECT)")
@click.option("--limit", default=50, type=int)
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.pass_context
def experiment_list(ctx, name: str | None, family: str | None,
                    verdict_prefix: str | None, limit: int, db: str):
    """List recent experiments, newest first."""
    from kaos.experiments import ExperimentStore

    _require_db(db)

    with ExperimentStore(db) as store:
        rows = store.list(name=name, family=family,
                          verdict_prefix=verdict_prefix, limit=limit)

    if _json_out(ctx, {"experiments": [
        {"exp_id": r.exp_id, "name": r.name, "family": r.family,
         "git_sha": r.git_sha, "lock_sha256": r.lock_sha256,
         "started_at": r.started_at, "verdict": r.verdict,
         "judge_kappa": r.judge_kappa}
        for r in rows
    ]}):
        return

    console.print(f"[bold]{len(rows)} experiment(s)[/bold]")
    for r in rows:
        v = r.verdict or "—"
        vc = ("green" if v.startswith("ACCEPT")
              else "red" if v.startswith("REJECT")
              else "yellow" if v.startswith("VOID")
              else "white")
        sha = (r.git_sha or "—")[:8]
        console.print(
            f"  [{vc}]#{r.exp_id:<5}[/{vc}] {r.started_at}  "
            f"{r.name:30}  [{vc}]{v[:40]}[/{vc}]  {sha}"
        )


@experiment_group.command("show")
@click.argument("exp_id", type=int)
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.pass_context
def experiment_show(ctx, exp_id: int, db: str):
    """Dump one experiment row."""
    from dataclasses import asdict

    from kaos.experiments import ExperimentStore

    _require_db(db)

    with ExperimentStore(db) as store:
        exp = store.get(exp_id)
    if exp is None:
        if _json_err(ctx, f"no experiment #{exp_id}"):
            return
        console.print(f"[red]no experiment #{exp_id}[/red]")
        ctx.exit(1)
        return

    if _json_out(ctx, asdict(exp)):
        return
    console.print(json.dumps(asdict(exp), indent=2))


@experiment_group.command("compare")
@click.argument("a_id", type=int)
@click.argument("b_id", type=int)
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.pass_context
def experiment_compare(ctx, a_id: int, b_id: int, db: str):
    """Diff two experiment rows by field. Useful for 'what changed
    since the last run?'."""
    from kaos.experiments import ExperimentStore

    _require_db(db)

    with ExperimentStore(db) as store:
        try:
            diff = store.compare(a_id, b_id)
        except ValueError as e:
            if _json_err(ctx, str(e)):
                return
            console.print(f"[red]{e}[/red]")
            ctx.exit(1)
            return

    if _json_out(ctx, diff):
        return
    console.print(f"[bold]compare #{a_id} vs #{b_id}[/bold]")
    if not diff["changes"]:
        console.print("[green]no changes[/green]")
        return
    for k, (va, vb) in diff["changes"].items():
        console.print(f"  [yellow]{k}[/yellow]: {va!r}  ->  {vb!r}")


@cli.command()
@click.argument("task")
@click.option("--name", "-n", required=True, help="Agent name")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="Config file path")
@click.option("--model", "-m", help="Force a specific model")
@click.option("--checkpoint-interval", default=10, help="Auto-checkpoint every N iterations")
@click.option("--ask/--no-ask", default=False,
              help="Run the intake step first: analyze the task and ask any clarifying "
                   "questions the builder genuinely needs before starting (0 or more — dynamic, "
                   "no fixed count).")
@click.option("--answers", type=click.Path(exists=True, dir_okay=False),
              help="Path to a JSON file with pre-filled answers (for non-interactive --ask).")
@click.option("--intake-only", is_flag=True, default=False,
              help="Run only the intake step and print the questions as JSON. Does not spawn "
                   "an agent. Useful for scripting or previewing.")
@click.option("--budget", default=None,
              help="Ceiling for this agent and the agents it starts: 2m or 500k (tokens), "
                   "$5, '40 calls'. The run stops before the next model call at 100%.")
def run(task: str, name: str, db: str, config_file: str, model: str,
        checkpoint_interval: int, ask: bool, answers: str, intake_only: bool,
        budget: str | None = None):
    """Spawn and run an agent with a task."""
    from kaos.router.gepa import GEPARouter
    from kaos.ccr.runner import ClaudeCodeRunner

    ceiling = _parse_budget(budget)

    afs = _get_afs(db)

    if not Path(config_file).exists():
        console.print(f"[red]Config file not found:[/red] {config_file}")
        console.print("Run: cp kaos.yaml.example kaos.yaml")
        return

    router = GEPARouter.from_config(config_file)

    # ── Intake step (dynamic clarifying questions) ──────────────────
    if ask or intake_only:
        from kaos.intake import analyze, ask_interactively, enrich_task

        try:
            questions = asyncio.run(analyze(task, router, force_model=model))
        except Exception as e:
            console.print(f"[red]Intake step failed:[/red] {e}")
            afs.close()
            return

        if intake_only:
            click.echo(json.dumps([q.to_dict() for q in questions], indent=2))
            afs.close()
            return

        if not questions:
            console.print("[green]\u2714 intake-agent:[/green] task is fully specified. "
                          "No questions — proceeding.")
        else:
            if answers:
                with open(answers) as f:
                    answer_map = json.load(f)
            else:
                answer_map = ask_interactively(questions)
            task = enrich_task(task, answer_map)

    ccr = ClaudeCodeRunner(
        afs, router, checkpoint_interval=checkpoint_interval
    )

    agent_config = {}
    if model:
        agent_config["force_model"] = model
    if ceiling:
        agent_config["budget"] = ceiling

    agent_id = afs.spawn(name=name, config=agent_config)
    console.print(f"[cyan]Spawned agent:[/cyan] {agent_id} ({name})")

    exit_code = 0
    try:
        result = asyncio.run(ccr.run_agent(agent_id, task))
        status = {a["agent_id"]: a["status"] for a in afs.list_agents()}.get(agent_id)
        if status in ("failed", "killed"):
            # The runner returns a string even on max-iterations/timeout
            # failure paths — the agent's STATUS is the truth, and the exit
            # code must tell it (fleet launchers trust exit codes).
            console.print(f"\n[red]Agent {status}:[/red]\n{result}")
            exit_code = 1
        else:
            console.print(f"\n[green]Result:[/green]\n{result}")
    except Exception as e:
        console.print(f"\n[red]Agent failed:[/red] {e}")
        exit_code = 1
    finally:
        afs.close()
    if exit_code:
        raise SystemExit(exit_code)


@cli.command()
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="Config file path")
@click.option(
    "--task", "-t", multiple=True, nargs=2, metavar="NAME PROMPT",
    help="Task as --task NAME PROMPT (can specify multiple)"
)
def parallel(db: str, config_file: str, task: tuple):
    """Run multiple agents in parallel."""
    from kaos.router.gepa import GEPARouter
    from kaos.ccr.runner import ClaudeCodeRunner

    if not task:
        console.print("[red]No tasks specified. Use --task NAME PROMPT[/red]")
        return

    afs = _get_afs(db)
    router = GEPARouter.from_config(config_file)
    ccr = ClaudeCodeRunner(afs, router)

    tasks = [{"name": t[0], "prompt": t[1]} for t in task]

    console.print(f"[cyan]Running {len(tasks)} agents in parallel...[/cyan]")
    outcomes = asyncio.run(ccr.run_parallel_detailed(tasks))

    failed = [o for o in outcomes if not o["ok"]]
    for o in outcomes:
        mark = "[green]ok[/green]" if o["ok"] else f"[red]{o['status']}[/red]"
        console.print(f"\n[bold]Agent {o['name']}[/bold] ({mark}):")
        console.print(str(o["result"])[:500])
    afs.close()
    if failed:
        console.print(f"\n[red]{len(failed)}/{len(outcomes)} agent(s) failed[/red]")
        raise SystemExit(1)


@cli.command("ls")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--status", "-s", help="Filter by status")
@click.pass_context
def list_agents(ctx, db: str, status: str):
    """List all agents."""
    afs = _get_afs(db, create=False)
    agents = afs.list_agents(status_filter=status)
    try:
        # tokens and model calls per agent, with the agents it started rolled up
        from kaos.harness import budget as _budget
        used = _budget.usage_by_agent(afs)
        ceilings = dict(afs.conn.execute(
            "SELECT agent_id, json_extract(config, '$.budget') FROM agents "
            "WHERE json_extract(config, '$.budget') IS NOT NULL").fetchall())
        for agent in agents:
            agent["usage"] = used.get(agent["agent_id"])
            if ceilings.get(agent["agent_id"]):
                agent["budget"] = _budget.stored(afs, agent["agent_id"])[1]
    except Exception:  # noqa: BLE001 — the listing never depends on it
        pass

    if _json_out(ctx, agents):
        afs.close()
        return

    if not agents:
        console.print("[dim]No agents found[/dim]")
        return

    table = Table(title="Agents")
    table.add_column("ID", style="cyan", max_width=14)
    table.add_column("Name", style="bold")
    table.add_column("Status")
    table.add_column("Created")
    table.add_column("Used")

    for agent in agents:
        status_text = Text(agent["status"])
        if agent["status"] == "running":
            status_text.stylize("bold green")
        elif agent["status"] == "completed":
            status_text.stylize("green")
        elif agent["status"] in ("failed", "killed"):
            status_text.stylize("red")

        table.add_row(
            agent["agent_id"][:12] + "...",
            agent["name"],
            status_text,
            agent["created_at"][:19] if agent["created_at"] else "",
            _used_text(agent.get("usage"), agent.get("budget")),
        )

    console.print(table)
    afs.close()


@cli.command()
@click.argument("sql")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def query(ctx, sql: str, db: str):
    """Run a read-only SQL query against the agent database."""
    afs = _get_afs(db, create=False)
    try:
        results = afs.query(sql)
        if _json_out(ctx, results):
            return
        if results:
            table = Table()
            for col in results[0].keys():
                table.add_column(col)
            for row in results:
                table.add_row(*[str(v)[:80] for v in row.values()])
            console.print(table)
        else:
            console.print("[dim]No results[/dim]")
    except PermissionError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    except Exception as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]Query error: {e}[/red]")
    finally:
        afs.close()


@cli.command()
@click.argument("agent_id")
@click.option("--label", "-l", help="Optional checkpoint label")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def checkpoint(ctx, agent_id: str, label: str, db: str):
    """Create a checkpoint for an agent."""
    afs = _get_afs(db, create=False)
    try:
        cp_id = afs.checkpoint(agent_id, label=label)
        if _json_out(ctx, {"checkpoint_id": cp_id, "agent_id": agent_id, "label": label}):
            return
        console.print(f"[green]Checkpoint created:[/green] {cp_id}")
        if label:
            console.print(f"  Label: {label}")
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@cli.command()
@click.argument("agent_id")
@click.option("--checkpoint", "checkpoint_id", required=True, help="Checkpoint ID to restore")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
def restore(agent_id: str, checkpoint_id: str, db: str):
    """Restore an agent to a previous checkpoint."""
    afs = _get_afs(db, create=False)
    try:
        afs.restore(agent_id, checkpoint_id)
        console.print(f"[green]Agent {agent_id} restored to checkpoint {checkpoint_id}[/green]")
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@cli.command()
@click.argument("agent_id")
@click.option("--from", "from_cp", required=True, help="Source checkpoint ID")
@click.option("--to", "to_cp", required=True, help="Target checkpoint ID")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
def diff(agent_id: str, from_cp: str, to_cp: str, db: str):
    """Compare two checkpoints of an agent."""
    from kaos.cli.diff import render_diff

    afs = _get_afs(db, create=False)
    try:
        result = afs.diff_checkpoints(agent_id, from_cp, to_cp)
        render_diff(result, console)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@cli.command()
@click.argument("agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def checkpoints(ctx, agent_id: str, db: str):
    """List all checkpoints for an agent."""
    afs = _get_afs(db, create=False)
    cps = afs.list_checkpoints(agent_id)

    if _json_out(ctx, cps):
        afs.close()
        return

    if not cps:
        console.print("[dim]No checkpoints found[/dim]")
        return

    table = Table(title=f"Checkpoints for {agent_id[:12]}...")
    table.add_column("ID", style="cyan", max_width=14)
    table.add_column("Label")
    table.add_column("Created")
    table.add_column("Event ID", justify="right")

    for cp in cps:
        table.add_row(
            cp["checkpoint_id"][:12] + "...",
            cp.get("label") or "-",
            cp["created_at"][:19],
            str(cp.get("event_id") or "-"),
        )

    console.print(table)
    afs.close()


@cli.command("export")
@click.argument("agent")
@click.option("-o", "--output", required=True, help="Output file path")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--force", is_flag=True, default=False,
              help="Overwrite the output file if it exists")
@click.pass_context
def export_agent(ctx, agent: str, output: str, db: str, force: bool):
    """Export one agent (id or name) to a standalone database file.

    The file holds only that agent: its files, state, tool calls, events and
    checkpoints. It appears at the output path only once it is complete.
    """
    from kaos.transfer import TransferError, export_agents

    afs = _get_afs(db, create=False)
    agent_id = _resolve_agent(ctx, afs, agent)
    afs.close()
    try:
        report = export_agents(db, [agent_id], output, overwrite=force)
    except TransferError as e:
        _fail(ctx, f"Export failed, nothing was written: {e}")
    if _json_out(ctx, report):
        return
    rows = report["rows"]
    console.print(
        f"[green]Exported {agent_id[:12]}… to {output}[/green] "
        f"({rows['files']} file rows, {rows['events']} events, "
        f"{rows['checkpoints']} checkpoints, {report['bytes']:,} bytes)")
    console.print(f"[dim]Load it elsewhere with: kaos import {output}[/dim]")


@cli.command("import")
@click.argument("file_path")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--merge/--replace", default=True,
              help="--merge (default) skips agents already here; "
                   "--replace overwrites them with the imported copy")
@click.pass_context
def import_agent(ctx, file_path: str, db: str, merge: bool):
    """Import every agent from a KAOS database file (see: kaos export).

    All-or-nothing: either every file, event and checkpoint arrives, or the
    database is left as it was and the error says what was missing.
    """
    from kaos.transfer import TransferError, copy_agents, open_readonly

    if not Path(file_path).exists():
        _fail(ctx, f"File not found: {file_path}")
    if Path(file_path).resolve() == Path(db).resolve():
        _fail(ctx, "That file is the database you are importing into")
    try:
        source = open_readonly(file_path)
    except TransferError as e:
        _fail(ctx, str(e))
    afs = _get_afs(db)
    try:
        report = copy_agents(source, afs.conn, replace=not merge)
    except (TransferError, sqlite3.Error) as e:
        source.close()
        afs.close()
        _fail(ctx, f"Import failed, nothing was changed: {e}")
    source.close()
    afs.close()

    if _json_out(ctx, report):
        return
    for a in report["imported"]:
        console.print(f"[cyan]Imported agent:[/cyan] {a['agent_id'][:12]}… ({a['name']})")
    for a in report["skipped"]:
        console.print(f"[yellow]Skipped (already here):[/yellow] "
                      f"{a['agent_id'][:12]}… ({a['name']}) — use --replace to overwrite")
    rows = report["rows"]
    console.print(
        f"[green]Import complete — {len(report['imported'])} agent(s), "
        f"{rows['files']} file rows, {rows['events']} events, "
        f"{rows['checkpoints']} checkpoints[/green]")


@cli.command()
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--port", default=3100, help="MCP server port")
@click.option("--host", default="127.0.0.1", help="MCP server host")
@click.option("--transport", default="stdio", type=click.Choice(["stdio", "sse"]), help="Transport")
@click.option("--config-file", default=DEFAULT_CONFIG, help="Config file path")
@click.option("--agent-scope", default=None, envvar="KAOS_MCP_AGENT_SCOPE",
              help="Limit the server to one agent (id or name) and the agents it "
                   "spawns. Default: every agent in the database.")
def serve(db: str, port: int, host: str, transport: str, config_file: str,
          agent_scope: str | None):
    """Start the Kaos MCP server."""
    from kaos.mcp.server import init_server
    from kaos.router.gepa import GEPARouter
    from kaos.ccr.runner import ClaudeCodeRunner

    afs = _get_afs(db)

    # Try config file first, then fall back to claude_code provider (no API key needed)
    _cfg_paths = [config_file, os.environ.get("KAOS_CONFIG", ""), "./kaos.yaml"]
    _loaded = False
    for _cfg in _cfg_paths:
        if _cfg and Path(_cfg).exists():
            router = GEPARouter.from_config(_cfg)
            _loaded = True
            break

    if not _loaded:
        # Default: use claude_code provider (Claude Code subscription, no API key)
        from kaos.router.gepa import ModelConfig
        from kaos.router.providers import ClaudeCodeProvider
        _provider = ClaudeCodeProvider(model_id="claude-sonnet-4-6")
        from kaos.router.gepa import GEPARouter as _GR
        router = _GR(
            models={"claude-sonnet": ModelConfig(
                name="claude-sonnet",
                provider="claude_code",
                model_id="claude-sonnet-4-6",
                use_for=["trivial", "moderate", "complex", "critical"],
            )},
        )
        # Inject the provider directly since GEPARouter.__init__ creates it from config
        router.clients["claude-sonnet"] = _provider

    ccr = ClaudeCodeRunner(afs, router)
    try:
        mcp_server = init_server(afs, ccr, agent_scope=agent_scope)
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        raise SystemExit(1)

    if transport == "stdio":
        # The MCP protocol uses stdout for JSON-RPC responses.
        # But stray print() calls and library logging also go to stdout,
        # corrupting the protocol. Fix: redirect sys.stdout to stderr
        # for all Python code, but pass the ORIGINAL stdout to
        # stdio_server so MCP responses go to the right place.
        _original_stdout = sys.stdout
        sys.stdout = sys.stderr
        logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
        asyncio.run(_run_stdio(mcp_server, _original_stdout))
    else:
        console.print(f"[cyan]Listening on {host}:{port}[/cyan]")
        asyncio.run(_run_sse(mcp_server, host, port))


async def _run_stdio(mcp_server, original_stdout=None):
    from mcp.server.stdio import stdio_server
    # If we redirected sys.stdout, temporarily restore it so
    # stdio_server() binds to the real stdout file descriptor.
    if original_stdout:
        saved = sys.stdout
        sys.stdout = original_stdout
    async with stdio_server() as (read, write):
        if original_stdout:
            sys.stdout = saved  # re-redirect after binding
        await mcp_server.run(read, write, mcp_server.create_initialization_options())


async def _run_sse(mcp_server, host: str, port: int):
    from mcp.server.sse import SseServerTransport
    from starlette.applications import Starlette
    from starlette.routing import Route
    import uvicorn

    sse = SseServerTransport("/messages")

    async def handle_sse(request):
        async with sse.connect_sse(request.scope, request.receive, request._send) as streams:
            await mcp_server.run(
                streams[0], streams[1], mcp_server.create_initialization_options()
            )

    app = Starlette(routes=[
        Route("/sse", endpoint=handle_sse),
        Route("/messages", endpoint=sse.handle_post_message, methods=["POST"]),
    ])

    config = uvicorn.Config(app, host=host, port=port)
    server = uvicorn.Server(config)
    await server.serve()


@cli.command()
@click.option("--db", default=DEFAULT_DB, help="Database file path")
def dashboard(db: str):
    """Launch the TUI dashboard for real-time agent monitoring."""
    from kaos.cli.dashboard import KaosDashboard

    afs = _get_afs(db, create=False)
    app = KaosDashboard(afs)
    app.run()
    afs.close()


@cli.command()
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--port", default=8765, help="UI server port")
@click.option("--host", default="127.0.0.1", help="UI server host")
@click.option("--no-browser", is_flag=True, default=False, help="Don't open browser automatically")
@click.option("--allow-db", "allow_db", multiple=True,
              help="Another database this UI may show (repeatable). "
                   "By default it serves only --db.")
@click.option("--allow-remote", is_flag=True, default=False,
              help="Listen on a non-loopback --host. The UI has no login: "
                   "anyone who can reach it can read these databases.")
@click.pass_context
def ui(ctx, db: str, port: int, host: str, no_browser: bool, allow_db: tuple,
       allow_remote: bool):
    """Launch the web UI dashboard (agent graph, events, tool calls)."""
    import threading
    import time as _time
    from kaos.ui.server import LOOPBACK_HOSTS
    from kaos.ui.server import run as _run_ui

    _require_db(db)
    if host not in LOOPBACK_HOSTS and not allow_remote:
        _fail(ctx, f"The KAOS UI has no login, so it only listens on this machine "
                   f"(127.0.0.1), not {host}. To expose it anyway add: --allow-remote")
    db_abs = str(Path(db).resolve())

    if not no_browser:
        def _open():
            _time.sleep(1.2)
            import webbrowser
            webbrowser.open(f"http://{host}:{port}/?db={db_abs}")
        threading.Thread(target=_open, daemon=True).start()

    console.print(f"[bold cyan]KAOS UI[/bold cyan]  →  [link=http://{host}:{port}/?db={db_abs}]http://{host}:{port}/[/link]")
    console.print(f"[dim]Project: {db_abs}[/dim]")
    console.print("[dim]Ctrl+C to stop[/dim]")
    try:
        _run_ui(host=host, port=port, db=db_abs, extra_dbs=list(allow_db),
                allow_remote=allow_remote)
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped.[/dim]")


@cli.command()
@click.option("--port", default=8765, help="UI server port")
@click.option("--host", default="127.0.0.1", help="UI server host")
@click.option("--no-browser", is_flag=True, default=False, help="Don't open browser automatically")
@click.option("--print", "print_only", is_flag=True, default=False,
              help="Terminal-only aha: seed a temporary db, run a real search, print one "
                   "screen with measured numbers, exit. No browser, nothing written here.")
def demo(port: int, host: str, no_browser: bool, print_only: bool):
    """Seed a demo database and open the live dashboard.

    Creates demo.db with realistic agent data (code review swarm, parallel
    refactors, failed migrations) so you can explore the UI without running
    real agents. With --print, prints a one-screen terminal demo instead.
    """
    if print_only:
        from kaos.demo_print import run_print
        run_print(out=lambda s: click.echo(s))
        return
    import random
    import threading
    import time as _time
    from kaos.ui.server import run as _run_ui

    demo_db = str(Path("./demo.db").resolve())

    # ── Seed demo data ────────────────────────────────────────────────────
    console.print("[bold cyan]KAOS Demo[/bold cyan]  Seeding demo.db…")

    if Path(demo_db).exists():
        try:
            Path(demo_db).unlink()
        except PermissionError:
            # File locked (old server still running) — use a timestamped name
            import time as _ts
            demo_db = str(Path(f"./demo_{int(_ts.time())}.db").resolve())

    db_obj = Kaos(db_path=demo_db)

    waves = [
        {
            "goal": "Code review swarm: security + perf + style analysis of payments module",
            "agents": [
                ("security-reviewer", "completed", 4, 18,
                 "Scan payments module for SQL injection, auth bypass, and hardcoded secrets"),
                ("perf-reviewer", "completed", 3, 12,
                 "Profile payments module for N+1 queries, missing indexes, and slow loops"),
                ("style-reviewer", "completed", 3, 10,
                 "Enforce PEP 8, naming conventions, and docstring coverage"),
                ("test-writer", "completed", 5, 22,
                 "Write pytest unit tests for all payment endpoints"),
                ("doc-writer", "completed", 4, 8,
                 "Generate API reference docs from code and write usage examples"),
            ],
        },
        {
            "goal": "Parallel refactor: auth module + legacy parser + API redesign",
            "agents": [
                ("auth-refactor", "completed", 6, 28,
                 "Refactor auth.py to use JWT tokens, remove session-based auth"),
                ("legacy-parser", "failed", 2, 9,
                 "Parse legacy CSV format and migrate to Parquet — fails on encoding edge cases"),
                ("api-redesign", "running", 4, 20,
                 "Redesign REST API to follow OpenAPI 3.1 spec with versioned endpoints"),
                ("migration-agent", "running", 3, 15,
                 "Run database migration: add user_preferences table, backfill defaults"),
            ],
        },
        {
            "goal": "Post-deploy triage: investigate prod anomaly in checkout flow",
            "agents": [
                ("log-analyst", "completed", 2, 6,
                 "Parse production logs from last 2 hours, find spike in 500 errors"),
                ("runaway-agent", "killed", 1, 5,
                 "Attempt auto-rollback — terminated after exceeding 30-minute budget"),
                ("data-pipeline", "paused", 3, 11,
                 "Backfill missing orders from cache into PostgreSQL — paused awaiting approval"),
            ],
        },
    ]

    tool_names = ["fs_read", "fs_write", "fs_ls", "shell_exec", "state_set", "state_get", "fs_mkdir"]
    total_agents = 0

    for wave in waves:
        for name, target_status, num_files, num_calls, task in wave["agents"]:
            aid = db_obj.spawn(name)
            db_obj.set_state(aid, "task", task)

            db_obj.write(aid, "/src/main.py",
                         f"# {name}\n\ndef main():\n    pass\n".encode())
            db_obj.write(aid, "/README.md", f"# {name}\n\n{task}\n".encode())
            if "reviewer" in name:
                db_obj.write(aid, "/review.md",
                             f"# Review by {name}\n\n## Findings\n- Issue 1: SQL injection risk\n".encode())
            if "test" in name:
                db_obj.write(aid, "/tests/test_main.py",
                             b"import pytest\n\ndef test_basic():\n    assert True\n")
            for i in range(max(0, num_files - 2)):
                db_obj.write(aid, f"/src/module_{i}.py", f"# module {i}\n".encode())

            db_obj.set_state(aid, "progress",
                             100 if target_status == "completed" else random.randint(15, 70))
            db_obj.set_state(aid, "iteration", random.randint(5, 50))

            for i in range(num_calls):
                tool = random.choice(tool_names)
                call_id = db_obj.log_tool_call(aid, tool, {"path": f"/src/file_{i}.py"})
                db_obj.start_tool_call(call_id)
                if target_status == "failed" and i >= num_calls - 2:
                    db_obj.complete_tool_call(
                        call_id, {"error": "ConnectionError"},
                        status="error", error_message="ConnectionError",
                        token_count=random.randint(50, 300),
                    )
                else:
                    db_obj.complete_tool_call(
                        call_id, {"result": "ok"},
                        status="success", token_count=random.randint(400, 4500),
                    )

            db_obj.checkpoint(aid, label=f"{name}-initial")
            if target_status == "completed":
                db_obj.checkpoint(aid, label=f"{name}-final")
                db_obj.complete(aid)
            elif target_status == "running":
                db_obj.set_status(aid, "running", pid=12345)
                db_obj.heartbeat(aid)
            elif target_status == "failed":
                db_obj.fail(aid, error="ConnectionError: endpoint unreachable")
            elif target_status == "killed":
                db_obj.kill(aid)
            elif target_status == "paused":
                db_obj.set_status(aid, "running", pid=12345)
                db_obj.pause(aid)

            total_agents += 1

    db_obj.close()
    console.print(f"[green]✓[/green] Seeded {total_agents} agents across {len(waves)} execution waves")

    # ── Open UI ───────────────────────────────────────────────────────────
    if not no_browser:
        def _open():
            _time.sleep(1.2)
            import webbrowser
            webbrowser.open(f"http://{host}:{port}/?db={demo_db}")
        threading.Thread(target=_open, daemon=True).start()

    console.print(f"[bold cyan]Dashboard[/bold cyan]  →  [link=http://{host}:{port}/]http://{host}:{port}/[/link]")
    console.print("[dim]Ctrl+C to stop[/dim]\n")
    try:
        _run_ui(host=host, port=port, db=demo_db)
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        raise SystemExit(1)
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped.[/dim]")


@cli.command()
@click.argument("agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def kill(ctx, agent_id: str, db: str):
    """Kill a running agent."""
    afs = _get_afs(db, create=False)
    try:
        afs.kill(agent_id)
        if _json_out(ctx, {"agent_id": agent_id, "status": "killed"}):
            return
        console.print(f"[red]Agent {agent_id[:12]}... killed[/red]")
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@cli.command()
@click.argument("agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def status(ctx, agent_id: str, db: str):
    """Get detailed status of an agent."""
    afs = _get_afs(db, create=False)
    try:
        info = afs.status(agent_id)
        if _json_out(ctx, info):
            return
        console.print_json(json.dumps(info, indent=2))
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@cli.command("read")
@click.argument("agent_id")
@click.argument("path")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def read_file(ctx, agent_id: str, path: str, db: str):
    """Read a file from an agent's virtual filesystem."""
    afs = _get_afs(db, create=False)
    agent_id = _resolve_agent(ctx, afs, agent_id)
    try:
        content = afs.read(agent_id, path)
        text = content.decode("utf-8", errors="replace")
        if ctx.obj.get("json"):
            click.echo(json.dumps({"agent_id": agent_id, "path": path, "content": text}))
        else:
            click.echo(text)
    except FileNotFoundError:
        if not _json_err(ctx, f"File not found: {agent_id}:{path}"):
            console.print(f"[red]File not found: {agent_id}:{path}[/red]")
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


def _parse_budget(text: str | None) -> dict | None:
    """A ceiling as a person types it (``2m``, ``$5``, ``40 calls``, ``off``)."""
    if text is None:
        return None
    from kaos.harness.budget import BudgetError, parse
    try:
        return parse(text)
    except BudgetError as e:
        raise click.ClickException(str(e)) from e


def _used_text(usage: dict | None, budget: dict | None = None) -> str:
    """Tokens and model calls; dollars only when a provider reported a cost."""
    from kaos.harness.budget import describe, fmt_tokens
    if not usage or not usage.get("calls"):
        return f"— / {describe(budget)}" if budget else "—"
    text = f"{fmt_tokens(usage['tokens'])} · {usage['calls']} calls"
    if usage.get("agents", 1) > 1:
        text += f" · {usage['agents']} agents"
    if usage.get("usd") is not None:
        text += f" · ${usage['usd']:.2f}"
    return text + (f" / {describe(budget)}" if budget else "")


@cli.command("budget")
@click.argument("agent")
@click.argument("amount", required=False)
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def agent_budget(ctx, agent: str, amount: str | None, db: str):
    """See or set an agent's ceiling: `kaos budget AGENT 4m` (or $5, '40 calls', off).

    The ceiling covers the agent and the agents it starts. KAOS checks it
    before every model call. Only you change it: there is no tool for an
    agent to do so. For a conversation, type /budget in it instead.
    """
    from kaos.harness import budget as _budget
    afs = _get_afs(db, create=False)
    try:
        agent_id = _resolve_agent(ctx, afs, agent)
        if amount is not None:
            _budget.set_agent_budget(afs, agent_id, _parse_budget(amount), by="you")
        limits = _budget.stored(afs, agent_id)[1]
        used = _budget.usage_of(afs, agent_id)
    finally:
        afs.close()
    if _json_out(ctx, {"agent_id": agent_id, "budget": limits, "usage": used}):
        return
    console.print(f"[bold]{agent_id}[/bold]  used: {_budget.fmt_usage(used['total'])}")
    if used["started"]["calls"]:
        console.print(f"[dim]  of which the agents it started: "
                      f"{_budget.fmt_usage(used['started'])}[/dim]")
    console.print(f"ceiling: {_budget.describe(limits)}")
    if amount is None and not limits:
        console.print(f"[dim]Set one with: kaos budget {agent} 2m   ($5 and '40 calls' "
                      "work too)[/dim]")


@cli.command("spawn")
@click.argument("name")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--budget", default=None,
              help="Ceiling for this agent and the agents it starts: 2m, 500k, $5, '40 calls'")
@click.pass_context
def spawn_agent(ctx, name: str, db: str, budget: str | None = None):
    """Create an empty agent called NAME. No model needed.

    A way to try the core by hand: then `kaos write`, `kaos cp`, `kaos read`,
    `kaos checkpoint` work on it like on any agent.
    """
    ceiling = _parse_budget(budget)
    created = not Path(db).exists()
    afs = _get_afs(db)
    try:
        agent_id = afs.spawn(name, config={"budget": ceiling} if ceiling else None)
    finally:
        afs.close()
    if _json_out(ctx, {"agent_id": agent_id, "name": name, "db": db,
                       "created_db": created, **({"budget": ceiling} if ceiling else {})}):
        return
    if created:
        console.print(f"[dim]Created database {db}[/dim]")
    console.print(f"[green]Spawned agent[/green] {name}  [dim]{agent_id}[/dim]")
    console.print(f"[dim]Next: kaos write {name} /notes.txt \"hello\"[/dim]")


@cli.command("files")
@click.argument("agent")
@click.argument("path", default="/")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def list_files(ctx, agent: str, path: str, db: str):
    """List the files of AGENT (id or name) under PATH (default /)."""
    afs = _get_afs(db, create=False)
    agent_id = _resolve_agent(ctx, afs, agent)
    try:
        entries = afs.ls(agent_id, path)
    except ValueError as e:
        afs.close()
        _fail(ctx, str(e))
    afs.close()
    if _json_out(ctx, entries):
        return
    if not entries:
        console.print(f"[dim]Nothing in {path}[/dim]")
        return
    for e in entries:
        if e["is_dir"]:
            console.print(f"[cyan]{e['path']}/[/cyan]")
        else:
            console.print(f"{e['path']}  [dim]{e['size']} bytes, v{e['version']}[/dim]")


@cli.command("write")
@click.argument("agent")
@click.argument("path")
@click.argument("text", required=False)
@click.option("--from", "from_file", type=click.Path(dir_okay=False),
              help="Take the content from this local file ('-' for stdin)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def write_file(ctx, agent: str, path: str, text: str | None, from_file: str | None,
               db: str):
    """Write a file into AGENT's filesystem at PATH.

    \b
    kaos write alice /notes.txt "hello"
    kaos write alice /report.md --from ./report.md
    echo hi | kaos write alice /notes.txt
    """
    if text is not None and from_file is not None:
        _fail(ctx, "Give the text or --from FILE, not both")
    if from_file is not None and from_file != "-":
        if not Path(from_file).is_file():
            _fail(ctx, f"No such file: {from_file}")
        content = Path(from_file).read_bytes()
    elif text is not None:
        content = text.encode("utf-8")
    elif from_file == "-" or not sys.stdin.isatty():
        content = click.get_binary_stream("stdin").read()
    else:
        _fail(ctx, "Nothing to write — give the text, --from FILE, or pipe it in")
    afs = _get_afs(db, create=False)
    agent_id = _resolve_agent(ctx, afs, agent)
    try:
        afs.write(agent_id, path, content)
        info = afs.stat(agent_id, path)
    except ValueError as e:
        afs.close()
        _fail(ctx, str(e))
    afs.close()
    if _json_out(ctx, {"agent_id": agent_id, "path": info["path"],
                       "size": info["size"], "version": info["version"]}):
        return
    console.print(f"[green]Wrote[/green] {info['path']}  "
                  f"[dim]{info['size']} bytes, version {info['version']}[/dim]")


def _split_agent_path(spec: str) -> tuple[str, str] | None:
    """'alice:/notes.txt' -> ('alice', '/notes.txt'); a local path -> None.
    A one-letter prefix is a Windows drive (C:/x), never an agent."""
    agent, sep, path = spec.partition(":")
    if not sep or len(agent) < 2 or "/" in agent or "\\" in agent:
        return None
    return agent, path or "/"


@cli.command("cp")
@click.argument("src")
@click.argument("dst")
@click.option("-r", "--recursive", is_flag=True, default=False,
              help="Copy a whole directory")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def cp_files(ctx, src: str, dst: str, recursive: bool, db: str):
    """Copy files into or out of an agent. Agent paths are AGENT:/path.

    \b
    kaos cp ./report.md alice:/docs/report.md     into an agent
    kaos cp alice:/docs/report.md ./out.md        out of an agent
    kaos cp -r ./src alice:/src                   a whole directory
    kaos cp -r alice:/src ./copy-of-src
    kaos cp alice:/a.txt bob:/a.txt               between agents
    """
    a_src, a_dst = _split_agent_path(src), _split_agent_path(dst)
    if a_src is None and a_dst is None:
        _fail(ctx, "One side must be an agent path like alice:/notes.txt "
                   "(for two local paths use your shell's cp)")
    afs = _get_afs(db, create=False)

    def fail(msg: str):
        afs.close()
        _fail(ctx, msg)

    copied: list[dict] = []
    try:
        # what to copy: [(relative name, bytes)]
        if a_src is not None:
            src_agent = _resolve_agent(ctx, afs, a_src[0])
            src_path = afs._normalize_path(a_src[1])
            if not afs.exists(src_agent, src_path):
                fail(f"No such file in {a_src[0]}: {src_path} — "
                     f"see: kaos files {a_src[0]}")
            src_is_dir = afs.stat(src_agent, src_path)["is_dir"]
            base = src_path.rstrip("/").rsplit("/", 1)[-1]
            if src_is_dir:
                if not recursive:
                    fail(f"{src_path} is a directory — add -r to copy it")
                prefix = src_path.rstrip("/") + "/"
                rows = afs.conn.execute(
                    "SELECT path FROM files WHERE agent_id = ? AND deleted = 0 "
                    "AND is_dir = 0 AND path > ? AND path < ? ORDER BY path",
                    (src_agent, prefix, prefix[:-1] + "0")).fetchall()
                items = [(r[0][len(prefix):], afs.read(src_agent, r[0])) for r in rows]
            else:
                items = [("", afs.read(src_agent, src_path))]
        else:
            local = Path(src)
            if not local.exists():
                fail(f"No such file: {src}")
            src_is_dir, base = local.is_dir(), local.resolve().name
            if src_is_dir:
                if not recursive:
                    fail(f"{src} is a directory — add -r to copy it")
                items = [(f.relative_to(local).as_posix(), f.read_bytes())
                         for f in sorted(local.rglob("*")) if f.is_file()]
            else:
                items = [("", local.read_bytes())]

        # where it goes
        if a_dst is not None:
            dst_agent = _resolve_agent(ctx, afs, a_dst[0])
            raw = a_dst[1]
            target = afs._normalize_path(raw)
            into_dir = raw.endswith("/") or (
                afs.exists(dst_agent, target) and afs.stat(dst_agent, target)["is_dir"])
            if into_dir and not (src_is_dir and not afs.exists(dst_agent, target)):
                target = target.rstrip("/") + "/" + base
            for rel, data in items:
                path = target if not rel else target.rstrip("/") + "/" + rel
                afs.write(dst_agent, path, data)
                copied.append({"to": f"{a_dst[0]}:{afs._normalize_path(path)}",
                               "size": len(data)})
        else:
            target_p = Path(dst)
            if (dst.endswith(("/", os.sep)) or target_p.is_dir()) and not (
                    src_is_dir and not target_p.exists()):
                target_p = target_p / base
            for rel, data in items:
                out = target_p if not rel else target_p / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
                copied.append({"to": str(out), "size": len(data)})
    except ValueError as e:
        fail(str(e))
    except OSError as e:
        fail(f"Could not copy: {e}")
    afs.close()

    if _json_out(ctx, {"copied": copied}):
        return
    total = sum(c["size"] for c in copied)
    if len(copied) == 1:
        console.print(f"[green]Copied[/green] to {copied[0]['to']}  "
                      f"[dim]{total} bytes[/dim]")
    else:
        console.print(f"[green]Copied {len(copied)} files[/green] to {dst}  "
                      f"[dim]{total} bytes[/dim]")


@cli.command("logs")
@click.argument("agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--tail", "-n", type=int, help="Show last N events")
@click.pass_context
def logs(ctx, agent_id: str, db: str, tail: int):
    """View an agent's conversation history and event log."""
    afs = _get_afs(db, create=False)
    try:
        # Try conversation first
        conversation = afs.get_state_or(agent_id, "conversation")
        events = afs.query(
            "SELECT timestamp, event_type, payload FROM events "
            "WHERE agent_id = ? ORDER BY timestamp",
            (agent_id,),
        )
        if tail:
            events = events[-tail:]

        result = {
            "agent_id": agent_id,
            "conversation_turns": len(conversation) if conversation else 0,
            "events": events,
        }
        if conversation:
            result["conversation"] = conversation

        if _json_out(ctx, result):
            return

        # Pretty print
        info = afs.status(agent_id)
        console.print(f"[bold]{info['name']}[/bold] [{info['status']}]")
        if conversation:
            console.print(f"\n[cyan]Conversation ({len(conversation)} turns):[/cyan]")
            for msg in conversation:
                role = msg.get("role", "?")
                content = str(msg.get("content", ""))[:200]
                console.print(f"  [{role}] {content}")
        console.print(f"\n[cyan]Events ({len(events)}):[/cyan]")
        for evt in events[-20:]:
            console.print(f"  {evt['timestamp'][:19]} {evt['event_type']}")
        if len(events) > 20:
            console.print(f"  ... ({len(events) - 20} more, use --json for all)")
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@cli.command("index")
@click.argument("agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def build_index(ctx, agent_id: str, db: str):
    """Build an /index.md for an agent's VFS."""
    afs = _get_afs(db, create=False)
    try:
        content = afs.build_index(agent_id)
        if ctx.obj.get("json"):
            click.echo(json.dumps({"agent_id": agent_id, "index": content}))
        else:
            console.print(content)
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@cli.command("search")
@click.argument("query_text")
@click.option("--agent", "-a", help="Scope to one agent")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--limit", "-n", default=50, help="Max results")
@click.pass_context
def search_files(ctx, query_text: str, agent: str, db: str, limit: int):
    """Search the text of every agent's files (case-insensitive)."""
    afs = _get_afs(db, create=False)
    try:
        if agent:
            agent = _resolve_agent(ctx, afs, agent)
        found = afs.search_detailed(query_text, agent_id=agent, limit=limit)
        results = found["results"]
        more = (f"Showing the first {len(results)} matches — there are more. "
                f"Raise the limit with: -n {limit * 4}")
        if ctx.obj.get("json"):
            click.echo(json.dumps(results, indent=2, default=str))
            if found["truncated"]:
                click.echo(more, err=True)
            return
        if not results:
            console.print(f"[dim]No matches in {found['files_total']} file(s)[/dim]")
            return
        from rich.table import Table as _T
        table = _T(title=f"Search: {query_text}")
        table.add_column("Agent", style="cyan", max_width=14)
        table.add_column("Path")
        table.add_column("Line", justify="right")
        table.add_column("Content", max_width=60)
        for r in results:
            table.add_row(r["agent_id"][:12] + "...", r["path"], str(r["line"]), r["content"][:60])
        console.print(table)
        if found["truncated"]:
            console.print(f"[yellow]{more}[/yellow]")
    finally:
        afs.close()


def _human_bytes(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


@cli.command("gc")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--apply", "do_apply", is_flag=True, default=False,
              help="Actually delete and shrink the file (default: only report)")
@click.option("--prune-history", is_flag=True, default=False,
              help="Also drop old file versions that no checkpoint needs")
@click.option("--no-vacuum", is_flag=True, default=False,
              help="With --apply: skip the VACUUM that returns space to the disk")
@click.pass_context
def gc_cmd(ctx, db: str, do_apply: bool, prune_history: bool, no_vacuum: bool):
    """Free space: remove file contents that nothing refers to any more.

    Dry run by default — it prints what would be freed and changes nothing.
    Checkpoints stay restorable: anything a checkpoint needs is kept.
    """
    afs = _get_afs(db, create=False)
    try:
        report = afs.gc(apply=do_apply, prune_history=prune_history,
                        vacuum=not no_vacuum)
    except (ValueError, sqlite3.Error) as e:
        afs.close()
        _fail(ctx, f"gc did not run: {e}")
    afs.close()
    if _json_out(ctx, report):
        return
    n, size = report["blobs_unreferenced"], report["blob_bytes_unreferenced"]
    console.print(
        f"{report['blobs_total']} stored contents "
        f"({_human_bytes(report['blob_bytes_total'])} compressed); "
        f"{n} unused ({_human_bytes(size)}).")
    if not prune_history and report["history_rows"]:
        console.print(
            f"[dim]{report['history_rows']} old file version(s) are kept as history; "
            "--prune-history would release those no checkpoint needs.[/dim]")
    if not do_apply:
        if n or (prune_history and report["history_rows"]):
            extra = " --prune-history" if prune_history else ""
            console.print(f"Dry run, nothing changed. To free it: kaos gc --apply{extra}")
        else:
            console.print("[green]Nothing to free.[/green]")
        return
    saved = report["db_bytes_before"] - report["db_bytes_after"]
    console.print(
        f"[green]Removed {n} unused contents"
        + (f" and {report['history_rows_pruned']} old file versions"
           if prune_history else "")
        + f".[/green] Database: {_human_bytes(report['db_bytes_before'])} → "
          f"{_human_bytes(report['db_bytes_after'])} (freed {_human_bytes(max(saved, 0))})")
    if report.get("vacuum_error"):
        console.print(
            f"[yellow]The file was not compacted ({report['vacuum_error']}). "
            "Close other KAOS processes and run: kaos gc --apply[/yellow]")


# ── Meta-Harness Commands ────────────────────────────────────────


@cli.group()
def bench():
    """Attraktor — the validated collective-learning loop (workspace brain)."""
    pass


@bench.command("status")
@click.option("--config-file", default=DEFAULT_CONFIG, help="kaos.yaml path")
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.pass_context
def bench_status(ctx, config_file: str, db: str):
    """Show the Attraktor integration config + local brain contents."""
    from kaos.bench.config import load_bench_config
    from kaos.bench.schema import open_bench

    cfg = load_bench_config(config_file)
    out: dict = {
        "enabled": cfg.enabled,
        "mode": "remote" if cfg.is_remote else "local-only",
        "endpoint": cfg.endpoint,
        "workspace": cfg.workspace,
        "tier": cfg.tier,
        "publish_scope": cfg.resolved_publish_scope(),
        "token_present": cfg.token() is not None,
        "problems": cfg.problems,
    }
    bench_path = Path(db).parent / cfg.local_bench_path
    if bench_path.exists():
        conn = open_bench(bench_path)
        try:
            out["candidates"] = dict(conn.execute(
                "SELECT status, COUNT(*) FROM bench_candidates GROUP BY status").fetchall())
            out["records"] = dict(conn.execute(
                "SELECT verdict, COUNT(*) FROM eval_records GROUP BY verdict").fetchall())
            out["pulls"] = conn.execute("SELECT COUNT(*) FROM bench_pulls").fetchone()[0]
        finally:
            conn.close()
    else:
        out["local_bench"] = "not created yet — run `kaos bench harvest`"

    if _json_out(ctx, out):
        return
    console.print(f"[bold]Attraktor[/bold] — {'enabled' if cfg.enabled else '[dim]disabled[/dim]'} "
                  f"({out['mode']}, publish → {out['publish_scope']})")
    for k in ("candidates", "records", "pulls"):
        if k in out:
            console.print(f"  {k}: {out[k]}")
    for p in cfg.problems:
        console.print(f"  [yellow]•[/yellow] {p}")


@bench.command("harvest")
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="kaos.yaml path")
@click.pass_context
def bench_harvest(ctx, db: str, config_file: str):
    """Harvest validated-candidate learnings from this workspace (idempotent)."""
    import sqlite3 as _sq
    from kaos.bench.config import load_bench_config
    from kaos.bench.harvest import harvest_all
    from kaos.bench.schema import open_bench

    cfg = load_bench_config(config_file)
    kaos_conn = _sq.connect(f"file:{db}?mode=ro", uri=True)
    bench_conn = open_bench(Path(db).parent / cfg.local_bench_path)
    try:
        rep = harvest_all(kaos_conn, bench_conn)
    finally:
        kaos_conn.close()
        bench_conn.close()
    if _json_out(ctx, rep.to_dict()):
        return
    console.print(f"harvested: {rep.skills_harvested} skills, "
                  f"{rep.promotions_harvested} promotions, "
                  f"{rep.experiments_harvested} mechanism evals "
                  f"(E1 passed {rep.e1_passed}, rejected {rep.e1_rejected}, "
                  f"E0 accumulating {rep.e0_accumulating})")


@bench.command("validate")
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="kaos.yaml path")
@click.option("--limit", type=int, default=None, help="max candidates this pass")
@click.option("--no-model", is_flag=True, default=False,
              help="mint probe-validated mechanism evals only; skills stay E1")
@click.pass_context
def bench_validate(ctx, db: str, config_file: str, limit: int | None, no_model: bool):
    """Run pending candidates through the entry ladder (E2 replay probe).

    Mechanism evals mint directly (their pre-registered probe IS the validation
    — REJECT/VOID mint too; rejections are data). Skills/learnings run the
    three-arm held-out replay probe via the router; without a configured model
    they stay E1, counted, never silently dropped.
    """
    import sqlite3 as _sq
    from kaos.bench.config import load_bench_config
    from kaos.bench.schema import open_bench
    from kaos.bench.validate import completion_from_router, validate_pending

    cfg = load_bench_config(config_file)
    complete = None
    if not no_model:
        try:
            from kaos.router.gepa import GEPARouter
            router = GEPARouter.from_config(config_file)
            if getattr(router, "clients", None):
                complete = completion_from_router(router)
        except Exception:
            complete = None   # honest degradation: skills stay E1, counted below

    kaos_conn = _sq.connect(f"file:{db}?mode=ro", uri=True)
    bench_conn = open_bench(Path(db).parent / cfg.local_bench_path)
    try:
        rep = validate_pending(kaos_conn, bench_conn, complete=complete, limit=limit)
    finally:
        kaos_conn.close()
        bench_conn.close()

    if _json_out(ctx, rep.to_dict()):
        return
    console.print(
        f"minted {rep.minted_mechanism_evals} mechanism evals · "
        f"E2: {rep.e2_passed} passed, {rep.e2_rejected} rejected, "
        f"{rep.harness_inadmissible} harness-inadmissible, "
        f"{rep.not_runnable} not runnable · {rep.skipped_no_model} awaiting a model")
    for d in rep.details[:10]:
        console.print(f"  {d['candidate']}: {d['outcome']}")


@bench.command("rejections")
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="kaos.yaml path")
@click.option("--limit", default=20)
@click.pass_context
def bench_rejections(ctx, db: str, config_file: str, limit: int):
    """What has this workspace tried and rejected, and WHY (D0.1: rejections
    are first-class data — check here before re-trying a known-dead pattern)."""
    from kaos.bench.config import load_bench_config
    from kaos.bench.schema import open_bench

    cfg = load_bench_config(config_file)
    bench_path = Path(db).parent / cfg.local_bench_path
    if not bench_path.exists():
        if not _json_err(ctx, "no local bench yet — run `kaos bench harvest`"):
            console.print("[yellow]no local bench yet — run `kaos bench harvest`[/yellow]")
        return
    conn = open_bench(bench_path)
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT source_ref, kind, status, rejection_reason, decided_at "
            "FROM bench_candidates WHERE status IN ('e1_rejected','e2_rejected','error') "
            "ORDER BY decided_at DESC LIMIT ?", (limit,))]
    finally:
        conn.close()
    if _json_out(ctx, {"rejections": rows}):
        return
    if not rows:
        console.print("no rejections recorded yet")
    for r in rows:
        console.print(f"  [red]✗[/red] {r['source_ref']} [{r['kind']}] — {r['rejection_reason']}")


@bench.command("push")
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="kaos.yaml path")
@click.option("--limit", type=int, default=25, help="max records this pass")
@click.pass_context
def bench_push(ctx, db: str, config_file: str, limit: int):
    """Push local validated records to the shared Attraktor bench.

    Needs bench.endpoint in kaos.yaml and the workspace token in the
    environment (default $KAOS_BENCH_TOKEN — generate it in the dashboard).
    Publish routing is decided server-side from the token's workspace tier;
    the server re-hashes every record's canonical bytes before storing.
    """
    from kaos.bench.config import load_bench_config
    from kaos.bench.remote import push_records
    from kaos.bench.schema import open_bench

    cfg = load_bench_config(config_file)
    bench_path = Path(db).parent / cfg.local_bench_path
    if not bench_path.exists():
        if not _json_err(ctx, "no local bench yet — run `kaos bench harvest`"):
            console.print("[yellow]no local bench yet — run `kaos bench harvest`[/yellow]")
        return
    bench_conn = open_bench(bench_path)
    try:
        rep = push_records(bench_conn, cfg, limit=limit)
    finally:
        bench_conn.close()
    if _json_out(ctx, rep.to_dict()):
        return
    console.print(f"pushed {rep.pushed} · duplicates {rep.duplicates} · "
                  f"refused {rep.refused} · errors {rep.errors}")
    for d in rep.details[:10]:
        console.print(f"  {d.get('record_cid', '')[:24]} {d.get('status', d.get('error', ''))}")


@bench.command("pull")
@click.argument("task_text")
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="kaos.yaml path")
@click.option("-k", type=int, default=3, help="max items")
@click.pass_context
def bench_pull(ctx, task_text: str, db: str, config_file: str, k: int):
    """Show what an agent starting TASK_TEXT would receive from the brain.

    Runs the real pipeline: remote fetch (verified + cached) when an endpoint
    is configured, then the local match/rank/serve path. This CLI pull is
    ledgered without an arm, so it never pollutes the binding probe's data.
    """
    from kaos.bench.config import load_bench_config
    from kaos.bench.fingerprint import Grain, Level, TaskShape, anchor_tokens
    from kaos.bench.pull import pull
    from kaos.bench.schema import open_bench

    cfg = load_bench_config(config_file)
    bench_conn = open_bench(Path(db).parent / cfg.local_bench_path)
    try:
        cached = 0
        if cfg.is_remote:
            from kaos.bench.remote import fetch_and_cache
            cached = fetch_and_cache(bench_conn, cfg, task_text=task_text)
        shape = TaskShape(m1=Level.UNKNOWN, m2=Level.PRESENT, m4=Level.UNKNOWN,
                          m2_grain=Grain.EPISODE,
                          m3_anchor_tokens=anchor_tokens(task_text))
        res = pull(bench_conn, agent_id="cli-pull", task_text=task_text,
                   task_shape=shape, k=k,
                   kinds=("skill", "learning", "mechanism_eval"))
    finally:
        bench_conn.close()

    out = {"remote_cached": cached, "withheld": res.withheld_count,
           "items": [{"record_cid": i.record_cid, "kind": i.kind,
                      "trust": i.trust_level, "fidelity": i.fidelity,
                      "name": (i.payload.get("name")
                               or (i.payload.get("payload") or {}).get("name")),
                      "lesson": ((i.payload.get("payload") or {}).get("lesson")
                                 or i.payload.get("lesson"))}
                     for i in res.items]}
    if _json_out(ctx, out):
        return
    if cached:
        console.print(f"[dim]cached {cached} new record(s) from the registry[/dim]")
    if not res.items:
        console.print("no matched learnings for this task "
                      f"({res.withheld_count} withheld by the transfer gate)")
    for i in out["items"]:
        console.print(f"[bold]{i['name']}[/bold] · T{i['trust']} · {i['fidelity']}")
        if i["lesson"]:
            console.print(f"  {i['lesson']}")


@bench.command("probe")
@click.option("--db", default=DEFAULT_DB, help="kaos.db path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="kaos.yaml path")
@click.option("--bind", is_flag=True, default=False,
              help="THE binding run: falsification self-test + write results.json")
@click.option("--out", default="benchmarks/demo_attraktor_loop_bench",
              help="output dir for results.json (with --bind)")
@click.pass_context
def bench_probe(ctx, db: str, config_file: str, bind: bool, out: str):
    """The loop's binding kill-gate probe (pre-registered, hash-locked).

    Without --bind: read-only progress surface — current per-gate status and
    the verdict-if-bound-now (VOID until the pre-registered floors are met).
    With --bind: runs the falsification self-test (ON := OFF must fail G1),
    computes the BINDING verdict, and writes results.json. No retune-and-rerun.
    """
    from demo_attraktor_loop_bench.probe_adapter import run_probe, status
    from kaos.bench.config import load_bench_config
    from kaos.bench.schema import open_bench

    cfg = load_bench_config(config_file)
    bench_path = Path(db).parent / cfg.local_bench_path
    if not bench_path.exists():
        if not _json_err(ctx, "no local bench yet — run `kaos bench harvest`"):
            console.print("[yellow]no local bench yet — run `kaos bench harvest`[/yellow]")
        return
    conn = open_bench(bench_path)
    try:
        rep = run_probe(conn, out_dir=out) if bind else status(conn)
    finally:
        conn.close()
    if _json_out(ctx, rep):
        return
    verdict = rep.get("verdict") or rep.get("verdict_if_bound_now")
    console.print(f"[bold]{rep.get('lock_name', rep.get('lock'))}[/bold] "
                  f"({'BINDING' if bind else 'progress'})")
    console.print(f"  episodes: {rep['episodes']}  wins: {rep['wins']}")
    console.print(f"  pulls: {rep['pulls']}  matched: {rep['matched_pulls']}")
    for g in rep["gates"]:
        mark = "[green]✓[/green]" if g["passed"] else "[red]✗[/red]"
        console.print(f"  {mark} {g['gate']} {g['name']}: {g['detail']}")
    if bind:
        st = "passed" if rep["self_test_passed"] else "[red]FAILED[/red]"
        console.print(f"  falsification self-test: {st}")
    console.print(f"  verdict{'' if bind else ' if bound now'}: [bold]{verdict}[/bold]")


@cli.group()
def mh():
    """Meta-Harness — automated harness optimization."""
    pass


@mh.command("stats")
@click.argument("search_agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def mh_stats(ctx, search_agent_id: str, db: str):
    """Read-only bootstrap stats over a completed search archive.

    For each evaluated candidate, computes the vs-incumbent correctness
    difference and its 95%% bootstrap CI, flagging which apparent improvements
    are within noise. Reads the archive only — never mutates the search.
    """
    from kaos.metaharness.stats import compute_search_stats

    afs = _get_afs(db, create=False)
    try:
        stats = compute_search_stats(afs, search_agent_id)
    finally:
        afs.close()

    if _json_out(ctx, stats.to_dict()):
        return

    console.print(f"[bold]Search[/bold] {search_agent_id}")
    console.print(f"objectives: {stats.objectives or '(none recorded)'}")
    console.print(f"incumbent: {stats.incumbent_id or '(none)'}\n")
    for c in sorted(stats.candidates, key=lambda x: (not x.is_incumbent, -x.accuracy)):
        tag = " [cyan](incumbent)[/cyan]" if c.is_incumbent else ""
        line = f"  {c.harness_id[:12]}…  acc={c.accuracy:.3f} (n={c.n_problems}){tag}"
        if c.mean_diff is not None:
            verdict = "[green]distinguishable[/green]" if c.distinguishable else "[dim]within noise[/dim]"
            line += (f"  Δvs-incumbent={c.mean_diff:+.3f} "
                     f"CI[{c.ci_lo:+.3f}, {c.ci_hi:+.3f}] {verdict}")
        console.print(line)
    for note in stats.notes:
        console.print(f"\n[yellow]•[/yellow] {note}")


@mh.command("search")
@click.option("--benchmark", "-b", required=True,
              type=click.Choice(["text_classify", "math_rag", "agentic_coding"]),
              help="Benchmark to optimize for")
@click.option("--iterations", "-n", default=20, help="Number of search iterations")
@click.option("--candidates", "-k", default=3, help="Candidates per iteration")
@click.option("--seed", "-s", multiple=True, help="Seed harness file paths")
@click.option("--proposer-model", help="Force model for proposer agent")
@click.option("--eval-model", help="Force model for evaluation")
@click.option("--max-parallel", default=4, help="Max parallel evaluations")
@click.option("--eval-subset", type=int, help="Subsample problems for faster search")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="Config file path")
@click.option("--background/--foreground", default=False, help="Run as detached background process")
@click.option("--dry-run", is_flag=True, default=False, help="Evaluate seeds only, report baseline scores")
@click.pass_context
def mh_search(ctx, benchmark, iterations, candidates, seed, proposer_model,
              eval_model, max_parallel, eval_subset, db, config_file, background, dry_run):
    """Run a meta-harness search to optimize a harness for a benchmark."""
    import subprocess as _sp

    if not Path(config_file).exists():
        if not _json_err(ctx, f"Config file not found: {config_file}"):
            console.print(f"[red]Config file not found:[/red] {config_file}")
        return

    if background:
        # Launch as detached worker process
        cmd = [
            sys.executable, "-m", "kaos.metaharness.worker",
            "--db", db,
            "--config-file", config_file,
            "--benchmark", benchmark,
            "--iterations", str(iterations),
            "--candidates", str(candidates),
            "--max-parallel", str(max_parallel),
        ]
        if eval_subset:
            cmd += ["--eval-subset", str(eval_subset)]
        if proposer_model:
            cmd += ["--proposer-model", proposer_model]
        for s in seed:
            cmd += ["--seed", s]

        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = (
                _sp.CREATE_NEW_PROCESS_GROUP | _sp.DETACHED_PROCESS
            )
        else:
            kwargs["start_new_session"] = True

        import time as _time
        log_path = os.path.join(os.path.dirname(os.path.abspath(db)), f"kaos-worker-{int(_time.time())}.log")
        log_file = open(log_path, "w")
        proc = _sp.Popen(cmd, stdout=log_file, stderr=log_file, **kwargs)

        result = {
            "status": "running",
            "pid": proc.pid,
            "log_path": log_path,
            "message": f"Worker launched (PID {proc.pid}). Log: {log_path}",
        }
        if _json_out(ctx, result):
            return
        console.print(f"[green]Worker launched[/green] (PID {proc.pid})")
        console.print(f"  Log: {log_path}")
        console.print("  Poll with: kaos mh status <search_agent_id>")
        return

    # Foreground mode — run in-process
    from kaos.metaharness.search import MetaHarnessSearch
    from kaos.metaharness.harness import SearchConfig
    from kaos.metaharness.benchmarks import get_benchmark
    import kaos.metaharness.benchmarks.text_classify  # noqa: F401
    import kaos.metaharness.benchmarks.math_rag  # noqa: F401
    import kaos.metaharness.benchmarks.agentic_coding  # noqa: F401
    from kaos.router.gepa import GEPARouter

    afs = _get_afs(db)
    router = GEPARouter.from_config(config_file)

    config = SearchConfig(
        benchmark=benchmark,
        max_iterations=iterations,
        candidates_per_iteration=candidates,
        seed_harnesses=list(seed),
        proposer_model=proposer_model,
        evaluator_model=eval_model,
        max_parallel_evals=max_parallel,
        eval_subset_size=eval_subset,
    )

    bench = get_benchmark(benchmark)

    if not ctx.obj.get("json"):
        console.print("[cyan]Starting meta-harness search[/cyan]")
        console.print(f"  Benchmark: {benchmark}")
        console.print(f"  Iterations: {iterations}")
        console.print(f"  Candidates/iter: {candidates}")
        console.print(f"  Max parallel: {max_parallel}")

    search = MetaHarnessSearch(afs, router, bench, config)
    if ctx.params.get("dry_run"):
        if not ctx.obj.get("json"):
            console.print("[cyan]Dry-run: evaluating seeds only[/cyan]")
        result = asyncio.run(search.run_seeds_only())
    else:
        result = asyncio.run(search.run())

    result_data = {
        "search_agent_id": result.search_agent_id,
        "status": "completed",
        "summary": result.summary(),
        "total_harnesses": result.total_harnesses_evaluated,
        "duration_seconds": round(result.total_duration_seconds, 1),
        "frontier_size": len(result.frontier.points),
    }
    if not _json_out(ctx, result_data):
        console.print(f"\n[green]{result.summary()}[/green]")
    afs.close()


@mh.command("frontier")
@click.argument("search_agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def mh_frontier(ctx, search_agent_id, db):
    """Show the Pareto frontier of a meta-harness search."""
    afs = _get_afs(db, create=False)
    try:
        data = afs.read(search_agent_id, "/pareto/frontier.json")
        frontier = json.loads(data)

        if _json_out(ctx, frontier):
            return

        table = Table(title="Pareto Frontier")
        table.add_column("Harness ID", style="cyan", max_width=16)
        table.add_column("Iteration", justify="right")
        for obj in frontier.get("objectives", {}):
            table.add_column(obj.capitalize(), justify="right")

        for point in frontier.get("points", []):
            row = [point["harness_id"][:14] + "...", str(point.get("iteration", "?"))]
            for obj in frontier.get("objectives", {}):
                val = point.get("scores", {}).get(obj, 0)
                row.append(f"{val:.4f}")
            table.add_row(*row)

        console.print(table)
    except FileNotFoundError:
        if not _json_err(ctx, "No frontier found"):
            console.print("[red]No frontier found. Is this a valid search agent?[/red]")
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@mh.command("inspect")
@click.argument("search_agent_id")
@click.argument("harness_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
def mh_inspect(search_agent_id, harness_id, db):
    """Inspect a specific harness — source, scores, and trace summary."""
    afs = _get_afs(db, create=False)
    try:
        base = f"/harnesses/{harness_id}"

        # Source
        source = afs.read(search_agent_id, f"{base}/source.py").decode()
        console.print("[bold]Source Code:[/bold]")
        console.print(source)

        # Scores
        scores = json.loads(afs.read(search_agent_id, f"{base}/scores.json"))
        console.print("\n[bold]Scores:[/bold]")
        for k, v in scores.items():
            console.print(f"  {k}: {v:.4f}")

        # Metadata
        meta = json.loads(afs.read(search_agent_id, f"{base}/metadata.json"))
        console.print("\n[bold]Metadata:[/bold]")
        console.print(f"  Iteration: {meta.get('iteration', '?')}")
        console.print(f"  Parents: {meta.get('parent_ids', [])}")
        console.print(f"  Duration: {meta.get('duration_ms', 0)}ms")
        if meta.get("metadata", {}).get("rationale"):
            console.print(f"  Rationale: {meta['metadata']['rationale'][:200]}")

        # Trace summary
        try:
            trace_data = afs.read(search_agent_id, f"{base}/trace.jsonl").decode()
            lines = [ln for ln in trace_data.split("\n") if ln.strip()]
            console.print(f"\n[bold]Trace:[/bold] {len(lines)} entries")
            for line in lines[:10]:
                entry = json.loads(line)
                console.print(f"  {entry.get('type', '?')}: {str(entry)[:80]}")
            if len(lines) > 10:
                console.print(f"  ... and {len(lines) - 10} more")
        except FileNotFoundError:
            console.print("\n[dim]No trace available[/dim]")

    except FileNotFoundError as e:
        console.print(f"[red]Not found: {e}[/red]")
    finally:
        afs.close()


@mh.command("status")
@click.argument("search_agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def mh_status(ctx, search_agent_id, db):
    """Show the status of a meta-harness search."""
    afs = _get_afs(db, create=False)
    try:
        info = afs.status(search_agent_id)
        iteration = afs.get_state_or(search_agent_id, "current_iteration", 0)
        harnesses = afs.ls(search_agent_id, "/harnesses")

        result = {
            "search_agent_id": search_agent_id,
            "status": info["status"],
            "pid": info.get("pid"),
            "current_iteration": iteration,
            "harnesses_evaluated": len(harnesses),
        }

        try:
            frontier = json.loads(
                afs.read(search_agent_id, "/pareto/frontier.json")
            )
            result["frontier_size"] = len(frontier.get("points", []))
        except FileNotFoundError:
            result["frontier_size"] = 0

        if _json_out(ctx, result):
            return

        console.print(f"[bold]Search Agent:[/bold] {search_agent_id[:14]}...")
        console.print(f"  Status: {info['status']}")
        console.print(f"  Current iteration: {iteration}")
        console.print(f"  Harnesses evaluated: {len(harnesses)}")
        console.print(f"  Frontier size: {result['frontier_size']}")

    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@mh.command("resume")
@click.argument("search_agent_id")
@click.option("--benchmark", "-b", required=True,
              help="Benchmark name (must match original search)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--config-file", default=DEFAULT_CONFIG, help="Config file path")
def mh_resume(search_agent_id, benchmark, db, config_file):
    """Resume an interrupted meta-harness search from its last iteration."""
    from kaos.metaharness.search import MetaHarnessSearch
    from kaos.metaharness.harness import SearchConfig
    from kaos.metaharness.benchmarks import get_benchmark
    import kaos.metaharness.benchmarks.text_classify  # noqa: F401
    import kaos.metaharness.benchmarks.math_rag  # noqa: F401
    import kaos.metaharness.benchmarks.agentic_coding  # noqa: F401
    import kaos.metaharness.benchmarks.paper_datasets  # noqa: F401
    from kaos.router.gepa import GEPARouter

    afs = _get_afs(db, create=False)

    if not Path(config_file).exists():
        console.print(f"[red]Config file not found:[/red] {config_file}")
        return

    router = GEPARouter.from_config(config_file)
    bench = get_benchmark(benchmark)
    config = SearchConfig(benchmark=benchmark)
    search = MetaHarnessSearch(afs, router, bench, config)

    console.print(f"[cyan]Resuming search {search_agent_id[:14]}...[/cyan]")

    result = asyncio.run(search.resume(search_agent_id))

    console.print(f"\n[green]{result.summary()}[/green]")
    afs.close()


@mh.command("lint")
@click.argument("search_agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def mh_lint(ctx, search_agent_id, db):
    """Health-check a search archive for issues."""
    afs = _get_afs(db, create=False)
    try:
        info = afs.status(search_agent_id)
        harness_dirs = afs.ls(search_agent_id, "/harnesses")
        issues_found = []

        # Check for harnesses with empty scores
        empty_scores = 0
        failed_harnesses = 0
        all_scores = {}
        for entry in harness_dirs:
            if not entry.get("is_dir"):
                continue
            hid = entry["name"]
            try:
                scores = json.loads(afs.read(search_agent_id, f"/harnesses/{hid}/scores.json").decode())
                meta = json.loads(afs.read(search_agent_id, f"/harnesses/{hid}/metadata.json").decode())
                if not scores:
                    empty_scores += 1
                if meta.get("error"):
                    failed_harnesses += 1
                all_scores[hid] = scores
            except FileNotFoundError:
                issues_found.append(f"Missing scores/metadata for harness {hid[:12]}")

        if empty_scores:
            issues_found.append(f"{empty_scores} harnesses have empty scores (evaluation failed)")
        if failed_harnesses:
            issues_found.append(f"{failed_harnesses} harnesses have errors in metadata")

        # Check for iteration errors
        iter_dirs = afs.ls(search_agent_id, "/iterations")
        error_iters = 0
        for entry in iter_dirs:
            if entry.get("is_dir"):
                try:
                    afs.read(search_agent_id, f"{entry['path']}/error.json")
                    error_iters += 1
                except FileNotFoundError:
                    pass
        if error_iters:
            issues_found.append(f"{error_iters} iterations had errors (proposer timeout or eval failure)")

        # Check frontier
        try:
            frontier = json.loads(afs.read(search_agent_id, "/pareto/frontier.json").decode())
            frontier_size = len(frontier.get("points", []))
            if frontier_size == 0:
                issues_found.append("Pareto frontier is empty — no successful harnesses")
        except FileNotFoundError:
            issues_found.append("No Pareto frontier found")
            frontier_size = 0

        result = {
            "search_agent_id": search_agent_id,
            "status": info["status"],
            "total_harnesses": len(harness_dirs),
            "frontier_size": frontier_size,
            "issues": issues_found,
            "health": "clean" if not issues_found else f"{len(issues_found)} issues",
        }
        if _json_out(ctx, result):
            return

        console.print(f"[bold]Lint: {search_agent_id[:14]}...[/bold]")
        console.print(f"  Status: {info['status']}")
        console.print(f"  Harnesses: {len(harness_dirs)}, Frontier: {frontier_size}")
        if issues_found:
            console.print(f"\n[yellow]{len(issues_found)} issues found:[/yellow]")
            for issue in issues_found:
                console.print(f"  - {issue}")
        else:
            console.print("\n[green]Clean — no issues found[/green]")
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


@mh.command("knowledge")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def mh_knowledge(ctx, db):
    """Show the persistent knowledge base — discoveries from all prior searches."""
    afs = _get_afs(db, create=False)
    try:
        knowledge_id = afs.get_or_create_singleton("kaos-knowledge")
        files = afs.ls(knowledge_id, "/discoveries") if afs.exists(knowledge_id, "/discoveries") else []

        benchmarks = []
        for entry in files:
            if entry.get("is_dir"):
                bname = entry["name"]
                try:
                    latest = json.loads(
                        afs.read(knowledge_id, f"/discoveries/{bname}/latest_search.json").decode()
                    )
                except FileNotFoundError:
                    latest = {}
                harnesses = afs.ls(knowledge_id, f"/discoveries/{bname}/harnesses") if afs.exists(knowledge_id, f"/discoveries/{bname}/harnesses") else []
                benchmarks.append({
                    "benchmark": bname,
                    "harnesses_stored": len(harnesses),
                    "latest_search": latest,
                })

        result = {"knowledge_agent_id": knowledge_id, "benchmarks": benchmarks}
        if _json_out(ctx, result):
            return

        console.print(f"[bold]Knowledge Agent:[/bold] {knowledge_id[:14]}...")
        if not benchmarks:
            console.print("[dim]No discoveries yet — run a search first[/dim]")
        for b in benchmarks:
            console.print(f"\n  [cyan]{b['benchmark']}[/cyan]")
            console.print(f"    Harnesses stored: {b['harnesses_stored']}")
            if b["latest_search"]:
                console.print(f"    Best scores: {b['latest_search'].get('best_scores', {})}")
    except ValueError as e:
        if not _json_err(ctx, str(e)):
            console.print(f"[red]{e}[/red]")
    finally:
        afs.close()


# ── Journal + connect (kaos journal append / kaos connect) ────────────────

@cli.group()
def journal():
    """Append-only event journal — record events from external sessions
    (Claude Code, Pi) so they show up as auditable KAOS agents."""


@journal.command("append")
@click.option("--agent", "family", default="claude-code",
              help="External agent family; one KAOS agent is kept per (family, session)")
@click.option("--session", required=True, help="External session id")
@click.option("--event", "event_type", required=True,
              help="Event type, e.g. session_start, user_prompt, tool_use, turn_end, session_end")
@click.option("--payload", default=None, help="JSON payload string")
@click.option("--stdin", "from_stdin", is_flag=True, default=False,
              help="Read the JSON payload from stdin (what hooks do)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def journal_append(ctx, family: str, session: str, event_type: str, payload: str,
                   from_stdin: bool, db: str):
    """Append one event for an external session to the journal."""
    from kaos.hook import append_external_event
    data: dict = {}
    if from_stdin:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    elif payload:
        data = json.loads(payload)
    res = append_external_event(db, family, session, event_type, data)
    if _json_out(ctx, res):
        return
    console.print(f"[green]✓[/green] {event_type}  agent={res['agent_id'][:14]}  event #{res['event_id']}")


@cli.command("connect")
@click.argument("target", type=click.Choice(["claude-code"]))
@click.option("--scope", type=click.Choice(["project", "user"]), default="project",
              help="project: .claude/settings.json + .mcp.json here; user: ~/.claude/settings.json")
@click.option("--prompt-inject/--no-prompt-inject", default=False,
              help="Also inject memory on every prompt (off until the latency probe accepts it)")
@click.option("--dir", "root", default=".", help="Project directory (project scope)")
@click.pass_context
def connect(ctx, target: str, scope: str, prompt_inject: bool, root: str):
    """Wire KAOS into a tool you already run — hooks + MCP server, no marketplace needed.

    Prefer the marketplace when you can:  claude plugin marketplace add canivel/kaos
    """
    from kaos.connect import connect_claude_code
    res = connect_claude_code(Path(root), scope=scope, prompt_inject=prompt_inject)
    if _json_out(ctx, res):
        return
    for f in res["written"]:
        console.print(f"[green]✓[/green] wrote {f}")
    console.print(f"[dim]{res['next']}[/dim]")


# ── Memory CLI (kaos memory ...) ──────────────────────────────────────────

@cli.group()
def memory():
    """Cross-agent memory store — write and search shared knowledge."""


@memory.command("write")
@click.argument("agent_id")
@click.argument("content")
@click.option("--type", "-t", "mem_type", default="observation",
              type=click.Choice(["observation", "result", "skill", "insight", "error"]),
              help="Memory type")
@click.option("--key", "-k", default=None, help="Optional human-readable key")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def memory_write(ctx, agent_id: str, content: str, mem_type: str, key: str, db: str):
    """Write a memory entry for AGENT_ID with CONTENT.

    AGENT_ID may also be an agent *name* (e.g. ``claude-code`` or ``me``); if no
    agent has that id or name, a lightweight one is created so a human can save
    a lesson without spawning anything first.
    """
    from kaos.memory import MemoryStore
    afs = _get_afs(db)
    try:
        row = afs.conn.execute("SELECT agent_id FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
        if row is None:
            row = afs.conn.execute(
                "SELECT agent_id FROM agents WHERE name = ? ORDER BY created_at DESC LIMIT 1", (agent_id,)
            ).fetchone()
            if row is None:
                agent_id = afs.spawn(agent_id, config={"role": "memory-author"})
                afs.complete(agent_id)
            else:
                agent_id = row[0]
        mem = MemoryStore(afs.conn)
        mid = mem.write(agent_id=agent_id, content=content, type=mem_type, key=key)
        result = {"memory_id": mid, "agent_id": agent_id, "type": mem_type, "key": key}
        if _json_out(ctx, result):
            return
        console.print(f"[green]Memory #{mid} written[/green]  agent={agent_id[:14]}  type={mem_type}"
                      + (f"  key={key}" if key else ""))
    finally:
        afs.close()


@memory.command("search")
@click.argument("query")
@click.option("--limit", "-n", default=10, help="Max results")
@click.option("--type", "-t", "mem_type", default=None,
              type=click.Choice(["observation", "result", "skill", "insight", "error"]),
              help="Filter by type")
@click.option("--agent", "-a", default=None, help="Filter by agent_id")
@click.option("--rank",
              type=click.Choice(["bm25", "weighted"]),
              default="bm25",
              help="bm25 (default) or weighted (plasticity-aware: "
                   "retrieval frequency + recency decay reorder results)")
@click.option("--record-hits/--no-record-hits", default=False,
              help="Record retrieval as memory_hits rows so plasticity "
                   "learns which entries are actually consulted.")
@click.option("--format", "fmt", type=click.Choice(["plain", "inject"]), default="plain",
              help="inject: compact <kaos-memory> block for hook/context injection")
@click.option("--token-cap", default=800, help="Max tokens for --format inject (~4 chars/token)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def memory_search(ctx, query: str, limit: int, mem_type: str, agent: str,
                  rank: str, record_hits: bool, fmt: str, token_cap: int, db: str):
    """Full-text search across shared memory (FTS5 + porter stemming,
    optionally plasticity-weighted)."""
    from kaos.memory import MemoryStore
    if fmt == "inject" and not Path(db).exists():
        return  # nothing to recall yet; hooks must stay silent
    afs = _get_afs(db, create=False)
    try:
        mem = MemoryStore(afs.conn)
        try:
            hits = mem.search(query=query, limit=limit, type=mem_type,
                              agent_id=agent, rank=rank,
                              record_hits=record_hits,
                              requesting_agent_id=agent)
        except sqlite3.OperationalError:
            # Raw FTS5 syntax rejected the text (hyphens, colons, unbalanced
            # quotes…): retry as plain words instead of crashing the user.
            from kaos.hook import fts_query
            safe = fts_query(query)
            hits = mem.search(query=safe, limit=limit, type=mem_type,
                              agent_id=agent, rank=rank,
                              record_hits=record_hits,
                              requesting_agent_id=agent) if safe else []
        if fmt == "inject":
            from kaos.hook import format_inject
            block = format_inject(hits, token_cap)
            if block:
                click.echo(block)
            return
        if _json_out(ctx, [h.to_dict() for h in hits]):
            return
        if not hits:
            console.print("[dim]No results[/dim]")
            return
        if rank == "weighted":
            console.print("[magenta](weighted)[/magenta] "
                          f"[dim]query: {query!r}[/dim]")
        for h in hits:
            key_str = f"  [dim]key={h.key}[/dim]" if h.key else ""
            console.print(f"[bold cyan]#{h.memory_id}[/bold cyan]  "
                          f"[yellow]{h.type}[/yellow]  "
                          f"[dim]{h.agent_id[:14]}[/dim]  "
                          f"[dim]{h.created_at[:19]}[/dim]{key_str}")
            console.print(f"  {h.content[:120]}" + ("..." if len(h.content) > 120 else ""))
    finally:
        afs.close()


@memory.command("ls")
@click.option("--agent", "-a", default=None, help="Filter by agent_id")
@click.option("--type", "-t", "mem_type", default=None,
              type=click.Choice(["observation", "result", "skill", "insight", "error"]),
              help="Filter by type")
@click.option("--limit", "-n", default=20, help="Max results")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def memory_ls(ctx, agent: str, mem_type: str, limit: int, db: str):
    """List memory entries (most recent first)."""
    from kaos.memory import MemoryStore
    afs = _get_afs(db, create=False)
    try:
        mem = MemoryStore(afs.conn)
        entries = mem.list(agent_id=agent, type=mem_type, limit=limit)
        if _json_out(ctx, [e.to_dict() for e in entries]):
            return
        stats = mem.stats()
        console.print(f"[bold]Memory Store[/bold]  total={stats['total']}  "
                      + "  ".join(f"{k}={v}" for k, v in stats["by_type"].items()))
        if not entries:
            console.print("[dim]No entries[/dim]")
            return
        for e in entries:
            key_str = f"  [dim]{e.key}[/dim]" if e.key else ""
            console.print(f"  [cyan]#{e.memory_id}[/cyan]  [yellow]{e.type}[/yellow]  "
                          f"[dim]{e.agent_id[:14]}[/dim]  [dim]{e.created_at[:19]}[/dim]{key_str}")
            console.print(f"    {e.content[:100]}" + ("..." if len(e.content) > 100 else ""))
    finally:
        afs.close()


# ── Shared Log CLI (kaos log ...) ─────────────────────────────────────────

@cli.group("log")
def shared_log_group():
    """Shared coordination log — LogAct intent/vote/decide protocol."""


@shared_log_group.command("tail")
@click.option("--n", "-n", "count", default=20, help="Number of entries to show")
@click.option("--type", "-t", "log_type", default=None, help="Filter by entry type")
@click.option("--agent", "-a", default=None, help="Filter by agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def log_tail(ctx, count: int, log_type: str, agent: str, db: str):
    """Show the last N entries from the shared coordination log."""
    from kaos.shared_log import SharedLog
    afs = _get_afs(db, create=False)
    try:
        log = SharedLog(afs.conn)
        if log_type or agent:
            entries = log.read(type=log_type, agent_id=agent, limit=count)
        else:
            entries = log.tail(count)
        if _json_out(ctx, [e.to_dict() for e in entries]):
            return
        if not entries:
            console.print("[dim]Log is empty[/dim]")
            return
        TYPE_COLORS = {
            "intent": "cyan", "vote": "yellow", "decision": "green",
            "commit": "bold green", "result": "magenta", "abort": "red",
            "policy": "bold white", "mail": "blue",
        }
        for e in entries:
            color = TYPE_COLORS.get(e.type, "white")
            ref_str = f"  [dim]ref={e.ref_id}[/dim]" if e.ref_id else ""
            console.print(f"[dim]{e.position:4d}[/dim]  [{color}]{e.type:8s}[/{color}]  "
                          f"[dim]{e.agent_id[:14]}[/dim]  [dim]{e.created_at[:19]}[/dim]{ref_str}")
            payload_str = str(e.payload)
            console.print(f"       {payload_str[:100]}" + ("..." if len(payload_str) > 100 else ""))
    finally:
        afs.close()


@shared_log_group.command("ls")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def log_ls(ctx, db: str):
    """Show shared log statistics."""
    from kaos.shared_log import SharedLog
    afs = _get_afs(db, create=False)
    try:
        log = SharedLog(afs.conn)
        stats = log.stats()
        if _json_out(ctx, stats):
            return
        console.print(f"[bold]Shared Log[/bold]  total={stats['total']}")
        for t, n in stats["by_type"].items():
            console.print(f"  {t:12s} {n}")
    finally:
        afs.close()


# ── Skills CLI (kaos skills ...) ──────────────────────────────────────────

@cli.group("skills")
def skills_group():
    """Cross-agent skill library — save and search reusable solution patterns."""


@skills_group.command("save")
@click.option("--name", "-n", required=True, help="Skill name (snake_case)")
@click.option("--description", "-d", required=True, help="What the skill does and when to use it")
@click.option("--template", "-t", required=True, help="Prompt template (use {param} for variables)")
@click.option("--agent", "-a", default=None, help="Source agent_id")
@click.option("--tags", default=None, help="Comma-separated tags (e.g. classification,ensemble)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def skills_save(ctx, name: str, description: str, template: str, agent: str, tags: str, db: str):
    """Save a reusable skill to the shared library."""
    from kaos.skills import SkillStore
    afs = _get_afs(db)
    try:
        sk = SkillStore(afs.conn)
        tag_list = [t.strip() for t in tags.split(",")] if tags else []
        sid = sk.save(name=name, description=description, template=template,
                      source_agent_id=agent, tags=tag_list)
        skill = sk.get(sid)
        result = skill.to_dict() if skill else {"skill_id": sid}
        if _json_out(ctx, result):
            return
        params_str = ", ".join(skill.params()) if skill and skill.params() else "(no params)"
        console.print(f"[green]Skill #{sid} saved[/green]  name={name}  params=[{params_str}]")
        if tag_list:
            console.print(f"  tags: {', '.join(tag_list)}")
    finally:
        afs.close()


@skills_group.command("search")
@click.argument("query")
@click.option("--limit", "-n", default=10, help="Max results")
@click.option("--tag", default=None, help="Filter by tag")
@click.option("--rank",
              type=click.Choice(["bm25", "weighted"]),
              default="bm25",
              help="bm25 (default) or weighted (plasticity-aware: bm25 "
                   "× Wilson-lower-bound success × recency decay)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def skills_search(ctx, query: str, limit: int, tag: str, rank: str, db: str):
    """Full-text search across the skill library (FTS5 + BM25, optionally
    plasticity-weighted)."""
    from kaos.skills import SkillStore
    afs = _get_afs(db, create=False)
    try:
        sk = SkillStore(afs.conn)
        hits = sk.search(query=query, limit=limit, tag=tag, rank=rank)
        if _json_out(ctx, [s.to_dict() for s in hits]):
            return
        if not hits:
            console.print("[dim]No skills found[/dim]")
            return
        mode_tag = "[magenta](weighted)[/magenta] " if rank == "weighted" else ""
        console.print(f"{mode_tag}[dim]query: {query!r}[/dim]")
        for s in hits:
            rate = f"{s.success_count}/{s.use_count}" if s.use_count else "unused"
            tags_str = f"  [dim]{', '.join(s.tags)}[/dim]" if s.tags else ""
            console.print(f"[bold cyan]#{s.skill_id}[/bold cyan]  [yellow]{s.name}[/yellow]  "
                          f"[dim]{rate}[/dim]{tags_str}")
            console.print(f"  {s.description[:120]}" + ("..." if len(s.description) > 120 else ""))
            params = s.params()
            if params:
                console.print(f"  params: {{{', '.join(params)}}}")
    finally:
        afs.close()


@skills_group.command("ls")
@click.option("--tag", default=None, help="Filter by tag")
@click.option("--agent", "-a", default=None, help="Filter by source agent_id")
@click.option("--order", default="created_at",
              type=click.Choice(["created_at", "success_count", "use_count", "name"]),
              help="Sort order")
@click.option("--limit", "-n", default=20, help="Max results")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def skills_ls(ctx, tag: str, agent: str, order: str, limit: int, db: str):
    """List skills in the library (most recent first)."""
    from kaos.skills import SkillStore
    afs = _get_afs(db, create=False)
    try:
        sk = SkillStore(afs.conn)
        skills = sk.list(tag=tag, source_agent_id=agent, order_by=order, limit=limit)
        if _json_out(ctx, [s.to_dict() for s in skills]):
            return
        stats = sk.stats()
        console.print(f"[bold]Skill Library[/bold]  total={stats['total']}")
        if not skills:
            console.print("[dim]No skills[/dim]")
            return
        t = Table(show_header=True, header_style="bold")
        t.add_column("ID", style="cyan", width=5)
        t.add_column("Name", style="yellow", width=24)
        t.add_column("Tags", width=20)
        t.add_column("Used", width=6)
        t.add_column("OK%", width=6)
        t.add_column("Description", width=40)
        for s in skills:
            rate = f"{s.success_count/s.use_count*100:.0f}%" if s.use_count else "-"
            t.add_row(
                str(s.skill_id),
                s.name,
                ", ".join(s.tags[:3]),
                str(s.use_count),
                rate,
                s.description[:40] + ("..." if len(s.description) > 40 else ""),
            )
        console.print(t)
    finally:
        afs.close()


@skills_group.command("apply")
@click.argument("skill_id", type=int)
@click.option("--param", "-p", "params", multiple=True,
              help="Template param as key=value (repeat for multiple)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def skills_apply(ctx, skill_id: int, params: tuple, db: str):
    """Render a skill template with parameters and print the result.

    Example: kaos skills apply 3 -p model=gpt4 -p voting=majority
    """
    from kaos.skills import SkillStore
    afs = _get_afs(db)
    try:
        sk = SkillStore(afs.conn)
        skill = sk.get(skill_id)
        if not skill:
            console.print(f"[red]Skill #{skill_id} not found[/red]")
            return
        kv: dict[str, str] = {}
        for p in params:
            if "=" in p:
                k, v = p.split("=", 1)
                kv[k.strip()] = v.strip()
        rendered = skill.apply(**kv)
        if _json_out(ctx, {"skill_id": skill_id, "name": skill.name, "rendered": rendered}):
            return
        console.print(f"[bold]Skill #{skill_id} — {skill.name}[/bold]")
        console.print(rendered)
    finally:
        afs.close()


@skills_group.command("outcome")
@click.argument("skill_id", type=int)
@click.option("--success/--fail", "success", default=None,
              help="Binary outcome")
@click.option("--quality", type=float, default=None,
              help="Continuous outcome in [0,1] (v0.8.3). When given, the "
                   "plasticity ranker uses it instead of the binary flag.")
@click.option("--agent", default=None, help="Attributing agent id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def skills_outcome(ctx, skill_id: int, success: bool | None,
                   quality: float | None, agent: str, db: str):
    """Record the outcome of applying a skill.

    Examples:
        kaos skills outcome 5 --success
        kaos skills outcome 5 --quality 0.75
        kaos skills outcome 5 --fail --quality 0.0
    """
    from kaos.skills import SkillStore
    if success is None and quality is None:
        msg = "provide --success/--fail and/or --quality"
        if _json_err(ctx, msg):
            return
        console.print(f"[red]{msg}[/red]")
        ctx.exit(1)
        return
    # If only quality given, derive the binary flag from the midpoint so the
    # agent_skills aggregate still moves sensibly.
    eff_success = success if success is not None else (quality >= 0.5)
    afs = _get_afs(db)
    try:
        sk = SkillStore(afs.conn)
        try:
            sk.record_outcome(skill_id, eff_success, agent_id=agent,
                              quality=quality)
        except ValueError as e:
            if _json_err(ctx, str(e)):
                return
            console.print(f"[red]{e}[/red]")
            ctx.exit(1)
            return
        result = {"skill_id": skill_id, "success": eff_success,
                  "quality": quality}
        if _json_out(ctx, result):
            return
        q = f", quality={quality}" if quality is not None else ""
        console.print(f"[green]Outcome recorded[/green]  skill #{skill_id}  "
                      f"success={eff_success}{q}")
    finally:
        afs.close()


@skills_group.command("delete")
@click.argument("skill_id", type=int)
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def skills_delete(ctx, skill_id: int, db: str):
    """Delete a skill by ID."""
    from kaos.skills import SkillStore
    afs = _get_afs(db)
    try:
        sk = SkillStore(afs.conn)
        removed = sk.delete(skill_id)
        result = {"skill_id": skill_id, "deleted": removed}
        if _json_out(ctx, result):
            return
        if removed:
            console.print(f"[green]Skill #{skill_id} deleted[/green]")
        else:
            console.print(f"[yellow]Skill #{skill_id} not found[/yellow]")
    finally:
        afs.close()


def _resolve_identifier(conn, kind: str, identifier: str) -> int | None:
    """Accept either a numeric id or a name/key and return the integer id."""
    if identifier.isdigit():
        return int(identifier)
    if kind == "skill":
        row = conn.execute(
            "SELECT skill_id FROM agent_skills WHERE name = ?",
            (identifier,),
        ).fetchone()
    elif kind == "memory":
        row = conn.execute(
            "SELECT memory_id FROM memory WHERE key = ?",
            (identifier,),
        ).fetchone()
    else:
        return None
    return int(row[0]) if row else None


@cli.group("dream")
def dream_group():
    """Neuroplasticity cycle — replay events, score entities, write a digest."""


@dream_group.command("run")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--dry-run/--apply", default=True,
              help="dry-run (default) = no DB mutations beyond the dream_runs "
                   "row; apply = also upsert episode_signals")
@click.option("--since", "since_ts", default=None,
              help="ISO timestamp; only replay agents created at/after this")
@click.option("--digest-dir", default=None,
              help="Where to write the markdown digest (default: Dreams/ next to DB)")
@click.option("--print-digest/--no-print-digest", default=True,
              help="Print the digest to stdout (default on)")
@click.pass_context
def dream_run(ctx, db: str, dry_run: bool, since_ts: str, digest_dir: str,
              print_digest: bool):
    """Run one dream cycle (replay + weights + narrative)."""
    from kaos.dream import DreamCycle
    if not Path(db).exists():
        msg = f"Database not found: {db}"
        if _json_err(ctx, msg):
            return
        console.print(f"[red]{msg}[/red]")
        ctx.exit(1)
        return

    afs = _get_afs(db)
    try:
        default_dir = Path(db).resolve().parent / "Dreams"
        cycle = DreamCycle(afs, digest_dir=digest_dir or default_dir)
        result = cycle.run(dry_run=dry_run, since_ts=since_ts)
    finally:
        afs.close()

    if _json_out(ctx, result.summary()):
        return

    console.print(
        f"[green]\u2714 Dream finished[/green]  "
        f"run_id=[cyan]{result.run_id}[/cyan]  "
        f"mode=[cyan]{result.mode}[/cyan]  "
        f"episodes=[cyan]{result.episodes}[/cyan]  "
        f"skills=[cyan]{result.skills_scored}[/cyan]  "
        f"memories=[cyan]{result.memories_scored}[/cyan]  "
        f"({result.phase_timings_ms.get('total_ms', 0)}ms)"
    )
    if result.digest_path:
        console.print(f"  Digest: [dim]{result.digest_path}[/dim]")
    if print_digest:
        console.print("")
        console.print(result.digest_markdown)


@dream_group.command("runs")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--limit", default=20, help="Number of past runs to list")
@click.pass_context
def dream_runs(ctx, db: str, limit: int):
    """List recent dream runs."""
    from kaos.dream.cycle import list_runs
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db, create=False)
    try:
        runs = list_runs(afs.conn, limit=limit)
    finally:
        afs.close()
    if _json_out(ctx, runs):
        return
    if not runs:
        console.print("[yellow]No dream runs yet.[/yellow]")
        return
    for r in runs:
        console.print(
            f"[cyan]#{r['run_id']}[/cyan]  {r['started_at']}  "
            f"[dim]{r['mode']}[/dim]  "
            f"episodes={r['episodes']} skills={r['skills_scored']} "
            f"memories={r['memories_scored']}"
        )


@dream_group.command("related")
@click.argument("kind", type=click.Choice(["skill", "memory"]))
@click.argument("identifier")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--limit", default=10, help="Max related entities to show")
@click.pass_context
def dream_related(ctx, kind: str, identifier: str, db: str, limit: int):
    """Show entities strongly associated with SKILL|MEMORY by name or id."""
    from kaos.dream.phases.associations import related
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db, create=False)
    try:
        ent_id = _resolve_identifier(afs.conn, kind, identifier)
        if ent_id is None:
            msg = f"{kind} not found: {identifier}"
            if _json_err(ctx, msg):
                return
            console.print(f"[red]{msg}[/red]")
            ctx.exit(1)
            return
        edges = related(afs.conn, kind, ent_id, limit=limit)
    finally:
        afs.close()

    if _json_out(ctx, [
        {
            "kind": e.kind_b, "id": e.id_b, "label": e.label_b,
            "weight": e.decayed_weight, "uses": e.uses,
            "last_seen": e.last_seen,
        } for e in edges
    ]):
        return
    if not edges:
        console.print(f"[yellow]No associations yet for {kind} '{identifier}'[/yellow]")
        return
    console.print(f"[bold]{len(edges)} associations[/bold] for {kind} [cyan]{identifier}[/cyan]:")
    for e in edges:
        console.print(
            f"  [dim]{e.kind_b}[/dim]  [cyan]{e.label_b}[/cyan]  "
            f"weight=[green]{e.decayed_weight:.2f}[/green]  uses={e.uses}"
        )


@dream_group.command("consolidate")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--apply/--dry-run", default=False,
              help="--apply executes safe proposals (prune/promote). "
                   "Merges are never auto-applied.")
@click.pass_context
def dream_consolidate(ctx, db: str, apply: bool):
    """Identify (and optionally execute) structural consolidation proposals."""
    from kaos.dream.phases.consolidation import run as run_consolidation
    from kaos.dream.phases.policies import run as run_policies
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db)
    try:
        cons = run_consolidation(afs.conn, dry_run=not apply,
                                 trigger_reason="manual")
        pol = run_policies(afs.conn, dry_run=not apply)
    finally:
        afs.close()

    payload = {
        "mode": "apply" if apply else "dry_run",
        "consolidation": {
            "total": len(cons.proposals),
            "promoted": cons.promoted,
            "pruned": cons.pruned,
            "merge_candidates": cons.merge_candidates,
            "applied": cons.applied,
        },
        "policies": {
            "promoted": pol.total_promoted,
            "existing_skipped": pol.skipped_existing,
        },
    }
    if _json_out(ctx, payload):
        return
    console.print(f"[bold]Consolidation ({'apply' if apply else 'dry_run'})[/bold]")
    console.print(f"  {cons.promoted} promote, {cons.pruned} prune, "
                  f"{cons.merge_candidates} merge candidates "
                  f"\u2192 applied [green]{cons.applied}[/green]")
    for p in cons.proposals[:12]:
        marker = {"promote": "\u2191", "prune": "\u2193",
                  "merge": "=", "split": "\u2502"}.get(p.kind, "-")
        applied = " [green](applied)[/green]" if p.applied else ""
        console.print(f"  {marker} {p.kind}: {p.rationale}{applied}")
    if pol.total_promoted or pol.skipped_existing:
        console.print("\n[bold]Policies[/bold]")
        console.print(f"  promoted {pol.total_promoted}  "
                      f"skipped {pol.skipped_existing} (already known)")


@dream_group.command("localize")
@click.argument("agent_id")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def dream_localize(ctx, agent_id: str, db: str):
    """Find the earliest decisive error in a failed agent's trajectory.

    The visible error is rarely the root cause. This reconstructs the
    agent's tool_calls + shared_log timeline and points at the step where
    the outcome was effectively decided.
    """
    from kaos.dream.phases.localize import localize
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db)
    try:
        cs = localize(afs.conn, agent_id)
    finally:
        afs.close()
    if cs is None:
        if _json_out(ctx, {"agent_id": agent_id, "critical_step": None}):
            return
        console.print(f"[yellow]No failure found in {agent_id}'s "
                       f"trajectory — nothing to localize.[/yellow]")
        return
    payload = {
        "agent_id": cs.agent_id,
        "log_position": cs.log_position,
        "tool_call_id": cs.tool_call_id,
        "rationale": cs.rationale,
        "method": cs.method,
        "confidence": cs.confidence,
    }
    if _json_out(ctx, payload):
        return
    console.print(f"[bold]Critical step[/bold] for [cyan]{agent_id}[/cyan]")
    console.print(f"  position: {cs.log_position}  "
                  f"method: {cs.method}  "
                  f"confidence: {cs.confidence:.2f}")
    if cs.tool_call_id:
        console.print(f"  tool_call: {cs.tool_call_id}")
    console.print(f"  [dim]{cs.rationale}[/dim]")


@dream_group.command("merges")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--accept", type=int, default=None,
              help="Accept the merge with this proposal_id")
@click.option("--reject", type=int, default=None,
              help="Reject the merge with this proposal_id")
@click.option("--keep", type=int, default=None,
              help="When accepting: which skill_id to keep (default: lower id)")
@click.option("--reason", default=None,
              help="When rejecting: short rationale stored on the proposal")
@click.option("--limit", default=20, help="Max pending merges to list")
@click.pass_context
def dream_merges(ctx, db: str, accept: int, reject: int, keep: int,
                 reason: str, limit: int):
    """List pending merge proposals; accept or reject by proposal_id.

    Merge proposals are never auto-applied — an operator reviews them and
    runs one of:

        kaos dream merges --accept 7
        kaos dream merges --reject 9 --reason "serve different callers"
    """
    from kaos.dream.phases.consolidation import (
        accept_merge, list_pending_merges, reject_merge,
    )
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    if accept is not None and reject is not None:
        msg = "--accept and --reject are mutually exclusive"
        if _json_err(ctx, msg):
            return
        console.print(f"[red]{msg}[/red]")
        ctx.exit(1)
        return

    afs = _get_afs(db)
    try:
        if accept is not None:
            result = accept_merge(afs.conn, accept, keep_skill_id=keep)
        elif reject is not None:
            result = reject_merge(afs.conn, reject, reason=reason)
        else:
            result = {"pending": list_pending_merges(afs.conn, limit=limit)}
    finally:
        afs.close()

    if _json_out(ctx, result):
        return

    if "error" in result:
        console.print(f"[red]{result['error']}[/red]")
        ctx.exit(1)
        return
    if accept is not None:
        console.print(f"[bold green]Merge applied[/bold green]  "
                      f"proposal #{result['proposal_id']}")
        console.print(f"  kept skill #{result['kept_skill_id']}, "
                      f"retired skill #{result['retired_skill_id']}")
        console.print(f"  migrated {result['uses_migrated']} uses "
                      f"({result['successes_migrated']} successful)")
        return
    if reject is not None:
        console.print(f"[yellow]Merge rejected[/yellow]  "
                      f"proposal #{result['proposal_id']}")
        return

    pending = result.get("pending", [])
    if not pending:
        console.print("[dim]No pending merge proposals.[/dim]")
        return
    console.print(f"[bold]{len(pending)} pending merge proposal(s)[/bold]")
    for p in pending:
        ids = p.get("targets", {}).get("skill_ids", [])
        console.print(
            f"  [cyan]#{p['proposal_id']}[/cyan]  "
            f"skills {ids}  "
            f"[dim]{p.get('created_at', '')}[/dim]"
        )
        if p.get("rationale"):
            console.print(f"    {p['rationale']}")


@dream_group.command("diagnose")
@click.argument("fp_id", type=int)
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--category",
              type=click.Choice(["transient", "config", "code", "infra", "unknown"]),
              help="Manually set the category (overrides heuristic diagnosis)")
@click.option("--root-cause", help="Human-readable root cause description")
@click.option("--action", help="Suggested action")
@click.pass_context
def dream_diagnose(ctx, fp_id: int, db: str, category: str, root_cause: str,
                   action: str):
    """Show or set the diagnosis for a failure fingerprint."""
    import sqlite3 as _sq
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db)
    try:
        if category:
            from kaos.dream.phases.failures import set_category
            ok = set_category(afs.conn, fp_id, category=category,
                              root_cause=root_cause,
                              suggested_action=action)
            if not ok:
                msg = f"fp_id {fp_id} not found"
                if _json_err(ctx, msg):
                    return
                console.print(f"[red]{msg}[/red]")
                ctx.exit(1)
                return

        conn = afs.conn
        conn.row_factory = _sq.Row
        row = conn.execute(
            "SELECT fp_id, fingerprint, tool_name, example_error, count, "
            "category, root_cause, suggested_action, diagnostic_method, "
            "diagnosed_at, fix_attempts, fix_success_count, fix_summary "
            "FROM failure_fingerprints WHERE fp_id = ?",
            (fp_id,),
        ).fetchone()
    finally:
        afs.close()

    if row is None:
        msg = f"fp_id {fp_id} not found"
        if _json_err(ctx, msg):
            return
        console.print(f"[red]{msg}[/red]")
        ctx.exit(1)
        return

    payload = dict(row)
    if _json_out(ctx, payload):
        return

    console.print(f"[bold cyan]Fingerprint #{fp_id}[/bold cyan]  "
                  f"tool=[magenta]{payload['tool_name']}[/magenta]  "
                  f"count={payload['count']}")
    console.print(f"  error:    [dim]{payload['example_error']}[/dim]")
    console.print(f"  category: [yellow]{payload['category']}[/yellow]  "
                  f"(method: {payload.get('diagnostic_method') or 'not diagnosed'})")
    if payload["root_cause"]:
        console.print(f"  cause:    {payload['root_cause']}")
    if payload["suggested_action"]:
        console.print(f"  action:   {payload['suggested_action']}")
    attempts = payload.get("fix_attempts", 0) or 0
    if attempts:
        rate = (payload.get("fix_success_count", 0) or 0) / attempts
        console.print(f"  fix:      "
                      f"{payload.get('fix_success_count', 0)}/{attempts} = "
                      f"{rate * 100:.0f}% success rate")


@dream_group.command("fix-outcome")
@click.argument("fp_id", type=int)
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--succeeded/--failed", required=True,
              help="Did applying the known fix actually resolve the error?")
@click.pass_context
def dream_fix_outcome(ctx, fp_id: int, db: str, succeeded: bool):
    """Record whether a previously-suggested fix actually worked.

    Agents should call this after trying a known fix. If the fix's
    success rate drops below 50% after 5+ attempts, it auto-downgrades
    so future agents stop applying a broken suggestion.
    """
    from kaos.dream.phases.failures import record_fix_outcome
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db)
    try:
        result = record_fix_outcome(afs.conn, fp_id, succeeded=succeeded)
    finally:
        afs.close()
    if _json_out(ctx, result):
        return
    console.print(f"[bold]Fix outcome recorded[/bold]  fp_id={fp_id}")
    console.print(f"  attempts: {result.get('fix_attempts')}  "
                  f"successes: {result.get('fix_success_count')}  "
                  f"rate: {(result.get('fix_success_rate') or 0) * 100:.0f}%")
    if result.get("downgraded"):
        console.print("  [yellow]Fix DOWNGRADED \u2014 success rate below "
                      "threshold. Future agents won't get this suggestion.[/yellow]")


@dream_group.command("systemic")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--ack", type=int, default=None,
              help="Acknowledge alert by ID (marks as seen but not resolved)")
@click.option("--resolve", type=int, default=None,
              help="Mark alert as resolved by ID")
@click.option("--by", default=None,
              help="Who's acking/resolving (stored in acked_by/resolved_by)")
@click.pass_context
def dream_systemic(ctx, db: str, ack: int, resolve: int, by: str):
    """List active systemic alerts; ack/resolve by ID."""
    from kaos.dream.phases.failures import (
        ack_alert, list_active_alerts, resolve_alert,
    )
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db)
    try:
        if ack is not None:
            ok = ack_alert(afs.conn, ack, acked_by=by)
            if _json_out(ctx, {"alert_id": ack, "acked": ok}):
                return
            console.print(f"{'acked' if ok else 'not found'}: alert #{ack}")
            return
        if resolve is not None:
            ok = resolve_alert(afs.conn, resolve, resolved_by=by)
            if _json_out(ctx, {"alert_id": resolve, "resolved": ok}):
                return
            console.print(f"{'resolved' if ok else 'not found'}: alert #{resolve}")
            return
        alerts = list_active_alerts(afs.conn)
    finally:
        afs.close()

    if _json_out(ctx, alerts):
        return
    if not alerts:
        console.print("[green]No active systemic alerts.[/green]")
        return
    console.print(f"[bold red]{len(alerts)} active systemic alert(s)[/bold red]")
    for a in alerts:
        acked = f" [dim](acked by {a['acked_by'] or '?'})[/dim]" if a.get("acked_at") else ""
        console.print(
            f"  [cyan]#{a['alert_id']}[/cyan]  "
            f"detected {a['detected_at']}  "
            f"[yellow]{a['agent_count']} agents[/yellow] hit "
            f"`{a['tool_name']}` in {a['window_seconds']}s{acked}"
        )
        if a.get("root_cause"):
            console.print(f"    cause: {a['root_cause']}")


@dream_group.command("failures")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--min-count", default=2, help="Only show fingerprints seen N+ times")
@click.option("--taxonomy-class",
              type=click.Choice(["memory", "reflection", "planning",
                                 "action", "system", "unknown"]),
              default=None,
              help="Filter to one reasoning-class taxonomy bucket (v0.8.3)")
@click.pass_context
def dream_failures(ctx, db: str, min_count: int, taxonomy_class: str | None):
    """List recurring failure fingerprints."""
    from kaos.dream.phases.failures import run as run_failures
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db, create=False)
    try:
        report = run_failures(afs.conn, min_count_for_recurring=min_count)
    finally:
        afs.close()
    # Also fetch category + taxonomy info per fp_id. taxonomy_* columns
    # arrived in v8; fall back gracefully on older databases.
    import sqlite3 as _sq
    afs2 = _get_afs(db, create=False)
    try:
        conn = afs2.conn
        conn.row_factory = _sq.Row
        try:
            cat_rows = {
                r["fp_id"]: dict(r) for r in conn.execute(
                    "SELECT fp_id, category, root_cause, suggested_action, "
                    "taxonomy_class, taxonomy_subclass "
                    "FROM failure_fingerprints"
                ).fetchall()
            }
        except _sq.OperationalError:
            cat_rows = {
                r["fp_id"]: dict(r) for r in conn.execute(
                    "SELECT fp_id, category, root_cause, suggested_action "
                    "FROM failure_fingerprints"
                ).fetchall()
            }
    finally:
        afs2.close()

    recurring = report.recurring
    if taxonomy_class is not None:
        recurring = [
            e for e in recurring
            if (cat_rows.get(e.fp_id, {}).get("taxonomy_class")
                == taxonomy_class)
        ]

    payload = []
    for e in recurring:
        info = cat_rows.get(e.fp_id, {})
        payload.append({
            "fp_id": e.fp_id, "fingerprint": e.fingerprint,
            "tool": e.tool_name, "count": e.count,
            "category": info.get("category", "unknown"),
            "taxonomy_class": info.get("taxonomy_class"),
            "taxonomy_subclass": info.get("taxonomy_subclass"),
            "root_cause": info.get("root_cause"),
            "suggested_action": info.get("suggested_action"),
            "has_fix": bool(e.fix_summary or e.fix_skill_id),
            "example": e.example_error,
            "last_seen": e.last_seen,
        })
    if _json_out(ctx, payload):
        return
    if not recurring:
        if taxonomy_class:
            console.print(f"[yellow]No recurring failures in taxonomy "
                          f"'{taxonomy_class}'[/yellow]")
        else:
            console.print("[yellow]No recurring failures[/yellow]")
        return
    console.print(f"[bold]{report.total_fingerprints} distinct failure fingerprints[/bold] "
                  f"({len(recurring)} shown):")
    for e in recurring:
        info = cat_rows.get(e.fp_id, {})
        category = info.get("category") or "unknown"
        cat_colour = {"infra": "red", "config": "yellow", "code": "magenta",
                      "transient": "cyan", "unknown": "white"}.get(category, "white")
        tax = info.get("taxonomy_class")
        tax_str = f" [blue]\u29bf{tax}[/blue]" if tax else ""
        fix = "[green](has fix)[/green]" if e.fix_summary or e.fix_skill_id else ""
        console.print(f"  [cyan]#{e.fp_id}[/cyan] "
                      f"[{cat_colour}]{category}[/{cat_colour}]{tax_str} "
                      f"`{e.fingerprint}` "
                      f"{e.tool_name or '?'} \u00d7{e.count} {fix}")
        if info.get("root_cause"):
            console.print(f"    cause: {info['root_cause']}")
        elif e.example_error:
            console.print(f"    [dim]{e.example_error[:100]}[/dim]")


@dream_group.command("show")
@click.argument("run_id", type=int)
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def dream_show(ctx, run_id: int, db: str):
    """Show the digest and metadata for a past dream run."""
    from kaos.dream.cycle import get_run
    if not Path(db).exists():
        if _json_err(ctx, f"Database not found: {db}"):
            return
        console.print(f"[red]Database not found: {db}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db, create=False)
    try:
        run = get_run(afs.conn, run_id)
    finally:
        afs.close()
    if run is None:
        if _json_err(ctx, f"Run {run_id} not found"):
            return
        console.print(f"[yellow]Run #{run_id} not found[/yellow]")
        ctx.exit(1)
        return
    if _json_out(ctx, run):
        return
    console.print(f"[bold cyan]Dream run #{run_id}[/bold cyan]  ({run['mode']})")
    console.print(f"  Started:  {run['started_at']}")
    console.print(f"  Finished: {run['finished_at']}")
    console.print(f"  Window:   {run['since_ts'] or 'all-time'}")
    console.print(f"  Episodes: {run['episodes']}  "
                  f"Skills: {run['skills_scored']}  "
                  f"Memories: {run['memories_scored']}")
    console.print(f"  Timings:  {run['phase_timings']}")
    if run.get("digest_path"):
        p = Path(run["digest_path"])
        if p.exists():
            console.print("")
            console.print(p.read_text(encoding="utf-8"))
        else:
            console.print(f"  [yellow]Digest file not found on disk: {p}[/yellow]")


@cli.group("ideal-state")
def isa_group():
    """Ideal State Artifacts — declare what 'done' looks like upfront,
    verify per-criterion at completion (v0.8.3)."""


@isa_group.command("create")
@click.argument("title")
@click.option("--agent", required=True, help="Owning agent id")
@click.option("--summary", default="", help="One-line 'done' summary")
@click.option("--criterion", "-c", "criteria", multiple=True, required=True,
              help="A criterion (repeat for several)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def isa_create(ctx, title: str, agent: str, summary: str,
               criteria: tuple, db: str):
    """Create an ISA with one or more criteria.

    Example:
        kaos ideal-state create "Ship refund endpoint" --agent a1 \\
            -c "returns 201 on valid input" \\
            -c "duplicate request is idempotent"
    """
    from kaos.ideal_state import IdealStateStore
    afs = _get_afs(db)
    try:
        store = IdealStateStore(afs.conn)
        try:
            isa_id = store.create(agent, title, summary or title,
                                  [{"criterion": c} for c in criteria])
        except ValueError as e:
            if _json_err(ctx, str(e)):
                return
            console.print(f"[red]{e}[/red]")
            ctx.exit(1)
            return
        result = {"isa_id": isa_id, "title": title,
                  "criteria": len(criteria)}
        if _json_out(ctx, result):
            return
        console.print(f"[green]ISA #{isa_id}[/green] created — "
                      f"{len(criteria)} criteria")
    finally:
        afs.close()


@isa_group.command("mark")
@click.argument("isc_id", type=int)
@click.option("--passed", "status", flag_value="passed")
@click.option("--failed", "status", flag_value="failed")
@click.option("--skipped", "status", flag_value="skipped")
@click.option("--taxonomy", default=None,
              help="When --failed: reasoning-class (Track B1)")
@click.option("--reason", default=None, help="Optional note")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def isa_mark(ctx, isc_id: int, status: str, taxonomy: str, reason: str,
             db: str):
    """Mark a single criterion passed / failed / skipped."""
    from kaos.ideal_state import IdealStateStore
    if not status:
        msg = "specify one of --passed / --failed / --skipped"
        if _json_err(ctx, msg):
            return
        console.print(f"[red]{msg}[/red]")
        ctx.exit(1)
        return
    afs = _get_afs(db)
    try:
        store = IdealStateStore(afs.conn)
        store.mark(isc_id, status, failure_taxonomy=taxonomy, note=reason)
        if _json_out(ctx, {"isc_id": isc_id, "status": status}):
            return
        console.print(f"[green]ISC #{isc_id}[/green] -> {status}")
    finally:
        afs.close()


@isa_group.command("show")
@click.argument("isa_id", type=int)
@click.option("--finalize", is_flag=True,
              help="Compute + persist overall status before showing")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def isa_show(ctx, isa_id: int, finalize: bool, db: str):
    """Show an ISA and its criteria."""
    from kaos.ideal_state import IdealStateStore
    afs = _get_afs(db, create=False)
    try:
        store = IdealStateStore(afs.conn)
        if finalize:
            store.finalize(isa_id)
        isa = store.get(isa_id)
        if isa is None:
            if _json_err(ctx, f"ISA {isa_id} not found"):
                return
            console.print(f"[red]ISA {isa_id} not found[/red]")
            ctx.exit(1)
            return
        if _json_out(ctx, isa.to_dict()):
            return
        q = isa.quality
        console.print(f"[bold]ISA #{isa.isa_id}[/bold] {isa.title}  "
                      f"[dim]({isa.overall_status or 'pending'})[/dim]")
        console.print(f"  {isa.summary}")
        if q is not None:
            console.print(f"  quality: [cyan]{q:.2f}[/cyan]")
        for c in isa.criteria:
            colour = {"passed": "green", "failed": "red",
                      "skipped": "yellow"}.get(c.status, "white")
            tx = f" [blue]⦿{c.failure_taxonomy}[/blue]" if c.failure_taxonomy else ""
            console.print(f"  [{colour}]{c.status:>7}[/{colour}] "
                          f"#{c.isc_id} {c.criterion}{tx}")
    finally:
        afs.close()


@isa_group.command("list")
@click.option("--agent", default=None, help="Filter by agent")
@click.option("--open", "open_only", is_flag=True,
              help="Only ISAs still pending")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def isa_list(ctx, agent: str, open_only: bool, db: str):
    """List ISAs."""
    from kaos.ideal_state import IdealStateStore
    afs = _get_afs(db, create=False)
    try:
        store = IdealStateStore(afs.conn)
        isas = (store.list_open(agent) if open_only
                else store.list_all(agent))
        payload = [{"isa_id": i.isa_id, "title": i.title,
                    "status": i.overall_status,
                    "criteria": len(i.criteria),
                    "quality": i.quality} for i in isas]
        if _json_out(ctx, payload):
            return
        if not isas:
            console.print("[dim]No ISAs.[/dim]")
            return
        for i in isas:
            st = i.overall_status or "pending"
            console.print(f"  [cyan]#{i.isa_id}[/cyan] [{st}] "
                          f"{i.title}  ({len(i.criteria)} criteria)")
    finally:
        afs.close()


@cli.group("obsidian")
def obsidian_group():
    """Export a KAOS database to an Obsidian-compatible markdown vault."""


@obsidian_group.command("export")
@click.option("--vault", required=True, type=click.Path(),
              help="Path to the vault directory (created if missing)")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.option("--clean", is_flag=True, default=False,
              help="Wipe generated directories/files before export (preserves "
                   ".obsidian/workspace* and any hand-written notes outside "
                   "the owned folders).")
@click.pass_context
def obsidian_export(ctx, vault: str, db: str, clean: bool):
    """Render agents, skills, memory, checkpoints, and the shared log as a vault."""
    from kaos.obsidian import VaultExporter

    if not Path(db).exists():
        msg = f"Database not found: {db}"
        if _json_err(ctx, msg):
            return
        console.print(f"[red]{msg}[/red]")
        ctx.exit(1)
        return

    exporter = VaultExporter(db_path=db, vault_path=vault)
    stats = exporter.export_all(clean=clean)

    result = {
        "vault": str(exporter.vault_path),
        "db": db,
        "agents": stats.agents,
        "skills": stats.skills,
        "memories": stats.memories,
        "checkpoints": stats.checkpoints,
        "log_entries": stats.log_entries,
        "files_written": stats.files_written,
    }
    if _json_out(ctx, result):
        return
    console.print(f"[green]\u2714 Vault exported:[/green] {exporter.vault_path}")
    console.print(
        f"  {stats.agents} agents  \u00b7  {stats.skills} skills  \u00b7  "
        f"{stats.memories} memories  \u00b7  {stats.checkpoints} checkpoints  \u00b7  "
        f"{stats.log_entries} log entries"
    )
    console.print(f"  [dim]{stats.files_written} files written[/dim]")
    console.print(
        "\n  Open the folder in Obsidian: "
        "[cyan]Manage Vaults \u2192 Open folder as vault \u2192 select the path above[/cyan]"
    )


@obsidian_group.command("info")
@click.option("--db", default=DEFAULT_DB, help="Database file path")
@click.pass_context
def obsidian_info(ctx, db: str):
    """Preview what would be exported without writing anything."""
    import sqlite3 as _sqlite3
    if not Path(db).exists():
        msg = f"Database not found: {db}"
        if _json_err(ctx, msg):
            return
        console.print(f"[red]{msg}[/red]")
        ctx.exit(1)
        return

    conn = _sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = _sqlite3.Row
    try:
        counts: dict[str, int] = {}
        for table, label in [
            ("agents", "agents"),
            ("agent_skills", "skills"),
            ("memory", "memories"),
            ("checkpoints", "checkpoints"),
            ("shared_log", "log_entries"),
        ]:
            try:
                counts[label] = conn.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
            except _sqlite3.OperationalError:
                counts[label] = 0
    finally:
        conn.close()

    if _json_out(ctx, counts):
        return
    console.print(f"[bold]Export preview for[/bold] {db}")
    for key, n in counts.items():
        console.print(f"  {key:<14} {n}")


@cli.command("plugins")
@click.pass_context
def plugins_cmd(ctx):
    """List installed KAOS plugins (entry-point group 'kaos.plugins')."""
    from kaos.plugins import get_registry
    reg = get_registry()
    data = {
        "loaded": reg.loaded,
        "errors": reg.errors,
        "providers": sorted(reg.providers),
        "benchmarks": sorted(reg.benchmarks),
        "mcp_tools": sorted(
            t["name"] for pack in reg.mcp_tool_packs for t in pack.tools
        ),
        "fleet_adapters": sorted(reg.fleet_adapters),
        "dream_phases": sorted(reg.dream_phases),
    }
    if _json_out(ctx, data):
        return
    if not reg.loaded and not reg.errors:
        console.print(
            "No plugins installed. A plugin is any package exposing an "
            "entry point in the [bold]kaos.plugins[/bold] group."
        )
        return
    for name in reg.loaded:
        console.print(f"[green]loaded[/green]  {name}")
    for name, err in reg.errors.items():
        console.print(f"[red]failed[/red]  {name}: {err}")
    for label, items in [
        ("providers", data["providers"]),
        ("benchmarks", data["benchmarks"]),
        ("mcp tools", data["mcp_tools"]),
        ("fleet adapters", data["fleet_adapters"]),
        ("dream phases", data["dream_phases"]),
    ]:
        if items:
            console.print(f"  {label}: {', '.join(items)}")


# the coding harness: up / chat / consensus / lessons / sessions
from kaos.cli.harness import register as _register_harness  # noqa: E402

_register_harness(cli)


def main() -> None:
    """Console-script entry point (v2.0).

    Turns a missing optional dependency into one actionable install line
    instead of a traceback — G1.2 of the v0.11/v2.0 adoption roadmap.
    """
    from kaos._extras import MissingExtraError
    try:
        cli()
    except MissingExtraError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
