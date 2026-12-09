# KAOS CLI Reference

All commands support `--json` for structured output (composable with `jq` and agent frameworks).

```bash
kaos --json <command>
```

---

## Setup & Init

### `kaos setup`
Interactive wizard. Picks a model preset, generates `kaos.yaml`, initializes the database, and auto-installs the MCP server into Claude Code.

```bash
kaos setup
```

Presets: Claude (Sonnet/Opus), OpenAI (GPT-4o), local vLLM (7B/70B), or custom endpoint.

### `kaos init`
Initialize a new database at the default path (`./kaos.db`) or a custom path.

```bash
kaos init
kaos init --db ./my-project.db
```

### `kaos demo`
Seed a demo database with realistic agent data and open the web dashboard. No API keys needed.

```bash
kaos demo
kaos demo --port 9000
kaos demo --no-browser
```

Creates `demo.db` with 3 execution waves: code review swarm, parallel refactor, prod triage.

---

## Running Agents

### `kaos run`
Spawn and run a single agent.

```bash
kaos run "Refactor auth.py to use JWT tokens" --name auth-agent
kaos run "Find security vulnerabilities" --name security --db ./project.db
```

Options:
- `--name`, `-n` — agent name (auto-generated if omitted)
- `--db` — database path (default: `./kaos.db`)
- `--budget` — a ceiling for this agent and the agents it starts: `2m` or `500k`
  (tokens), `$5`, `"40 calls"`. KAOS checks it before every model call; at 100%
  the run ends before the next call and can be resumed after `kaos budget`

### `kaos parallel`
Run multiple agents simultaneously. Each `-t name "prompt"` pair is one agent.

```bash
kaos parallel \
  -t security  "Find vulnerabilities in auth.py" \
  -t tests     "Write unit tests for auth.py" \
  -t docs      "Update API documentation"
```

Options:
- `-t name prompt` — define an agent (repeatable)
- `--db` — database path

---

## Inspecting Agents

### `kaos ls`
List all agents with their status and what each has used (tokens, model calls,
dollars only when a provider reported a cost). An agent that started others
shows their use too. With `--json` each agent has a `usage` object and, when
one is set, its `budget`.

```bash
kaos ls
kaos ls --db ./project.db
kaos --json ls | jq '.[] | select(.status == "failed")'
kaos --json ls | jq '.[] | {name, tokens: .usage.tokens}'
```

### `kaos usage`
What your agents used: today, the last days, by day, by project and by model.
Tokens and model calls for everything; dollars only where the provider reported
a real cost (a sign-in counts against your plan, not a bill).

```bash
kaos usage
kaos usage --days 30
kaos --json usage | jq '.by_model'
```

The default database is the harness one (`~/.kaos/kaos.db`, or `./kaos.db`
when it exists); `--db` picks another.

### `kaos budget`
See or set one agent's ceiling. It covers the agent and the agents it starts.

```bash
kaos budget my-agent           # what it used, and its ceiling
kaos budget my-agent 4m        # tokens (also 500k, $5, "40 calls")
kaos budget my-agent off       # remove it
```

