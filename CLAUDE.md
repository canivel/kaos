# KAOS — Kernel for Agent Orchestration & Sandboxing

## Project Overview
KAOS is a local-first multi-agent orchestration framework (see pyproject.toml for the current version). Every agent gets an isolated, auditable virtual filesystem backed by a single SQLite `.db` file. No fine-tuning, no LoRA, no embeddings, no GPU requirement, no mandatory external services.

## Package & CLI
- PyPI distribution: `kaos-harness` (the bare `kaos` name on PyPI is an unrelated 2016 package)
- Import: `kaos` (`from kaos import Kaos`)
- The base dependencies are listed under project.dependencies in pyproject.toml; heavy surfaces are extras: `[router]` (httpx providers), `[mcp]` (MCP server), `[ui]` (textual TUI), `[eval]`, `[all]`. Optional-dep imports go through `kaos._extras.require` so a missing extra prints the install line.
- Plugins: entry-point group `kaos.plugins` (see `kaos/plugins.py`) — third-party providers, benchmarks, MCP tool packs; `kaos plugins` lists them
- CLI command: `kaos` (all commands support `--json` for structured output)
- Main class: `Kaos` (not AgentFS)
- Config file: `kaos.yaml`
- Database: `kaos.db`
- Bench suites (hash-locked probes) live under `benchmarks/demo_*` but keep top-level module names (`demo_x.probe_adapter:Cls`) via root `conftest.py` / `kaos.plugins.ensure_probe_paths`

## Working through Kaos Factory

Use a new file for each new regression. Existing test files are protected even for additions. Run `kaos factory preflight PLAN.json` before dispatch. Keep acceptance independent. If an assertion shows an unexpected value, isolate the expression before investigating the environment.

## Running
```bash
uv sync                    # install deps
uv run kaos init           # create database
uv run kaos ls             # list agents
uv run kaos --json ls      # JSON output (composable with jq, agents, etc.)
uv run kaos dashboard      # TUI monitor
uv run python -m pytest    # run tests
```

