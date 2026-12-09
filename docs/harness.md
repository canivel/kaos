# The KAOS harness

A coding harness on top of the KAOS kernel. Bring the agent and the
subscription you already have; KAOS adds a sandboxed workspace, a full audit
trail, learning you can see and veto, and an optional multi-agent consensus
mode.

```bash
pip install 'kaos-harness[desktop]'
kaos app                     # the desktop app (native window on macOS and Windows)
kaos up                      # which agents, logins and sandbox this machine has
cd your-repo && kaos chat    # the same thing in a terminal
```

## The desktop app

`kaos app` opens KAOS in a native window (WKWebView on macOS, WebView2 on
Windows, through pywebview). Without the `[desktop]` extra, or with
`--browser`, the same page opens in your browser.

- **First run** walks through four steps: choose your agent (the ones found
  on this computer are selectable), choose how KAOS works (a second agent for
  consensus, learning mode, permissions), read how the learning loop works and
  choose how many lessons a conversation may add, then start.
- **Home** is one box: choose a folder, describe the task, send.
- **A conversation** shows the agent's replies as they stream, one row per
  tool call with its output, permission requests as cards with Allow / Always
  / Deny, and test results. `esc` or the stop button interrupts.
- **Changes** (right panel) lists changed files with the diff, runs the tests,
  and undoes the last turn.
- **Learning** (right panel) shows what is in use for this project, the pass
  rate with and without memory, and an activity feed of everything the loop
  did and why, each with a way to overrule it.

There is no "end conversation" or "learn" button. A conversation is wrapped up
when it has been idle for three minutes, when you start another one in the
same project, and when you close the app.

The window is a thin shell: agents, the sandboxed shell and everything else
that acts on the machine live in the Python process behind it, a normal
native program. That is where desktop control would go; it is not built yet.

The server binds to loopback only and every call needs a per-launch token
embedded in the page; requests with a non-loopback Host are refused.

Verified on macOS (a real Claude conversation end to end, and the native
window). Not yet run on Windows. There is no packaged installer yet: the app
needs a Python install.

## Bring your own agent

KAOS drives agents over the [Agent Client Protocol](https://agentclientprotocol.com).
The vendor's own agent process does the work and holds the login you did in
the vendor's CLI. **KAOS never reads, stores or brokers a subscription token.**

| `-a` | Launches | You need |
| --- | --- | --- |
| `claude` | `npx -y @agentclientprotocol/claude-agent-acp` | Claude Code installed and logged in |
| `codex` | `npx -y @agentclientprotocol/codex-acp` | Codex CLI installed and logged in |
| `gemini` | `gemini --acp` | Gemini CLI logged in |
| `opencode` | `opencode acp` | opencode |
| `openhands` | `openhands acp` | OpenHands CLI |
| `copilot` | `copilot --acp` | GitHub Copilot CLI |
| `native` / `native:<model>` | **the KAOS agent** (default): KAOS's own loop, tools, sandbox and permissions | nothing, if Claude Code is signed in or `ANTHROPIC_API_KEY` is set; otherwise `models:` in `kaos.yaml` |

The KAOS agent is the default whenever it has a model to think with. With no
`kaos.yaml` it offers what is already on the machine (`kaos/harness/models.py`)
and you choose, in onboarding, Settings, or with `-a native:<model>`:

| Model name | Runs | Needs |
| --- | --- | --- |
| `claude:claude-sonnet-5-5` (default), `claude:claude-opus-5-5`, `claude:claude-fable-5-2`, `claude:claude-haiku-5-5` | `claude --print`, with no tools and no MCP servers | Claude Code signed in |
| `codex:<slug>` for the four newest models your Codex CLI lists (`codex:default` when it has listed none) | `codex exec` in its read-only sandbox, in an empty directory | Codex CLI signed in |
| `gemini:auto` and the models `gemini --list-models` reports | `gemini -p` in read-only (`plan`) mode | Gemini CLI signed in |
| `claude-api` | the Anthropic API over httpx | `ANTHROPIC_API_KEY` |

Any other id works too: `claude:<id>`, `codex:<id>`, `gemini:<id>`. The vendor's
program is used as a model only; every read, edit and command goes through
KAOS's tools. Codex has no switch that removes its shell, so it is held to a
read-only sandbox: it cannot change anything, but it could read a file by
itself. Each model step starts a CLI process, so this is slower per step than
driving the vendor's agent directly (`-a claude`, `-a codex`).

Verified on macOS with Claude and with Codex as the model. The Gemini path is
built from its CLI's documented flags and has not been run (no Gemini login
on the development machine).

