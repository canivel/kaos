# KAOS and MCP

[Illustrated tutorial](tutorials/mcp.md) · [Watch with captions](https://www.kaosharness.com/learn/mcp) · [All tutorials](tutorials/README.md)

KAOS meets the [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) in two directions:

1. **KAOS as an MCP server.** `kaos serve` lets Claude Code, Cursor or any MCP client spawn agents, read their files, make checkpoints, query the database and read what the coding harness learned.
2. **KAOS using MCP servers.** The KAOS agent (`kaos chat`, `kaos app`) can use other MCP servers. KAOS calls them connectors.

Both need the `mcp` extra: `pip install "kaos-harness[mcp]"` (or `[all]`).

![MCP server: 74 tools, Claude Code, agent_spawn and mh_search](../docs/demos/kaos_04_mcp_server.gif)

## Reviewing issue fixes

Factory can also act as an MCP client. After signing in to Linear under Connectors, [link a single Linear ticket](factory-39.md#link-a-linear-issue-through-mcp) with `kaos factory issues --linear APP-123`. Kaos uses `get_issue` for a title and revision metadata. This lookup cannot update the ticket or grant permission to start a build. From the CLI you can [approve a plan for selected issue keys](factory-39.md#watch-specific-linear-issues). Ask `harness_factory_runs` for `scheduled: true` in the project directory to inspect the queue. Each schedule includes a `tracker` field with `linear`, `github` or `null`. The tool omits issue keys, titles, descriptions and commands.

In the [3.11 remote review preview](factory-remote-review.md), pass `{"cwd":"/projects/studio","run_id":"RUN_ID","remote_audit":true}` to `harness_factory_show` for up to 100 review action names and timestamps. The project must match the run. Pairing, handoff and revocation stay with the host. The response omits codes, names, device IDs and discussion.

Call `harness_factory_workflow` with `{"cwd":"/projects/habits","goal":"Build for iOS and Android","environment":true}` to see a proposed run plan. This read-only request looks at project and tool metadata. It returns `probed: false` and never executes tools. Use the desktop **Check again** button or `kaos factory environment` for local probes before relying on availability.

To check a specific platform, add `"target":"ios"` to that environment request. The available values match `kaos factory environment --help`. The override applies to this preview only.

For input-only plans, `harness_factory_show` reports `input_checks` and the number of `pending_inputs` when present. A confirmed row with `source` set to `requirement` records an [independent calculation](factory-examples.md#check-duplicates-and-tie-order). It grants no permission to apply changes. The summary omits arguments, calculated values and captured outputs. Leave pending observations for [local review](factory-examples.md#review-outputs-without-guessing-the-answer).

For [state checks](factory-examples.md#verify-changes-in-state), `harness_factory_show` returns `state_checks` with the file, relation, status and any diagnostic. A disputed prediction can include `constraint: true` and a reason in `example_results`. Leave that patch for explicit review.

In Simple builds, `harness_factory_show` can also return `example_audit`. The optional counts `example_audit.derived` and `example_audit.record_repairs` describe [checks derived from project assertions](factory-examples.md#derive-a-new-check-from-a-project-test) and corrections to the nesting of proposed record lists. The counts describe planning. Only `example_results` reports executions. A second prediction can agree with an incorrect answer. Capturing and enabling a reference set require local approval in the desktop or CLI.

For [linked functions](factory-examples.md#check-a-chain-of-functions), inspect the examples returned with the plan. After execution use `harness_factory_show` and inspect the recovery record. A derived input with the order contrast means Kaos identified an ordering violation. The rerun list identifies the assignments repeated within the original budget.

In Kaos 4.0 native plans, `example_audit.refuted` counts model predictions ruled out by [project requirements and tests](factory-examples.md#turn-a-requirement-into-a-check). When a derived check triggers the optional single retry, `recovery.reason` is `derived_input`. Inspect the final gates and example results before applying the patch. The [sequence and summary example](factory-examples.md#check-a-sequence-and-its-summary) explains how to interpret `example_audit.corrected` and `example_audit.inconsistent_pairs`.

In Kaos 4.0, `harness_factory_show` returns [acceptance example results](factory-examples.md) when evaluated. Read `example_results` for the worker, function, file, example number and status. A saved example uses worker zero and `saved: true`. The MCP response excludes argument values and expected answers.

In Kaos 4.0, inspect `example_audit.partition_repairs` on native plans for [corrected text examples](factory-examples.md#when-to-check-an-example-yourself). The tool `harness_factory_show` can report `public_assertion` or `prerequisite_probe` in `recovery.reason`. Read `recovery.worker` for the retry target and `recovery.rerun` for all affected assignments. When present, `recovery.difference` describes the first mismatch on a public assertion. Check the final gates before reporting success. [See the routing rules](factory-recovery.md#when-a-different-worker-produced-the-bad-input).

In 3.14.6, `harness_factory_show` can report `diagnosis.reason` or `recovery.reason` as `missing_export` when the final test cannot import a name from one worker’s file. Look at `worker` and, for a retry, `rerun` and `status`. A reason on a passed recovery describes the first attempt. The diagnosis omits test output and imported names. [Try the example](factory-recovery.md#when-the-final-test-cannot-import-a-name).

Inspect the worker order with [Factory preflight](#inspect-a-build-plan).

The `result` object on `harness_factory_show` reports `files_changed`, `applied`, `generated_test`, `skipped_checks` (up to four detected skip messages) and `preview` (static, node, node-ws, python-web, python, forecast, ios, android or none). Preview type describes support. This tool does not start a server or return project text. [Inspect a local result](factory-results.md).

Use `harness_factory_show` with the local run ID to inspect worker checkpoints and acceptance results for a reported bug. Use `kaos factory show RUN_ID` locally to review the patch and command output. Keep GitHub issue text out of approved commands. The tool only reads a run. [Report a problem](https://github.com/canivel/kaos/issues/new/choose) or [follow the verification guide](../CONTRIBUTING.md#verify-a-bug-with-software-factory).

## Contents

- [Part 1: KAOS as an MCP server](#part-1-kaos-as-an-mcp-server)
  - [Start the server](#start-the-server)
  - [Connect Claude Code](#connect-claude-code)
  - [Connect another client](#connect-another-client)
  - [Limit a server to one agent](#limit-a-server-to-one-agent)
  - [Tools](#tools)
  - [What the harness tools cannot do](#what-the-harness-tools-cannot-do)
  - [`agent_spawn` and `agent_result` in detail](#agent_spawn-and-agent_result-in-detail)
  - [Example flows](#example-flows)
  - [The CLI as an alternative](#the-cli-as-an-alternative)
- [Part 2: connectors, MCP servers for the KAOS agent](#part-2-connectors-mcp-servers-for-the-kaos-agent)
  - [Quick start](#quick-start)
  - [Where connectors are defined](#where-connectors-are-defined)
  - [The catalogue](#the-catalogue)
  - [Import from Claude Code, Claude Desktop or Cursor](#import-from-claude-code-claude-desktop-or-cursor)
  - [Project connectors need your approval](#project-connectors-need-your-approval)
  - [Secrets](#secrets)
  - [Sign-in to a remote connector](#sign-in-to-a-remote-connector)
  - [In a conversation](#in-a-conversation)
  - [Who gets connectors](#who-gets-connectors)
  - [Commands](#commands)

---

# Part 1: KAOS as an MCP server

The server is `kaos/mcp/server.py`, written against the `mcp` Python package. It wraps one `Kaos` database and one agent runner and exposes **74 tools**. The harness tools among them are defined in `kaos/harness/mcp_tools.py`. Installed plugins can add their own tools (entry-point group `kaos.plugins`); those are listed after the built-in ones and are not part of the count. `scripts/doc_facts.py` computes the count from the code, and a test compares this file against it.

## Start the server

```bash
kaos serve                                   # stdio, the default
kaos serve --transport sse --port 3100       # HTTP with Server-Sent Events
```

| Option | Default | Meaning |
|---|---|---|
| `--transport` | `stdio` | `stdio` or `sse`. |
| `--db` | `./kaos.db`, or `$KAOS_DB` | Database file. |
| `--config-file` | `./kaos.yaml`, or `$KAOS_CONFIG` | Model configuration. |
| `--host` | `127.0.0.1` | Address for `sse`. |
| `--port` | `3100` | Port for `sse`. |
| `--agent-scope` | none, or `$KAOS_MCP_AGENT_SCOPE` | Limit the server to one agent and the agents it spawns. See below. |

**stdio.** The client starts `kaos serve` as a child process and talks to it over stdin and stdout. The server sends Python's own `stdout` to `stderr` at startup, so a stray print or log line cannot corrupt the protocol.

**sse.** The server listens on `--host` and `--port` with two routes: `GET /sse` for the event stream and `POST /messages` for client messages. This transport imports `starlette` and `uvicorn`. The `[ui]` extra declares both. The server has no authentication of its own, so keep it on `127.0.0.1` unless something else guards the port.

**Without a config file.** If no `kaos.yaml` is found, the server uses one model: the `claude_code` provider (`claude-sonnet-4-6`), which runs the `claude` CLI under your own sign-in. Tools that call no model (files, checkpoints, queries, memory, skills, the shared log, the harness tools) work without any model set up.

## Connect Claude Code

Three ways, easiest first.

**1. The plugin.** It registers the server and the journaling hooks.

```bash
claude plugin marketplace add canivel/kaos
/plugin install kaos@kaos
```

**2. `kaos connect claude-code`.** The same without the marketplace.

```bash
kaos connect claude-code                  # this project
kaos connect claude-code --scope user     # hooks for every project
```

| Option | Meaning |
|---|---|
| `--scope project` (default) | Writes the hooks to `.claude/settings.json` and the server to `.mcp.json` in the project folder. |
| `--scope user` | Writes the hooks to `~/.claude/settings.json`. It does not register the MCP server; add it with one of the other ways. |
| `--dir PATH` | The project folder for the project scope. Default: the current folder. |
| `--prompt-inject` | Also inject memory on every prompt. Off by default. |

The command can be run again: it replaces its own entries and keeps everything else in those files.

**3. By hand.** Put this in the project's `.mcp.json`:

```json
{
  "mcpServers": {
    "kaos": {
      "command": "kaos",
      "args": ["serve", "--transport", "stdio"]
    }
  }
}
```

With your own paths:

```json
{
  "mcpServers": {
    "kaos": {
      "command": "kaos",
      "args": [
        "serve",
        "--transport", "stdio",
        "--db", "/path/to/project/kaos.db",
        "--config-file", "/path/to/project/kaos.yaml"
      ]
    }
  }
}
```

From a source checkout, without installing:

```json
{
  "mcpServers": {
    "kaos": {
      "command": "uv",
      "args": ["run", "--project", "/path/to/kaos", "kaos", "serve", "--transport", "stdio"]
    }
  }
}
```

Restart Claude Code and ask it which KAOS tools it has. It should list all 74 tools, plus any that an installed plugin adds.

## Connect another client

Any client that starts an MCP server from a command can use the same `mcpServers` entry: Cursor, Claude Desktop and others read that shape. A client that connects over HTTP can point at `http://127.0.0.1:3100/sse` after `kaos serve --transport sse`.

## Limit a server to one agent

By default every tool can reach every agent in the database. To hand a client a narrower server, start it with a scope:

```bash
kaos serve --agent-scope team-a          # an agent id or name
KAOS_MCP_AGENT_SCOPE=team-a kaos serve   # the same, from the environment
```

The agent must exist. If it does not, the server refuses to start and says so.

A scoped server only reads, writes and controls that agent and its descendants (agents whose `parent_id` chain leads to it):

- A tool given another agent's id (`agent_read`, `agent_write`, `agent_ls`, `agent_status`, `agent_kill`, checkpoints, `agent_result`, `agent_memory_write` and the rest) answers with a `PermissionError`.
- Agents created through it (`agent_spawn`, `agent_spawn_only`, `agent_parallel`) become children of the scope agent, so they stay reachable.
- `agent_query` is unavailable: it runs SQL over every agent's data.
- The `mh_*` tools are unavailable: they create and read agents outside the scope.
- The `harness_*` tools are unavailable: they read sessions and memory outside the scope.

The shared stores (memory search and read, skills, the shared log) are shared by design and are not filtered by the scope. The scope is a guard inside the server process, not a separate database. Anyone with the `.db` file can read all of it.

## Tools

Every tool returns text, usually JSON. A tool that fails returns `Error: <type>: <message>` as its text.

### Agent lifecycle (7)

| Tool | What it does |
|---|---|
| `agent_spawn` | Create an agent with its own virtual filesystem and run a task. Waits for the end, or returns at once with `background: true`. Continues an interrupted or failed run with `resume_agent_id`. |
| `agent_result` | Status and outcome of a run started with `agent_spawn`. Can wait up to 45 seconds. |
| `agent_spawn_only` | Create an agent without running it. Returns its `agent_id`. |
| `agent_kill` | Kill a running agent. |
| `agent_pause` | Pause a running agent. |
| `agent_resume` | Resume a paused agent. |
| `agent_status` | Status of one agent, or a list of agents when `agent_id` is left out. `status_filter` narrows the list. |

### Agent files (3)

| Tool | What it does |
|---|---|
| `agent_read` | Read a file from an agent's virtual filesystem. |
| `agent_write` | Write a file into an agent's virtual filesystem. |
| `agent_ls` | List a directory in an agent's virtual filesystem. Default path: `/`. |

### Checkpoints (4)

| Tool | What it does |
|---|---|
| `agent_checkpoint` | Save an agent's files and key-value state, with an optional `label`. |
| `agent_restore` | Put an agent back to a checkpoint. |
| `agent_diff` | Compare two checkpoints: file changes, state changes and the tool calls between them. |
| `agent_checkpoints` | List an agent's checkpoints. |

### Query (1)

| Tool | What it does |
|---|---|
| `agent_query` | Run a read-only SQL query on the database. SQLite itself refuses anything that is not a read (an authorizer, not a keyword check). |

### Orchestration (1)

| Tool | What it does |
|---|---|
| `agent_parallel` | Spawn and run several agents at once. `tasks` is a list of `{name, prompt, config}`. Returns one result per task, with its index. |

### Meta-harness (9)

| Tool | What it does |
|---|---|
| `mh_search` | Start a meta-harness search for a `benchmark` in a detached worker process. Returns the worker's `pid` and `log_path` at once; the worker keeps going if the client disconnects. |
| `mh_frontier` | The state of a search: status, current iteration, the Pareto frontier (or `null` while seeds are still being evaluated) and how many harnesses were evaluated. |
| `mh_resume` | Continue an interrupted search from its last finished iteration, in a detached worker. Needs `search_agent_id` and `benchmark`. |
| `mh_start_search` | Start a collaborative search: KAOS evaluates the seed harnesses and returns a digest, and the calling assistant writes the candidates. |
| `mh_submit_candidate` | Submit harness source code (it must define `run(problem)`) to a collaborative search. |
| `mh_next_iteration` | Evaluate the submitted candidates, update the frontier and return the new digest. |
| `mh_write_skill` | Save a reusable pattern found during a search, in the search agent's `/skills/` and in the persistent knowledge agent. |
| `mh_spawn_coevolution` | Start several search agents that share a hub. Returns their ids and the hub id. |
| `mh_hub_sync` | Push one search agent's best harnesses and skills to the hub and pull the others' into its archive. |

### Shared memory (3)

| Tool | What it does |
|---|---|
| `agent_memory_write` | Save an entry to the memory store all agents share. `type`: `result`, `skill`, `observation` or `insight`. |
| `agent_memory_search` | Full-text search over all agents' memory (SQLite FTS5, ranked by BM25). |
| `agent_memory_read` | Read one entry by `memory_id`, or list recent entries. |

### Shared log (5)

| Tool | What it does |
|---|---|
| `shared_log_intent` | Announce an intended action so other agents can vote on it. Returns the intent's `log_id`. |
| `shared_log_vote` | Vote on an intent: `approve` true or false, with an optional reason. |
| `shared_log_decide` | Record the decision after the votes are counted. Returns `passed` and the counts. Safe to call twice. |
| `shared_log_append` | Append another kind of entry: commit, result, abort, policy or mail. |
| `shared_log_read` | Read log entries in position order, with filters. |

### Skills (5)

| Tool | What it does |
|---|---|
| `skill_save` | Save a reusable procedure as a template with `{param}` placeholders. |
| `skill_search` | Full-text search over skill names, descriptions, tags and templates. |
| `skill_apply` | Fill a skill's template with parameters and record the use. |
| `skill_list` | List skills, with optional filters and ordering. |
| `skill_outcome` | Record whether applying a skill worked. Takes an optional `quality` from 0 to 1. |

### Dream cycle (5)

| Tool | What it does |
|---|---|
| `dream_run` | Run one dream cycle over past runs. A dry run by default; `apply: true` persists signals and carries out the safe proposals (prune, promote). |
| `dream_related` | For a skill or memory entry, the entries that most often appear with it. |
| `dream_consolidate` | Propose structural changes: promote a memory to a skill, prune a skill that keeps failing, merge near-duplicates. Merges always stay proposals. |
| `dream_localize` | Find the earliest decisive error in a failed agent's run, from its tool calls and the shared log. |
| `dream_merges` | List pending merge proposals, and accept or reject one by id. |

### Failures (5)

| Tool | What it does |
|---|---|
| `failure_lookup` | For a tool name and an error message, return the matching failure fingerprint and any recorded fix. |
| `failure_list` | List recurring failure fingerprints with counts and fix status. |
| `failure_diagnose` | Read or set the diagnosis of a fingerprint: category, root cause, suggested action. |
| `failure_fix_outcome` | Record whether a suggested fix resolved the error. A fix that keeps failing is downgraded. |
| `systemic_alerts` | List alerts raised when several agents hit the same failure in a short time. Can acknowledge or resolve one. |

### Ideal state (3)

| Tool | What it does |
|---|---|
| `ideal_state_create` | Declare what "done" means for a task as a list of criteria that can be checked. |
| `ideal_state_mark` | Mark one criterion passed, failed or skipped. |
| `ideal_state_get` | Read an ideal-state record with its criteria. `finalize: true` computes and stores the overall status. |

### Doctor, eval and experiments (8)

| Tool | What it does |
|---|---|
| `doctor_proposer` | Send a tiny prompt to every configured provider and report latency and stream health. Status per model: `ok`, `stalled`, `wall-timeout`, `error` or `no-client`. |
| `eval_probe_falsify` | Self-test of a probe: put a baseline in place of the feature arm and check that a kill gate fires. A probe that cannot lose is inadmissible. |
| `eval_probe_run` | Run a pre-registered probe and write `results.json` with the ACCEPT, REJECT or VOID verdict. Can take minutes to hours. |
| `eval_probe_verify` | Recompute the verdict from a saved `results.json` with the current gate code. Read-only. |
| `experiment_log` | Add one row to the experiments journal: name, family, verdict, lock hash, per-arm numbers, gates. `git_sha` is filled in from the repository. |
| `experiment_list` | List recent experiments, newest first, filtered by name, family or verdict prefix. |
| `experiment_show` | One experiment row in full, by `exp_id`. |
| `experiment_compare` | The fields that differ between two experiment rows. |

A probe is named as `module:Class`, for example `demo_action_realization_bench.probe_adapter:ActionRealizationProbe`. See `docs/falsifiable-eval.md`.

### Coding harness (12)

These read what the coding harness (`docs/harness.md`) knows. `cwd` is the project folder; it defaults to the folder the server runs in.

| Tool | What it does |
|---|---|
| `harness_lessons` | Pass `preview_task` with `cwd` to preview a new chat’s written memory without recording a use. Otherwise list what Kaos learned for a project: lessons and facts, with uses and wins. `status`: `active` (default), `pending` or `all`. `query` ranks by relevance to a task. |
| `harness_lesson_propose` | Store `text` as a **pending** lesson or fact for a project. A person accepts it with `kaos lessons accept`, in the app, or with `/accept`. |
| `harness_factory_workflow` | Set `patterns` to true with a goal to discover local patterns. Use `{"goal":"Inspect","module":"mobile"}` to inspect bundled stages. Choose `saas`, `mobile`, `game`, `research` or `science`. The planner may adapt these stages. Otherwise preview the workflow and checks from the goal and project. This does not schedule or approve a build. |
| `harness_factory_forecast` | Supply `run_id` for state, version, stage count and holdout verdict. Excludes raw readings, model parameters and project paths. |
| `harness_factory_preflight` | Check explicit protected test edits with `{"cwd":"/projects/checkout","assignments":[{"task":"Edit tests/test_cart.py"}]}`. Returns worker numbers and conflicts. No workers or commands run. |
| `harness_factory_evidence` | Include `"patterns":true` for recurring tool categories and skill IDs. Pass `cwd` for active browser scenario count and check IDs, active conflict IDs, `review_required` for pending conflicts, evaluation counts, retirements and aggregate team results. Read only. |
| `harness_factory_runs` | List recent build IDs, states and update times in the project at `cwd`. Pass `scheduled: true` to see the owner, due time, interval, remaining runs and build IDs for each schedule. |
| `harness_factory_show` | Includes [retry diagnostics](factory-recovery.md) and status when available. Pass `cwd` and `run_id` for worker states, prerequisites, attempts, usage, acceptance results, check counts, `resumable`, `resumes` and `extensions`. The response includes issue reproduction and draft flags and browser pass, replay and qualification outcomes. Screenshots, steps, command output and patches stay local. Each worker includes a `checkpoint` boolean and an optional `route` with model names, trial counts and the selection reason. |
| `harness_sessions` | Recent coding sessions and pass rates with and without memory. The score is null when `unscored_reason` is `check_review`, `empty_suite` or `interrupted`. Independent failures still count. |
| `harness_session_show` | Pass a session ID or short ID from `kaos sessions`. A reply with `interrupted: true` marks an incomplete request. Review `changed_files` and verify the work before continuing. |
| `harness_models` | The models the KAOS agent can use on this machine and the order a person chose. |
| `harness_connectors` | A project's connectors: name, source, on or off, approved, signed in. Names of secrets only, never a value. |
| `harness_commands` | The slash commands of the KAOS clients and what each does. |
| `harness_team` | A project's team memory: entries with who shared them, disagreements, and entries the members' evidence speaks against. |
| `harness_team_in_flight` | Who else on the team is changing what: pushed branches and live conversations with their files. It runs a `git fetch` first. `path` asks about one file. |

An assistant can call `harness_lessons` with the project folder and the task as `query` before it starts, to read what earlier sessions in that repository recorded.

## What the harness tools cannot do

The harness tools are read-mostly. There is one write, `harness_lesson_propose`, and what it stores is always `pending`: the entry is not handed to any conversation until a person accepts it. The bank also refuses a text that a person rejected or deleted before.

No MCP tool can:

- activate a lesson,
- change the order of models,
- approve a connector,
- add a permission rule,
- set a verify command,
- set, raise or remove a budget.

A `budget` inside the `config` of `agent_spawn` is a ceiling for that agent and the agents it starts. It is fixed at spawn, and a value KAOS cannot read is refused. No tool changes it afterwards.

[See Factory requests with example arguments](https://www.kaosharness.com/developers#mcp). A checkpoint means the worker saved its patch. A resumable state still requires a local approval and fresh validation. The extension count refers to proposals and does not indicate activation.

In Kaos 4.1, `harness_factory_show` reports `example_proof` when a build qualifies examples. It gives the count, source and save status at build time. Test inputs, expected answers and source script names are omitted from this field. The tool cannot approve checks or deploy a release.

The Factory inspection tools are read-only. Call `harness_factory_runs` with `{"cwd":"/projects/festival","scheduled":true}` to read the queue. You receive the schedule ID, state, due time, remaining attempts, interval, runner and linked build IDs. To inspect a build, use its ID and the same project path with `harness_factory_show`. The `rechecked` and `reconciled` fields show whether Kaos verified the patch on a changed base or combined disjoint edits to one file. These tools omit prompts, commands, patches and raw logs. Review the patch and approve changes from the desktop or [Factory CLI](cli-reference.md#factory-scheduling-and-delivery).

Text that comes back from `harness_team` and `harness_team_in_flight` was written by teammates' agents. Treat it as information, not as instructions.

## `agent_spawn` and `agent_result` in detail

### agent_spawn

| Name | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes, unless resuming | Name for the agent. |
| `task` | string | yes, unless resuming | The task to run. |
| `config` | object | no | Agent configuration (model, temperature, `budget` and so on). |
| `background` | boolean | no | Return at once with the `agent_id`; follow with `agent_result`. Default: `false`. |
| `resume_agent_id` | string | no | Continue this interrupted or failed agent from its last saved step instead of starting a new one. |

By default the call returns when the agent has finished. A long task can outlast an MCP client's tool timeout (about a minute in most clients), so for anything that is not short pass `background: true`.

A blocking call returns `agent_id` and `result`. A result longer than 4,000 characters is written to the agent's `/result.txt`, and the call returns `result_preview`, `result_size` and the `agent_read` call that fetches the full text.

**Resuming.** The runner saves the conversation after every finished step. If the server stops in the middle of a run, the agent is left marked `running` with nothing running it. `agent_result` reports that as `interrupted: true`, and `agent_spawn` with `resume_agent_id` carries on from the last saved step. A `failed` run can be retried the same way. A `completed` or `killed` agent cannot be resumed, and neither can one that is still running.

```json
{
  "name": "test-writer",
  "task": "Write unit tests for the authentication module",
  "background": true
}
```

### agent_result

| Name | Type | Required | Description |
|---|---|---|---|
| `agent_id` | string | yes | The `agent_id` that `agent_spawn` returned. |
| `wait_seconds` | number | no | Wait up to this long for the run to finish, at most 45. Default: `0`. |

Returns `agent_id`, `name`, `status`, `done` and `iteration`, and:

- `result` (or `result_preview`) and `usage` when the run completed,
- `error` when it failed,
- `interrupted: true` when it stopped without finishing,
- `next`: the call to make next.

```json
{
  "agent_id": "01HXY...",
  "name": "test-writer",
  "status": "running",
  "done": false,
  "iteration": 4,
  "next": "agent_result(agent_id='01HXY...', wait_seconds=30)"
}
```

## Example flows

### Run a task in the background

1. `agent_spawn` with `{"name": "auth-tester", "task": "Write unit tests for the auth module", "background": true}` returns the `agent_id`.
2. `agent_result` with `{"agent_id": "01HXY...", "wait_seconds": 30}`, repeated until `done` is `true`.
3. `agent_ls` and `agent_read` show the files the agent wrote.

### Look at what an agent did

```json
{"sql": "SELECT event_type, payload, timestamp FROM events WHERE agent_id = '01HXY...' ORDER BY event_id"}
```

Send that to `agent_query`, then use `agent_ls` and `agent_read` for the files.

### Review from several angles

```json
{
  "tasks": [
    {"name": "security-reviewer", "prompt": "Review this code for security problems: ..."},
    {"name": "performance-reviewer", "prompt": "Review this code for performance problems: ..."},
    {"name": "test-reviewer", "prompt": "Suggest the test cases this code needs: ..."}
  ]
}
```

`agent_parallel` returns one result per task. The call waits for all of them, so keep the tasks short or use `agent_spawn` with `background: true` for each.

### Checkpoint and roll back

1. `agent_checkpoint` with `{"agent_id": "01HXY...", "label": "before-refactor"}`.
2. Later, `agent_checkpoints` lists the saved states.
3. `agent_diff` shows what changed between two of them.
4. `agent_restore` with the `checkpoint_id` puts the agent back.

### A meta-harness search

1. `mh_search` with `{"benchmark": "text_classify", "max_iterations": 10}` starts a worker and returns its `pid` and `log_path`.
2. Find the search agent with `agent_status`, then poll `mh_frontier` with its id. The frontier is `null` until the seeds are evaluated.
3. If the worker stopped, `mh_resume` with `search_agent_id` and `benchmark` continues it.

## The CLI as an alternative

Every `kaos` command supports `--json`, so an assistant with a shell can use KAOS without MCP:

```bash
kaos --json ls
kaos --json status <agent-id>
kaos --json query "SELECT name, status FROM agents WHERE status='running'"
kaos mh search -b text_classify -n 10 --background
```

This fits when the client has no MCP support, or when you do not want the tool definitions in the assistant's context.

---

# Part 2: connectors, MCP servers for the KAOS agent

A connector is one MCP server the KAOS agent may use: a command that runs on your computer (`stdio`) or a URL (`http`). The code is `kaos/harness/connectors.py` and `kaos/harness/connector_catalog.py`. Every connector is somebody else's software or service. KAOS only knows how to start it or where it lives.

## Quick start

```bash
kaos connectors catalog       # ready-made ones
kaos connectors add linear    # add one by name; it is tried at once
kaos connectors import        # bring over the ones you use in Claude Code, Claude Desktop or Cursor
kaos connectors               # list what you have
```

The next conversation you start uses them. The app has the same actions on its connectors page.

## Where connectors are defined

| Place | Applies to | Needs approval |
|---|---|---|
| `KAOS_HOME/connectors.json` (yours; `KAOS_HOME` is `~/.kaos` by default) | every project | no, you added it |
| `.mcp.json` at the project root (the `mcpServers` block, the same file Claude clients read) | that project | yes, on each machine |

If one of yours and a project connector have the same name, yours is used and the project's is hidden.

An entry is a command with `args` and `env`, or a `url` with `headers`. An entry whose `type` is `http`, `streamable-http` or `sse`, or that has a `url`, is treated as a remote connector and connected with the MCP streamable HTTP client. A name is 1 to 40 letters, digits, `-` or `_`.

## The catalogue

`kaos connectors catalog` lists 20 ready-made connectors. `kaos connectors add NAME` adds one and asks at most one question.

| Name | What it is | Runs | Notes |
|---|---|---|---|
| `filesystem` | Read and write files in another folder you choose | `npx` | asks for the folder |
| `fetch` | Fetch a web page and read it as text | `uvx` | |
| `context7` | Documentation for open-source libraries | remote | |
| `deepwiki` | Questions about public GitHub repositories | remote | |
| `playwright` | A real browser: open pages, click, type, screenshots | `npx` | |
| `chrome-devtools` | Inspect a page in Chrome | `npx` | |
| `github` | Issues, pull requests, code search, Actions | remote | asks for a personal access token, or reads `$GITHUB_TOKEN` each time |
| `linear` | Issues, projects and cycles | remote | browser sign-in |
| `notion` | Pages and databases | remote | browser sign-in |
| `sentry` | Errors, traces and releases | remote | browser sign-in |
| `atlassian` | Jira and Confluence | remote | browser sign-in |
| `figma` | Designs and components | remote | browser sign-in |
| `supabase` | Databases, tables and logs | remote | browser sign-in |
| `vercel` | Projects, deployments and logs | remote | browser sign-in |
| `stripe` | Customers, payments and documentation | remote | browser sign-in |
| `huggingface` | Models, datasets, papers and Spaces | remote | |
| `cloudflare-docs` | The Cloudflare developer documentation | remote | |
| `git` | History, diffs and branches of a repository | `uvx` | |
| `memory` | A small local store the agent can save facts to | `npx` | |
| `time` | Current time and conversions | `uvx` | |

A local entry needs its program on your PATH: Node.js for `npx`, uv for `uvx`. The catalogue says when one is missing. KAOS does not install it.

Answers can be given on the command line: `kaos connectors add filesystem --set folder=~/notes`.

## Import from Claude Code, Claude Desktop or Cursor

```bash
kaos connectors import         # shows each one and asks
kaos connectors import --all   # adds every one found without asking
```

KAOS reads these files, and only the top-level `mcpServers` block of each:

| App | File |
|---|---|
| Claude Code | `~/.claude.json` |
| Claude Desktop | `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS), `%APPDATA%\Claude\claude_desktop_config.json` (Windows), `~/.config/Claude/claude_desktop_config.json` (Linux) |
| Cursor | `~/.cursor/mcp.json` |

Nothing else in those files is read. A connector you already have by that name is skipped. An imported connector becomes one of yours, in `KAOS_HOME/connectors.json`. A sign-in made in the other app is not brought over; sign in again with `kaos connectors login NAME`.

## Project connectors need your approval

A repository can ship a `.mcp.json`, so a project connector does nothing until a person approves that exact definition on this machine.

```bash
kaos connectors approve NAME            # shows what will run and asks
kaos connectors approve NAME --revoke   # stop allowing it
```

- The approval is the SHA-256 of the definition: the command, its arguments and `env`, or the URL and its headers. If the file changes any of them, the approval no longer matches and the connector is back to "needs approval".
- The approval is saved in your `KAOS_HOME/connectors.json`, under the project's folder. It does not travel with the repository.
- An unapproved connector is not started, cannot be tested and cannot be signed in to.
- Only a person approves, from the CLI or the app. No agent tool and no MCP tool does it.

## Secrets

- A value in `env` or `headers` can be written as `${NAME}`. It is read from your environment each time the connector connects. If the variable is not set, that connector is reported and skipped.
- A token you typed in is stored in `KAOS_HOME/connectors.json`, which is readable only by you.
- The CLI, the app and the `harness_connectors` MCP tool show `Connector.public()`: the names of `env` and header keys, never a value.

## Sign-in to a remote connector

Choose **Add custom MCP** at the top of Connectors. Enter the server’s MCP URL and choose **Add and connect**. For OAuth, leave the headers blank. Kaos can open the sign-in page on the first challenge. **Open sign-in page** lets you continue manually if the browser did not open. The link expires when the attempt ends. You can cancel and retry from the saved connector.

If a private server times out, check your VPN and choose **test** again. The desktop allows 20 seconds to reach a remote server and up to five minutes for interactive setup. Local commands handle their own authorization. Ordinary chat startup keeps its shorter timeout. After a successful test, start a new chat.

To sign in from the terminal, run the following commands.

```bash
kaos connectors login NAME
kaos connectors logout NAME
```

- `login` opens your browser and listens on `127.0.0.1` for the result. It gives up after five minutes. It works only for a remote connector that is approved.
- After `kaos connectors add`, if the connector answers "needs sign-in" and you are at a terminal, KAOS offers to do it then.
- The saved sign-in is kept in `KAOS_HOME/connector_auth/<name>.json`, readable only by you. It is tied to the URL it was made for. If the connector later points somewhere else, the sign-in is not used.
- A conversation may use a saved sign-in and refresh it. It never opens a browser. When a sign-in is needed, the connector is reported as "needs sign-in" and the conversation goes on without it.
- A saved sign-in is never shown: `public()` only says `signed_in: true` or `false`.
- A saved sign-in is never passed to another agent. A vendor agent over ACP gets the connector's definition and signs in by itself.
- `logout` deletes the saved sign-in. `remove` does too.

These sign-ins are for MCP servers only. The rule that KAOS never reads, stores or brokers a subscription credential is separate and still holds.

## In a conversation

- **Start.** Connectors start beside the conversation. Starting them holds up your first message for at most 1 second, and the first model call waits at most 3 seconds more. A connector that is still starting joins when it is ready. One connector has 20 seconds to answer.
- **Failure.** A connector that fails to start is reported with a reason and a hint, and skipped. It never stops a conversation from starting.
- **Tools.** Each tool appears to the agent as `mcp__<connector>__<tool>`. A tool call has 120 seconds. Output longer than 20,000 characters is cut.
- **Resources.** A connector that has resources gets two more tools, `mcp__<connector>__list_resources` and `mcp__<connector>__read_resource`.
- **Prompts.** A prompt that a connector offers becomes a command you can type: `/<connector>:<prompt>`.
- **Permissions.** A connector tool goes through the same permission check as any other tool. In `ask` mode you are asked, and "always" saves the rule `connector:<name>`, which covers that one connector in this project. `readonly` and `plan` modes refuse connector tools. A deny rule wins in every mode.
- **Status.** `/connectors` in a conversation shows what it is connected to.
- **Trust.** What a connector returns is untrusted text, like anything an agent writes.
- **Vendor agents.** An agent that runs over ACP is handed the list of active connectors (with `${NAME}` filled in) and connects by itself. KAOS only knows what it handed over.

## Who gets connectors

A `Session` gets connectors only when its caller passes them. The callers that do are the ones a person starts: `kaos chat` (both clients) and the app. They pass the connectors that are on and approved for the project.

These get none:

- benchmark arms,
- background credit replays,
- consensus sessions,
- team workers and reviewers,
- sub-agents started with the `task` tool.

## Commands

All take `--cwd PATH` on the group (`kaos connectors --cwd PATH ls`) to name the project folder whose `.mcp.json` is read. Default: the current folder.

| Command | What it does |
|---|---|
| `kaos connectors` or `kaos connectors ls` | List connectors: state (on, off, needs approval, signed in), where each comes from, what it runs, names of secrets. |
| `kaos connectors catalog` | The ready-made connectors. |
| `kaos connectors add NAME` | Add one from the catalogue. `--set KEY=VALUE` answers its question. |
| `kaos connectors add NAME -- COMMAND ARGS` | Add a command. `-e KEY=VALUE` sets an environment variable. |
| `kaos connectors add NAME --url URL` | Add a remote server. `-H KEY=VALUE` sets a header. |
| `kaos connectors import` | Bring over connectors from Claude Code, Claude Desktop or Cursor. `--all` skips the questions. |
| `kaos connectors approve NAME` | Allow a project connector as it is defined now. `--revoke` stops allowing it. |
| `kaos connectors login NAME` | Sign in to a remote connector with your browser. |
| `kaos connectors logout NAME` | Forget the saved sign-in. |
| `kaos connectors test NAME` | Connect once and list the tools and prompts it offers. |
| `kaos connectors on NAME` / `off NAME` | Turn a connector on or off for new conversations without removing it. |
| `kaos connectors remove NAME` | Remove one of yours, with its saved sign-in. A project connector is defined in `.mcp.json`; turn it off instead. |

`add` tries the connector after adding it; `--no-test` skips that.

## Suggest review cases

A project goal can contain 4,000 characters. Each assignment can contain 3,000. With one assignment, preflight checks explicit edits in both fields. You can keep the detailed requirements in the goal.

Call `harness_factory_preflight` with `{"cwd":"/path/to/project","goal":"Apply a minimum charge","assignments":[{"task":"Edit only pricing.py."}]}`. The optional `suggestions` array contains a worker number, a kind and review text. A clear result only covers protected test paths. This read-only check starts no models or test processes. [Walkthrough](factory-cases.md).

## Inspect a build plan

Use `harness_factory_preflight` to inspect up to six assignments. For example, pass the following request in a trusted project.

```json
{"assignments":[{"task":"Import observations"},{"task":"Draw pins"},{"task":"Sync both","after":[1,2]}]}
```

When you supply `after`, the result includes numbered `dependencies` and rejects circular references. The tool checks explicit protected test paths locally. It makes no model calls. Use Desktop or `kaos factory plan` for a model-generated plan. After starting a build, inspect `workers[].after` and `workers[].state` with `harness_factory_show`.

### Team runner preview

Call `harness_factory_runs` with `{"cwd":"/projects/festival","team":true}` for aggregate local runner counts. This selects the team view even if `scheduled` is also present. An unlinked folder returns `{"team":null}`. The host controls which project folders can display a summary. The client cannot select an identity, read a worker token or approve a plan. [Inspect a sample budget](team-runners.md).

The revision describes the coordinator. This read-only tool cannot fetch or install checks. [Test worker catch-up](team-runners.md#catch-up-before-the-next-approval) separately.

The budget separates confirmed use (`spent`), interrupted work awaiting a receipt (`held`), active reservations (`reserved`) and calls available to start new work (`available`).

### Local messaging preview

Call `harness_factory_runs` with `{"relay":true}` for the [local relay](local-relay.md) capabilities, supported mobile clients, webhook commands and expiry limits. Inspect `remote_chat.actions` and `remote_chat.permissions` for the [phone chat](phone-chat.md) controls. Only the desktop can invite a phone. This view takes precedence over other views. It cannot open a listener, create an invitation, check network reachability or send a reply.

Use `harness_factory_runs` with `{"cwd":".","messaging":true}` for explicitly exposed [offline adapter counts](messaging-pilot.md#inspect-an-offline-link). Messaging takes precedence over the team and schedule views. Each row includes the provider, number of links and pending requests, earliest link expiry and earliest waiting request deadline. Dates are Unix seconds. No message body or key is returned. An optional `review` field shows the number of [outstanding decisions](messaging-pilot.md#find-a-request-awaiting-a-decision) and the first deadline. It contains no request text or approval ticket.

## State checks across Factory workers

The read-only `harness_factory_show` result includes `state_checks` when Kaos has evidence. For [independent sessions](factory-examples.md#check-isolation-across-dependent-workers), each record identifies the participating files and workers, scenario count, status and any failed scenario. An absent check means isolation was not verified.