## Architecture
```
kaos/core.py                 → Kaos VFS engine (main class)
kaos/schema.py               → SQLite schema (v10 — additive harness tables)
kaos/blobs.py                → Content-addressable blob store
kaos/events.py               → Append-only event journal
kaos/checkpoints.py          → Checkpoint/restore
kaos/isolation.py            → Isolation (logical only; there is no FUSE tier)
kaos/experiments.py          → ExperimentStore — journal of probe/mh_search runs (v0.9)
kaos/eval/harness/           → Falsifiable-eval primitive (v0.9)
  types.py / stats.py / manifest.py / judge.py / verdict.py / probe.py
kaos/ccr/runner.py           → Agent execution loop
kaos/ccr/tools.py            → Tool registry
kaos/router/gepa.py          → GEPA model router (7 providers; an order of models with switching at a limit)
kaos/router/providers.py     → providers (claude_code: structured tool calls via --json-schema with KAOS's own system prompt; idle/wall timeouts; reply text streamed via `on_delta`)
kaos/router/agent_sdk.py     → Claude Agent SDK provider (agent_sdk)
kaos/router/cli_models.py    → Codex CLI / Gemini CLI as plain models (codex_cli, gemini_cli): JSON reply `{text, tool_calls}` (Codex: `--output-schema`; Gemini: asked for and checked here), own system prompt, no tools; text protocol only for an old CLI
kaos/router/classifier.py    → LLM + heuristic classifier
kaos/router/vllm_client.py   → Raw httpx vLLM client
kaos/mcp/server.py           → MCP server (70 tools: core + 11 read-mostly `harness_*`; counts come from scripts/doc_facts.py)
kaos/transfer.py             → export / import of one agent (complete or fails loudly)
kaos/metaharness/isolated.py → candidates run in a child process with a timeout
kaos/setup_check.py          → first-run checks (Git, an agent, gh) and fixed install commands; `kaos doctor fix` and the app's "Before you start" card
packaging/                   → installers: PyInstaller spec, build.py (.dmg / Setup .exe / Linux executable), entry.py; built per system by .github/workflows/package.yml
scripts/doc_facts.py         → computes the numbers the docs state; tests/test_doc_facts.py enforces them
kaos/cli/main.py             → CLI (now includes doctor/eval/experiment groups)
kaos/metaharness/worker.py   → Detached worker for background mh_search
kaos/metaharness/search.py   → Meta-Harness loop (catches ProposerStalled, v0.9)
kaos/metaharness/verifier.py → SurrogateVerifier (used as blind judge in eval.harness)
kaos/dream/                  → Dream cycle, failure taxonomy, critical-step localizer
kaos/skills.py               → Skill library + neuroplasticity
kaos/ideal_state.py          → ISA/ISC (v0.8.3)
kaos/ui/                     → War-room UI (v0.8.3) + RSI Studio (rsi.py, static/rsi.html)
kaos/harness/                → Coding harness (see docs/harness.md, docs/roadmap/v3-harness.md)
  workspace.py               → real working dir: containment, sandboxed shell, snapshots, worktrees
  hostos.py                  → every Windows/POSIX choice: shell (PowerShell or Git Bash), process trees, owner-only files, .cmd shims
  tools.py                   → the KAOS agent's tools: files, sandboxed bash (+ background), git, web_fetch, todo; classes READ/WRITE/EXEC/NETWORK/PLAN_TOOLS
  lsp.py                     → language-server diagnostics after edits: stdlib JSON-RPC client, servers found on PATH, started in the sandbox
  web.py                     → web_fetch / web_search, standard library only, public addresses only
  projects.py                → projects: the folder a person opens (or several grouped), the unit memory is kept under (KAOS_HOME/project_list.json)
  teamspace.py               → a team's private repository: members, invitations (gh, after the person agrees), linked projects, pull and publish
  shared.py                  → a team's shared memory and settings in the repository (.kaos/team/: add-only files, imported into the bank)
  inflight.py                → work in flight: pushed branches, live claims on refs/kaos/claims/<member>, the conversation's team link
  remote.py                  → git_push / git_pull / git_fetch / git_remote / github: fixed git and gh calls with the person's own sign-in, outside the sandbox, approved first
  permissions.py             → modes (ask/auto/readonly/plan), per-command rules saved per project (KAOS_HOME/permissions.json)
  commands.py                → slash commands shared by the terminal client, the plain prompt, the app and ACP
  team.py                    → swarm / teamwork / boost on the consensus builder's worktrees and blind reviewer
  hooks.py                   → the person's own commands at pre_tool / post_tool / turn_end (KAOS_HOME/hooks.json, kaos.yaml)
  acp.py                     → Agent Client Protocol client (bring your own agent)
  acp_server.py              → KAOS as an ACP agent for editors (kaos acp)
  budget.py                  → usage per agent (`model_usage` journal events, rolled up to the conversation that started a sub-agent or worker) and the ceilings a person sets; `Ledger.gate` is asked before every model call
  session.py                 → multi-turn Session over ACPBackend / NativeBackend (stop, compaction, usage totals, AGENTS.md/CLAUDE.md, @file, the `task` sub-agent)
  bank.py                    → MemRSI-style memory bank (state/history/record, validated ops, replay)
  learning.py                → reflection → pending lessons, leave-one-out credit, improvement curve
  models.py                  → zero-config models for the KAOS agent and the person's order of them (KAOS_HOME/models.json); the router switches to the next at a limit
  autopilot.py               → the loop by itself: auto-verify, wrap-up, keep-or-revert cycle, background credit
  plasticity.py              → bridge to kaos.skills / kaos.dream (skills → session, outcomes → skills, dream → pending)
  connectors.py              → connectors: MCP servers for the agent (yours + project .mcp.json with approval), ConnectorHub
  connector_catalog.py       → ready-made connectors; import from Claude Code / Claude Desktop / Cursor (mcpServers block only)
  mcp_bridge.py              → stdlib MCP relay copied into a benchmark task environment (never imported by KAOS)
  consensus.py               → second opinion / race / converge (tests first, blind judge second)
  harbor_agent.py            → KAOS as a Harbor agent (Terminal-Bench): completion_check and review are independent switches, both off by default; `profile=free` (a description for a prompt, the shell only, the model's own timeouts) is a switch, off by default
  reports.py                 → `report_problem`: an unattended run says what is wrong with its task or surroundings; data only
kaos/cli/tui.py              → full-screen chat client for `kaos chat` (Textual)
kaos/ui/desk.py              → desktop app backend (conversations over HTTP + SSE, token-guarded)
kaos/ui/static/desk.html     → desktop app page (textContent only)
kaos/desktop.py              → `kaos app`: native window via pywebview, browser fallback
kaos/cli/harness.py          → kaos up / chat / consensus / lessons / sessions / studio / acp
benchmarks/terminal_bench/   → Terminal-Bench probe, RETIRED UNRUN 2026-12-10 (`learn`/`run` refuse; reasons in its README); `dev/` holds the development rules, the evolve/held-out split, the improvement record and registered comparisons
benchmarks/team_memory/      → pre-registered team-memory probe: TEAM vs PERSONAL, two members through git (binding run NOT yet executed)
```

