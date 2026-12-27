# KAOS CLI Reference

[Illustrated tutorial](tutorials/local.md) · [Watch with captions](https://www.kaosharness.com/learn/local) · [All tutorials](tutorials/README.md)

Every command of the `kaos` program, as `kaos --help` lists it. The first part covers the coding harness (the desktop app, the terminal client, models, teams). The second part covers the runtime underneath (agents, files, checkpoints, the MCP server, evals).

```bash
kaos COMMAND --help      # help for one command
```

## Options on every command

```
kaos [--version] [--json] COMMAND [ARGS]...
```

| Option | What it does |
|---|---|
| `--version` | Print the version, commit and date, then exit. Example: `kaos, version 3.0.0 · bbd7b87 · 2026-12-11` |
| `--json` | Output structured JSON. It goes before the command name: `kaos --json ls`. It turns on by itself when the output is piped. |
| `--help` | Help for `kaos`, or for any command or sub-command. Not repeated in the tables below. |

The top-level help says most commands take `--db PATH` and all support `--json`.

```bash
kaos --version
kaos --json ls | jq '.[] | select(.status == "failed")'
```

### Which database

Runtime commands (`init`, `run`, `ls`, `read` and the rest of part two) use `$KAOS_DB`, or `./kaos.db` when it is not set.

Harness commands (`chat`, `app`, `lessons`, `sessions`, `usage`, `studio`, `team`, `consensus`, `acp`) use `$KAOS_DB` when set, then `./kaos.db` when that file exists, then `~/.kaos/kaos.db`. A conversation in someone's repository does not leave a `kaos.db` there.

---

# Part one: the harness

## `kaos app`

Open the desktop app: talk to your agent and see what it learned. It opens a native window, or the browser with `--browser`.

```
kaos app [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database (default: `~/.kaos/kaos.db`) |
| `--browser` | Open in the browser instead of a native window |
| `--port INTEGER` | Loopback port (default: a free one) |
| `--config-file TEXT` | Path of `kaos.yaml` |

```bash
kaos app
kaos app --browser
```

## Changing the model in an ACP chat

Run `/model` in the chat to list the model IDs the adapter offers. Type `/model ID` to change the selection for that session. The built-in Kaos agent keeps its own model order.

## `kaos factory`

Preview [checks and timing](factory-verification.md) with `kaos factory checks --cwd . --change "run in 30 minutes"`. Use `kaos factory workflow GOAL` for module selection. [Forecast electricity use](factory-demand.md) with `kaos factory forecast`, then pass the reviewed lock with `--approve LOCK`. Read results with `--show RUN_ID` and query a passing model using `kaos factory forecast-predict RUN_ID inputs.json`. These commands are in the development preview.

In the [3.11 remote review preview](factory-remote-review.md), start a review from the desktop. On an already trusted SSH client, use `kaos factory connect user@host --port PORT` with the review port shown by the host. On the host, `kaos factory audit RUN_ID` lists up to 100 recent actions and times.

Ask your model for an editable plan with `kaos factory plan "Import observations and display them on a map" --model MODEL --cwd . --verify "python -m pytest" > ../plan.json`. Use [`--acceptance "python3 -B owner.py"`](factory-examples.md#use-an-existing-acceptance-test-while-planning) to include literal project examples in the plan and retain the command for independent verification. Review each task, label, model and numbered `after` dependency. [See two examples](factory-planning.md).

### Check assignments

Run `kaos factory preflight plan.json`. Supply `cwd`, `assignments` and an optional `goal`. When relevant, `suggestions` lists a worker number, kind and proposed review text. Put selected text in the assignment’s `criteria`. Only protected path issues affect the exit code. [Complete example](factory-cases.md).

For a plan saved before 3.14.6 with fixed worker profiles, generate a fresh plan and review your checks. To withdraw an older shared local template use `kaos factory agents --cwd PATH --withdraw BUILD_ID`.

### Retrying acceptance

For a small project with an explicitly named specification, Kaos can plan in one model call when the source files are empty or contain only comments and every other path is accounted for. If you supply an acceptance test, the short planning path requires a literal example that matches a documented function. Otherwise the planner can inspect the project further. The worker and project checks still run.

Kaos 4.1 includes `example_proof` in a Factory run summary when examples qualify. It gives the count, source (`project` or `plan`) and status (`unsaved`, `pending` or `active`) at the time of the build. Review the current status in Learning. See [project assertions](factory-examples.md#reuse-a-project-assertion).

For a refactor in Kaos 4.0, inspect the `reference_calls` and `boundary_calls` arrays in a native plan. Save one assignment’s list of up to three valid calls in a JSON file. Run `kaos factory capture ../calls.json --cwd . --approve` against known-good code. Review the returned answers and use `kaos factory examples --cwd . --enable RUN_ID` to activate them. See [the pagination walkthrough](factory-examples.md#preserve-current-behavior). Optional `plan --review-examples` requests a second prediction. Read `example_audit` for counts and status. When present, `partition_repairs` counts corrected splits in generated text examples.

In Kaos 4.0, assignments support [executable input and output examples](factory-examples.md). Use `kaos factory examples --cwd .` to review saved sets. For a blocked local build use `kaos factory recheck RUN_ID --examples revised.json --approve` to correct expected answers without another model call.

In Kaos 4.0, use `kaos factory show RUN_ID` to inspect `recovery.reason` and `recovery.rerun`. A `public_assertion` identifies the worker for a visible assertion. A `prerequisite_probe` means a planned example pointed to a dependency. [See how Kaos selects a retry](factory-recovery.md#when-a-different-worker-produced-the-bad-input).

For a goal that says “Do not mutate inputs.”, inspect `example_results[].inputs_changed` in `kaos factory show RUN_ID --summary` or `harness_factory_show`. A missing value means the input check did not report a result. A true value blocks the patch. [Try it with an in-place sort](factory-examples.md#check-what-changes-outside-the-return-value).

When you use `kaos factory plan` with `--acceptance`, inspect `example_audit.derived` for [checks based on a project assertion](factory-examples.md#derive-a-new-check-from-a-project-test). The optional `record_repairs` count reports corrected list nesting. Inspect the actual examples in `assignments` before running the plan.

For [linked functions](factory-examples.md#check-a-chain-of-functions), inspect the examples returned with the plan. After execution use `kaos factory show RUN_ID` and inspect the recovery record. A derived input with the order contrast means Kaos identified an ordering violation. The rerun list identifies the assignments repeated within the original budget.

In Kaos 4.0 native plans, `example_audit.refuted` counts model predictions ruled out by [project requirements and tests](factory-examples.md#turn-a-requirement-into-a-check). When a derived check triggers the optional single retry, `recovery.reason` is `derived_input`. Inspect the final gates and example results before applying the patch. The [sequence and summary example](factory-examples.md#check-a-sequence-and-its-summary) explains how to interpret `example_audit.corrected` and `example_audit.inconsistent_pairs`.

The Factory summary lists `input_checks` and `pending_inputs`. Each input has a source and a status. A source of `requirement` means Kaos independently calculated the result from a [supported rule](factory-examples.md#check-duplicates-and-tie-order) and verified it against the project. Business approval remains separate. Review the [observed outputs](factory-examples.md#review-outputs-without-guessing-the-answer) in the desktop app or the full local run before applying. The `--accept-disputes` option also confirms pending observations.

When `kaos factory show RUN_ID` includes [state checks](factory-examples.md#verify-changes-in-state), inspect each `state_checks` entry for the file, relation and result. A disputed planner prediction in `example_results` can include the condition it violated. The patch still requires review.

For trusted functions, `kaos factory capture calls.json --cwd . --approve --strengthen` [checks nearby inputs in disposable copies](factory-examples.md#test-whether-your-examples-catch-a-regression). Review pending examples before enabling them. Check `disputed_examples` with `kaos factory show RUN_ID` or the MCP Factory status tool. Only use `kaos factory apply RUN_ID --approve --accept-disputes` after reviewing each disputed answer.

Add `--retry-acceptance` to `kaos factory simple` to enable [one targeted retry](factory-recovery.md). A trusted run plan can specify `retry_acceptance` and `full_turns`. Read `diagnosis` and `recovery` with `kaos factory show RUN_ID --summary`.

Run `kaos factory simple "Build a tip calculator" --cwd . --approve` in a trusted project to plan, build and verify in temporary copies. The command uses the configured model order unless you supply `--model NAME`. It leaves the patch for review. A worker can add a smoke test when no project test is available.

Use `kaos factory modules --cwd .` to list [available patterns and version hashes](factory-modules.md#inspect-from-a-terminal-or-mcp-client). Review the selected steps, then run `kaos factory modules ID --cwd . --pin DIGEST --approve`. Use `kaos factory modules --cwd . --unpin --approve` to restore automatic selection. Pass `--general` to `kaos factory simple` to ignore the pattern once.

Use `kaos factory templates --plan plan.json` to inspect a [build pattern](factory-patterns.md#cli-and-mcp). Add `--save NAME --match PHRASE --approve` to store it locally. List matches with `--goal TEXT` and preview with `--use ID --goal TEXT`. The `patterns` command still reports recurring tool activity.

Use `kaos factory show RUN_ID --summary` to inspect worker names, dependencies and states without the patch or test logs.

Use `kaos factory preflight PLAN.json` to check explicit protected test edits before running a plan. Pass `cwd` and one to six `assignments` with a `task` each. The result contains `clear`, `workers` and `issues`. A clean report exits 0. A conflict exits 1 with JSON. Invalid input reports an error. It reads local file metadata and starts no workers or test commands. [Try it](tutorials/preflight.md).

To restrict a worker to a single relative file, begin its task with a complete directive such as `Edit only src/checkout.py.` The worker patch must contain exactly that path. This check applies after the worker runs. Preflight only looks for explicit edits to protected tests.

Inspect repeated activity with `kaos factory patterns --cwd .`. In `kaos factory evidence --cwd .`, look for `review_required: true` on a pending check and compare the active IDs in `conflicts`. [Resolve the conflict in Learning](project-checks.md#resolve-conflicting-checks) and rerun your tests. A review alone blocks verification and appears as `review` in `kaos sessions`. In session history JSON the outcome is null and `outcome_source` is `check_review`. To suspend a check, inspect the latest event with `kaos factory evidence --cwd .` first. Run `kaos factory false-alarm ENTRY_ID EVENT_ID --cwd . --approve` after confirming the event was incorrect. [Review a repeated change](learning-310.md).

[Kaos 3.9 guide](factory-39.md) with the waiting queue, worker controls and rechecks. CLI schedules require a running CLI worker. Desktop schedules use the desktop app.

```sh
kaos factory schedule /tmp/plan.json --delay 5 --count 2 --interval 60 --budget "20 calls" --approve
kaos factory queue
kaos factory queue pause JOB_ID
kaos factory queue resume JOB_ID
kaos factory queue cancel JOB_ID
kaos factory work --once
kaos factory worker RUN_ID 1 reassign --attempt TOKEN
kaos factory worker RUN_ID 1 cancel --attempt TOKEN
kaos factory recheck RUN_ID --approve
```

[Run the browser and issue walkthrough](factory-38.md) for complete example plans. Browser installation uses npm. Only run checks on trusted static projects. Review every changed file before publishing a draft.

~~~sh
kaos factory browser-install --approve
kaos factory browser-test /path/to/scenario.json --cwd . --approve
kaos factory scenarios --cwd .
kaos factory scenarios --enable RUN_ID
kaos factory scenarios --retire RUN_ID
kaos factory issues --cwd .
kaos factory issues --linear APP-123 --cwd .  # Read one ticket via the signed-in Linear MCP connector
kaos factory draft RUN_ID --approve
kaos factory evidence --cwd .
kaos factory reuse ENTRY_ID --source /path/to/original --cwd .
~~~

Use `kaos factory environment "Build a habit tracker for iOS and Android" --cwd .` to see the proposed targets, the checks Kaos plans to run and missing prerequisites. To inspect one target, add `--target android`. Options are `auto`, `static`, `node`, `python-web`, `python`, `ios`, `android` and `manual`. This invokes local tool checks without installing anything, calling a model or launching the project. A ready plan still needs a successful build and launch.

Keep saved plans under names such as `plan.json` or `team-plan.json`. For an explicit check, run `kaos factory environment "Build a tablet app" --target ios --cwd .`. On Linux this identifies the need for a Mac with Xcode and the iOS Simulator.

Use `kaos factory show RUN_ID --summary` to read local files changed, verification command, exit code, skipped checks, preview type and available project instructions as JSON. The full command includes worker evidence and patch text. Neither command starts a preview. [Read the result in the app](factory-results.md).

The [private Slack host](slack-factory.md) validates a policy with `kaos factory --config host.yaml slack-host --policy policy.json --state state`. Add `--serve` to connect. The host prompts for both credentials. Each personal or team checkout has a separate Factory database.

Plan and run a [local software factory build](app.md#software-factory). Commands print JSON. Use `kaos factory --db PATH --config FILE` before the subcommand to select a database and model configuration. Use the same settings for run and apply.

```sh
kaos factory plan "Fix the two upload bugs" --cwd . --model local --verify "python3 -m unittest discover" > /tmp/plan.json
# Read the plan. Check the project path, models, tasks and every command.
kaos factory preflight /tmp/plan.json
kaos factory run /tmp/plan.json --approve
kaos factory list
kaos factory show RUN_ID
# Review the patch and test output before applying.
kaos factory apply RUN_ID --approve
```

Replace `local` with a configured model. A plan contains `cwd`, `goal`, `verify` and one to six `assignments`. A relative project path resolves from the shell's working directory. Each assignment has a `task`, a `model` and optional fields `after` (one-based worker numbers), `fallback` (one replacement) and `acceptance` (a test command). Top-level `acceptance` checks the combined result. [See the festival plan](../examples/festival/plan.json).

In a second terminal, use the same database and configuration. Pause waits for active workers to finish. Inspect the state before approving recovery. The route preview reads history without running the command.

```sh
kaos factory list
kaos factory pause RUN_ID
kaos factory show RUN_ID
kaos factory resume RUN_ID --approve
kaos factory route "Fix admissions.py" --cwd . --model local --fallback alternate --acceptance "python3 acceptance_test.py"
```

Set `"auto_route": true` on an assignment with two distinct models and a worker acceptance command to use [past results](app.md#choose-a-model-from-past-results). Replace both names with available models. [Build an example plan](https://www.kaosharness.com/developers#plan). Resume requires a saved checkpoint, matching inputs, the original learning mode and an equal or tighter budget. A paused run returns a successful exit code. Inspect `state` for `review` before applying.

Run executes approved commands in temporary copies and waits for review. It exits nonzero if the build fails. Apply separately approves writing to the original folder and saving eligible checks under the configured learning mode. Keep JSON output private because it can contain local code and test logs.

## `kaos chat`

Start a coding conversation in the current folder with the KAOS agent or with your own agent. KAOS journals it. The full-screen terminal client is the default. `--plain` gives a line-by-line prompt and `-p` runs one prompt and exits.

```
kaos chat [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database (default: `~/.kaos/kaos.db`) |
| `--cwd TEXT` | Project directory (default: current) |
| `-a`, `--agent TEXT` | `native` (the KAOS agent, default), `claude`, `codex`, `gemini`, `opencode`, `openhands`, `copilot`, or `native:<model>` |
| `-p`, `--prompt TEXT` | Run one prompt headlessly and exit |
| `--auto` | Allow every action without asking |
| `--readonly` | Refuse edits and commands |
| `--plan` | Look and propose a plan first; `/go` builds it |
| `--no-learn` | Learning off: journaled wrapper only |
| `--review` | Hold proposed lessons for your review instead of using them automatically |
| `--resume TEXT` | Conversation to resume: its id or the short id `kaos sessions` prints |
| `-c`, `--continue` | Resume the most recent conversation in this folder |
| `--verify TEXT` | Verify the edit. Empty or fully skipped suites need a matching isolated replay. |
| `--sandbox-agent` | Run the whole agent process inside the workspace sandbox |
| `--plain` | Line-by-line prompt instead of the full-screen client |
| `--budget TEXT` | Ceiling for this conversation and the agents it starts: `2m` or `500k` (tokens), `$5`, `'40 calls'`, or `off`. `/budget` changes it later |
| `--config-file TEXT` | Path of `kaos.yaml` |

```bash
kaos chat
kaos chat -c
kaos chat -p "Why does test_login fail?" --readonly
kaos chat --agent claude --budget 2m
```

Lines that start with `/` inside a conversation are [slash commands](#slash-commands-inside-a-conversation).

## `kaos up`

Show which agents, sign-ins and sandbox this machine has.

```
kaos up [OPTIONS]
```

| Option | What it does |
|---|---|
| `--config-file TEXT` | Path of `kaos.yaml` |

```bash
kaos up
```

## `kaos doctor`

Check this machine and the database. It is offline: nothing is sent and nothing is changed. There is one line per check, each `ok`, `warn` (works, with a limit) or `fail` (fix this first), with what to do next. It exits 1 if any check failed.

```
kaos doctor [OPTIONS] [COMMAND]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `--config-file TEXT` | Config file path |

```bash
kaos doctor
kaos --json doctor
```

### `kaos doctor fix`

Check this computer and get what KAOS needs: Git, an agent to think with, and the GitHub CLI. It asks before each install.

```
kaos doctor fix [OPTIONS]
```

| Option | What it does |
|---|---|
| `-y`, `--yes` | Install what is missing without asking |
| `--check` | Only look; install nothing |

```bash
kaos doctor fix
kaos doctor fix --check
```

### `kaos doctor proposer`

Send a tiny prompt to every configured provider and report latency and stream health. Unlike plain `kaos doctor`, this calls your models. It exits non-zero if any provider fails to respond within the bounds.

```
kaos doctor proposer [OPTIONS]
```

| Option | What it does |
|---|---|
| `--config-file TEXT` | Config file path |
| `--wall-timeout FLOAT` | Hard wall timeout per provider, in seconds |
| `--idle-timeout FLOAT` | Idle (no new bytes) timeout per provider, in seconds |

```bash
kaos doctor proposer --wall-timeout 30 --idle-timeout 10
```

## `kaos models`

Which models the KAOS agent thinks with, and in which order. Without a sub-command it runs `ls`.

```
kaos models [OPTIONS] [COMMAND]
```

| Option | What it does |
|---|---|
| `--config-file TEXT` | Path of `kaos.yaml` |

| Sub-command | What it does |
|---|---|
| `kaos models ls` | List the models on this machine and the order in use |
| `kaos models choose` | Pick the models to use and their order |
| `kaos models use NAMES...` | Set the order directly |
| `kaos models reset` | Forget your order and any resting models; go back to the default |

The sub-commands have no options of their own.

```bash
kaos models
kaos models use claude:sonnet codex:default
```

## `kaos budget`

See or set one agent's ceiling. The ceiling covers the agent and the agents it starts. KAOS checks it before every model call. Only a person changes it: there is no tool for an agent to do so. For a conversation, type `/budget` in it, or start it with `kaos chat --budget`.

```
kaos budget [OPTIONS] AGENT [AMOUNT]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos budget my-agent           # what it used, and its ceiling
kaos budget my-agent 4m        # tokens (also 500k, $5, '40 calls')
kaos budget my-agent off       # remove it
```

## `kaos usage`

What your agents used: today, the last days, by project and by model. It shows tokens and model calls for everything. It shows dollars only where the provider reported a real cost. A sign-in counts against your plan, not a bill.

```
kaos usage [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database (default: `~/.kaos/kaos.db`) |
| `--days INTEGER` | How many days back (default: 7) |
| `--config-file TEXT` | Path of `kaos.yaml` |

```bash
kaos usage --days 30
```

## `kaos team`

Your team on this project: shared memory, and who is changing what. Without a sub-command it shows the status.

```
kaos team [OPTIONS] [COMMAND]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database |
| `--cwd TEXT` | Repository (default: current directory) |

| Sub-command | What it does | Options |
|---|---|---|
| `kaos team status` | The team's memory and the work in flight | none |
| `kaos team create NAME` | Start a team: a private space for its members, projects and memory | `--url TEXT`: an empty private repository to use as the team space. `--owner TEXT`: GitHub account or organisation that owns the team's repository. `-y`, `--yes`: do not ask before creating the repository |
| `kaos team init` | Start a team in this repository | `--name TEXT`: the team's name (default: the folder's) |
| `kaos team join URL` | Join a team from the link a teammate sent you | none |
| `kaos team leave` | Forget a team on this computer | `--team TEXT` |
| `kaos team members` | Who is on the team | `--team TEXT` |
| `kaos team invite GITHUB_USER` | Invite someone: they get access to the team space and a join line | `--team TEXT`. `-y`, `--yes`: do not ask |
| `kaos team remove GITHUB_USER` | Take someone off the team | `--team TEXT`. `-y`, `--yes` |
| `kaos team link` | Make this project one of the team's: its conversations can share memory | `--team TEXT`: which team, if you are on several. `--name TEXT`: the project's name on the team |
| `kaos team unlink` | This project stops being a team's on this computer | none |
| `kaos team share [IDS]...` | Share what KAOS learned here with the team: all of it, or the ids given | none |
| `kaos team forget ENTRY_ID` | Remove an entry from the team's memory, for everyone | `--reason TEXT`: why, for your teammates |
| `kaos team fold` | Replace the many small memory files with one file of what is current | none |
| `kaos team claims {on\|off}` | Whether teammates' agents see which files yours is changing | none |
| `kaos team org [URL]` | Use an organisation's memory repository above the team's (a git URL) | `--off`: stop using an organisation's memory |

```bash
kaos team create payments --owner my-org
kaos team invite octocat
kaos team link
kaos team share
```

## `kaos project`

This folder's project: its name, its folders, its team. Without a sub-command it runs `show`.

```
kaos project [OPTIONS] [COMMAND]
```

| Option | What it does |
|---|---|
| `--cwd TEXT` | Folder (default: current directory) |

| Sub-command | What it does |
|---|---|
| `kaos project show` | What project this folder is |
| `kaos project ls` | Every project on this computer |
| `kaos project rename NAME` | Give this project another name |
| `kaos project add FOLDER` | Group another folder into this project: they share one memory |
| `kaos project split` | Make this folder a project of its own, apart from the one it is inside |

The sub-commands have no options of their own.

```bash
kaos project
kaos project add ../api
```

## `kaos connectors`

MCP servers the agent can use: yours and the project's. Without a sub-command it runs `ls`.

```
kaos connectors [OPTIONS] [COMMAND]
```

| Option | What it does |
|---|---|
| `--cwd TEXT` | Project folder (for its `.mcp.json`) |

| Sub-command | What it does | Options |
|---|---|---|
| `kaos connectors ls` | List connectors and whether each is in use | none |
| `kaos connectors catalog` | Ready-made connectors you can add by name | none |
| `kaos connectors add NAME [COMMAND]...` | Add a connector: one from the catalogue, a command, or a URL | `--url TEXT`: URL of a remote (HTTP) MCP server. `-e`, `--env TEXT`: `KEY=VALUE` for a command; `${NAME}` reads your environment. `-H`, `--header TEXT`: `KEY=VALUE` header for a URL; `${NAME}` reads your environment. `--set TEXT`: `KEY=VALUE` answer for a catalogue connector. `--test / --no-test`: try the connector after adding it |
| `kaos connectors import` | Bring over connectors you already set up in Claude Code, Claude Desktop or Cursor | `--all`: add every one found without asking |
| `kaos connectors approve NAME` | Allow a connector that the project's `.mcp.json` defines. It shows what will run and asks first, because the file came with the project | `--revoke`: stop allowing it |
| `kaos connectors login NAME` | Sign in to a remote connector with your browser | none |
| `kaos connectors logout NAME` | Forget the saved sign-in for a connector | none |
| `kaos connectors on NAME` | Turn a connector on | none |
| `kaos connectors off NAME` | Turn a connector off without removing it | none |
| `kaos connectors remove NAME` | Remove one of your connectors | none |
| `kaos connectors test NAME` | Connect once and list what a connector offers | none |

```bash
kaos connectors add github
kaos connectors add files -- npx -y @modelcontextprotocol/server-filesystem .
kaos connectors add tracker --url https://example.com/mcp
```

## `kaos consensus`

Run several agents on one task. Tests come first, then a blind judge picks the winner.

```
kaos consensus [OPTIONS] TASK
```

| Option | What it does |
|---|---|
| `--agents TEXT` | Comma-separated agents, for example `claude,codex`. Repeat one to sample it twice. Required |
| `--mode [race\|converge]` | How the agents work (default: `race`) |
| `--verify TEXT` | Test command run on every candidate |
| `--judge TEXT` | Agent used as blind judge (default: first agent) |
| `--rounds INTEGER` | Max rounds for converge |
| `--no-apply` | Report the winner without changing the workspace |
| `--db TEXT` | Database |
| `--cwd TEXT` | Project directory |
| `--sandbox-agent` | Run the agent processes inside the workspace sandbox |
| `--config-file TEXT` | Path of `kaos.yaml` |

```bash
kaos consensus "Fix the flaky retry test" --agents claude,codex --verify "pytest -q"
```

## `kaos lessons`

What KAOS learned for this repository: review, accept, reject, measure. Without a sub-command it runs `ls`.

```
kaos lessons [OPTIONS] [COMMAND]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database |
| `--cwd TEXT` | Repository (default: current directory) |

| Sub-command | What it does | Options |
|---|---|---|
| `kaos lessons preview TASK` | Preview selected written memory and character count for a new chat. Makes no model call. | |
| `kaos lessons ls` | List the memory bank for this repository | `--all`: include rejected and superseded |
| `kaos lessons show ENTRY` | Show one entry's provenance: operations, versions, source events | none |
| `kaos lessons add TEXT` | Add a lesson (or a state fact) by hand | `--state TEXT`: store as a state fact with this subject |
| `kaos lessons accept [IDS]...` | Accept pending entries (ids, or `all`) | none |
| `kaos lessons reject [IDS]...` | Reject entries; they are never handed to a conversation again | none |
| `kaos lessons credit ENTRY` | Leave-one-out credit: replay a task with and without one entry | `--task TEXT`: task to replay, required. `--verify TEXT`: test command that scores it, required. `-a`, `--agent TEXT`. `--trials INTEGER`. `--config-file TEXT` |
| `kaos lessons depth [conservative\|medium\|high\|ultra\|genius]` | How deeply KAOS learns, and KAOS's suggestion if there is one. Deeper levels keep more and replay more past tasks, which uses more of your subscription. KAOS only suggests a change; nothing changes until you approve | `--approve`: accept KAOS's suggested change. `--decline`: keep the current level. `--suggest / --no-suggest`: let KAOS suggest changes as evidence comes in. `--config-file TEXT` |
| `kaos lessons dream` | Run the dream cycle and bring its findings here for review. Recurring failures become pending entries. Nothing is accepted or retired for you | `--apply`: let the dream cycle prune and promote skills (default: dry run) |
| `kaos lessons autopilot` | One background pass of the learning loop. KAOS starts this itself | `-a`, `--agent TEXT`. `--config-file TEXT` |

```bash
kaos lessons
kaos lessons accept all
kaos lessons depth high
```

## `kaos sessions`

Past harness sessions and the improvement curve.

```
kaos sessions [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database |
| `--cwd TEXT` | Limit to this repository |
| `--all` | Every repository |

```bash
kaos sessions --all
```

## `kaos studio`

Open RSI Studio in the browser: what was learned and the evidence for it.

```
kaos studio [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database (default: `~/.kaos/kaos.db`) |
| `--port INTEGER` | Server port |
| `--host TEXT` | Server host |
| `--no-browser` | Do not open the browser |

```bash
kaos studio --port 9000
```

## `kaos acp`

Run KAOS as an Agent Client Protocol agent over stdio, for editors (Zed, JetBrains, Neovim).

```
kaos acp [OPTIONS]
```

| Option | What it does |
|---|---|
| `-a`, `--agent TEXT` | Agent KAOS drives behind the editor |
| `--db TEXT` | Database |
| `--no-learn` | Learning off |
| `--review` | Hold proposed lessons for review |
| `--sandbox-agent` | Run the agent process inside the workspace sandbox |
| `--config-file TEXT` | Path of `kaos.yaml` |

```bash
kaos acp --agent claude
```

## Slash commands inside a conversation

A line that starts with `/` in `kaos chat`, the app or an ACP editor is a command. Only a line a person typed runs one. The list comes from `kaos/harness/commands.py`; `/help` prints it.

A command that only looks something up or changes a setting runs at once, even while the agent is working. A command that is itself a turn, and `/undo`, `/verify`, `/good`, `/bad`, `/new`, `/commit`, `/push` and `/pr`, wait until the running turn ends.

Two more forms: `@path` attaches a file, and `/connector:prompt` runs a connector's prompt.

### Conversation

| Command | Also typed as | What it does |
|---|---|---|
| `/help` | `/?` | Show the commands |
| `/new` | `/clear` | Start a fresh conversation in this project |
| `/resume` | `/continue`, `/sessions` | How to come back to this or an earlier conversation |
| `/rename <name>` | | Name this conversation |
| `/export [file]` | | Save the conversation as Markdown |
| `/btw <question>` | `/side` | Ask a side question without adding it to the conversation. KAOS agent only |
| `/compact [what to keep]` | `/compress`, `/condense` | Summarise older turns to free room. KAOS agent only |
| `/context` | | How full the model's memory is |
| `/usage` | `/cost`, `/status`, `/stats` | Tokens, cost and model for this conversation |
| `/budget [amount\|off]` | `/limit`, `/ceiling` | See or set the ceiling: `/budget 2m`, `$5`, `40 calls` |
| `/exit` | `/quit` | Finish the conversation |

### Model

| Command | Also typed as | What it does |
|---|---|---|
| `/model [numbers or names]` | `/models` | See or change the models and their order |
| `/agents` | | The agents on this machine you can use or race |

### Work

| Command | Also typed as | What it does |
|---|---|---|
| `/plan [task]` | | Look first and propose a plan; nothing changes until `/go` |
| `/go [note]` | `/approve` | Approve the plan and let the agent build it |
| `/mode ask\|auto\|readonly\|plan` | | Who approves the agent's actions |
| `/permissions [allow\|deny\|remove <rule>]` | `/rules` | Saved rules for this project |
| `/undo` | `/rewind` | Restore files to before the last turn, including interrupted edits. `kaos sessions` shows interrupted edits as unscored until you verify or continue the work. |
| `/diff` | | Everything this conversation changed |
| `/verify <command>` | | Run the tests; the result is the outcome |
| `/good` | | Mark the outcome as passed |
| `/bad` | | Mark the outcome as failed |
| `/goal <what must be true>`, `/goal clear` | | Keep working until it is true |
| `/init` | | Write `AGENTS.md`: what an agent should know about this project |
| `/memory` | | The instruction files and lessons this conversation uses |
| `/review [agent] [focus]` | | Review the uncommitted changes |
| `/commit [message]` | | Commit this conversation's work (no push) |
| `/push` | | Commit what is left and push this branch |
| `/pr [title]` | `/pull-request` | Push this branch and open a pull request on GitHub |
| `/issue <number or URL>` | | Read a GitHub issue and work on it |
| `/tasks` | `/bashes`, `/ps` | Background commands the agent started |
| `/todo` | | The agent's task list |

### Team (several agents)

| Command | What it does |
|---|---|
| `/second <agent>` | Next prompt: `<agent>` reviews the change, then it is revised |
| `/race <a,b> <task>` | Agents build it separately; the best one is applied |
| `/converge <a,b> <task>` | Like `/race`, with rounds where they learn from each other |
| `/swarm [n] [agents] <task>` | Split the task; workers build the parts at the same time |
| `/teamwork [reviewer] <task>` | Milestones, each built, reviewed and checked |
| `/boost [rounds] [challenger] <task>` | Build it, then a challenger tries to break it |

### Your team (the people on the project)

| Command | Also typed as | What it does |
|---|---|---|
| `/team` | `/who` | Your team: shared memory and who is changing what |
| `/share [id or all]` | | Share what KAOS learned here with your team |
| `/sync` | | Fetch team changes and check for conflicts. A check stays in effect while another identical reviewed copy remains. If review data is incomplete, Kaos preserves the current checks. [Resolve missing Git files](project-checks.md#when-git-cannot-read-the-full-review). |
| `/handoff [to whom]` | | Write a handoff note so someone else can continue |
| `/pickup` | | Continue from the newest handoff note on this branch |

### Learning and connectors

| Command | Also typed as | What it does |
|---|---|---|
| `/lessons` | | What KAOS has learned for this project |
| `/dream` | | Review recurring failures and weak lessons |
| `/accept <id\|all>` | | Accept pending lessons |
| `/reject <id>` | | Reject a lesson |
| `/learn on\|off` | | Switch learning for this conversation |
| `/connectors` | `/mcp` | What this conversation is connected to |

---

# Part two: the runtime

These commands work on agents in a KAOS database. `--db TEXT` is the database file path in every table below unless a row says otherwise.

## Start

### `kaos init`

Create a database (`kaos.db`) in this folder, or at the path given.

```
kaos init [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos init --db ./my-project.db
```

### `kaos setup`

Guided setup: pick models and write `kaos.yaml`.

```
kaos setup [OPTIONS]
```

| Option | What it does |
|---|---|
| `-o`, `--output TEXT` | Output config file path |

```bash
kaos setup
```

### `kaos demo`

Seed `demo.db` with sample agent data and open the web dashboard. No model is needed. With `--print` it seeds a temporary database, runs a search, prints one screen and exits.

```
kaos demo [OPTIONS]
```

| Option | What it does |
|---|---|
| `--port INTEGER` | UI server port |
| `--host TEXT` | UI server host |
| `--no-browser` | Do not open the browser automatically |
| `--print` | Terminal only: no browser, nothing written in this folder |

```bash
kaos demo --print
```

### `kaos connect`

Wire KAOS into a tool you already run: hooks and the MCP server. The only target is `claude-code`.

```
kaos connect [OPTIONS] {claude-code}
```

| Option | What it does |
|---|---|
| `--scope [project\|user]` | `project`: `.claude/settings.json` and `.mcp.json` here. `user`: `~/.claude/settings.json` |
| `--prompt-inject / --no-prompt-inject` | Also inject memory on every prompt (off until the latency probe accepts it) |
| `--dir TEXT` | Project directory (project scope) |

```bash
kaos connect claude-code --scope project
```

## Agents

### `kaos run`

Create an agent, give it a task and run it.

```
kaos run [OPTIONS] TASK
```

| Option | What it does |
|---|---|
| `-n`, `--name TEXT` | Agent name. Required |
| `--db TEXT` | Database file path |
| `--config-file TEXT` | Config file path |
| `-m`, `--model TEXT` | Force a specific model |
| `--checkpoint-interval INTEGER` | Checkpoint automatically every N iterations |
| `--ask / --no-ask` | Run the intake step first: analyse the task and ask the clarifying questions the builder needs before starting |
| `--answers FILE` | JSON file with answers filled in beforehand, for `--ask` without a prompt |
| `--intake-only` | Run only the intake step and print the questions as JSON. No agent is created |
| `--budget TEXT` | Ceiling for this agent and the agents it starts: `2m` or `500k` (tokens), `$5`, `'40 calls'`. The run stops before the next model call at 100% |

```bash
kaos run "Refactor auth.py to use JWT tokens" --name auth-agent --budget 2m
```

### `kaos parallel`

Run several agents at once. Each `-t NAME PROMPT` pair is one agent.

```
kaos parallel [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `--config-file TEXT` | Config file path |
| `-t`, `--task NAME PROMPT` | One task. Repeat for several |

```bash
kaos parallel \
  -t security "Find vulnerabilities in auth.py" \
  -t tests    "Write unit tests for auth.py"
```

### `kaos spawn`

Create an empty agent called NAME. No model is needed. `kaos write`, `kaos cp`, `kaos read` and `kaos checkpoint` then work on it like on any agent.

```
kaos spawn [OPTIONS] NAME
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `--budget TEXT` | Ceiling for this agent and the agents it starts: `2m`, `500k`, `$5`, `'40 calls'` |

```bash
kaos spawn alice
```

### `kaos ls`

List all agents with their status and what each used.

```
kaos ls [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `-s`, `--status TEXT` | Filter by status |

```bash
kaos ls --status failed
kaos --json ls | jq '.[] | {name, tokens: .usage.tokens}'
```

### `kaos status`

Details of one agent.

```
kaos status [OPTIONS] AGENT_ID
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos status <agent-id>
```

### `kaos logs`

An agent's conversation history and event log.

```
kaos logs [OPTIONS] AGENT_ID
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `-n`, `--tail INTEGER` | Show the last N events |

```bash
kaos logs <agent-id> --tail 20
```

### `kaos kill`

Stop a running agent.

```
kaos kill [OPTIONS] AGENT_ID
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos kill <agent-id>
```

### `kaos checkpoint`

Save an agent's state as a checkpoint.

```
kaos checkpoint [OPTIONS] AGENT_ID
```

| Option | What it does |
|---|---|
| `-l`, `--label TEXT` | Optional checkpoint label |
| `--db TEXT` | Database file path |

```bash
kaos checkpoint <agent-id> --label before-migration
```

### `kaos checkpoints`

List all checkpoints of an agent.

```
kaos checkpoints [OPTIONS] AGENT_ID
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos checkpoints <agent-id>
```

### `kaos restore`

Put an agent back to an earlier checkpoint. Get checkpoint ids from `kaos checkpoints`.

```
kaos restore [OPTIONS] AGENT_ID
```

| Option | What it does |
|---|---|
| `--checkpoint TEXT` | Checkpoint id to restore. Required |
| `--db TEXT` | Database file path |

```bash
kaos restore <agent-id> --checkpoint <checkpoint-id>
```

### `kaos diff`

Compare two checkpoints of an agent.

```
kaos diff [OPTIONS] AGENT_ID
```

| Option | What it does |
|---|---|
| `--from TEXT` | Source checkpoint id. Required |
| `--to TEXT` | Target checkpoint id. Required |
| `--db TEXT` | Database file path |

```bash
kaos diff <agent-id> --from <checkpoint-a> --to <checkpoint-b>
```

## Files

### `kaos files`

List the files of AGENT (id or name) under PATH. The default PATH is `/`.

```
kaos files [OPTIONS] AGENT [PATH]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos files alice /docs
```

### `kaos read`

Print one file from an agent's virtual filesystem.

```
kaos read [OPTIONS] AGENT_ID PATH
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos read alice /notes.txt
```

### `kaos write`

Write a file into AGENT's filesystem at PATH. The content is the TEXT argument, a local file, or stdin.

```
kaos write [OPTIONS] AGENT PATH [TEXT]
```

| Option | What it does |
|---|---|
| `--from FILE` | Take the content from this local file (`-` for stdin) |
| `--db TEXT` | Database file path |

```bash
kaos write alice /notes.txt "hello"
kaos write alice /report.md --from ./report.md
```

### `kaos cp`

Copy files into or out of an agent, or between agents. An agent path is written `AGENT:/path`.

```
kaos cp [OPTIONS] SRC DST
```

| Option | What it does |
|---|---|
| `-r`, `--recursive` | Copy a whole directory |
| `--db TEXT` | Database file path |

```bash
kaos cp ./report.md alice:/docs/report.md
kaos cp -r alice:/src ./copy-of-src
kaos cp alice:/a.txt bob:/a.txt
```

### `kaos search`

Search the text of every agent's files. Case is ignored.

```
kaos search [OPTIONS] QUERY_TEXT
```

| Option | What it does |
|---|---|
| `-a`, `--agent TEXT` | Limit to one agent |
| `--db TEXT` | Database file path |
| `-n`, `--limit INTEGER` | Max results |

```bash
kaos search "ConnectionError" --agent alice
```

### `kaos index`

Build an `/index.md` for an agent's files.

```
kaos index [OPTIONS] AGENT_ID
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos index <agent-id>
```

### `kaos query`

Run a read-only SQL query against the database. See the [schema reference](schema.md) for the tables.

```
kaos query [OPTIONS] SQL
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos query "SELECT name, status FROM agents"
```

### `kaos export`

Save one agent (id or name) to a database file of its own. The file holds only that agent: its files, state, tool calls, events and checkpoints. It appears at the output path only once it is complete.

```
kaos export [OPTIONS] AGENT
```

| Option | What it does |
|---|---|
| `-o`, `--output TEXT` | Output file path. Required |
| `--db TEXT` | Database file path |
| `--force` | Overwrite the output file if it exists |

```bash
kaos export alice --output alice.db
```

### `kaos import`

Load every agent from an exported database file. It is all or nothing: either every file, event and checkpoint arrives, or the database is left as it was and the error says what was missing.

```
kaos import [OPTIONS] FILE_PATH
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `--merge / --replace` | `--merge` (default) skips agents already here. `--replace` overwrites them with the imported copy |

```bash
kaos import alice.db --replace
```

## Learning and eval

### `kaos memory`

Notes that agents share: write, list and search.

```
kaos memory COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos memory write AGENT_ID CONTENT` | Write a memory entry. AGENT_ID may be an agent name; if no agent has that id or name, a lightweight one is created | `-t`, `--type [observation\|result\|skill\|insight\|error]`: memory type. `-k`, `--key TEXT`: optional key a person can read. `--db TEXT` |
| `kaos memory ls` | List memory entries, most recent first | `-a`, `--agent TEXT`: filter by agent id. `-t`, `--type [observation\|result\|skill\|insight\|error]`: filter by type. `-n`, `--limit INTEGER`: max results. `--db TEXT` |
| `kaos memory search QUERY` | Full-text search across shared memory | `-n`, `--limit INTEGER`: max results. `-t`, `--type [observation\|result\|skill\|insight\|error]`: filter by type. `-a`, `--agent TEXT`: filter by agent id. `--rank [bm25\|weighted]`: `bm25` (default), or `weighted` by retrieval frequency and recency. `--record-hits / --no-record-hits`: record each retrieval as a `memory_hits` row. `--format [plain\|inject]`: `inject` prints a compact `<kaos-memory>` block for hooks. `--token-cap INTEGER`: max tokens for `--format inject`. `--db TEXT` |

```bash
kaos memory write me "The staging DB needs VPN" --type insight
kaos memory search "staging"
```

### `kaos skills`

A library of reusable how-tos that agents save and find.

```
kaos skills COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos skills save` | Save a skill to the shared library | `-n`, `--name TEXT`: skill name in snake_case, required. `-d`, `--description TEXT`: what the skill does and when to use it, required. `-t`, `--template TEXT`: prompt template with `{param}` for variables, required. `-a`, `--agent TEXT`: source agent id. `--tags TEXT`: comma-separated tags. `--db TEXT` |
| `kaos skills ls` | List skills, most recent first | `--tag TEXT`: filter by tag. `-a`, `--agent TEXT`: filter by source agent id. `--order [created_at\|success_count\|use_count\|name]`: sort order. `-n`, `--limit INTEGER`: max results. `--db TEXT` |
| `kaos skills search QUERY` | Full-text search across the skill library | `-n`, `--limit INTEGER`: max results. `--tag TEXT`: filter by tag. `--rank [bm25\|weighted]`: `bm25` (default), or `weighted` by success and recency. `--db TEXT` |
| `kaos skills apply SKILL_ID` | Render a skill template with parameters and print the result | `-p`, `--param TEXT`: template parameter as `key=value`, repeatable. `--db TEXT` |
| `kaos skills outcome SKILL_ID` | Record the outcome of applying a skill | `--success / --fail`: binary outcome. `--quality FLOAT`: outcome between 0 and 1; when given, the ranker uses it instead of the binary flag. `--agent TEXT`: the agent it is attributed to. `--db TEXT` |
| `kaos skills delete SKILL_ID` | Delete a skill by id | `--db TEXT` |

```bash
kaos skills search "retry"
kaos skills apply 3 -p model=gpt4 -p voting=majority
```

### `kaos lessons`

See [`kaos lessons`](#kaos-lessons) in part one.

### `kaos dream`

Review past runs: replay events, score skills and memory entries, and write a digest.

```
kaos dream COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos dream run` | Run one dream cycle | `--dry-run / --apply`: dry run (default) writes only the `dream_runs` row; apply also writes `episode_signals`. `--since TEXT`: ISO timestamp; only replay agents created at or after it. `--digest-dir TEXT`: where to write the Markdown digest (default: `Dreams/` next to the database). `--print-digest / --no-print-digest`: print the digest (default on). `--db TEXT` |
| `kaos dream runs` | List recent dream runs | `--limit INTEGER`: number of past runs to list. `--db TEXT` |
| `kaos dream show RUN_ID` | Show the digest and metadata of a past dream run | `--db TEXT` |
| `kaos dream related {skill\|memory} IDENTIFIER` | Show entities strongly associated with a skill or memory entry, by name or id | `--limit INTEGER`: max related entities. `--db TEXT` |
| `kaos dream consolidate` | Find structural consolidation proposals, and optionally carry them out | `--apply / --dry-run`: `--apply` carries out the safe proposals (prune, promote); merges are never applied automatically. `--db TEXT` |
| `kaos dream merges` | List pending merge proposals; accept or reject one by its id | `--accept INTEGER`: accept the merge with this proposal id. `--reject INTEGER`: reject it. `--keep INTEGER`: when accepting, which skill id to keep (default: the lower id). `--reason TEXT`: when rejecting, a short reason stored on the proposal. `--limit INTEGER`: max pending merges to list. `--db TEXT` |
| `kaos dream failures` | List recurring failure fingerprints | `--min-count INTEGER`: only fingerprints seen N or more times. `--taxonomy-class [memory\|reflection\|planning\|action\|system\|unknown]`: one taxonomy class only. `--db TEXT` |
| `kaos dream diagnose FP_ID` | Show or set the diagnosis of a failure fingerprint | `--category [transient\|config\|code\|infra\|unknown]`: set the category by hand. `--root-cause TEXT`: root cause in words. `--action TEXT`: suggested action. `--db TEXT` |
| `kaos dream fix-outcome FP_ID` | Record whether a suggested fix worked. A fix whose success rate drops below 50% after 5 or more attempts is downgraded | `--succeeded / --failed`: required. `--db TEXT` |
| `kaos dream localize AGENT_ID` | Find the earliest decisive error in a failed agent's trajectory | `--db TEXT` |
| `kaos dream systemic` | List active systemic alerts; acknowledge or resolve one by id | `--ack INTEGER`: acknowledge an alert (seen, not resolved). `--resolve INTEGER`: mark an alert resolved. `--by TEXT`: who did it. `--db TEXT` |

```bash
kaos dream run
kaos dream failures --min-count 3
```

### `kaos bench`

Attraktor: learnings validated in this workspace and shared across a team.

```
kaos bench COMMAND [ARGS]...
```

Every sub-command takes `--db TEXT` (path of `kaos.db`) and `--config-file TEXT` (path of `kaos.yaml`).

| Sub-command | What it does | Other options |
|---|---|---|
| `kaos bench status` | Show the Attraktor config and what is stored locally | none |
| `kaos bench harvest` | Collect candidate learnings from this workspace. Running it twice changes nothing more | none |
| `kaos bench validate` | Run pending candidates through the entry ladder (a replay probe) | `--limit INTEGER`: max candidates this pass. `--no-model`: mint only mechanism evals that a probe validated; skills stay at E1 |
| `kaos bench pull TASK_TEXT` | Show what an agent starting TASK_TEXT would receive | `-k INTEGER`: max items |
| `kaos bench push` | Push local validated records to the shared bench. Needs `bench.endpoint` in `kaos.yaml` and the workspace token in the environment (`$KAOS_BENCH_TOKEN` by default) | `--limit INTEGER`: max records this pass |
| `kaos bench rejections` | What this workspace tried and rejected, and why | `--limit INTEGER` |
| `kaos bench probe` | The loop's pre-registered, hash-locked probe. Without `--bind` it only reads: status per gate and the verdict if it were bound now | `--bind`: the binding run: falsification self-test, then write `results.json`. `--out TEXT`: output directory for `results.json` (with `--bind`) |

```bash
kaos bench status
kaos bench pull "add pagination to the orders endpoint" -k 5
```

### `kaos mh`

Meta-Harness: search for a better agent harness on a benchmark. See the [Meta-Harness guide](meta-harness.md).

```
kaos mh COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos mh search` | Run a search | `-b`, `--benchmark [text_classify\|math_rag\|agentic_coding]`: required. `-n`, `--iterations INTEGER`: number of search iterations. `-k`, `--candidates INTEGER`: candidates per iteration. `-s`, `--seed TEXT`: seed harness file paths. `--proposer-model TEXT`: force the proposer's model. `--eval-model TEXT`: force the evaluation model. `--max-parallel INTEGER`: max evaluations at once. `--eval-subset INTEGER`: use a sample of the problems. `--background / --foreground`: run as a detached background process. `--dry-run`: evaluate the seeds only and report baseline scores. `--db TEXT`. `--config-file TEXT` |
| `kaos mh status SEARCH_AGENT_ID` | Show the status of a search | `--db TEXT` |
| `kaos mh frontier SEARCH_AGENT_ID` | Show the Pareto frontier of a search | `--db TEXT` |
| `kaos mh inspect SEARCH_AGENT_ID HARNESS_ID` | Show one harness: source, scores and trace summary | `--db TEXT` |
| `kaos mh resume SEARCH_AGENT_ID` | Resume an interrupted search from its last iteration | `-b`, `--benchmark TEXT`: must match the original search, required. `--db TEXT`. `--config-file TEXT` |
| `kaos mh stats SEARCH_AGENT_ID` | Bootstrap statistics over a finished search archive: each candidate's difference from the incumbent with its 95% interval. Read-only | `--db TEXT` |
| `kaos mh lint SEARCH_AGENT_ID` | Check a search archive for problems | `--db TEXT` |
| `kaos mh knowledge` | Show the knowledge base kept from all earlier searches | `--db TEXT` |

```bash
kaos mh search -b text_classify -n 10 -k 2 --background
kaos mh status <search-agent-id>
```

### `kaos eval`

Pre-registered, falsifiable probes (`kaos/eval/harness/`). A probe is named as `pkg.module:ClassName`.

```
kaos eval COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos eval probe falsify` | Self-test: put a baseline in place of the feature arm and prove a kill gate fires. A harness that cannot lose is inadmissible, and the command exits non-zero | `--probe TEXT`: required |
| `kaos eval probe run` | Run the probe end to end and write `results.json` with the binding verdict. Exits non-zero on REJECT or VOID | `--probe TEXT`: required. `--out-dir TEXT`: directory for `results.json` and the files of each arm, required |
| `kaos eval probe verify` | Compute the verdict again from a saved `results.json` and confirm it matches the gate code at HEAD | `--probe TEXT`: required. `--results TEXT`: path of the `results.json` that `probe run` wrote, required |
| `kaos eval verify-numerics ARTIFACT` | Trace every measurement-like number in ARTIFACT to a recorded measurement. Exits non-zero if a number cannot be traced | `--db TEXT`: path of `kaos.db` (the measurements). `--results TEXT`: a `results.json` to include, repeatable |

```bash
kaos eval probe falsify \
    --probe demo_action_realization_bench.probe_adapter:ActionRealizationProbe
```

### `kaos experiment`

An append-only journal of probe, search and benchmark runs.

```
kaos experiment COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos experiment log` | Insert one row and print its id | `--name TEXT`: free label, required. `--family TEXT`: `probe`, `mh_search`, `benchmark` or another. `--verdict TEXT`: `ACCEPT`, `REJECT: ...` or `VOID: ...`. `--judge-kappa FLOAT`. `--lock-sha256 TEXT`. `--git-sha TEXT`: HEAD sha; an empty string turns off filling it in. `--arms-json TEXT`: JSON file with the totals of each arm. `--gates-json TEXT`: JSON file with the list of gate outcomes. `--metadata-json TEXT`: JSON file with the caller's own metadata. `--results-path TEXT`: the `results.json` on disk, recorded as a pointer. `--db TEXT` |
| `kaos experiment list` | List recent experiments, newest first | `--name TEXT`. `--family TEXT`. `--verdict-prefix TEXT`: only verdicts starting with this, for example `REJECT`. `--limit INTEGER`. `--db TEXT` |
| `kaos experiment show EXP_ID` | Print one row | `--db TEXT` |
| `kaos experiment compare A_ID B_ID` | Compare two rows field by field | `--db TEXT` |

```bash
kaos experiment list --verdict-prefix REJECT
kaos experiment compare 41 42
```

### `kaos ideal-state`

Say what "done" means before the work, then check each criterion at the end.

```
kaos ideal-state COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos ideal-state create TITLE` | Create an ideal state with one or more criteria | `--agent TEXT`: owning agent id, required. `--summary TEXT`: one line on what done is. `-c`, `--criterion TEXT`: a criterion, repeatable, required. `--db TEXT` |
| `kaos ideal-state list` | List ideal states | `--agent TEXT`: filter by agent. `--open`: only those still pending. `--db TEXT` |
| `kaos ideal-state show ISA_ID` | Show one and its criteria | `--finalize`: compute and store the overall status first. `--db TEXT` |
| `kaos ideal-state mark ISC_ID` | Mark one criterion passed, failed or skipped | `--passed`. `--failed`. `--skipped`. `--taxonomy TEXT`: with `--failed`, the reasoning class. `--reason TEXT`: optional note. `--db TEXT` |

```bash
kaos ideal-state create "Ship refund endpoint" --agent a1 \
    -c "returns 201 on valid input" -c "duplicate request is idempotent"
```

### `kaos log`

The shared log that agents coordinate through (intent, vote, decide).

```
kaos log COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos log ls` | Show statistics of the shared log | `--db TEXT` |
| `kaos log tail` | Show the last N entries | `-n`, `--n INTEGER`: number of entries. `-t`, `--type TEXT`: filter by entry type. `-a`, `--agent TEXT`: filter by agent id. `--db TEXT` |

```bash
kaos log tail -n 20
```

### `kaos journal`

Record events from sessions of other tools (Claude Code, Pi), so they show up as KAOS agents.

```
kaos journal COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos journal append` | Append one event of an external session | `--agent TEXT`: external agent family; one KAOS agent is kept per family and session. `--session TEXT`: external session id, required. `--event TEXT`: event type, for example `session_start`, `user_prompt`, `tool_use`, `turn_end`, `session_end`; required. `--payload TEXT`: JSON payload string. `--stdin`: read the JSON payload from stdin (what hooks do). `--db TEXT` |

```bash
kaos journal append --agent claude-code --session abc123 --event session_start
```

## Admin

### `kaos serve`

Start the MCP server (74 tools) for Claude Code and other MCP clients. `--agent-scope` limits the server to one agent and the agents it spawns; without it every agent in the database is reachable. See the [MCP integration guide](mcp-integration.md).

```
kaos serve [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `--port INTEGER` | MCP server port |
| `--host TEXT` | MCP server host |
| `--transport [stdio\|sse]` | Transport (default: `stdio`) |
| `--config-file TEXT` | Config file path |
| `--agent-scope TEXT` | Limit the server to one agent (id or name) and the agents it spawns. `KAOS_MCP_AGENT_SCOPE` does the same |

```bash
kaos serve --transport stdio
```

### `kaos ui`

Open the web dashboard: agent graph, events and tool calls. The UI has no login. By default it listens on the loopback address and serves only the database given with `--db`. See the [dashboard guide](dashboard.md).

```
kaos ui [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `--port INTEGER` | UI server port |
| `--host TEXT` | UI server host |
| `--no-browser` | Do not open the browser automatically |
| `--allow-db TEXT` | Another database this UI may show. Repeatable |
| `--allow-remote` | Listen on a non-loopback `--host`. Anyone who can reach it can read these databases |

```bash
kaos ui --port 9000 --no-browser
```

### `kaos dashboard`

Open the live terminal dashboard.

```
kaos dashboard [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |

```bash
kaos dashboard
```

### `kaos gc`

Free disk space: remove file contents that nothing refers to any more. It is a dry run unless `--apply` is given. Anything a checkpoint needs is kept.

```
kaos gc [OPTIONS]
```

| Option | What it does |
|---|---|
| `--db TEXT` | Database file path |
| `--apply` | Delete and shrink the file (default: only report) |
| `--prune-history` | Also drop old file versions that no checkpoint needs |
| `--no-vacuum` | With `--apply`: skip the VACUUM that returns space to the disk |

```bash
kaos gc
kaos gc --apply --prune-history
```

### `kaos obsidian`

Export a KAOS database to a Markdown vault that Obsidian can open.

```
kaos obsidian COMMAND [ARGS]...
```

| Sub-command | What it does | Options |
|---|---|---|
| `kaos obsidian export` | Write agents, skills, memory, checkpoints and the shared log as a vault | `--vault PATH`: vault directory, created if missing, required. `--clean`: wipe the generated folders and files first; notes written by hand outside them are kept. `--db TEXT` |
| `kaos obsidian info` | Show what would be exported, without writing anything | `--db TEXT` |

```bash
kaos obsidian export --vault ./vault
```

### `kaos plugins`

List installed KAOS plugins (entry-point group `kaos.plugins`). It has no options.

```
kaos plugins
```

```bash
kaos plugins
```

---

## Environment variables

| Variable | Default | What it does |
|---|---|---|
| `KAOS_DB` | `./kaos.db` | Default database path |
| `KAOS_CONFIG` | `./kaos.yaml` | Config file path |
| `KAOS_HOME` | `~/.kaos` | Where the harness keeps its database and settings |
| `KAOS_MCP_AGENT_SCOPE` | unset | Limit `kaos serve` to one agent (id or name) and the agents it spawns |
| `KAOS_SHELL_SANDBOX` | `auto` | `shell_exec`: `auto` (OS sandbox when available), `none`, or `strict` (refuse without one) |
| `KAOS_WEB_SEARCH` | on | `0` turns `web_search` off |
| `KAOS_STREAM` | on | `0` shows each reply in one piece instead of streaming it |
| `KAOS_LSP` | on | `0` turns language-server diagnostics off |
| `KAOS_BENCH_TOKEN` | unset | Workspace token for `kaos bench push` |

### Factory scheduling and delivery

[Schedule a reviewed build](factory-39.md#choose-when-to-start) from a trusted plan. The CLI runner uses the same database and configuration as the scheduler. The first four lines run a single scheduled plan. The watcher is a separate example for an issue-specific plan with an independent acceptance test.

```sh
kaos factory schedule /tmp/plan.json --delay 5 --budget "20 calls" --approve
kaos factory queue
kaos factory work --once
kaos factory queue
kaos factory watch /tmp/upload.json --label reproduce-upload --budget "12 calls" --once --approve
```

To [watch specific Linear issues](factory-39.md#watch-specific-linear-issues), replace `--label reproduce-upload` with `--linear APP-123`. Repeat `--linear` for other issues that use the same plan. Only active, unassigned issues qualify. Remove `--once` and set `--limit` to keep polling until that many new jobs have been queued. The default limit is one.

Run `kaos factory work` to keep polling. With `--once` the runner checks for a due job and exits immediately if none is ready. Select `kaos factory queue pause JOB_ID`, `resume` or `cancel` before dispatch. For a running worker see [attempt-specific actions](factory-39.md#intervene-without-restarting-the-whole-build). A verified result waits for review. If the base changed, use `kaos factory recheck RUN_ID --approve` before applying it.

For a browser change that passed review and was applied, see [local trial and rollback](factory-39.md#try-a-local-canary-and-rollback).

```sh
kaos factory stage RUN_ID --approve
kaos factory rollout status
kaos factory rollout serve --approve
```
### Local team status preview

Run `kaos factory team-status --cwd .` to see the call budget, reservations, job counts, active check revision and number of pending changes for an explicitly linked project. An unlinked folder returns `{"team":null}`. This command has no approval or dispatch options. [Run the local trial](team-runners.md).

The revision belongs to the coordinator. The command cannot prove a disconnected worker received it. [Check an offline copy](team-runners.md#catch-up-before-the-next-approval) before the next approval.

The budget separates confirmed use (`spent`), interrupted work awaiting a receipt (`held`), active reservations (`reserved`) and calls available to start new work (`available`).

### Local relay and messaging preview

| Command | What it does |
| --- | --- |
| `kaos factory relay-check` | Sends a random encrypted message to a temporary loopback relay, verifies its reply and tests revocation. The `remote_chat` field lists [phone actions](phone-chat.md), permission scope and idle timeout. Pair in the desktop app. |
| `kaos factory relay-serve --workspaces 2` | Runs a [separate relay](local-relay.md#test-the-relay-separately) for one to four temporary workspaces on macOS or Linux. Ctrl+C ends the session. |
| `kaos factory message-listen RUN_ID --provider slack` | Accepts private `status` and `result` at `127.0.0.1:48732/webhook`. Change the port with `--port`. Choose slack, whatsapp, discord or telegram. Replies require `--send`, credentials and local confirmation. See [webhook testing](messaging-pilot.md#test-a-webhook). |

Use `kaos factory message-status --cwd .` to read active link counts and request deadlines in the [local messaging pilot](messaging-pilot.md#inspect-an-offline-link). This command cannot send a message, grant access or schedule work. An optional `review` field shows the number of [outstanding decisions](messaging-pilot.md#find-a-request-awaiting-a-decision) and the first deadline. It contains no request text or approval ticket.

## State checks across Factory workers

The Factory summary returned by `kaos factory show RUN_ID --summary` includes `state_checks` when Kaos has evidence. For [independent sessions](factory-examples.md#check-isolation-across-dependent-workers), each record identifies the participating files and workers, scenario count, status and any failed scenario. An absent check means isolation was not verified.