Only a person changes a budget: there is no agent tool and no MCP tool for it.
`kaos spawn NAME --budget 2m` and `kaos run ... --budget 2m` set one at the
start, as does `config: {budget: "2m"}` in MCP `agent_spawn`. For a harness
conversation use `kaos chat --budget 2m` or `/budget` (see
[the harness guide](harness.md#usage-and-budgets)).

### `kaos status`
Detailed status for one agent.

```bash
kaos status <agent-id>
kaos --json status <agent-id>
```

### `kaos logs`
Full conversation log and event timeline for an agent.

```bash
kaos logs <agent-id>
kaos logs <agent-id> --tail 20    # last 20 events
```

### `kaos read`
Read a file from an agent's virtual filesystem.

```bash
kaos read <agent-id> /path/to/file
kaos read <agent-id> /src/auth.py
```

---

## Checkpoints

### `kaos checkpoint`
Create a named snapshot of an agent's files and state.

```bash
kaos checkpoint <agent-id> --label "before-migration"
kaos checkpoint <agent-id> -l "pre-refactor"
```

### `kaos checkpoints`
List all checkpoints for an agent.

```bash
kaos checkpoints <agent-id>
kaos --json checkpoints <agent-id>
```

### `kaos restore`
Roll back an agent to a previous checkpoint. Other agents are unaffected.

```bash
kaos restore <agent-id> --checkpoint <checkpoint-id>
```

Get checkpoint IDs from `kaos checkpoints <agent-id>`.

### `kaos diff`
Show what changed between two checkpoints: files added/removed/modified, state changes.

```bash
kaos diff <agent-id> --from <checkpoint-id-A> --to <checkpoint-id-B>
```

---

## Querying

### `kaos query`
Run arbitrary SQL against the database.

```bash
kaos query "SELECT name, status FROM agents"
kaos query "SELECT SUM(token_count) FROM tool_calls"
kaos query "SELECT * FROM events WHERE agent_id = 'abc123' ORDER BY timestamp"
```

See [schema reference](schema.md) for all tables.

### `kaos search`
Full-text search across all agent files and state.

```bash
kaos search "SQL injection"
kaos search "ConnectionError" --db ./project.db
kaos --json search "keyword" | jq '.results'
```

### `kaos index`
Build a `/index.md` file in an agent's VFS summarizing all its files (for faster search).

```bash
kaos index <agent-id>
```

---

## Agent Lifecycle

### `kaos kill`
Terminate a running agent.

```bash
kaos kill <agent-id>
```

### `kaos export`
Export one agent (id or name) to a standalone database file holding only that
agent: files with their history, state, tool calls, events and checkpoints.
The file appears only when the export is complete; `--force` overwrites.

```bash
kaos export <agent> --output agent-snapshot.db
```

### `kaos import`
Import every agent from an exported database file. All-or-nothing: either every
row arrives, or nothing changes and the error says what was missing. An agent
that is already present is skipped (`--merge`, the default) or overwritten
(`--replace`).

```bash
kaos import agent-snapshot.db
kaos import agent-snapshot.db --replace
```

### `kaos gc`
Free disk space. A dry run unless `--apply` is given.

```bash
kaos gc                           # what would be freed; changes nothing
kaos gc --apply                   # delete unused contents and VACUUM the file
kaos gc --apply --prune-history   # also drop old file versions no checkpoint needs
```

---

## Try the core without a model

```bash
kaos init
kaos spawn alice                                # an empty agent
kaos write alice /notes.txt "hello"             # text, --from FILE, or stdin
kaos cp ./report.md alice:/docs/report.md       # into an agent
kaos cp -r ./src alice:/src                     # a whole directory
kaos cp alice:/docs/report.md ./out.md          # out of an agent
kaos files alice /docs                          # list an agent's files
kaos read alice /notes.txt
kaos checkpoint alice --label before-edit
```

`spawn`, `write`, `cp`, `files`, `read`, `search --agent` and `export` accept an
agent name, a full id, or a unique id prefix. Paths are rooted at `/`; `..` is
resolved and a path that would leave the agent's root is refused.

---

## Dashboard & Monitoring

### `kaos ui`
Launch the web dashboard. Opens a browser tab with the Gantt timeline, live event feed, and agent inspector.

```bash
kaos ui
kaos ui --port 9000
kaos ui --db ./project.db --no-browser
```

The UI has no login, so it is deliberately narrow: it listens on `127.0.0.1`
only (`--allow-remote` to override), serves only the database given with
`--db` (add more with `--allow-db PATH`), sends no CORS headers, and refuses
requests from other web origins or addressed to another host name.

See [Dashboard guide](dashboard.md) for details.

### `kaos dashboard`
Launch the terminal TUI monitor.

```bash
kaos dashboard
kaos dashboard --db ./project.db
```

---

## MCP Server

### `kaos serve`
Start the MCP server (68 tools) for Claude Code and other MCP-compatible clients.

`--agent-scope NAME` (or `KAOS_MCP_AGENT_SCOPE`) limits the server to one agent and the agents it spawns: file and agent tools refuse any other agent, and `agent_query` and the `mh_*` tools are unavailable. Without it every agent is reachable, as before.

```bash
kaos serve --transport stdio       # for Claude Code / most clients
kaos serve --transport sse         # HTTP/SSE transport
kaos serve --port 8765             # custom port (SSE only)
```

See [MCP integration guide](mcp-integration.md) for setup.

---

## Meta-Harness

Commands for running automated prompt/strategy optimization searches.

```bash
kaos mh search -b <benchmark> -n <iterations>   # start a search
kaos mh search -b text_classify -n 10 -k 2      # 10 iterations, 2 candidates each
kaos mh search -b lawbench -n 20 --background   # run detached
kaos mh status <search-id>                       # poll progress
kaos mh frontier <search-id>                     # view best harnesses
kaos mh knowledge                                # view persistent knowledge base
kaos mh resume <search-id>                       # resume interrupted search
```

See [Meta-Harness guide](meta-harness.md) for details.

---

## Doctor

### `kaos doctor`
Offline health check. Nothing is sent anywhere and nothing is changed (a
missing database is not created, an old one is not upgraded).

```bash
kaos doctor
kaos doctor --db ./project.db
kaos --json doctor            # {"ok": ..., "checks": [{name, status, detail, fix}]}
```

One line per check, each `ok`, `warn` (works, with a limit) or `fail` (fix this
first) and what to do next: Python version, KAOS version, installed extras,
database, schema version, SQLite integrity, config file, model CLIs on `PATH`
(`claude`, `codex`, `gemini`), and whether an OS sandbox is available. Exits 1
if any check failed.

The subcommand below additionally calls your configured models. It catches the
P0 #11 failure mode (proposer hang on CLI subprocess) before it blocks a
meta-harness search.

### `kaos doctor proposer`
Sends a tiny "Reply with OK" prompt to every configured provider and reports latency + stream health. Exits non-zero if any provider fails to respond within the bounds.

```bash
kaos doctor proposer                                    # default bounds
kaos doctor proposer --wall-timeout 30 --idle-timeout 10
kaos --json doctor proposer                             # machine-readable
```

Status values: `ok` / `stalled` (idle stall, recoverable `ProposerStalled`) / `wall-timeout` / `error` / `no-client`.

---

## Eval — falsifiable-eval primitive (v0.9)

Pre-registered, hash-locked, falsifiable probe lifecycle. See `kaos/eval/harness/` and `examples/falsifiable_probe.py`. Probes are referenced as `pkg.module:ClassName`.

### `kaos eval probe falsify`
Gate-first self-test — substitutes the feature arm by a baseline and proves a kill-gate fires. A harness that cannot lose is **inadmissible** and the command exits non-zero.

```bash
kaos eval probe falsify \
    --probe demo_action_realization_bench.probe_adapter:ActionRealizationProbe
```

### `kaos eval probe run`
Executes the probe end-to-end and writes `results.json`. Exits non-zero on REJECT/VOID so it composes into CI.

```bash
kaos eval probe run \
    --probe demo_action_realization_bench.probe_adapter:ActionRealizationProbe \
    --out-dir benchmarks/demo_action_realization_bench
```

### `kaos eval probe verify`
Re-computes the verdict from a saved `results.json`. Confirms the on-disk verdict matches the gate code at HEAD.

```bash
kaos eval probe verify \
    --probe demo_action_realization_bench.probe_adapter:ActionRealizationProbe \
    --results benchmarks/demo_action_realization_bench/results.json
```

---

## Experiment — append-only journal (v0.9, closes #8)

Pointer rows over the existing `results.json` / `dream_runs` artifacts. No metric duplication; comparison reads through the pointers. Schema v9 (additive `experiments` table).

### `kaos experiment log`
Insert one experiment row. Auto-fills `git_sha` from `git rev-parse HEAD` unless `--git-sha ""` suppresses.

```bash
kaos experiment log \
    --name action-realization-probe --family probe \
    --verdict "VOID#1: ..." --judge-kappa 1.0 \
    --lock-sha256 3ca89983... \
    --arms-json arms.json --gates-json gates.json \
    --results-path benchmarks/demo_action_realization_bench/results.json
```

### `kaos experiment list`
Newest-first listing, with optional filters.

```bash
kaos experiment list                              # last 50
kaos experiment list --name action-realization-probe
kaos experiment list --family probe --limit 20
kaos experiment list --verdict-prefix REJECT      # only REJECT runs
kaos experiment list --verdict-prefix VOID
```

### `kaos experiment show`
Dump one experiment row.

```bash
kaos experiment show 42
kaos --json experiment show 42
```

### `kaos experiment compare`
Diff two experiment rows by field. Useful for "what changed since the last run?".

```bash
kaos experiment compare 41 42
```

---

## Global Options

| Flag | Description |
|---|---|
| `--json` | Output structured JSON (auto-enabled when stdout is piped) |
| `--db PATH` | Database file (default: `$KAOS_DB` or `./kaos.db`) |
| `--version` | Print version |
| `--help` | Help for any command |

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `KAOS_DB` | `./kaos.db` | Default database path |
| `KAOS_CONFIG` | `./kaos.yaml` | Config file path |
| `KAOS_MCP_AGENT_SCOPE` | unset | Limit `kaos serve` to one agent (id or name) and its children |
| `KAOS_SHELL_SANDBOX` | `auto` | `shell_exec`: `auto` (OS sandbox when available), `none`, or `strict` (refuse without one) |