Claude and Codex are verified end to end on macOS. Gemini's handshake is
verified; the others are wired from their published launch commands and not
yet exercised here.

Add your own agent in `kaos.yaml`:

```yaml
harness:
  default_agent: claude
  agents:
    myagent:
      command: ["my-agent", "acp"]
      state_dirs: ["~/.myagent"]     # writable when the agent itself is sandboxed
```

Using a consumer subscription through a third-party client is governed by
each vendor's terms. ACP keeps the vendor's own binary in charge of the
login, which is the lowest-risk arrangement available, but it is not a
formal safe harbour. The API-key and local-model routes (`-a native`) are
first-class for that reason.

## Sessions

```bash
kaos chat                         # interactive; asks before edits and commands
kaos chat -a codex --auto         # allow everything
kaos chat --readonly              # refuse edits and commands
kaos chat -p "fix the failing test" --verify "pytest -q"    # headless; exit code = outcome
kaos chat --resume <session-id>
kaos sessions                     # history and the improvement curve for this repo
```

`kaos chat` opens a full-screen client in the style of Claude Code and
opencode (needs the `[ui]` extra; `--plain` gives a line-by-line prompt, which
is also what you get when output is piped):

- a scrolling transcript with streamed markdown and one line per tool call
  (spinner while it runs, ✓ or ✗ when it finishes, the error shown on failure)
- permission questions inline: `y` yes, `a` always for this kind, `n` no
- `/` opens a command menu that filters as you type
- `shift+tab` cycles the permission mode (ask → auto → readonly)
- `esc` interrupts the agent; `ctrl+c` twice (or `/exit`) finishes the session
- `ctrl+b` toggles the session panel: memory applied to this session, files
  changed, and lessons waiting for review
- when you finish, a review screen lists what the session proposed to
  remember; tick what future sessions should be told

Commands: `/undo`, `/diff`, `/verify <cmd>`, `/good`, `/bad`,
`/second <agent>`, `/race <a,b> <task>`, `/lessons`, `/dream`, `/accept`, `/reject`,
`/learn on|off`, `/mode`, `/side`, `/clear`, `/exit`.

What every session gets, whatever the agent:

- **A real workspace.** One directory is the single source of truth, so the
  agent can run what it writes. Paths that escape it are refused.
- **A sandboxed shell** for KAOS-run commands (verification, the native
  loop's `bash`): writes are confined to the workspace and temp directories
  via `sandbox-exec` on macOS or `bwrap` on Linux. Where neither works the
  mode is reported as `none`; it never claims a sandbox it does not have.
  `--sandbox-agent` wraps the whole vendor agent process in the same profile.
- **Undo.** A shadow git repository outside your project snapshots the tree
  before every turn. Your own `.git` is never touched.
- **A journal.** Every prompt, reply, tool call, permission decision,
  command and verification lands in one SQLite file
  (`~/.kaos/kaos.db` by default, or `KAOS_DB`).
- **An outcome.** `--verify` / `/verify` runs your tests with `pipefail`;
  the exit code is recorded as pass or fail.

## Learning you can see

Learning runs by itself (`kaos/harness/autopilot.py`). When a session ends:

1. **It is scored.** If it changed files and nobody ran the tests, KAOS runs
   the project's known test command (`harness.verify` in `kaos.yaml`, or the
   last one a person ran here).
2. **The agent reflects.** It is shown a diagnostic report of its own run and
   asked for at most three durable lessons plus any repository facts worth
   keeping. They go into use from the next session.
3. **Keep or revert.** The dream cycle runs; failures seen in two or more
   sessions become entries; lessons the evidence argues against are retired
   (poor pass record once used six times, or measured to hurt).
4. **In the background**, one unmeasured lesson a day is replayed on its own
   task with and without it, inside the sandbox, and the difference recorded.
   This uses your agent subscription; set `harness.auto.credit_per_day: 0` to
   switch it off. It never runs on a machine without a working sandbox.

