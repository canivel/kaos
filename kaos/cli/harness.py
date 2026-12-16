"""CLI for the coding harness: up, chat, consensus, lessons, sessions."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from kaos.harness import connector_catalog as _catalog
from kaos.harness import connectors as _connectors
from kaos.harness import hooks as _hooks

console = Console()


# ── shared helpers ──────────────────────────────────────────────────


def default_db() -> str:
    """Harness sessions happen inside other people's repositories, so the
    default database is the user-level one — never a kaos.db dropped into the
    project. An explicit KAOS_DB or an existing ./kaos.db still wins."""
    if os.environ.get("KAOS_DB"):
        return os.environ["KAOS_DB"]
    if Path("./kaos.db").exists():
        return "./kaos.db"
    home = Path(os.environ.get("KAOS_HOME", Path.home() / ".kaos"))
    home.mkdir(parents=True, exist_ok=True)
    return str(home / "kaos.db")


def load_config(path: str | None) -> dict:
    for cand in (path, os.environ.get("KAOS_CONFIG"), "./kaos.yaml",
                 str(Path(os.environ.get("KAOS_HOME", Path.home() / ".kaos")) / "kaos.yaml")):
        if cand and Path(cand).exists():
            import yaml
            with open(cand) as f:
                data = yaml.safe_load(f) or {}
            data["_path"] = cand
            if (data.get("harness") or {}).get("web_search") is False:
                os.environ.setdefault("KAOS_WEB_SEARCH", "0")     # the person's opt-out
            if (data.get("harness") or {}).get("stream") is False:
                os.environ.setdefault("KAOS_STREAM", "0")         # replies in one piece
            lsp = (data.get("harness") or {}).get("lsp")
            if lsp is False:
                os.environ.setdefault("KAOS_LSP", "0")            # the person's opt-out
            elif isinstance(lsp, dict) and lsp.get("wait") is not None:
                os.environ.setdefault("KAOS_LSP_WAIT", str(lsp["wait"]))
            from kaos.harness import hostos
            hostos.configure(data)                 # harness.shell (used on Windows)
            return data
    return {}


def get_router(config: dict, agent: str | None = None):
    """Models for the KAOS agent: kaos.yaml if it has any, else what this
    machine already offers (see kaos.harness.models). ``agent`` may name a
    model (``native:codex:default``) that is then made available."""
    from kaos.harness.models import router_for
    want = agent.split(":", 1)[1] if agent and agent.startswith("native:") else None
    try:
        return router_for(config, want)
    except ImportError as e:
        # no [router] extra: say how to get it instead of "needs a model router"
        raise click.ClickException(
            "The KAOS agent needs one more package to reach a model. Install it with:\n"
            "  pip install 'kaos-harness[router]'\n"
            f"({e})") from e


def pick_agent(config: dict, requested: str | None) -> str:
    from kaos.harness.acp import detect_agents
    if requested:
        return requested
    preferred = (config.get("harness") or {}).get("default_agent")
    if preferred:
        return preferred
    # the KAOS agent is the default whenever it has a model to run on
    from kaos.harness.models import describe
    try:
        if describe(config):
            return "native"
    except ImportError:
        pass
    for a in detect_agents(config):
        if a["available"]:
            return a["name"]
    raise click.ClickException(
        "No agent found. Install and log in to one of: Claude Code (`claude`), "
        "Codex CLI (`codex`), Gemini CLI (`gemini`), opencode — or configure "
        "models in kaos.yaml and use --agent native. Run `kaos up` to check.")


def _afs(db: str | None):
    from kaos.core import Kaos
    return Kaos(db_path=db or default_db())


def _as_json(ctx) -> bool:
    return bool(ctx.obj and ctx.obj.get("json"))


# ── kaos up ─────────────────────────────────────────────────────────


@click.command("up")
@click.option("--config-file", default=None, help="kaos.yaml path")
@click.pass_context
def up(ctx, config_file):
    """Show which agents, logins and sandbox this machine has."""
    from kaos.harness.acp import detect_agents
    from kaos.harness.workspace import detect_sandbox
    config = load_config(config_file)
    agents = detect_agents(config)
    data = {"agents": agents, "sandbox": detect_sandbox(), "db": default_db(),
            "native_models": sorted((config.get("models") or {}).keys()),
            "default_agent": None,
            "config": config.get("_path")}
    if _as_json(ctx):
        click.echo(json.dumps(data, indent=2))
        return
    t = Table(title="Agents (bring your own — KAOS never handles their logins)")
    t.add_column("agent")
    t.add_column("status")
    t.add_column("launch command", overflow="fold")
    for a in agents:
        status = "[green]ready[/green]" if a["available"] \
            else f"[dim]missing {escape(str(a['missing']))}[/dim]"
        t.add_row(a["name"], status, escape(a["command"]))
    from kaos.harness import models as _models
    try:
        order = _models.order(config) if _models.describe(config) else []
    except ImportError:
        order = []
    if order:
        t.add_row("native", "[green]ready[/green]",
                  "the KAOS agent, thinking with " + " → ".join(
                      escape(_models.label(n)) for n in order) + "  (kaos models)")
    else:
        t.add_row("native", "[dim]no model yet[/dim]",
                  "sign in to Claude Code, Codex or Gemini, or set ANTHROPIC_API_KEY")
    console.print(t)
    sb = data["sandbox"]
    console.print(f"sandbox: {'[green]' + sb + '[/green]' if sb != 'none' else '[yellow]none — commands run unsandboxed[/yellow]'}")
    console.print(f"database: {data['db']}")
    ready = [a["name"] for a in agents if a["available"]]
    if order or ready:
        try:
            first = pick_agent(config, None)
        except click.ClickException:
            first = ready[0]
        console.print(f"\nStart a session:  [bold]kaos chat[/bold]  "
                      f"(uses {'the KAOS agent' if first == 'native' else first}; "
                      "pick another with -a)")
        if len(ready) > 1:
            console.print(f"Race two agents:  [bold]kaos consensus \"<task>\" "
                          f"--agents {ready[0]},{ready[1]} --verify \"<test cmd>\"[/bold]")
    else:
        console.print("\n[yellow]No agent is ready.[/yellow] Install one and log in "
                      "with its own CLI, then run `kaos up` again.")


# ── rendering a session stream ──────────────────────────────────────


class StreamPrinter:
    """Prints session events as they arrive."""

    def __init__(self, prefix: str = "", quiet_text: bool = False):
        self.prefix = prefix
        self.quiet_text = quiet_text
        self._mid_line = False

    def _nl(self):
        if self._mid_line:
            sys.stdout.write("\n")
            self._mid_line = False

    def __call__(self, ev) -> None:
        d = ev.data
        if ev.type == "text":
            if self.quiet_text:
                return
            sys.stdout.write(d["text"])
            sys.stdout.flush()
            self._mid_line = not d["text"].endswith("\n")
        elif ev.type == "text_discard":
            if not self.quiet_text:
                self._nl()
                console.print("[dim](that partial reply is discarded; the answer starts again)[/dim]")
        elif ev.type == "connectors":
            for line in _connectors.status_lines(d["connectors"]):
                console.print(f"[dim]{escape(line)}[/dim]")
        elif ev.type == "retry":
            from kaos.router.resilience import retry_note
            console.print(f"[dim]{retry_note(d)}[/dim]")
        elif ev.type == "project_check":
            self._nl()
            if d.get("note"):
                console.print(escape(d["note"]))
            if d.get("review_required"):
                console.print("[yellow]Compare the conflicting checks with kaos factory evidence --cwd .[/yellow]")
            for rule in d.get("learned", []):
                console.print("Project check (" + rule["status"] + "): " + escape(rule["title"]))
            for problem in d.get("problems", []):
                console.print("[red]" + escape(problem) + "[/red]")
            if d.get("checked") and not d.get("problems"):
                console.print("[green]Project checks passed[/green]")
        elif ev.type == "info_note":
            self._nl()
            console.print(f"[dim]{escape(str(d.get('text') or ''))}[/dim]")
        elif ev.type == "team":
            self._nl()
            console.print(f"[cyan]team[/cyan] [dim]{escape(str(d.get('text') or ''))}[/dim]")
        elif ev.type == "lsp":
            self._nl()
            console.print(f"[dim]diagnostics: {escape(str(d.get('server') or ''))}[/dim]")
        elif ev.type == "budget":
            self._nl()
            console.print(f"[yellow]budget[/yellow] {escape(str(d.get('text') or ''))}")
        elif ev.type == "model":
            if getattr(self, "_model", "") and d.get("name") != self._model:
                from kaos.harness.models import label
                self._nl()
                console.print(f"[dim]now answering: {escape(label(str(d.get('name'))))}[/dim]")
            self._model = str(d.get("name") or "")
        elif ev.type == "compact":
            self._nl()
            console.print(f"[dim]older turns summarised to free room (about "
                          f"{d.get('before', 0):,} → {d.get('after', 0):,} tokens)[/dim]")
        elif ev.type == "attached":
            console.print("[dim]attached " + escape(", ".join(d.get("files") or [])) + "[/dim]")
        elif ev.type == "hook":
            self._nl()
            console.print(f"[dim]hook: {escape(str(d.get('text'))[:600])}[/dim]")
        elif ev.type == "subagent":
            self._nl()
            console.print(f"{self.prefix}[dim]  ↳ {escape(str(d.get('task')))} · "
                          f"{escape(str(d.get('title'))[:110])}[/dim]")
        elif ev.type == "todo":
            self._nl()
            for i in (d.get("items") or [])[:14]:
                box = {"done": "[green]✓[/green]", "in_progress": "[cyan]›[/cyan]"}.get(
                    i.get("status"), "[dim]○[/dim]")
                console.print(f"{self.prefix}  {box} {escape(str(i.get('text', '')))}")
        elif ev.type == "memory" and not self.quiet_text:
            pick = (f"{d['lessons']} of {d['total_lessons']} lessons chosen for this task"
                    if d.get("ranked") else f"{d['lessons']} lessons")
            console.print(f"[dim]memory: {pick}, {d['facts']} project facts[/dim]")
        elif ev.type == "tool_call":
            if d.get("retitle") and d.get("title") in (None, "", "Terminal"):
                return
            self._nl()
            mark = "↳" if d.get("retitle") else "●"
            console.print(f"{self.prefix}[cyan]{mark} {escape(str(d.get('kind') or 'tool'))}[/cyan] "
                          f"[dim]{escape(str(d.get('title') or '')[:140])}[/dim]")
        elif ev.type == "tool_update" and not d.get("ok"):
            self._nl()
            console.print(f"{self.prefix}[red]  ✗ {escape((d.get('output') or 'failed')[:300])}[/red]")
        elif ev.type == "permission" and not d.get("allowed"):
            self._nl()
            console.print(f"{self.prefix}[yellow]  not allowed: "
                          f"{escape(str(d.get('title'))[:140])}"
                          + (f" [dim]({escape(str(d['why']))})[/dim]" if d.get("why") else "")
                          + "[/yellow]")
        elif ev.type == "error":
            self._nl()
            console.print(f"{self.prefix}[red]error: {escape(str(d.get('message')))}[/red]")
        elif ev.type == "turn_end":
            self._nl()
            files = d.get("changed_files") or []
            if files:
                console.print(f"{self.prefix}[dim]changed: {escape(', '.join(files[:8]))}"
                              f"{' …' if len(files) > 8 else ''}[/dim]")


def print_cards(cards: list[dict]) -> None:
    if not cards:
        return
    held = any(c["accepted"] and c["status"] == "pending" for c in cards)
    console.print("\n[bold]Learned from this session[/bold] [dim]("
                  + ("pending until you accept — `kaos lessons`" if held
                     else "in use from the next session; KAOS retires what does not help")
                  + ")[/dim]")
    for c in cards:
        if not c["accepted"]:
            console.print(f"  [dim]✗ {escape(c['text'][:160])} ({escape(str(c['reason']))})[/dim]")
            continue
        tag = {"lesson": "lesson", "fact": "state", "event": "history"}.get(c["kind"], c["kind"])
        subj = f"{c['subject']}: " if c.get("subject") and c["kind"] == "fact" else ""
        console.print(f"  [green]+[/green] [{tag}] {escape(subj + c['text'])} "
                      f"[dim]{c['entry_id'][-6:]} · {c['status']}[/dim]")


# ── kaos chat ───────────────────────────────────────────────────────

STYLE = {"dim": "[dim]{}[/dim]", "ok": "[green]{}[/green]", "warn": "[yellow]{}[/yellow]",
         "error": "[red]{}[/red]", "title": "[bold]{}[/bold]", "": "{}"}


def _say(text: str, style: str = "") -> None:
    """How a shared slash command shows a line at the plain prompt."""
    if style == "diff":
        from rich.syntax import Syntax
        console.print(Syntax(text, "diff", theme="ansi_dark", word_wrap=True))
    else:
        console.print(STYLE.get(style, "{}").format(escape(text)))


async def _ask_permission(req: dict) -> bool | str:
    console.print(f"\n[yellow]Allow {escape(str(req['kind']))}?[/yellow] "
                  f"{escape(str(req['title'])[:300])}")
    if req.get("preview"):
        _say(str(req["preview"]), "diff")
    remember = str(req.get("remember") or "")
    always = f"[a]lways allow `{remember.partition(':')[2] or remember}` in this project" \
        if remember else "[a]lways this kind"
    ans = (await asyncio.to_thread(input, f"  [y]es / [n]o / {always}: ")).strip().lower()
    if ans.startswith("a"):
        return "always"
    return ans.startswith("y")


async def _read_prompt() -> str:
    """One prompt from the person. A line ending in a backslash continues."""
    lines: list[str] = []
    while True:
        line = await asyncio.to_thread(input, "\n› " if not lines else "… ")
        if line.rstrip().endswith("\\"):
            lines.append(line.rstrip()[:-1].rstrip())
            continue
        lines.append(line)
        return "\n".join(lines).strip()


async def _chat(db, cwd, agent, prompt, mode, learn, resume, verify_cmd, sandbox_agent,
                auto_accept, config, as_json, plain=False, resume_last=False, budget=None):
    from kaos.harness import autopilot
    from kaos.harness import budget as _budget
    try:
        ceilings = _budget.from_config(config, budget)
    except _budget.BudgetError as e:
        raise click.ClickException(str(e)) from e
    from kaos.harness.session import Permissions, Session, make_backend
    from kaos.harness.workspace import Workspace

    afs = _afs(db)
    interactive = prompt is None
    resume_token = None
    if resume or resume_last:
        from kaos.harness.session import resolve_session
        try:
            found = resolve_session(afs, resume, cwd=None if resume else (cwd or "."))
        except ValueError as e:
            raise click.ClickException(str(e)) from e
        if found is None:
            raise click.ClickException(
                f"No conversation matches '{resume}'. `kaos sessions` lists them."
                if resume else "No earlier conversation in this folder yet. "
                               "Start one with `kaos chat`.")
        resume = found
        row = afs.conn.execute(
            "SELECT backend FROM harness_sessions WHERE session_id = ?", (resume,)).fetchone()
        if agent is None:
            agent = row[0].split(":", 1)[1] if row[0].startswith("acp:") else row[0]
        cwd = cwd or afs.status(resume)["config"].get("cwd")
        resume_token = afs.get_state_or(resume, "backend_session")
    agent = pick_agent(config, agent)
    if agent == "native" and interactive and sys.stdin.isatty() and sys.stdout.isatty():
        from kaos.harness import models as _models
        try:
            if _models.needs_choice(config):
                choose_models(config)       # asked once; Enter keeps the default
        except (click.Abort, EOFError):
            pass
    router = get_router(config, agent) if agent.startswith("native") else None
    ws = Workspace(cwd or ".")
    if interactive and not plain and sys.stdin.isatty() and sys.stdout.isatty():
        try:
            from kaos.cli.tui import ChatApp
        except ImportError:
            ChatApp = None      # no [ui] extra: fall back to the plain prompt
        if ChatApp is not None:
            app = ChatApp(
                afs, ws, make_backend(agent, config=config, router=router,
                                      sandbox_agent=sandbox_agent,
                                      resume_session_id=resume_token),
                mode=mode, learning=learn, verify_cmd=verify_cmd, auto_accept=auto_accept,
                config=config, router=router, resume=resume, sandbox_agent=sandbox_agent,
                budget=ceilings)
            summary = await app.run_async() or {}
            if learn and auto_accept:
                autopilot.spawn_background(str(ws.root), agent, afs.db_path)
            afs.close()
            if summary.get("session_id"):
                console.print(f"[dim]session {summary['session_id']} saved · "
                              f"{summary.get('turns', 0)} turns"
                              + (f" · outcome {summary['outcome']}" if summary.get("outcome") else "")
                              + f" · resume with: kaos chat --resume {summary['session_id']}[/dim]")
            return summary.get("outcome")
    perms = Permissions(mode, ask=_ask_permission if interactive else None)
    printer = StreamPrinter(quiet_text=as_json)
    session = Session(
        afs, ws, make_backend(agent, config=config, router=router,
                              sandbox_agent=sandbox_agent, resume_session_id=resume_token),
        permissions=perms, on_event=None if as_json else printer, learning=learn,
        session_id=resume, connectors=_connectors.active(ws.root),
        hooks=_hooks.load(config), remote=True, budget=ceilings, config=config)
    cards: list[dict] = []
    result = None
    try:
        await session.start()
        if not as_json:
            console.print(
                f"[bold]KAOS[/bold] · {escape(session.backend.name)} · {escape(str(ws.root))}\n"
                f"[dim]session {session.agent_id} · sandbox {ws.sandbox} · permissions {mode} · "
                f"learning {'on' if learn else 'off'}"
                + (f" · {len(session.applied_entries)} memory entries applied"
                   if session.applied_entries else "") + "[/dim]")
            if learn and interactive:
                from kaos.harness import autopilot as _ap
                settled = _ap.settle_verify(afs, session.scope, ws.root, config)
                if settled is not None:
                    console.print(f"[dim]{escape(_ap.verify_note(settled))}[/dim]")
        if not interactive:
            result = await session.prompt(prompt)
            if verify_cmd:
                ok = session.verify(verify_cmd)
                if not as_json and session.outcome_source == "empty_suite":
                    from kaos.harness.regression import EMPTY_SUITE
                    console.print(EMPTY_SUITE)
                if not as_json:
                    console.print(f"\nverify: {'[green]PASS[/green]' if ok else '[red]FAIL[/red]'}")
        else:
            from kaos.harness.commands import Commands, usage_line
            console.print("[dim]/help for commands · @path attaches a file · end a line "
                          "with \\ to keep typing · /exit to finish[/dim]")
            leaving: list[bool] = []
            cmds = Commands(session, afs, config, _say, router=router,
                            sandbox_agent=sandbox_agent, verify_cmd=verify_cmd,
                            hooks={"exit": lambda: leaving.append(True)})
            if hasattr(session.backend, "plan"):
                session.backend.plan = mode == "plan"
            while not leaving:
                try:
                    line = await _read_prompt()
                except (EOFError, KeyboardInterrupt):
                    break
                if not line:
                    continue
                work = None
                line = cmds.answer(line) or line
                try:
                    if line.startswith("/") and not _connectors.is_prompt(
                            line, session.connector_status):
                        work = asyncio.ensure_future(cmds.run(line))
                        if not await work:
                            console.print(f"unknown command {escape(line.split()[0])} — "
                                          "/help lists them")
                    else:
                        work = asyncio.ensure_future(cmds._turn(line))
                        await work
                        line_usage = usage_line(session)
                        if line_usage:
                            console.print(f"[dim]{escape(line_usage)}[/dim]")
                except (KeyboardInterrupt, asyncio.CancelledError):
                    await session.cancel()          # ctrl+c stops the turn, not the chat
                    if work is not None and not work.done():
                        work.cancel()
                    console.print("[dim]stopped[/dim]")
                except Exception as e:  # noqa: BLE001
                    console.print(f"[red]{escape(type(e).__name__)}: {escape(str(e))}[/red]")
            verify_cmd = cmds.verify_cmd
        if session.learning and session.turns:
            if not as_json:
                console.print("\n[dim]reflecting…[/dim]")
            cards = (await autopilot.wrap_up(
                session, config, "auto" if auto_accept else "review"))["cards"]
            if not as_json:
                print_cards(cards)
    finally:
        await session.close()
    loop = {}
    if session.learning and session.agent_id:
        loop = autopilot.cycle(afs, session.scope, "auto" if auto_accept else "review")
        if not as_json:
            for c in loop["learned"]:
                console.print(f"  [green]+[/green] [dim]from repeated failures:[/dim] "
                              f"{escape(c['text'][:200])}")
            for c in loop["retired"]:
                console.print(f"  [red]−[/red] retired: {escape(c['text'][:120])} "
                              f"[dim]— {escape(c['reason'])}[/dim]")
        if loop.get("budget_proposal") and not as_json:
            p = loop["budget_proposal"]
            console.print(f"[yellow]KAOS suggests learning depth {p['to']} instead "
                          f"of {p['from']}[/yellow] [dim]— see `kaos lessons depth`[/dim]")
        if auto_accept:
            autopilot.spawn_background(str(ws.root), agent, afs.db_path)
    if as_json:
        click.echo(json.dumps({
            "session_id": session.agent_id, "backend": session.backend.name,
            "reply": result.text if result else None,
            "stop_reason": result.stop_reason if result else None,
            "changed_files": result.changed_files if result else [],
            "outcome": session.outcome, "outcome_source": session.outcome_source,
            "tool_calls": session.tool_calls,
            "tool_errors": session.tool_errors, "proposals": cards,
            "usage": _budget.usage_of(afs, session.agent_id)["total"]
            if session.agent_id else None,
            "budget": session.ledger.status() if session.ledger and session.ledger.limited
            else None,
            "autopilot": loop}, indent=2, default=str))
    else:
        console.print(f"\n[dim]session {session.agent_id} saved · "
                      f"resume with: kaos chat --resume {session.agent_id}[/dim]")
    afs.close()
    return session.outcome


@click.command("chat")
@click.option("--db", default=None, help="Database (default: ~/.kaos/kaos.db)")
@click.option("--cwd", default=None, help="Project directory (default: current)")
@click.option("-a", "--agent", default=None,
              help="native (the KAOS agent, default) | claude | codex | gemini | opencode | "
                   "openhands | copilot | native:<model>")
@click.option("-p", "--prompt", default=None, help="Run one prompt headlessly and exit")
@click.option("--auto", "mode", flag_value="auto", help="Allow every action without asking")
@click.option("--readonly", "mode", flag_value="readonly", help="Refuse edits and commands")
@click.option("--plan", "mode", flag_value="plan",
              help="Look and propose a plan first; /go builds it")
@click.option("--no-learn", is_flag=True, help="Learning off: journaled wrapper only")
@click.option("--review", is_flag=True,
              help="Hold proposed lessons for your review instead of using them automatically")
@click.option("--auto-accept", is_flag=True, hidden=True)
@click.option("--resume", default=None,
              help="Conversation to resume: its id or the short id `kaos sessions` prints")
@click.option("-c", "--continue", "resume_last", is_flag=True,
              help="Resume the most recent conversation in this folder")
@click.option("--verify", "verify_cmd", default=None,
              help="Verify the edit. Empty or fully skipped suites need a matching isolated replay.")
@click.option("--sandbox-agent", is_flag=True,
              help="Run the whole agent process inside the workspace sandbox")
@click.option("--plain", is_flag=True, help="Line-by-line prompt instead of the full-screen client")
@click.option("--budget", default=None,
              help="Ceiling for this conversation and the agents it starts: 2m or 500k "
                   "(tokens), $5, '40 calls', or off. /budget changes it later")
@click.option("--config-file", default=None, help="kaos.yaml path")
@click.pass_context
def chat(ctx, db, cwd, agent, prompt, mode, no_learn, review, auto_accept, resume, resume_last,
         verify_cmd, sandbox_agent, plain, budget, config_file):
    """Start a coding session with your own agent, journaled by KAOS."""
    from kaos.harness.autopilot import settings
    config = load_config(config_file)
    learn_mode = settings(config)["mode"]
    if no_learn:
        learn_mode = "off"
    elif review:
        learn_mode = "review"
    elif auto_accept:
        learn_mode = "auto"
    no_learn, auto_accept = learn_mode == "off", learn_mode == "auto"
    mode = mode or ("auto" if prompt is not None else "ask")
    as_json = _as_json(ctx) and prompt is not None
    outcome = asyncio.run(_chat(db, cwd, agent, prompt, mode, not no_learn, resume,
                                verify_cmd, sandbox_agent, auto_accept, config, as_json,
                                plain, resume_last, budget))
    if prompt is not None and outcome == "fail":
        ctx.exit(1)


# ── kaos consensus ──────────────────────────────────────────────────


@click.command("consensus")
@click.argument("task")
@click.option("--agents", required=True,
              help="Comma-separated agents, e.g. claude,codex (repeat one to sample it twice)")
@click.option("--mode", type=click.Choice(["race", "converge"]), default="race")
@click.option("--verify", "verify_cmd", default=None, help="Test command run on every candidate")
@click.option("--judge", default=None, help="Agent used as blind judge (default: first agent)")
@click.option("--rounds", default=3, help="Max rounds for converge")
@click.option("--no-apply", is_flag=True, help="Report the winner without changing the workspace")
@click.option("--db", default=None)
@click.option("--cwd", default=None)
@click.option("--sandbox-agent", is_flag=True)
@click.option("--config-file", default=None)
@click.pass_context
def consensus(ctx, task, agents, mode, verify_cmd, judge, rounds, no_apply, db, cwd,
              sandbox_agent, config_file):
    """Run several agents on one task; tests and a blind judge pick the winner."""
    from kaos.harness.consensus import ConsensusBuilder
    from kaos.harness.workspace import Workspace
    config = load_config(config_file)
    names = [a.strip() for a in agents.split(",") if a.strip()]
    as_json = _as_json(ctx)
    afs = _afs(db)
    ws = Workspace(cwd or ".")
    printers: dict[str, StreamPrinter] = {}

    def on_event(label, ev):
        if as_json or ev.type == "text":
            return
        printers.setdefault(label, StreamPrinter(prefix=f"[bold]{label}[/bold] "))(ev)

    router = get_router(config) if any(n.startswith("native") for n in names) else None
    cb = ConsensusBuilder(afs, ws, config=config, router=router,
                          sandbox_agent=sandbox_agent, on_event=on_event)
    if not as_json:
        console.print(f"[bold]KAOS consensus[/bold] · {mode} · {', '.join(names)} · "
                      f"{escape(str(ws.root))}")
        if not verify_cmd:
            console.print("[yellow]No --verify command: the blind judge decides alone.[/yellow]")
    fn = cb.converge if mode == "converge" else cb.race
    kwargs = dict(verify_cmd=verify_cmd, judge_agent=judge, apply=not no_apply)
    if mode == "converge":
        kwargs["rounds"] = rounds
    result = asyncio.run(fn(task, names, **kwargs))
    afs.close()
    if as_json:
        click.echo(json.dumps(result.to_dict(), indent=2))
    else:
        t = Table(title="Candidates")
        for col in ("", "agent", "verify", "judge rank", "tools", "errors", "rounds", "diff"):
            t.add_column(col)
        for c in sorted(result.candidates, key=lambda c: c.label):
            v = "—" if c.passed is None else ("[green]pass[/green]" if c.passed else "[red]fail[/red]")
            if c.error:
                v = f"[red]{escape(c.error[:40])}[/red]"
            win = "★" if result.winner is c else ""
            t.add_row(f"{win}{c.label}", c.agent, v,
                      "—" if c.rank is None else str(c.rank + 1), str(c.tool_calls),
                      str(c.tool_errors), str(c.rounds), f"{len(c.diff)} chars")
        console.print(t)
        console.print(f"[bold]Result:[/bold] {escape(result.reason)}")
        if result.applied:
            console.print("[green]Winner's change applied to the workspace.[/green]")
    if result.winner is None or result.winner.passed is False:
        ctx.exit(1)


# ── kaos lessons ────────────────────────────────────────────────────


def _print_entries(entries: list[dict]) -> None:
    if not entries:
        console.print("[dim]nothing learned yet for this repository[/dim]")
        return
    t = Table()
    for col in ("id", "layer", "status", "text", "uses", "wins", "credit"):
        t.add_column(col, overflow="fold")
    for e in entries:
        credit = "—" if e["credit"] is None else f"{e['credit']:+.2f} (n={e['credit_n']})"
        subj = f"{e['subject']}: " if e["subject"] and e["kind"] == "fact" else ""
        color = {"pending": "yellow", "active": "green"}.get(e["status"], "dim")
        from kaos.harness.shared import display_text
        t.add_row(e["entry_id"][-8:], f"{e['layer']}/{e['kind']}",
                  f"[{color}]{e['status']}[/{color}]", escape(subj + display_text(e)),
                  str(e["uses"]), str(e["wins"]), credit)
    console.print(t)


def _resolve(bank, scope: str, short: str) -> str:
    hits = [e["entry_id"] for e in bank.entries(scope, status=None, limit=5000)
            if e["entry_id"].endswith(short.upper()) or e["entry_id"] == short]
    if len(hits) != 1:
        raise click.ClickException(
            f"{'no' if not hits else 'more than one'} entry matches '{short}'")
    return hits[0]


def _decide(bank, scope: str, ids: list[str], status: str, session_id=None) -> None:
    if not ids:
        console.print("usage: accept <id|all> / reject <id>")
        return
    targets = [e["entry_id"] for e in bank.entries(scope, status="pending")] \
        if ids == ["all"] else [_resolve(bank, scope, i) for i in ids]
    for t in targets:
        res = bank.set_status(scope, t, status, session_id)
        console.print(f"{t[-8:]} → {status}" if res.accepted
                      else f"[red]{t[-8:]}: {escape(str(res.reason))}[/red]")
    if not targets:
        console.print("[dim]nothing pending[/dim]")


@click.group("lessons", invoke_without_command=True)
@click.option("--db", default=None)
@click.option("--cwd", default=None, help="Repository (default: current directory)")
@click.pass_context
def lessons(ctx, db, cwd):
    """What KAOS learned for this repository — review, accept, reject, measure."""
    from kaos.harness.bank import MemoryBank
    from kaos.harness.workspace import scope_key
    ctx.ensure_object(dict)
    afs = _afs(db)
    ctx.obj.update(afs=afs, bank=MemoryBank(afs._get_conn),
                   scope=scope_key(cwd or "."), cwd=cwd or ".")
    if ctx.invoked_subcommand is None:
        ctx.invoke(lessons_ls)


@lessons.command("ls")
@click.option("--all", "show_all", is_flag=True, help="Include rejected and superseded")
@click.pass_context
def lessons_ls(ctx, show_all=False):
    """List the memory bank for this repository."""
    bank, scope = ctx.obj["bank"], ctx.obj["scope"]
    entries = bank.entries(scope, status=None if show_all else ("active", "pending"))
    if _as_json(ctx):
        click.echo(json.dumps(entries, indent=2))
    else:
        console.print(f"[dim]scope: {escape(scope)}[/dim]")
        _print_entries(entries)


@lessons.command("preview")
@click.argument("task")
@click.pass_context
def lessons_preview(ctx, task):
    """Show which written memories a new chat would receive for TASK."""
    from kaos.harness.learning import preview_memory

    if not task.strip():
        raise click.UsageError("A task is required.")
    result = preview_memory(ctx.obj["bank"], ctx.obj["scope"], task)
    click.echo(json.dumps(result, indent=2, ensure_ascii=False))


@lessons.command("accept")
@click.argument("ids", nargs=-1)
@click.pass_context
def lessons_accept(ctx, ids):
    """Accept pending entries (ids, or 'all')."""
    _decide(ctx.obj["bank"], ctx.obj["scope"], list(ids), "active")


@lessons.command("reject")
@click.argument("ids", nargs=-1)
@click.pass_context
def lessons_reject(ctx, ids):
    """Reject entries; they will never be injected."""
    _decide(ctx.obj["bank"], ctx.obj["scope"], list(ids), "rejected")


@lessons.command("add")
@click.argument("text")
@click.option("--state", "subject", default=None, help="Store as a state fact with this subject")
@click.pass_context
def lessons_add(ctx, text, subject):
    """Add a lesson (or a state fact) by hand."""
    bank, scope = ctx.obj["bank"], ctx.obj["scope"]
    res = bank.add(scope, "state" if subject else "record", text,
                   kind="fact" if subject else "lesson", subject=subject or "")
    console.print(f"added {res.entry_id[-8:]}" if res.accepted
                  else f"[red]rejected: {escape(str(res.reason))}[/red]")


@lessons.command("dream")
@click.option("--apply", "apply_", is_flag=True,
              help="Let the dream cycle prune and promote skills (default: dry run)")
@click.pass_context
def lessons_dream(ctx, apply_):
    """Run the plasticity dream cycle and bring its findings here for review.

    Recurring failures become pending entries; lessons the evidence argues
    against are listed as suggestions. Nothing is accepted or retired for you.
    """
    from kaos.harness.plasticity import dream_proposals
    r = dream_proposals(ctx.obj["afs"], ctx.obj["scope"], apply=apply_)
    if _as_json(ctx):
        click.echo(json.dumps(r, indent=2, default=str))
        return
    sy = r["synced"]
    console.print(f"[dim]lessons mirrored into the skill library: {sy['created']} new, "
                  f"{sy['deprecated']} retired, {sy['restored']} restored[/dim]")
    if r["dream"] is None:
        console.print("[yellow]the dream cycle did not run; showing bank findings only[/yellow]")
    for c in r["proposed"]:
        console.print(f"[yellow]{c['entry_id'][-8:]}[/yellow] proposed {c['kind']} "
                      f"[dim]({c['sessions']} sessions)[/dim] {escape(c['text'])}")
    for c in r["review"]:
        console.print(f"[red]{c['entry_id'][-8:]}[/red] consider rejecting: "
                      f"{escape(c['text'])} [dim]— {escape(c['reason'])}[/dim]")
    if not (r["proposed"] or r["review"]):
        console.print("[dim]nothing to propose or review[/dim]")
    elif r["proposed"]:
        console.print("[dim]accept with: kaos lessons accept <id>[/dim]")


@lessons.command("depth")
@click.argument("level", required=False,
                type=click.Choice(["conservative", "medium", "high", "ultra", "genius"]))
@click.option("--approve", "decision", flag_value="approve", help="Accept KAOS's suggested change")
@click.option("--decline", "decision", flag_value="decline", help="Keep the current level")
@click.option("--suggest/--no-suggest", "tuning", default=None,
              help="Let KAOS suggest changes as evidence comes in")
@click.option("--config-file", default=None)
@click.pass_context
def lessons_depth(ctx, level, decision, tuning, config_file):
    """How deeply KAOS learns (and KAOS's suggestion, if any).

    `kaos lessons depth high` sets it. Deeper levels keep more and replay more
    past tasks to test lessons, which uses more of your subscription. KAOS only
    ever suggests a change, with the numbers behind it; nothing changes until
    you approve.
    """
    from kaos.harness import autopilot
    config = load_config(config_file)
    if decision:
        autopilot.decide_proposal(decision == "approve")
    if level is not None or tuning is not None:
        autopilot.set_budget(level, tuning=tuning)
    else:
        autopilot.tune(ctx.obj["afs"])
    b = autopilot.load_budget(config)
    ev = autopilot.budget_evidence(ctx.obj["afs"])
    if _as_json(ctx):
        click.echo(json.dumps({**b, "evidence": ev}, indent=2))
        return
    for lv in b["levels"]:
        on = lv["name"] == b["depth"]
        console.print(f"{'[bold green]›[/bold green]' if on else ' '} "
                      f"{'[bold]' if on else ''}{lv['name']:<13}{'[/bold]' if on else ''}"
                      f"{'▮' * lv['cost']}{'▯' * (5 - lv['cost'])}  [dim]{lv['summary']}[/dim]")
    console.print(f"[dim]set by {b['source']}; recommended start {b['recommended']}; "
                  f"suggestions {'on' if b['tuning'] else 'off'}. The bars are relative "
                  f"subscription use.[/dim]")
    rate = "—" if ev["useful_rate"] is None else f"{ev['useful_rate']:.0%}"
    console.print(f"[dim]evidence: {ev['learned']} learned · {ev['judged']} with a verdict · "
                  f"{rate} earned their place · {ev['measured']} measured by replay[/dim]")
    p = b["proposal"]
    if p:
        console.print(f"\n[yellow]KAOS suggests {p['from']} → {p['to']}[/yellow]: "
                      f"{escape(p['reason'])}\n[dim]kaos lessons depth --approve  |  --decline[/dim]")


@lessons.command("autopilot")
@click.option("-a", "--agent", default=None)
@click.option("--config-file", default=None)
@click.pass_context
def lessons_autopilot(ctx, agent, config_file):
    """One background pass of the learning loop (KAOS starts this itself).

    Adopts what the dream cycle found, retires lessons the evidence argues
    against, and measures one unmeasured lesson if today's budget allows.
    """
    from kaos.harness import autopilot
    from kaos.harness.workspace import Workspace
    afs, scope = ctx.obj["afs"], ctx.obj["scope"]
    config = load_config(config_file)
    mode = autopilot.settings(config)["mode"]
    with autopilot.RepoLock(scope) as held:
        if not held:
            click.echo(json.dumps({"ran": False, "why": "another pass is running"}))
            return
        out = {"cycle": autopilot.cycle(afs, scope, mode)}
        try:
            agent = pick_agent(config, agent)
            router = get_router(config, agent) if agent.startswith("native") else None
            out["credit"] = asyncio.run(autopilot.credit_job(
                afs, Workspace(ctx.obj["cwd"]), agent, config, router))
        except Exception as e:  # noqa: BLE001
            out["credit"] = {"ran": False, "why": f"{type(e).__name__}: {e}"}
    click.echo(json.dumps(out, default=str))


@lessons.command("show")
@click.argument("entry")
@click.pass_context
def lessons_show(ctx, entry):
    """Show one entry's provenance: operations, versions, source events."""
    bank, scope = ctx.obj["bank"], ctx.obj["scope"]
    trace = bank.trace(_resolve(bank, scope, entry))
    if _as_json(ctx):
        click.echo(json.dumps(trace, indent=2, default=str))
        return
    from kaos.harness.shared import display_text
    e = trace["entry"]
    console.print(f"[bold]{escape(display_text(e))}[/bold]\n"
                  f"{e['layer']}/{e['kind']} · {e['status']} · uses {e['uses']} · wins {e['wins']}"
                  f" · session {e['source_session']}")
    if e["kind"] in ("lesson", "check"):
        credit = f"{e['credit']:+.2f}" if e["credit_n"] else "unmeasured"
        console.print(f"Credit {credit} · {e['credit_n']} completed evaluations")
    for op in trace["ops"]:
        console.print(f"  op {op['operation']} at {op['created_at']} "
                      f"{'' if op['accepted'] else '(rejected: ' + str(op['reject_reason']) + ')'}")
        if op["accepted"] and op["operation"] == "EVALUATE":
            payload = op["payload"]
            before = "passed" if payload["before_pass"] else "failed"
            after = "passed" if payload["after_pass"] else "failed"
            console.print(f"    Independent tests {before} before repair and {after} after repair.")
        if op["accepted"] and op["operation"] == "STATUS" and op["payload"].get("reason"):
            console.print("    " + escape(op["payload"]["reason"]))
    for ev in trace["events"]:
        console.print(f"  evidence [event {ev['event_id']}] {ev['event_type']}: "
                      f"{escape(json.dumps(ev['payload'])[:200])}")


@lessons.command("credit")
@click.argument("entry")
@click.option("--task", required=True, help="Task to replay")
@click.option("--verify", "verify_cmd", required=True, help="Test command that scores it")
@click.option("-a", "--agent", default=None)
@click.option("--trials", type=click.IntRange(min=1), default=1)
@click.option("--config-file", default=None)
@click.pass_context
def lessons_credit(ctx, entry, task, verify_cmd, agent, trials, config_file):
    """Leave-one-out credit: replay a task with and without one entry."""
    from kaos.harness.learning import measure_credit
    from kaos.harness.session import make_backend
    from kaos.harness.workspace import Workspace
    bank, scope, afs = ctx.obj["bank"], ctx.obj["scope"], ctx.obj["afs"]
    config = load_config(config_file)
    agent = pick_agent(config, agent)
    router = get_router(config, agent) if agent.startswith("native") else None
    eid = _resolve(bank, scope, entry)
    if bank.get(eid)["kind"] == "check":
        raise click.ClickException("Checks are measured on actual repairs. Use kaos lessons show <id>.")
    out = asyncio.run(measure_credit(
        afs, Workspace(ctx.obj["cwd"]), eid, task, verify_cmd,
        lambda: make_backend(agent, config=config, router=router), trials=trials,
        on_progress=None if _as_json(ctx) else lambda m: console.print(f"[dim]{m}[/dim]")))
    if _as_json(ctx):
        click.echo(json.dumps(out, indent=2))
    elif out["delta"] is None:
        console.print("Inconclusive. No tests ran in at least one arm of each pair. Credit is unchanged.")
    else:
        console.print(f"with: {out['with_pass']}/{out['trials']} pass · without: "
                      f"{out['without_pass']}/{out['trials']} pass · credit {out['delta']:+.2f}")
        if out["skipped"]:
            console.print(f"Excluded {out['skipped']} pairs with missing test results.")


# ── kaos usage ──────────────────────────────────────────────────────


def _used_cell(t: dict | None) -> str:
    """What one agent used, for a table: tokens, calls, and dollars only when
    a provider reported a real cost."""
    if not t or not t.get("calls"):
        return "—"
    from kaos.harness.budget import fmt_tokens
    cell = f"{fmt_tokens(t['tokens'])} · {t['calls']} calls"
    if t.get("agents", 1) > 1:
        cell += f" · {t['agents']} agents"
    if t.get("usd") is not None:
        cell += f" · ${t['usd']:.2f}"
    return cell


@click.command("usage")
@click.option("--db", default=None, help="Database (default: ~/.kaos/kaos.db)")
@click.option("--days", default=7, show_default=True, help="How many days back")
@click.option("--config-file", default=None, help="kaos.yaml path")
@click.pass_context
def usage(ctx, db, days, config_file):
    """What your agents used: today, the last days, by project and by model.

    Tokens and model calls for everything; dollars only where the provider
    reported a real cost (a sign-in counts against your plan, not a bill).
    """
    from kaos.harness import budget as _budget
    afs = _afs(db)
    data = _budget.report(afs, days)
    try:
        day = _budget.from_config(load_config(config_file))["day"]
    except _budget.BudgetError:
        day = None
    data["budget"] = {"day": day}
    afs.close()
    if _as_json(ctx):
        click.echo(json.dumps(data, indent=2))
        return
    console.print(f"[bold]Today[/bold]  {escape(_budget.fmt_usage(data['today']))}")
    if day:
        for kind, limit in day.items():
            spent = data["today"]["usd"] or 0.0 if kind == "usd" else data["today"][kind]
            console.print(f"[dim]  ceiling per day: {escape(_budget._of(kind, spent, limit))} "
                          f"({spent / limit:.0%})[/dim]")
    console.print(f"[bold]Last {data['period']['days']} days[/bold]  "
                  f"{escape(_budget.fmt_usage(data['period']))}")
    if not data["period"]["calls"]:
        console.print("[dim]Nothing recorded yet. Usage is counted from the first model "
                      "call after this version was installed.[/dim]")
        return
    for title, key, name in (("By day", "by_day", "day"), ("By project", "by_project", "project"),
                             ("By model", "by_model", "model")):
        t = Table(title=title, title_justify="left")
        for col in (name, "calls", "tokens", "in", "out", "cost"):
            t.add_column(col, justify="left" if col == name else "right")
        for r in data[key]:
            label = str(r[name] or "(unknown)")
            if key == "by_model":
                try:
                    from kaos.harness.models import label as _label
                    label = _label(label) or label
                except Exception:  # noqa: BLE001
                    pass
            cost = f"${r['usd']:.2f}" if r["usd"] is not None else (
                "on your plan" if r["plan_calls"] else "—")
            t.add_row(escape(label), str(r["calls"]), _budget.fmt_tokens(r["tokens"]),
                      _budget.fmt_tokens(r["input"]), _budget.fmt_tokens(r["output"]), cost)
        console.print(t)
    console.print("[dim]A ceiling: `kaos chat --budget 2m`, /budget in a conversation, or "
                  "harness.budget in kaos.yaml.[/dim]")


# ── kaos sessions ───────────────────────────────────────────────────


@click.command("sessions")
@click.option("--db", default=None)
@click.option("--cwd", default=None, help="Limit to this repository")
@click.option("--all", "all_scopes", is_flag=True, help="Every repository")
@click.pass_context
def sessions(ctx, db, cwd, all_scopes):
    """Show outcomes and the improvement curve. A review alone is unscored. Later failures count."""
    from kaos.harness.consensus import win_rates
    from kaos.harness.learning import improvement_curve
    from kaos.harness.workspace import scope_key
    afs = _afs(db)
    scope = None if all_scopes else scope_key(cwd or ".")
    data = improvement_curve(afs, scope)
    data["win_rates"] = win_rates(afs, scope)
    from kaos.harness import budget as _budget
    used = _budget.usage_by_agent(afs)
    for s in data["sessions"]:
        s["usage"] = used.get(s["session_id"])
    afs.close()
    if _as_json(ctx):
        click.echo(json.dumps(data, indent=2))
        return
    t = Table(title=f"Sessions · {escape(scope or 'all repositories')}")
    for col in ("session", "started", "backend", "turns", "tools", "errors", "memory",
                "outcome", "rolling pass", "used"):
        t.add_column(col)
    for s in data["sessions"][-40:]:
        unscored = {"check_review": "[yellow]review[/yellow]", "empty_suite": "[yellow]no tests[/yellow]",
                    "interrupted": "[yellow]interrupted[/yellow]"}
        o = {"pass": "[green]pass[/green]", "fail": "[red]fail[/red]"}.get(
            s["outcome"], unscored.get(s["outcome_source"], "—"))
        t.add_row(s["session_id"][-8:], s["started_at"][:16], s["backend"], str(s["turns"]),
                  str(s["tool_calls"]), str(s["tool_errors"]), str(s["applied"]), o,
                  "—" if s["rolling_pass_rate"] is None else f"{s['rolling_pass_rate']:.0%}",
                  _used_cell(s.get("usage")))
    console.print(t)
    sm = data["summary"]

    def fmt(x):
        return "no scored sessions" if x["pass_rate"] is None \
            else f"{x['pass_rate']:.0%} pass (n={x['n']})"
    console.print(f"with memory applied: {fmt(sm['with_memory'])} · "
                  f"without: {fmt(sm['without_memory'])}")
    for w in data["win_rates"]:
        console.print(f"consensus: {w['agent']} won {w['wins']}/{w['runs']}")


@click.command("studio")
@click.option("--db", default=None, help="Database (default: ~/.kaos/kaos.db)")
@click.option("--port", default=8765)
@click.option("--host", default="127.0.0.1")
@click.option("--no-browser", is_flag=True)
def studio(db, port, host, no_browser):
    """Open RSI Studio: what was learned, the evidence, and whether it helped."""
    import threading
    import time
    from urllib.parse import quote

    from kaos.ui.server import run as run_ui
    db_abs = str(Path(db or default_db()).resolve())
    _afs(db_abs).close()        # make sure the schema is current before reading
    url = f"http://{host}:{port}/rsi.html?db={quote(db_abs)}"
    if not no_browser:
        def _open():
            time.sleep(1.2)
            import webbrowser
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()
    console.print(f"[bold]RSI Studio[/bold] → {url}\n[dim]Ctrl+C to stop[/dim]")
    try:
        run_ui(host=host, port=port, db=db_abs)
    except ValueError as e:
        # the UI has no login, so it only listens on this machine
        raise click.ClickException(
            f"{e} RSI Studio has no login: keep --host 127.0.0.1, or reach it "
            "through an SSH tunnel.") from e


@click.command("app")
@click.option("--db", default=None, help="Database (default: ~/.kaos/kaos.db)")
@click.option("--browser", is_flag=True, help="Open in the browser instead of a native window")
@click.option("--port", default=0, help="Loopback port (default: a free one)")
@click.option("--config-file", default=None)
def desk_app(db, browser, port, config_file):
    """Open the KAOS desktop app: chat with your agent, watch it learn."""
    from kaos._extras import require
    require("uvicorn", "ui", "The desktop app")
    from kaos.desktop import run
    db_abs = str(Path(db or default_db()).resolve())
    _afs(db_abs).close()        # make sure the schema is current
    run(db_abs, load_config(config_file), browser=browser, port=port, echo=click.echo)


@click.command("acp")
@click.option("-a", "--agent", default=None, help="Agent KAOS drives behind the editor")
@click.option("--db", default=None)
@click.option("--no-learn", is_flag=True)
@click.option("--review", is_flag=True, help="Hold proposed lessons for review")
@click.option("--auto-accept", is_flag=True, hidden=True)
@click.option("--sandbox-agent", is_flag=True)
@click.option("--config-file", default=None)
def acp_server(agent, db, no_learn, review, auto_accept, sandbox_agent, config_file):
    """Run KAOS as an ACP agent over stdio, for editors (Zed, JetBrains, Neovim…)."""
    from kaos.harness.acp_server import ACPServer
    from kaos.harness.autopilot import settings
    from kaos.harness.session import make_backend
    config = load_config(config_file)
    learn_mode = settings(config)["mode"]
    no_learn = no_learn or learn_mode == "off"
    auto_accept = not review and (auto_accept or learn_mode == "auto")
    name = pick_agent(config, agent)
    router = get_router(config, name) if name.startswith("native") else None
    afs = _afs(db)
    server = ACPServer(
        afs, lambda: make_backend(name, config=config, router=router,
                                  sandbox_agent=sandbox_agent),
        learning=not no_learn, auto_accept=auto_accept, config=config)
    try:
        asyncio.run(server.serve())
    except KeyboardInterrupt:
        pass
    finally:
        afs.close()


def _pairs(items) -> dict:
    out = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not key:
            raise click.BadParameter(f"expected KEY=VALUE, got '{item}'")
        out[key] = value
    return out


@click.group("connectors", invoke_without_command=True)
@click.option("--cwd", default=".", help="Project folder (for its .mcp.json).")
@click.pass_context
def connectors_group(ctx, cwd):
    """MCP servers the agent can use: yours and the project's."""
    ctx.ensure_object(dict)
    ctx.obj["root"] = str(Path(cwd).resolve())
    if ctx.invoked_subcommand is None:
        ctx.invoke(connectors_ls)


def _runs(c: dict) -> str:
    return c["url"] if c["transport"] == "http" else " ".join([c["command"], *c["args"]])


def _show_test(info: dict) -> bool:
    """Print what a connection attempt found. Returns whether it worked."""
    name = info["name"]
    if not info["ok"]:
        console.print(f"[red]{escape(name)} did not connect:[/red] {escape(info['error'])}")
        if info.get("hint"):
            console.print(f"  {escape(info['hint'])}")
        return False
    extra = "".join([
        f" · {len(info['prompt_details'])} prompts" if info.get("prompt_details") else "",
        " · resources" if info.get("resources") else ""])
    console.print(f"[green]{escape(name)} works[/green] · {len(info['tools'])} tools{extra}")
    for t in info["tool_details"][:30]:
        console.print(f"  {escape(t['name'])}  [dim]{escape(t['description'][:90])}[/dim]")
    if len(info["tool_details"]) > 30:
        console.print(f"  [dim]… and {len(info['tool_details']) - 30} more[/dim]")
    for pr in info.get("prompt_details") or []:
        console.print(f"  {escape(pr['command'])}  [dim]{escape(pr['description'][:80])}[/dim]")
    return True


def _login(c) -> dict:
    def show(url: str) -> None:
        import webbrowser
        console.print("Opening your browser to sign in. If it does not open, go to:")
        click.echo(url)
        webbrowser.open(url)
    return asyncio.run(_connectors.login(c, open_url=show))


def _check_new(ctx, name: str, test: bool) -> None:
    """After adding: try it, and offer the sign-in when that is what is missing."""
    if not test:
        return
    c = _connectors.find(name, ctx.obj["root"])
    console.print("[dim]Checking it…[/dim]")
    info = asyncio.run(_connectors.test(c))
    if info.get("needs_login") and c.transport == "http" and sys.stdin.isatty() \
            and click.confirm(f"{name} wants you to sign in. Do it now?", default=True):
        info = _login(c)
    _show_test(info)
    if info["ok"]:
        console.print("It will be used in the next conversation you start.")


@connectors_group.command("ls")
@click.pass_context
def connectors_ls(ctx):
    """List connectors and whether each is in use."""
    items = [c.public() for c in _connectors.load(ctx.obj["root"])]
    if ctx.obj.get("json"):
        click.echo(json.dumps(items))
        return
    if not items:
        console.print("No connectors yet. Three ways to get one:\n"
                      "  kaos connectors catalog          pick a ready-made one\n"
                      "  kaos connectors import           bring the ones you use in Claude or Cursor\n"
                      "  kaos connectors add NAME -- COMMAND ARGS      (or --url URL)")
        return
    table = Table(box=None)
    for col in ("name", "state", "from", "runs", "secrets"):
        table.add_column(col)
    for c in items:
        state = "needs approval" if not c["approved"] else "on" if c["enabled"] else "off"
        if c["signed_in"]:
            state += " · signed in"
        table.add_row(c["name"], state, "you" if c["scope"] == "user" else ".mcp.json",
                      escape(_runs(c)), ", ".join(c["env"] + c["headers"]))
    console.print(table)
    pending = [c["name"] for c in items if not c["approved"]]
    if pending:
        console.print(f"[yellow]Waiting for you:[/yellow] kaos connectors approve {pending[0]}")


@connectors_group.command("catalog")
@click.pass_context
def connectors_catalog(ctx):
    """Ready-made connectors you can add by name."""
    items = _catalog.listing()
    if ctx.obj.get("json"):
        click.echo(json.dumps(items))
        return
    table = Table(box=None)
    for col in ("name", "what it is", "notes"):
        table.add_column(col)
    for e in items:
        notes = []
        if e["sign_in"]:
            notes.append("sign in with your browser")
        if e["inputs"]:
            notes.append("asks for: " + ", ".join(i["label"].lower() for i in e["inputs"]))
        if not e["ready"]:
            notes.append(f"needs {e['needs']}")
        table.add_row(e["id"], escape(f"{e['title']} — {e['about']}"), "; ".join(notes))
    console.print(table)
    console.print("Add one with: kaos connectors add NAME")


@connectors_group.command("add")
@click.argument("name")
@click.argument("command", nargs=-1)
@click.option("--url", default="", help="URL of a remote (HTTP) MCP server.")
@click.option("--env", "-e", multiple=True, help="KEY=VALUE for a command. ${NAME} reads your environment.")
@click.option("--header", "-H", multiple=True, help="KEY=VALUE header for a URL. ${NAME} reads your environment.")
@click.option("--set", "values", multiple=True, help="KEY=VALUE answer for a catalogue connector.")
@click.option("--test/--no-test", default=True, help="Try the connector after adding it.")
@click.pass_context
def connectors_add(ctx, name, command, url, env, header, values, test):
    """Add a connector: one from the catalogue, a command, or a URL.

    \b
    kaos connectors add github                       (from `kaos connectors catalog`)
    kaos connectors add files -- npx -y @modelcontextprotocol/server-filesystem .
    kaos connectors add tracker --url https://example.com/mcp
    """
    try:
        if url:
            c = _connectors.Connector(name=name, transport="http", url=url,
                                      headers=_pairs(header))
        elif command:
            c = _connectors.Connector(name=name, command=command[0],
                                      args=list(command[1:]), env=_pairs(env))
        else:
            e = _catalog.entry(name)
            if e is None:
                close = [x["id"] for x in _catalog.CATALOG if name.lower() in x["id"]
                         or name.lower() in x["title"].lower()]
                raise click.ClickException(
                    f"'{name}' is not in the catalogue"
                    + (f" (did you mean {', '.join(close)}?)" if close else "")
                    + ". See `kaos connectors catalog`, or give a command "
                      "(`-- COMMAND ARGS`) or `--url URL`.")
            answers = _pairs(values)
            for i in _catalog.public(e)["inputs"]:
                if i["key"] in answers or not sys.stdin.isatty():
                    continue
                if i["help"]:
                    console.print(f"[dim]{escape(i['help'])}[/dim]")
                if i["secret"]:
                    label = i["label"] + (f" (leave empty to read ${i['env_var']} each time)"
                                          if i["env_var"] else "")
                    answers[i["key"]] = click.prompt(label, default="", hide_input=True,
                                                     show_default=False)
                else:
                    answers[i["key"]] = click.prompt(i["label"], default=i["default"] or None)
            c = _catalog.build(name, answers)
        _connectors.add(c)
    except _connectors.ConnectorError as e:
        raise click.ClickException(str(e))
    console.print(f"Added [bold]{escape(c.name)}[/bold].")
    _check_new(ctx, c.name, test)


@connectors_group.command("import")
@click.option("--all", "take_all", is_flag=True, help="Add every one found without asking.")
@click.pass_context
def connectors_import(ctx, take_all):
    """Bring over connectors you already set up in Claude Code, Claude Desktop or Cursor."""
    have = {c.name for c in _connectors.load(None)}
    found = [f for f in _catalog.importable() if f["connector"].name not in have]
    if ctx.obj.get("json") and not take_all:
        click.echo(json.dumps([{"app": f["app"], **f["connector"].public()} for f in found]))
        return
    if not found:
        console.print("Nothing new to bring over.")
        return
    added = []
    for f in found:
        c = f["connector"]
        console.print(f"[bold]{escape(c.name)}[/bold] from {f['app']}: {escape(_runs(c.public()))}")
        if take_all or click.confirm("  Add it?", default=True):
            _connectors.add(c)
            added.append(c.name)
    console.print(f"Added {len(added)}: {', '.join(added)}" if added else "Added none.")
    if added:
        console.print("Check one with: kaos connectors test NAME")


@connectors_group.command("login")
@click.argument("name")
@click.pass_context
def connectors_login(ctx, name):
    """Sign in to a remote connector with your browser."""
    try:
        info = _login(_connectors.find(name, ctx.obj["root"]))
    except _connectors.ConnectorError as e:
        raise click.ClickException(str(e))
    if not _show_test(info):
        raise SystemExit(1)


@connectors_group.command("logout")
@click.argument("name")
@click.pass_context
def connectors_logout(ctx, name):
    """Forget the saved sign-in for a connector."""
    try:
        had = _connectors.logout(_connectors.find(name, ctx.obj["root"]))
    except _connectors.ConnectorError as e:
        raise click.ClickException(str(e))
    console.print(f"Signed out of {escape(name)}." if had else f"{escape(name)} had no saved sign-in.")


@connectors_group.command("remove")
@click.argument("name")
def connectors_remove(name):
    """Remove one of your connectors."""
    try:
        c = _connectors.find(name)
        _connectors.remove(name)
        _connectors.logout(c)
    except _connectors.ConnectorError as e:
        raise click.ClickException(str(e))
    console.print(f"Removed {escape(name)}.")


def _connector_switch(ctx, name, fn, done):
    try:
        fn(name, ctx.obj["root"])
    except _connectors.ConnectorError as e:
        raise click.ClickException(str(e))
    console.print(done)


@connectors_group.command("on")
@click.argument("name")
@click.pass_context
def connectors_on(ctx, name):
    """Turn a connector on."""
    _connector_switch(ctx, name, lambda n, r: _connectors.set_enabled(n, True, r),
                      f"{escape(name)} is on for new conversations.")


@connectors_group.command("off")
@click.argument("name")
@click.pass_context
def connectors_off(ctx, name):
    """Turn a connector off without removing it."""
    _connector_switch(ctx, name, lambda n, r: _connectors.set_enabled(n, False, r),
                      f"{escape(name)} is off.")


@connectors_group.command("approve")
@click.argument("name")
@click.option("--revoke", is_flag=True, help="Stop allowing it.")
@click.pass_context
def connectors_approve(ctx, name, revoke):
    """Allow a connector that the project's .mcp.json defines.

    Shows what will run and asks first: the file came with the project.
    """
    try:
        c = _connectors.find(name, ctx.obj["root"])
        if not revoke:
            console.print(f"{escape(name)} will run: [bold]{escape(_runs(c.public()))}[/bold]")
            if not click.confirm("Allow this on your computer?", default=False):
                return
        _connectors.approve(name, ctx.obj["root"], not revoke)
    except _connectors.ConnectorError as e:
        raise click.ClickException(str(e))
    console.print(f"{escape(name)} is {'no longer allowed' if revoke else 'allowed'}.")


@connectors_group.command("test")
@click.argument("name")
@click.pass_context
def connectors_test(ctx, name):
    """Connect once and list what a connector offers."""
    try:
        info = asyncio.run(_connectors.test(_connectors.find(name, ctx.obj["root"])))
    except _connectors.ConnectorError as e:
        raise click.ClickException(str(e))
    if ctx.obj.get("json"):
        click.echo(json.dumps(info))
        return
    if not _show_test(info):
        raise SystemExit(1)


# ── kaos models ─────────────────────────────────────────────────────


def _model_rows(config: dict) -> tuple[dict, list[dict]]:
    from kaos.harness import models as _models
    from kaos.router.resilience import Health
    data = _models.choices(config)
    health = Health()
    for m in data["models"]:
        rest = health.cooldown(m["name"])
        m["resting_minutes"] = max(1, round(rest / 60)) if rest > 0 else 0
    return data, data["models"]


def _print_models(data: dict) -> None:
    t = Table(title="Models the KAOS agent can think with")
    for col in ("#", "order", "model", "through", "note"):
        t.add_column(col)
    for i, m in enumerate(data["models"], 1):
        pos = {0: "", 1: "[green]1st[/green]", 2: "2nd", 3: "3rd"}.get(
            m["position"], f"{m['position']}th")
        note = m.get("note") or ""
        if m.get("resting_minutes"):
            note = f"[yellow]resting ~{m['resting_minutes']} min after a limit[/yellow] " + note
        t.add_row(str(i), pos, f"{escape(m['label'])} [dim]{escape(m['name'])}[/dim]",
                  escape(m["source"]), note)
    console.print(t)
    for f in data["signed_out"]:
        console.print(f"[dim]{f['label']} is not signed in on this machine: sign in with its "
                      "own program and it appears here.[/dim]")


def choose_models(config: dict) -> list[str]:
    """Ask once which models to use and in which order. Enter keeps the default."""
    from kaos.harness import models as _models
    data, rows = _model_rows(config)
    _print_models(data)
    default = " ".join(str(i) for name in data["order"]
                       for i, m in enumerate(rows, 1) if m["name"] == name)
    console.print(
        "\nKAOS uses the [bold]first[/bold] model. If it hits its limit or keeps failing, "
        "KAOS carries on with the next one and returns to the first when it is free again.")
    while True:
        answer = click.prompt("Type the numbers in the order you want them",
                              default=default, show_default=True).replace(",", " ")
        try:
            picked = [rows[int(tok) - 1]["name"] for tok in answer.split()]
            if not picked or min(int(t) for t in answer.split()) < 1:
                raise IndexError
            saved = _models.set_order(picked)
            break
        except (ValueError, IndexError):
            console.print(f"[yellow]Use numbers from 1 to {len(rows)}, for example: "
                          f"{default or '1'}[/yellow]")
    console.print("Order saved: " + " → ".join(escape(_models.label(n)) for n in saved)
                  + "  [dim](change it any time with `kaos models choose`)[/dim]")
    return saved


@click.group("models", invoke_without_command=True)
@click.option("--config-file", default=None)
@click.pass_context
def models_group(ctx, config_file):
    """Which models the KAOS agent thinks with, and in which order."""
    ctx.ensure_object(dict)
    ctx.obj["config"] = load_config(config_file)
    if ctx.invoked_subcommand is None:
        ctx.invoke(models_ls)


@models_group.command("ls")
@click.pass_context
def models_ls(ctx):
    """List the models on this machine and the order in use."""
    data, rows = _model_rows(ctx.obj["config"])
    if _as_json(ctx):
        click.echo(json.dumps(data, indent=2))
        return
    if not rows:
        console.print("[yellow]No model is available yet.[/yellow] Sign in to Claude Code "
                      "(`claude`), Codex (`codex`) or Gemini (`gemini`) with its own program, "
                      "or set ANTHROPIC_API_KEY, then run `kaos models` again.")
        return
    _print_models(data)
    if not data["editable"]:
        console.print("[dim]These come from kaos.yaml. Set `router.order: [a, b]` there to "
                      "choose the order.[/dim]")
    elif not data["chosen"]:
        console.print("\nThis is the default order. Choose your own: [bold]kaos models choose[/bold]")
    else:
        console.print("\nChange the order: [bold]kaos models choose[/bold]")


@models_group.command("choose")
@click.pass_context
def models_choose(ctx):
    """Pick the models to use and their order."""
    config = ctx.obj["config"]
    if config.get("models"):
        raise click.ClickException("kaos.yaml lists the models here. Set `router.order: "
                                   "[a, b]` in it to choose the order.")
    from kaos.harness import models as _models
    if not _models.catalog():
        raise click.ClickException("No model is available yet. Run `kaos models` to see why.")
    choose_models(config)


@models_group.command("use")
@click.argument("names", nargs=-1, required=True)
@click.pass_context
def models_use(ctx, names):
    """Set the order directly: kaos models use claude:sonnet codex:default"""
    from kaos.harness import models as _models
    if ctx.obj["config"].get("models"):
        raise click.ClickException("kaos.yaml lists the models here; set `router.order` in it.")
    try:
        saved = _models.set_order(list(names))
    except ValueError as e:
        raise click.ClickException(str(e)) from e
    if _as_json(ctx):
        click.echo(json.dumps({"order": saved}))
    else:
        console.print("Order saved: " + " → ".join(escape(_models.label(n)) for n in saved))


@models_group.command("reset")
def models_reset():
    """Forget your order and any resting models; go back to the default."""
    from kaos.harness import models as _models
    from kaos.router.resilience import Health
    for path in (_models._order_path(), Health().path):
        try:
            path.unlink()
        except OSError:
            pass
    console.print("Back to the default order.")


# ── kaos team ───────────────────────────────────────────────────────

_STYLES = {"title": "bold", "dim": "dim", "warn": "yellow"}


def _team_root(cwd: str | None) -> Path:
    """The repository's top folder: the team folder lives there."""
    import subprocess
    start = Path(cwd or ".").resolve()
    try:
        top = subprocess.run(["git", "-C", str(start), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        top = ""
    return Path(top) if top else start


@click.group("team", invoke_without_command=True)
@click.option("--db", default=None)
@click.option("--cwd", default=None, help="Repository (default: current directory)")
@click.pass_context
def team_group(ctx, db, cwd):
    """Your team on this project: shared memory, and who is changing what."""
    from kaos.harness.bank import MemoryBank
    from kaos.harness.workspace import scope_key
    ctx.ensure_object(dict)
    from kaos.harness import projects, shared
    afs = _afs(db)
    folder = Path(cwd or ".").expanduser().resolve()
    # the folder is its project; `root` is where that project's team memory is
    # (a team space, or .kaos/team in the code repository), `code` the folder
    project = projects.find(folder)
    if project is None and ctx.invoked_subcommand not in (None, "status", "init", "claims",
                                                          "join", "create", "members",
                                                          "invite", "remove", "leave"):
        project, _ = projects.ensure(folder)
    ctx.obj.update(afs=afs, bank=MemoryBank(afs._get_conn), scope=scope_key(folder),
                   root=shared.home(folder), code=folder, top=_team_root(cwd),
                   project=project)
    if ctx.invoked_subcommand is None:
        ctx.invoke(team_status)


@team_group.command("status")
@click.pass_context
def team_status(ctx):
    """Sync reviewed changes, including check removals, and show the team's work."""
    from kaos.harness import inflight, shared
    o = ctx.obj
    from kaos.harness import teamspace
    review = None
    if shared.load(o["root"]) is not None:
        inflight.fetch(o["code"])
        shared.org_fetch(shared.load(o["root"]))
        if shared.in_space(o["root"]):
            sp = teamspace.space_of(o["root"])
            if sp is not None:
                teamspace.pull(sp)
        from kaos.harness.autopilot import settings
        review = shared.team_review(o["root"])
        shared.sync(o["bank"], o["scope"], o["root"], check_mode=settings(load_config(None))["mode"],
                    review=review)
    teams = [{"name": s["name"], "url": s["url"], "members": len(teamspace.members(s)),
              "projects": [p["name"] for p in teamspace.team_projects(s)]}
             for s in teamspace.spaces()]
    if _as_json(ctx):
        team = shared.load(o["root"])
        entries = shared.current(o["root"], review=review) if team else []
        click.echo(json.dumps({
            "team": team, "summary": shared.summary(o["root"], entries=entries) if team else None,
            "review_incomplete": bool(review and review.incomplete),
            "entries": entries,
            "in_flight": inflight.in_flight(o["code"], my_id=shared.me(o["code"])["id"])
            if team else [], "teams": teams,
            "project": (o["project"] or {}).get("name")}, indent=2))
        return
    for style, line in inflight.report(o["code"], o["bank"], o["scope"], review=review):
        console.print(escape(line), style=_STYLES.get(style))
    if teams and shared.load(o["root"]) is None:
        console.print("\nYour teams: " + ", ".join(escape(t["name"]) for t in teams)
                      + ". `kaos team link` makes this project one of a team's.")


@team_group.command("init")
@click.option("--name", default=None, help="The team's name (default: the folder's)")
@click.pass_context
def team_init(ctx, name):
    """Start a team in this repository."""
    from kaos.harness import shared
    o = ctx.obj
    try:
        team = shared.init(o["top"], name)
    except shared.TeamError as e:
        raise click.ClickException(str(e)) from e
    console.print(f"Team [bold]{escape(team['name'])}[/bold] is set up in "
                  f"{shared.TEAM_DIR}/.")
    if team["protect"]:
        console.print(f"  · {', '.join(team['protect'])} is kept for merged work: agents "
                      f"work on a branch and send a pull request")
    console.print("  · what KAOS learns here is shared with the team automatically")
    console.print("  · teammates' agents see which files yours is changing "
                  "(`kaos team claims off` stops that for you)")
    console.print(f"\nCommit the folder and push: that is all your teammates need.\n"
                  f"  git add {shared.TEAM_DIR} && git commit -m \"Start the KAOS team\"")


@team_group.command("share")
@click.argument("ids", nargs=-1)
@click.pass_context
def team_share(ctx, ids):
    """Share what KAOS learned here with the team (all of it, or the ids given)."""
    from kaos.harness import shared
    o = ctx.obj
    try:
        res = shared.share(o["bank"], o["scope"], o["root"], list(ids) or None)
    except shared.TeamError as e:
        raise click.ClickException(str(e)) from e
    for e, why in res["refused"]:
        console.print(f"[yellow]kept private[/yellow] ({escape(why)}): {escape(e['text'][:90])}")
    if res["shared"]:
        console.print(f"Shared {len(res['shared'])} with the team. Commit "
                      f"{shared.TEAM_DIR}/memory with your work; it reaches everyone when "
                      f"the branch is merged.")
    elif not res["refused"]:
        console.print("[dim]Nothing new to share.[/dim]")


@team_group.command("forget")
@click.argument("entry_id")
@click.option("--reason", default="", help="Why, for your teammates")
@click.pass_context
def team_forget(ctx, entry_id, reason):
    """Remove an entry from the team's memory, for everyone."""
    from kaos.harness import shared
    o = ctx.obj
    try:
        res = shared.forget(o["bank"], o["scope"], o["root"], entry_id, reason)
    except shared.TeamError as e:
        raise click.ClickException(str(e)) from e
    console.print(f"Removed: {escape(shared.display_text(res['entry'])[:120])}")
    if res["review_incomplete"]:
        console.print(shared.REVIEW_NOTICE)
    elif res["still_shared"]:
        console.print("Another reviewed copy still defines this check. Your local decision stays in effect.")
    if shared.in_space(o["root"]):
        console.print("Check the private team's sync status to confirm publication.")
    else:
        console.print(f"Commit {escape(res['path'])} for review. Teammates receive the "
                      "removal when they fetch and sync after merge.")
    console.print("[dim]The text stays in Git history. Rotate any exposed secret.[/dim]")


def _one_team(name: str | None):
    """The team a command is about: the named one, or the only one."""
    from kaos.harness import teamspace
    teams = teamspace.spaces()
    if name:
        sp = teamspace.space(name)
        if sp is None:
            raise click.ClickException(f"You are not on a team called '{name}'.")
        return sp
    if not teams:
        raise click.ClickException("You are not on a team yet. `kaos team create <name>` "
                                   "starts one; `kaos team join <link>` joins one.")
    if len(teams) > 1:
        raise click.ClickException("Which team? " + ", ".join(t["name"] for t in teams)
                                   + ". Add --team <name>.")
    return teams[0]


@team_group.command("create")
@click.argument("name")
@click.option("--url", default=None, help="An empty private repository to use as the team space")
@click.option("--owner", default=None,
              help="GitHub account or organisation that owns the team's repository")
@click.option("--yes", "-y", is_flag=True, help="Do not ask before creating the repository")
def team_create(name, url, owner, yes):
    """Start a team: a private space for its members, projects and memory."""
    from kaos.harness import teamspace
    if url is None:
        owners = teamspace.owners()
        if owners and owner is None and len(owners) > 1 and not yes:
            console.print("Where should the team's private repository live?")
            for i, o in enumerate(owners, 1):
                console.print(f"  {i}  {escape(o['login'])}"
                              + ("  (your own account)" if o["kind"] == "you"
                                 else "  (organisation)"))
            n = click.prompt("Number", type=click.IntRange(1, len(owners)), default=1)
            owner = owners[n - 1]["login"]
        login = owner or (owners[0]["login"] if owners else None)
        if login and not yes and not click.confirm(
                f"Create a private repository {login}/{teamspace._slug(name)}-kaos-team on "
                f"GitHub for the team's space?", default=True):
            raise click.ClickException("Nothing was created.")
    try:
        sp = teamspace.create(name, url, owner)
    except teamspace.SpaceError as e:
        raise click.ClickException(str(e)) from e
    console.print(f"Team [bold]{escape(sp['name'])}[/bold] is ready.\n"
                  f"  · add a project: cd into it and run `kaos team link`\n"
                  f"  · invite someone: kaos team invite <their GitHub name>")


@team_group.command("join")
@click.argument("url")
def team_join(url):
    """Join a team from the link a teammate sent you."""
    from kaos.harness import teamspace
    try:
        sp = teamspace.join(url)
    except teamspace.SpaceError as e:
        raise click.ClickException(str(e)) from e
    names = [p["name"] for p in teamspace.team_projects(sp)]
    console.print(f"You are on team [bold]{escape(sp['name'])}[/bold] "
                  f"({len(teamspace.members(sp))} people).")
    console.print("Its projects: " + (", ".join(escape(n) for n in names) or "none yet")
                  + ".\nOpen one of them with `kaos chat` or the app and KAOS recognises it.")


@team_group.command("link")
@click.option("--team", "team_name", default=None, help="Which team, if you are on several")
@click.option("--name", default=None, help="The project's name on the team")
@click.pass_context
def team_link(ctx, team_name, name):
    """Make this project one of the team's: its conversations can share memory."""
    from kaos.harness import teamspace
    o = ctx.obj
    sp = _one_team(team_name)
    try:
        res = teamspace.link(sp, o["project"], name)
    except teamspace.SpaceError as e:
        raise click.ClickException(str(e)) from e
    console.print(f"[bold]{escape(o['project']['name'])}[/bold] is now a project of team "
                  f"{escape(sp['name'])}." + ("" if res["new"] else " (The team already had it.)"))
    if res["recognised_by"]:
        console.print(f"[dim]Teammates who open {escape(res['recognised_by'])} get it by "
                      f"itself.[/dim]")
    else:
        console.print("[dim]This folder has no git remote, so teammates link it by hand: "
                      "`kaos team link` in their copy.[/dim]")


@team_group.command("unlink")
@click.pass_context
def team_unlink(ctx):
    """This project stops being a team's on this computer."""
    from kaos.harness import teamspace
    teamspace.unlink(ctx.obj["project"])
    console.print("This project is yours alone again. What was shared stays with the team.")


@team_group.command("members")
@click.option("--team", "team_name", default=None)
@click.pass_context
def team_members(ctx, team_name):
    """Who is on the team."""
    from kaos.harness import teamspace
    sp = _one_team(team_name)
    teamspace.pull(sp)
    rows = teamspace.members(sp)
    if _as_json(ctx):
        click.echo(json.dumps({"team": sp["name"], "members": rows}, indent=2))
        return
    console.print(f"[bold]Team {escape(sp['name'])}[/bold]")
    for m in rows:
        state = "" if m["role"] == "owner" or m["joined_at"] else "  (invited, not joined yet)"
        console.print(f"  {escape(m['name']):<24} {escape('@' + m['github'] if m['github'] else ''):<22}"
                      f" {m['role']}{state}")
    console.print(f"[dim]Invite: kaos team invite <GitHub name> · join line to send: "
                  f"kaos team join {escape(sp['url'])}[/dim]")


@team_group.command("invite")
@click.argument("github_user")
@click.option("--team", "team_name", default=None)
@click.option("--yes", "-y", is_flag=True, help="Do not ask")
def team_invite(github_user, team_name, yes):
    """Invite someone: they get access to the team space and a join line."""
    from kaos.harness import teamspace
    sp = _one_team(team_name)
    user = github_user.lstrip("@")
    if not yes and not click.confirm(
            f"Invite {user} to team {sp['name']}? They will be able to read and add to "
            f"the team's memory for every project of this team.", default=True):
        raise click.ClickException("Nobody was invited.")
    try:
        res = teamspace.invite(sp, user)
    except teamspace.SpaceError as e:
        raise click.ClickException(str(e)) from e
    if res["github"]:
        console.print(f"{escape(user)} is invited. GitHub sent them the invitation to accept.")
    else:
        console.print(f"{escape(user)} is on the member list, but I could not give them access "
                      f"on GitHub from here. Add them as a collaborator on the team's "
                      f"repository yourself. [dim]{escape(res['note'])}[/dim]")
    console.print("Send them this line:")
    click.echo("  " + res["join"])


@team_group.command("remove")
@click.argument("github_user")
@click.option("--team", "team_name", default=None)
@click.option("--yes", "-y", is_flag=True)
def team_remove(github_user, team_name, yes):
    """Take someone off the team."""
    from kaos.harness import teamspace
    sp = _one_team(team_name)
    if not yes and not click.confirm(f"Remove {github_user} from team {sp['name']}?",
                                     default=False):
        raise click.ClickException("Nobody was removed.")
    try:
        res = teamspace.remove(sp, github_user)
    except teamspace.SpaceError as e:
        raise click.ClickException(str(e)) from e
    console.print(f"{escape(res['member'])} is off the team"
                  + ("." if res["github"] else ", but their access on GitHub could not be "
                     "removed from here: remove them from the team's repository yourself."))
    console.print("[dim]What they already have on their computer stays there.[/dim]")


@team_group.command("leave")
@click.option("--team", "team_name", default=None)
def team_leave(team_name):
    """Forget a team on this computer."""
    from kaos.harness import teamspace
    sp = _one_team(team_name)
    teamspace.leave(sp)
    console.print(f"Team {escape(sp['name'])} is gone from this computer. Your access on "
                  "GitHub is unchanged; ask an owner to remove you there.")


# ── kaos project ────────────────────────────────────────────────────

@click.group("project", invoke_without_command=True)
@click.option("--cwd", default=None, help="Folder (default: current directory)")
@click.pass_context
def project_group(ctx, cwd):
    """This folder's project: its name, its folders, its team."""
    from kaos.harness import projects
    ctx.ensure_object(dict)
    folder = Path(cwd or ".").expanduser().resolve()
    ctx.obj.update(folder=folder, project=projects.find(folder))
    if ctx.invoked_subcommand is None:
        ctx.invoke(project_show)


def _project_or_make(ctx) -> dict:
    from kaos.harness import projects
    if ctx.obj["project"] is None:
        ctx.obj["project"], _ = projects.ensure(ctx.obj["folder"])
    return ctx.obj["project"]


@project_group.command("show")
@click.pass_context
def project_show(ctx):
    """What project this folder is."""
    from kaos.harness import teamspace
    p = ctx.obj["project"]
    if _as_json(ctx):
        click.echo(json.dumps({"project": p}, indent=2))
        return
    if p is None:
        console.print("This folder is not a project yet. It becomes one the first time you "
                      "start a conversation here (`kaos chat`, the app).")
        return
    console.print(f"[bold]{escape(p['name'])}[/bold]")
    for f in p["folders"]:
        console.print(f"  {escape(f)}")
    tie = p.get("team")
    sp = teamspace.space(tie["team_id"]) if tie else None
    console.print("  team: " + (escape(sp["name"]) if sp else "none (`kaos team link` adds it "
                                                             "to a team)"))


@project_group.command("ls")
@click.pass_context
def project_ls(ctx):
    """Every project on this computer."""
    from kaos.harness import projects
    rows = projects.everything()
    if _as_json(ctx):
        click.echo(json.dumps({"projects": rows}, indent=2))
        return
    for p in rows:
        console.print(f"  {escape(p['name']):<28} {escape(p['folders'][0])}"
                      + (f"  (+{len(p['folders']) - 1} more)" if len(p["folders"]) > 1 else ""))
    if not rows:
        console.print("[dim]No projects yet.[/dim]")


@project_group.command("rename")
@click.argument("name")
@click.pass_context
def project_rename(ctx, name):
    """Give this project another name."""
    from kaos.harness import projects
    p = projects.rename(_project_or_make(ctx)["id"], name)
    console.print(f"This project is now called {escape(p['name'])}.")


@project_group.command("add")
@click.argument("folder")
@click.pass_context
def project_add(ctx, folder):
    """Group another folder into this project: they share one memory."""
    from kaos.harness import projects
    try:
        p = projects.add_folder(_project_or_make(ctx)["id"], folder)
    except ValueError as e:
        raise click.ClickException(str(e)) from e
    console.print(f"{escape(p['name'])} now has {len(p['folders'])} folders.")


@project_group.command("split")
@click.pass_context
def project_split(ctx):
    """Make this folder a project of its own, apart from the one it is inside."""
    from kaos.harness import projects
    p = projects.split(ctx.obj["folder"])
    console.print(f"{escape(p['name'])} is its own project now; new conversations here keep "
                  "their memory apart.")


@team_group.command("fold")
@click.pass_context
def team_fold(ctx):
    """Replace the many small memory files with one file of what is current."""
    from kaos.harness import shared
    o = ctx.obj
    try:
        res = shared.fold(o["root"])
    except shared.TeamError as e:
        raise click.ClickException(str(e)) from e
    if not res["folded"]:
        console.print("[dim]Nothing to fold yet.[/dim]")
        return
    console.print(f"Folded {res['folded']} files into {escape(res['path'])} "
                  f"({res['kept']} current entries). Commit it as one change.")


@team_group.command("org")
@click.argument("url", required=False)
@click.option("--off", is_flag=True, help="Stop using an organisation's memory")
@click.pass_context
def team_org(ctx, url, off):
    """Use an organisation's memory repository above the team's (a git URL)."""
    from kaos.harness import shared
    o = ctx.obj
    try:
        if not url and not off:
            team = shared.load(o["root"])
            console.print(escape((team or {}).get("organisation") or "No organisation set. "
                                 "`kaos team org <git URL>` sets one."))
            return
        team = shared.set_option(o["root"], "organisation", None if off else url)
    except shared.TeamError as e:
        raise click.ClickException(str(e)) from e
    if off:
        console.print("The team no longer uses an organisation's memory. Commit the team file.")
        return
    got = shared.org_fetch(team)
    n = len(shared.live(shared.org_ops(team)))
    console.print((f"Using {n} entries from {escape(url)}." if got else
                   f"Set, but {escape(url)} could not be fetched with your git sign-in yet.")
                  + " Commit the team file so everyone gets it.")


@team_group.command("claims")
@click.argument("state", type=click.Choice(["on", "off"]))
def team_claims(state):
    """Whether teammates' agents see which files yours is changing."""
    from kaos.harness import inflight
    inflight.set_claims(state == "on")
    console.print("Teammates see which files your conversations are changing."
                  if state == "on" else
                  "Your conversations no longer tell the team which files they change.")


# ── kaos doctor fix ──────────────────────────────────────────────────────

@click.command("fix")
@click.option("--yes", "-y", is_flag=True, help="Install what is missing without asking")
@click.option("--check", is_flag=True, help="Only look; install nothing")
@click.pass_context
def setup_cmd(ctx, yes, check):
    """Check this computer and get what KAOS needs: Git, an agent to think
    with, and the GitHub CLI. Asks before each install."""
    from kaos import setup_check as sc
    rows = sc.checks()
    if _as_json(ctx):
        click.echo(json.dumps({"checks": rows, **sc.summary(rows)}, indent=2))
        return
    for r in rows:
        mark = "[green]ok  [/green]" if r["found"] else \
            ("[red]need[/red]" if r["required"] else "[yellow]miss[/yellow]")
        console.print(f"{mark}  {r['name']:<12} "
                      + (escape(r["version"] or "found") if r["found"] else escape(r["why"])))
    todo = [r for r in rows if not r["found"]]
    if check:
        todo = []
    for r in todo:
        cmd = r["install"]
        if cmd is None:
            console.print(f"\n[dim]{escape(r['name'])}: no automatic install here. "
                          f"{escape(r.get('url') or 'Install it with your package manager.')}[/dim]")
            continue
        if cmd["admin"]:
            console.print(f"\n{escape(r['name'])} needs your administrator password. Run it "
                          f"yourself:\n  {escape(cmd['text'])}")
            continue
        # one agent to think with is enough: do not push all three on --yes
        if r["model"] and yes and any(x["found"] for x in rows if x["model"]):
            continue
        if not yes and not click.confirm(f"\nInstall {r['name']} with `{cmd['text']}`?",
                                         default=r["required"] or not r["model"]):
            continue
        console.print(f"[dim]$ {escape(cmd['text'])}[/dim]")
        res = sc.install(r["key"])
        console.print("[green]installed[/green]" + (f" · {escape(r['after'])}" if r.get("after")
                                                    else "") if res["ok"]
                      else f"[red]did not work[/red]\n{escape(res['output'][-600:])}")
    if sc.packaged() and os.name != "nt":
        link = sc.link_cli()
        if link["ok"]:
            console.print(f"\n`kaos` in a terminal: {escape(link['detail'])}"
                          + ("" if link.get("on_path") else
                             "\n[yellow]Add ~/.local/bin to your PATH to use it.[/yellow]"))
    state = sc.summary(sc.checks())
    if state["ready"]:
        console.print("\n[green]Ready.[/green] Start with `kaos app` or `kaos chat`.")
    else:
        if state["missing_required"]:
            console.print(f"\n[red]Still needed:[/red] {', '.join(state['missing_required'])}")
        if not state["has_model"]:
            console.print("\n[yellow]No agent to think with yet.[/yellow] Install Claude Code, "
                          "Codex or Gemini CLI and sign in once, or put an API key in kaos.yaml.")
        ctx.exit(1)


def register(cli) -> None:
    from kaos.cli.factory import factory
    for cmd in (factory, up, chat, consensus, lessons, sessions, usage, studio, desk_app, acp_server,
                connectors_group, models_group, team_group, project_group):
        cli.add_command(cmd)
    # `kaos doctor` looks; `kaos doctor fix` gets what is missing
    doctor = cli.commands.get("doctor")
    if doctor is not None and hasattr(doctor, "add_command"):
        doctor.add_command(setup_cmd)