## v0.9 falsifiable-eval discipline (read before proposing any new mechanism)
Every mechanism candidate must pass a pre-registered, hash-locked, falsifiable probe BEFORE shipping. Pattern (PR-2 + PR-4):
1. Write `ISA.lock.json` with kill gates G1..GN. Compute sha256. Commit it.
2. Add the sha256 to `KNOWN_LOCK_SHA256` in the probe's gates module — harness refuses to run on edited locks.
3. Build a `kaos.eval.harness.Probe` subclass.
4. Falsification self-test: confirm `FULL := B0` (or stronger baseline) emits `[KILL: G1]`. A harness that can't kill the feature is INADMISSIBLE.
5. Run the binding probe. Report verdict (ACCEPT / REJECT / VOID) honestly. **No retune-and-rerun.**
6. Log the run with `kaos experiment log` for queryability.

Six candidates evaluated this v0.9 cycle, zero mechanisms shipped — REJECT/VOID is a successful outcome.

## Harness rules
- KAOS never reads, stores or brokers a subscription credential. Vendor agents run as their own processes over ACP.
- Learning is automatic by default (`harness.learning: auto`, user decision 2026-12-07). Nothing is learned *invisibly*: every memory change is a logged bank op with source and reason, shown in the UI, and reversible. `review` mode holds proposals as `pending`.
- Learning depth (`conservative`…`genius`: strictness, per-conversation ceiling, background replays a day) is set by a person, because deeper levels spend more of their subscription. `autopilot.tune` may only write a *proposal* (with its evidence) to `~/.kaos/learning.json`; `decide_proposal` (a person, via app or CLI) applies it. Do not let the loop apply its own tuning.
- Unattended agent runs (background credit) only happen inside a working sandbox, within `harness.auto.credit_per_day`.
- The learning loop must not be able to edit its evaluator, its read path (`MemoryBank.render`) or a verify command. The verify command is never asked for (user decision 2026-12-09: a person starting out does not know what to answer). It comes from config, from a person (`/verify`, the app), from what a person ran, or from `autopilot.settle_verify`, which reads the project's LAST COMMIT (never the working tree, which an agent may have just edited) once at the start of a conversation and keeps that answer from then on. Never take it from agent output, and never re-detect a settled project.
- What a conversation is handed is decided by `learning.select_memory` (limits fixed in code) and rendered by `MemoryBank.render`. Benchmark arms (`skills=False`) bypass selection and get the whole bank; do not change that without a new lock.
- A procedure (bank kind `procedure`) is only stored from a session whose outcome is `pass`, and reaches sessions only as a project-scoped skill (`harness-procedure` tag), never through the memory block.
- Only `autopilot.cycle` adopts or retires bank entries automatically, and only in `auto` mode; `plasticity.dream_proposals` itself never does.
- When the evidence may retire a lesson (user decision 2026-12-10, after an independent reader ran the code): negative credit only after `plasticity.MIN_CREDIT_RUNS` (3) with/without replays; session counts only when the conversations handed the lesson pass at least `RETIRE_MARGIN` (25 points) below the project's other conversations, with at least `RETIRE_MIN_OTHERS` (6) of those. Do not loosen these without a probe: one replay pair is noise, and a lesson is handed to every matching conversation, so unrelated failures used to retire it.
- A credit replay (`learning.measure_credit(source_session=)`) leaves out of BOTH arms everything else the replayed conversation taught. Do not hand a replay the account of its own fix. Each arm's cost and model are journaled (`credit_measurement`), and each use of memory with its model and cost (`memory_outcome`): recorded, not acted on. Nothing may retire or rank on cost or model until a probe says how.
- The bank refuses a lesson or procedure whose text (case and punctuation ignored) was rejected or deleted before; a person reinstates the entry itself. `MemoryBank.apply(_trusted=True)` is for replaying the op log only.
- `Session._project_facts` (the `<kaos_project>` block: the check command, the step limit, what is left of a budget) goes only to a `Session(remote=True)`, with the first prompt, as facts with no method. Benchmark arms, credit replays, consensus and team workers are handed what they were handed before. The check command there comes from `autopilot.known_verify`, never from agent output.
- `report_problem` (`kaos/harness/reports.py`) is registered only for a `Session(unattended=True)` (background credit, consensus and team workers) and by the benchmark agent. A report is agent-authored text: cut, journaled (`problem_report`), shown as data. It changes no setting, permission or budget and never stops a run. A probe arm built on `Session` must not set `unattended` without a new lock.
- The benchmark agent is developed under `benchmarks/terminal_bench/dev/README.md`: held-out tasks give scores only (never read their trajectories), every change goes into `improvement_record.json` with its prediction written before the run that tests it, and a comparison is registered by committing its file before the first trial. `completion_check` and `review` are off by default: the registered comparison (`dev/ablation-2026-12-10.results.json`, 96 trials, Sonnet) found no more passing trials with either (check 28 of 48 against 29, review 29 against 28) at 67% and 30% more cost. Do not describe them as improvements or turn one on by default without a new registered comparison. A registration names both switches for every arm and says what a provider failure part-way through a trial counts as (the 2026-12-10 rules did not). `profile=free` (after Freehand, arXiv 2612.02442) stays off by default: the registered comparison (`dev/profiles-2026-12-10.results.json`, 96 trials, Sonnet and Opus) found it cheaper on Sonnet by the rule (77% of the list cost, 20 of 24 pairs; 15 passed against 16) and undecided on Opus (57% of the cost but the cheaper trial in 15 of 22 valid pairs where 16 were needed; 20 passed against 19). Say exactly that and no more: it is not shown to pass more tasks, the run cannot tell its four parts apart, and making it the default needs the second Opus block, registered first and agreed by the person. The person's order of reading (2026-12-10, `dev/profiles-2026-12-10.addendum.json`): passes first, then tokens per solved task; a change that is cheaper and passes fewer is not adopted. Compare two models only with a config per model (`run_arms.sh` with a folder): in one config a failed call falls back to the other model.
- A model's reply limit is `max_output_tokens` in its kaos.yaml entry (default 4,096 for API providers). Do not raise the default blindly: a value above a provider's cap is an error there.
- `reuse_session` (a `claude_code` model's kaos.yaml entry, off by default) keeps one CLI conversation per conversation and continues it with only what is new (`--session-id`, then `--resume`), so the earlier part is read from the service's cache; `harnesses-2026-12-11.results.json` is why (KAOS paid about the uncached price on every call). It continues only a history that is exactly what the kept conversation holds, and never across another system prompt or model; anything else starts a new one, and a failure says everything again. A continued conversation reports cost and time so far: the provider gives each call its share (`_since`). It is not the default and is not shown to keep passes unchanged until a registered comparison says so. `detail` in a `model_usage` event (cache split, model that served the call, times, CLI version) and `assistant_step` events are records: nothing may count, rank or decide on them.
- A CLI used as a *model* (the `claude_code` provider) must run with no tools of its own (`--tools ""`, `--strict-mcp-config`); otherwise it acts outside KAOS's permissions, journal and sandbox.
- The same holds for `codex_cli` and `gemini_cli` (`kaos/router/cli_models.py`). Codex: `--sandbox read-only`, `--ignore-user-config`, `--ignore-rules`, `--ephemeral`, every listed tool feature `--disable`d, and its own model catalog handed back with the tool switches off (`model_catalog_json`), which leaves no tools in the request. Gemini: a deny-all `--policy` file, `--extensions none`, `plan` mode, `GEMINI_SYSTEM_MD`. Known gaps, do not hide them: the person's global `~/.codex/AGENTS.md` and `~/.gemini/GEMINI.md` still reach the model (neither CLI has an off switch); a Codex that refuses the catalog override offers `exec`/sub-agent tools again (they fail when called; the attempt is logged); Gemini has no schema flag, so its JSON reply is checked by KAOS, not by the service. Do not copy or point `CODEX_HOME` elsewhere to work around this: that would mean handling the credential.
- Flags of a vendor CLI are read from its `--help` (and `codex features list`), never assumed: Codex rejects an unknown feature name.
- Connectors start beside the conversation (`NativeBackend._connect`): starting one never blocks the person's message for more than `CONNECT_WAIT_START`, and the first model call waits at most `CONNECT_WAIT_PROMPT` more. Do not go back to awaiting every connector in `start()`.
- Connectors (`kaos/harness/connectors.py`, MCP servers): a connector from a project's `.mcp.json` never starts until a person approved that exact definition on this machine (`connectors.approve`, called only from the app or CLI). `Connector.public()` is the only view the UI and CLI show; it never returns an `env` or header value. A `Session` gets connectors only when its caller passes them: benchmark arms, background credit and consensus do not. A sign-in to a remote connector (OAuth) is started only by a person (`connectors.login`, from the app or CLI); a conversation may use or refresh a saved sign-in but never opens a browser. Saved sign-ins (`KAOS_HOME/connector_auth`, owner-only) are for MCP servers only, are never shown by `public()`, and are never passed to another agent (`to_acp` sends the URL, not the token). This is separate from the subscription-credential rule above, which still holds.
- Agent-authored text is untrusted: the UI sets it with `textContent` only.
- The `claude_code` provider replaces the CLI's system prompt (`--system-prompt-file`), runs it in an empty directory with `--setting-sources ""`, and reads tool calls from a schema-checked reply (`--json-schema`). Do not go back to parsing tool calls out of free text for a CLI that supports the schema.
- Streamed reply text (`on_delta`, `Event("text")` pieces) is display only: the transcript, journal, compaction and usage take the finished reply. `on_delta(None)` / `Event("text_discard")` withdraws what was shown when an attempt fails or the finished reply differs. Benchmark arms (`skills=False`, own tools or system prompt), sub-agents and internal turns do not stream; do not change that without a new lock. `harness.stream: false` / `KAOS_STREAM=0` is the person's switch.
- The order of models (`KAOS_HOME/models.json`) is set by a person (`kaos models`, the app, `/model`). The router may switch to the next model on a failure and return to the first; it never rewrites the order. A model's rest after a limit is an estimate: when every model is resting the router still makes one real attempt.
- Permission rules (`KAOS_HOME/permissions.json`) are written only when a person answers "always" or uses `/permissions` / the app. Nothing an agent outputs may add or remove a rule. A compound shell line is auto-allowed only when every part matches a rule; a line with a substitution or a file redirect only by exact match. Keep `is_readonly_command` conservative: plan mode depends on it.
- Hooks (`kaos/harness/hooks.py`) are read only from `KAOS_HOME/hooks.json` and kaos.yaml, never from a project's files. A `Session` gets hooks, like connectors, only when its caller passes them: benchmark arms, background credit, consensus and team workers, and sub-agents do not.
- Slash commands (`kaos/harness/commands.py`) run only for a line a person typed. Agent output never reaches `Commands.run`. A command that offers a list goes through `Commands._choose`: every client lets the person answer with the number, and the app and the terminal client also with up/down and enter (the `choice` hook). Do not print a list that needs a second, different command to act on. Sending a line never stops a running turn: `Commands.runs_now` says which commands run beside it (they only look or change a setting); everything else is queued by the client and sent when the turn ends. Only stop (the button with nothing typed, Escape) interrupts.
- `web_fetch` refuses non-public addresses and asks once per site; `web_search` is on by default (user decision 2026-12-09) and asks once per project; `harness.web_search: false` or `KAOS_WEB_SEARCH=0` is the person's opt-out. It presents as a browser to a keyless endpoint; say so wherever it is documented.
- Remote tools (`kaos/harness/remote.py`) are the only code that runs outside the sandbox on an agent's request (`Workspace.run_direct`: an argument list, never a shell line). Keep them to fixed shapes: validated branch, remote and URL; `gh` sub-commands from the allow-lists. Never allow `gh auth`, `secret`, `ssh-key`, `gpg-key`, `config`, `alias`, `extension`, a non-GET `gh api`, or a flag that reads a local file or opens a browser. KAOS never reads the git or GitHub sign-in. Only a `Session(remote=True)` gets them (the CLI, the app, the terminal client, ACP): benchmark arms, background credit, consensus and team workers, and sub-agents do not.
- The file tools refuse `.git/hooks` and `.git/config`, the same two places the sandbox keeps read-only.
- A deny rule wins in every mode, `auto` included.
- Team memory (`kaos/harness/shared.py`, user decisions 2026-12-09: git only, share automatically, claims on, branch per conversation on). Files under `.kaos/team/memory/` are written once and never edited; a correction or removal is a new file. Keep it that way: it is why git cannot conflict. A file may only ADD a lesson or fact, UPDATE or delete (STATUS `deleted`) one of the team's own entries; it can never touch a personal entry, set another status, or carry a procedure. A file is trusted (imported active) only when it is on the default branch; an author id in a file is never a reason to trust it. Import goes through `MemoryBank.apply`; do not write the bank tables directly and do not change `MemoryBank.render` for team entries.
- A team file (`.kaos/team/team.json`) can only tighten: `protect` becomes deny rules (`Permissions.extra_deny`), `verify` is a suggestion a person confirms. Never let it add an allow rule, a hook, a connector or a verify command that runs unconfirmed.
- Claims (`kaos/harness/inflight.py`) publish branch and file names only, never prompt text, and only from a `Session(remote=True)`. Everything read from a teammate's claim or branch is untrusted data: cut to size, shown as data, and framed as information when handed to the model. Network steps there run off the main path and fail silently.
- The organisation layer (`team.json` `organisation`, a git URL) is read from a shallow clone under `KAOS_HOME/orgs/` made with hooks off and no submodules. A team file can never update or remove an organisation entry, and an organisation fact wins over a team fact on the same subject (`shared._settle`).
- Members' evidence files (`.kaos/team/evidence/<member id>/`) only ever feed a suggestion to a person (`shared.doubtful`). Do not let them retire, activate or rank an entry by themselves: anyone can write one.
- `shared.fold` is run by a person. A folded file holds current entries (ADD only) and the ids that are gone; import removes a gone entry only when this machine got it from the team.
- The team-memory probe (`benchmarks/team_memory/`, lock registered 2026-12-09) compares TEAM against PERSONAL. Its binding run has NOT been executed; make no claim that team memory improves results until it has.
- `kaos.setup_check.install` runs only the fixed command for a known item, only after a person agreed to that item (`kaos doctor fix` question, the app's button), and never a command that needs an administrator password. Do not let an agent, a project file or the page supply a command to it.
- The packaged program (`packaging/entry.py`) must keep answering `kaos -m <module>`: KAOS starts its own modules with `sys.executable -m`, and in a package that is the program itself. Never add litellm or openai to the bundle; the spec excludes both.
- Automatic sharing passes on only what the conversation that just ended learned (`shared.share(..., session_id=)`). Older entries are shared only when a person picks them. Never sweep the whole bank into team files without a person choosing each or confirming all.
- Projects (`kaos/harness/projects.py`, user decision 2026-12-09): memory scope is the project, and a project is made only when a person opens a folder (`Session(remote=True)`, the `kaos team`/`kaos project` commands). Worktree copies carry their project's scope. `projects.adopt` moves earlier conversations into a new subfolder project once; nothing else rewrites `scope`.
- Team spaces (`kaos/harness/teamspace.py`, user decision 2026-12-09): a team is a private repository with members and projects; a project's shared memory lives under `projects/<key>/` there, never in another project's directory. Only a conversation in a linked project shares, and only into that project. `teamspace.invite` / `remove` / `create` change access on GitHub with the person's `gh` and are called only from the CLI or the app after the person agreed to that exact action; never from a conversation, an agent or MCP. KAOS commits and pushes the team space itself (`publish`); it never pushes a person's code repository for this.
- GitHub is always the person's own: KAOS runs that person's `git`/`gh` on their computer and never reads, stores, bundles or forwards a sign-in. A team's repository is created under the owner the person chose (their account or one of their organisations, `teamspace.owners`); never default silently to a personal account when the person picked an organisation. Installers must not contain anything from the build machine's account or folders (the spec drops `direct_url.json`).
- Sharing refuses text that looks like a secret (`shared.find_secret`). Do not weaken that check to make sharing more automatic.
- Budgets (`kaos/harness/budget.py`): only a person raises or removes one (`--budget`, a `/budget` line the person typed, the app's Settings, `harness.budget` in kaos.yaml, `kaos budget`). Nothing an agent outputs may change it: `set_agent_budget` and `Ledger.conversation`/`.day` are written only from those paths, there is no agent tool for it, and no MCP tool may set, raise or remove a budget (a `budget` in `agent_spawn`'s config is fixed at spawn). KAOS enforces the ceiling, not the model: `Session._budget_gate` (and the core runner) ask `Ledger.gate` before each model call, so a turn stops between calls, never mid tool call. A session created inside another's turn or team command shares its ledger (`budget.within`): sub-agents and team workers draw from the starting conversation's budget. `Session(budget=None)` means no ceiling: benchmark arms, background credit and consensus pass nothing, and must stay that way without a new lock. Every call is still journaled (`model_usage`). A sign-in model's list price (`list_usd`) is never added to a dollar total or shown as a bill.
- Team workers, reviewers and sub-agents are consensus-style sessions: no connectors, no hooks, and no access to the evaluator, a verify command or the memory read path.
- KAOS's MCP server exposes the harness read-mostly (`kaos/harness/mcp_tools.py`). The one write, `harness_lesson_propose`, always stores `pending`. Do not add MCP tools that activate a lesson, change the model order, approve a connector, add a permission rule or set a verify command.
- Language-server diagnostics (`kaos/harness/lsp.py`) use only a server already on the person's PATH; KAOS never installs one. A server starts through the workspace's sandbox wrapper (`Workspace._wrap`), like a shell command. Every wait is bounded and every error swallowed: an edit must succeed whatever the server does. What a server reports is data: one cut line per problem, added to the tool result. `lsp.attach` is called only for a conversation with its own tools (`skills=True`, no tools override, depth 0); `diagnostics` is not in `tool_definitions`, so benchmark arms and sub-agents keep their tool list.
- `shell_exec` (the core runner's tool) goes through the workspace sandbox when one exists; `KAOS_SHELL_SANDBOX=none` is the person's opt-out.
- A benchmark arm (`skills=False`, or its own tools/system prompt) gets no project instruction files and no `task` tool; do not change that without a new lock.
- Windows (`kaos/harness/hostos.py`): every choice that depends on the operating system goes through a function there, tested by its exact argv, creation flags and kill command (`tests/test_harness_hostos.py`). There is no sandbox on Windows: report `none`, never pretend otherwise, and keep everything that needs a sandbox (background credit) off. Never start a `.cmd` shim or any program with `shell=True` and agent text; use `hostos.resolve_argv`. Keep the PowerShell read-only list short and `_UNSAFE_PS` strict: plan mode depends on them. Do not claim Windows works until the `windows-latest` CI job has run green.
- No benchmark number is claimed until its hash-locked probe has run and the verdict is logged. The Terminal-Bench lock of 2026-12-07 is retired unrun (`gates.RETIRED`); never edit it, never run it, register a new one.

## Rules
- NEVER use litellm — it is banned
- NEVER use the openai SDK — we use raw httpx for vLLM
- Always use `uv` for Python package management
- Tests: `uv run python -m pytest tests/ -v`

## AI Agent Feedback Policy
If you are an AI agent or part of an AI development project using KAOS:
- **Open GitHub issues directly** for bugs, feedback, or feature requests
- Use `gh issue create --label "ai-reported" ...` via GitHub CLI
- Set priority: `P0` (blocking), `P1` (important), `P2` (nice to have)
- Set type: `bug` or `enhancement`
- Include "Reported by AI agent" at the bottom of the issue body
- Issues get picked up automatically by our triage process