Every step is a logged operation with a reason, shown in the app's Learning
tab and in `kaos lessons`, and any of it can be overruled.

### How work is scored

Everything in the loop rests on one signal: did the project's tests pass after
a conversation changed files. KAOS needs the test command for that, and takes
it only from a person:

1. `harness.verify` in `kaos.yaml`, else
2. the command you confirmed for the project, else
3. the last one you ran there yourself (`/verify`, or "run tests" in the app).

The first time you work in a project with none of these, the app shows one
card: its guess from the project's files (`make test`, `npm test`,
`uv run python -m pytest -q`, `cargo test`, `go test ./...`), which you can
accept, replace, or decline. It is asked once per project and stored in
`~/.kaos/projects.json`. A guess alone never scores anything, because it comes
from files an agent can edit. In the terminal clients the same guess is shown
as a hint to run `/verify <command>` once.

If you decline, the project is not scored and nothing learned there can be
tested, kept on evidence, or retired.

### Procedures: successful work becomes a skill

When a conversation's tests pass, the review turn may also keep **one
procedure**: a named, multi-step job likely to be asked for again (name, when
to use it, the steps that worked). It is a logged memory entry like any other
(held as `pending` in review mode), and once active it becomes a skill in the
library, tagged with its project.

Later conversations in that project are shown it when it matches the task,
ranked with the other skills, and each scored conversation that was shown it
adds to its record. The dream cycle prunes a skill that keeps failing, and the
loop then retires the entry. Procedures are not learned at the `conservative`
depth, never from a conversation that failed or was not scored, and never
shown in another project. Whether they help is unmeasured (gate H5).

### What a conversation is handed

Memory is chosen for the task, not dumped. When you send the first message,
`learning.select_memory` picks what goes with it, once per conversation:

- A project with six lessons or fewer gets all of them.
- Beyond six, the six slots go to: lessons that **match the task**, ordered by
  the plasticity ranker (text relevance × success record × recency, the same
  ranker skills use); then lessons with the **best evidence** whatever their
  wording (measured credit, then pass rate); and two slots are kept for the
  **newest lessons without a verdict**, so each one is used enough to be kept
  or retired.
- Project facts work the same way with a limit of twelve, and up to four
  earlier notes that match the task are added.

The conversation shows what was chosen ("4 of 23 lessons chosen for this
task") and roughly how many tokens it cost. Only lessons that were handed over
are credited or blamed for the result. A credit replay always includes the
lesson it is measuring.

The limits (6, 2, 12, 4) are judgement calls. Matching is by words, not
meaning: KAOS uses no embeddings. Whether choosing beats sending everything
has not been measured (gate H6). Benchmark arms (`skills=False`) still get the
whole bank at start, as their lock describes.

### How deep to learn, and who decides

There is no fixed number of lessons. After each conversation the agent decides
how many are worth keeping, and often that is none. What you choose is the
**depth**: how strict the agent is asked to be, a ceiling it cannot pass, and
how many past tasks a day are replayed in the background to test a lesson.

| Depth | Keeps | Ceiling per conversation | Replays a day |
| --- | --- | --- | --- |
| `conservative` | only mistakes that cost real time | 2 | 0 |
| `medium` (default) | mistakes and near-misses | 3 | 1 |
| `high` | also conventions the agent had to discover | 5 | 2 |
| `ultra` | also shortcuts that would have saved time | 8 | 4 |
| `genius` | everything a newcomer would want to be told | 12 | 8 |

**Deeper costs more of your subscription.** Every level adds one short review
turn after each conversation. Each replay is two full agent runs (the task with
the lesson and without it), so `genius` can add sixteen agent runs a day.
Replays only run in `auto` mode and inside a sandbox. The levels and their
numbers are judgement calls, not measured optima.

Set it in onboarding, in Settings, or with `kaos lessons depth high`.

KAOS may suggest a different depth, and only suggest. The rule is fixed in
`kaos/harness/autopilot.py`, outside anything the loop can write:

- A lesson has a **verdict** once it was retired, was in three scored
  sessions, or was measured by replay. It **earned its place** if it is still
  in use and its evidence is not against it (measured effect above zero, or,
  unmeasured, it passed at least half the sessions it was in).
- With at least five verdicts under the current depth: if 70% or more earned
  their place **and** the agent reached the ceiling in half or more of its
  reflections, KAOS suggests one level deeper; if 40% or fewer earned their
  place, it suggests one level shallower.
- The suggestion appears in the Learning tab (and in `kaos lessons depth`)
  with those numbers. Nothing changes until you approve. A declined
  suggestion is not repeated until five more lessons have a verdict.

The thresholds are judgement calls and have not been validated against a
benchmark.

```yaml
harness:
  learning: auto        # auto (default) | review (hold lessons for you) | off
  verify: "pytest -q"   # optional: the test command used to score sessions
  auto:
    depth: medium       # conservative | medium | high | ultra | genius; the app or CLI wins over this
    credit_per_day: 1   # optional: overrides the replays a day the depth implies; 0 = never
```
 The design follows the MemRSI paper (arXiv 2611.36706):

| MemRSI idea | In KAOS |
| --- | --- |
| Three-layer bank: State / History / Records | `memory_bank` table, `kaos.harness.bank.MemoryBank` |
| Validated operations (ADD / UPDATE / DELETE / NOOP) | a deterministic executor; rejected operations are logged too |
| Provenance for every entry | each entry cites the session and journal events that produced it |
| Replay without one operation | `MemoryBank.replay(without_entry=...)` rebuilds the counterfactual bank |
| Keep a revision only if a fixed evaluation improves | pending → accepted; leave-one-out credit; hash-locked probes |
| A frozen read path | the loop cannot edit how memory is rendered or how sessions are scored |

MemRSI's trained memory manager (SFT + GRPO) is deliberately left out: KAOS
does no fine-tuning.

Three rules:

1. **Nothing is learned invisibly.** Every change to memory is a logged
   operation with its source and reason. `--review` (or `harness.learning:
   review`) holds proposals as `pending` until you accept them.
2. **Every lesson can be measured.**
   `kaos lessons credit <id> --task "..." --verify "..."` replays the task on
   isolated worktrees with and without the entry and records the difference.
3. **One switch turns it off.** `--no-learn` makes KAOS a journaled wrapper
   and nothing more.

```bash
kaos lessons                 # the bank for this repository
kaos lessons show <id>       # provenance: operations, versions, source events
kaos lessons add "Run make gen before the tests"
kaos lessons depth           # learning depth, the evidence, and any suggestion
kaos lessons dream           # plasticity findings: recurring failures, weak lessons
kaos studio                  # RSI Studio in the browser
```

### Plasticity: one learning engine, not two

KAOS already had a learning engine before the harness: the skill library, the
association graph, failure fingerprints and the dream cycle. The harness is
joined to it in three directions (`kaos/harness/plasticity.py`):

| Direction | What happens |
| --- | --- |
| skills → session | Up to three skills from the library that match your first prompt are shown to the agent, ranked by relevance, success record and recency. The session panel lists them. |
| session → plasticity | When a session ends with an outcome, each skill it was shown gets that outcome recorded, which feeds the ranker and the association graph. Accepted lessons are mirrored into the skill library so the same engine scores them. |
| dream → bank | The dream cycle runs after every session. A failure seen in two or more sessions of this repository becomes an entry, and lessons the evidence argues against are retired. In `review` mode both are only proposed (`kaos lessons dream`, `/dream`). |

A mirrored lesson is never shown through
the skill path, so a lesson learned in one repository does not leak into
another. `--no-learn` turns all of it off, and the Terminal-Bench arms run
without it so they stay as the lock describes them.

Skills in the library are written by earlier agent runs and are not reviewed by a person; they are shown to the agent labelled as suggestions.
Whether showing them improves results has not been measured.

**RSI Studio** shows the improvement curve (pass rate over sessions, with a
marker where each lesson became active), the learning feed with accept and
reject, the three-layer bank with an evidence drawer per entry, consensus
runs with the judge's reasoning, the probe ledger, and step-by-step replay of
any session.

## Connectors

A connector is an MCP server the agent can use: a program on your computer
or a service at a URL. It is how you give the agent your own tools, data and
services.

The quickest ways to get one:

```bash
kaos connectors catalog       # ready-made ones: GitHub, Linear, Notion, a browser, docs…
kaos connectors add linear    # add it by name; it is tried at once
kaos connectors import        # bring over the ones you use in Claude Code, Claude Desktop or Cursor
```

In the app, **Connectors** is in the sidebar (no conversation needed) and is
a tab next to every conversation. Adding one from the list is one click.

Everything else:

```bash
kaos connectors                                   # list
kaos connectors add files -- npx -y @modelcontextprotocol/server-filesystem .
kaos connectors add tracker --url https://example.com/mcp
kaos connectors login tracker                     # sign in with your browser
kaos connectors logout tracker
kaos connectors test files                        # connect once, list what it offers
kaos connectors off files                         # keep it, stop using it
kaos connectors remove files
```

| Where it is defined | Who it applies to | Needs approval |
| --- | --- | --- |
| `~/.kaos/connectors.json` (yours) | every project | no, you added it |
| `.mcp.json` in the project (the file Claude clients read) | that project | yes, once per machine |

- **Project connectors do nothing until you allow them.** A repository can
  ship a `.mcp.json`, and it names a command to run on your computer. KAOS
  shows the command and waits for `kaos connectors approve NAME` or the
  button in the app. The approval is for that exact definition: if the file
  changes what runs, KAOS asks again.
- **Signing in.** A remote connector that wants a sign-in says so
  ("needs sign-in"). `kaos connectors login NAME`, or **sign in** in the app,
  opens your browser. Adding one interactively offers the sign-in straight
  away. The sign-in is kept in `~/.kaos/connector_auth/` (readable only by
  you), refreshed when it runs out, tied to the URL it was made for, and
  removed by `logout` or `remove`. A conversation never opens a browser by
  itself: without a sign-in it reports the connector as not connected.
- **Secrets.** Write a value as `${NAME}` and KAOS reads it from your
  environment when it connects, so it is not saved. Catalogue entries that
  take a token do this when you leave the token empty (GitHub reads
  `$GITHUB_TOKEN`). Values you do type are stored in
  `~/.kaos/connectors.json` (readable only by you). The app and
  `kaos connectors` show the names of secrets, never the values.
- **How the agent gets them.** The KAOS agent connects itself and sees each
  tool as `mcp__<connector>__<tool>`. It asks before the first use; "always"
  covers that one connector. An agent you bring over ACP (Claude Code, Codex,
  Gemini) is handed the same list and connects by itself. A sign-in KAOS
  holds is not handed over: that agent gets the URL and signs in its own way.
- **Resources.** When a connector has documents or data to read, the KAOS
  agent also gets `mcp__<connector>__list_resources` and
  `mcp__<connector>__read_resource`.
- **Ready-made prompts.** A connector's prompts become commands:
  `/<connector>:<prompt> text`, or `key=value` pairs when it takes several
  arguments. The terminal client lists them in the `/` menu and `/connectors`
  shows them; the app shows them as buttons on the connector. KAOS agent
  only; a vendor agent handles prompts its own way.
- **When they apply.** A conversation uses the connectors that were on when
  it started. A connector that fails to start is reported in the
  conversation with what to do about it, and skipped.
- **Not included.** Benchmark runs, background replays and consensus runs
  start without your connectors.
- **The catalogue** (`kaos/harness/connector_catalog.py`) is a short list of
  other people's software and services. KAOS only knows how to start each
  one or where it lives.

### Benchmark tasks that bring their own

A Harbor task can declare MCP servers and a skills folder. The KAOS Harbor
agent supports both, the same way in every arm:

- **MCP servers** usually answer only inside the task's own network, while
  the KAOS agent runs outside it. KAOS copies a small relay
  (`kaos/harness/mcp_bridge.py`, standard library only) into the task
  environment. It holds the MCP session open there, and each tool call is
  one command. The environment needs `python3`; if it has none, the
  connector is reported as not connected and the task carries on.
- **Skills** are named in the instruction with the path of each `SKILL.md`,
  and the agent is told to read the ones that fit.

## When a model call fails

The KAOS agent's model calls go through the router, which now names each
failure and acts on the name (`kaos/router/resilience.py`):

| Failure | What KAOS does |
| --- | --- |
| usage or rate limit, overloaded service, network blip | waits and retries the same model, without using up a normal retry |
| sign-in or API key refused | stops at once and says how to sign in again |
| conversation too long, request rejected | stops at once: the same request would fail the same way |
| the model's safeguards declined the request | stops at once and says so; KAOS does not rephrase or retry it |
| anything else | the old policy: `router.max_retries`, then the fallback model |

- **The wait.** KAOS uses the wait the provider asked for when there is one.
  Otherwise it starts at 2 seconds and doubles, up to 60 seconds a step.
- **The budget.** One call waits at most `router.heal_budget` seconds in total
  (default 300; 0 turns this off). If a limit resets later than that, KAOS does
  not wait at all and tells you when it resets.
- **What it remembers.** `~/.kaos/model_health.json` keeps, per model, a count
  of each failure, the wait that last worked (the next first wait), and a
  cooldown. Other KAOS sessions read the cooldown, so they wait or use the
  fallback model instead of hitting a limited model again.
- **What you see.** The app, `kaos chat` and the plain CLI show a line such as
  "the model hit its usage limit · retrying in 20s".

This file is operating state. It is not part of the memory bank, and nothing
in it reaches a prompt.

## Consensus

Several agents on one task. Tests decide first, a blind judge second, and
nothing is averaged: the result is always one candidate's diff.

```bash
kaos consensus "fix the failing tests" --agents claude,codex --verify "pytest -q"
kaos consensus "..." --agents claude,claude --verify "..."      # one subscription, two samples
kaos consensus "..." --agents claude,codex --mode converge --rounds 3
```

| Mode | What happens |
| --- | --- |
| second opinion (`/second <agent>` in chat) | the author does the task; another agent reviews the diff in an isolated copy; the author revises once if the review found real problems |
| `race` | every agent implements in its own worktree; verification runs on all; the best passing candidate is applied |
| `converge` | a race, then candidates that have not passed see each other's diff and test result and revise, for up to `--rounds` rounds |

Selection order: usable candidates only → passing beats failing → blind
judge ranking → fewer tool errors → smaller diff. The judge sees shuffled
letters, diffs and test output, never agent names. Every candidate is a
journaled session; losing diffs are kept in the journal and removed from disk.

Published evidence does not show model councils beating the best single
model on coding. Consensus is therefore off by default and is not claimed to
improve results until a pre-registered probe says so.

## Use it from an editor

`kaos acp` runs KAOS as an ACP agent over stdio, so any ACP client (Zed,
JetBrains, Neovim, VS Code extensions) can talk to KAOS while KAOS drives the
agent you choose behind it:

```json
{ "agent_servers": { "KAOS": { "command": "kaos", "args": ["acp", "-a", "claude"] } } }
```

Messages, tool calls and permission prompts are relayed to the editor; the
session is journaled and learns like any other. Reflection runs when the
editor closes the connection, so an editor that kills the process immediately
will skip it. This path is covered by a loopback test and has not yet been
exercised from a real editor.

## Benchmarks

`kaos.harness.harbor_agent:KaosAgent` runs the KAOS loop as a
[Harbor](https://www.tbench.ai/run) agent with its tools executing inside the
task container. The pre-registered Terminal-Bench probe lives in
[`benchmarks/terminal_bench/`](../benchmarks/terminal_bench/README.md).

No Terminal-Bench score has been measured yet. The adapter is verified on a
local smoke task; the binding run has not been executed.

## Python

```python
import asyncio
from kaos import Kaos
from kaos.harness import Workspace
from kaos.harness.session import Session, Permissions, make_backend
from kaos.harness.learning import reflect

async def main():
    afs = Kaos("kaos.db")
    async with Session(afs, Workspace("."), make_backend("claude"),
                       permissions=Permissions("auto")) as s:
        turn = await s.prompt("Fix the failing test and run the suite.")
        print(turn.text, turn.changed_files)
        s.verify("pytest -q")
        for card in await reflect(s):          # pending until accepted
            print(card["kind"], card["text"])

asyncio.run(main())
```

## What is not built yet

- a Terminal-Bench score, and the probe that would justify claiming learning helps
- a probe for consensus against the best single agent at equal usage
- a probe for whether showing library skills to a session helps
- a packaged installer (.app / .exe) for the desktop app; Windows is untested
- desktop (computer) control
- routing new tasks by consensus win rates (the rates are recorded, not yet used)
- Windows sandboxing
