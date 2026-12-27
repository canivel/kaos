[Documentation](README.md)　/　**Harness reference**　·　[Desktop](app.md)　·　[Project checks](project-checks.md)

# The KAOS harness

[Illustrated tutorial](tutorials/models.md) · [Watch with captions](https://www.kaosharness.com/learn/models) · [All tutorials](tutorials/README.md)

A coding harness on top of the KAOS kernel. Bring the agent and the
subscription you already have; KAOS adds a sandboxed workspace, a full audit
trail, learning you can see and veto, and an optional multi-agent consensus
mode.

**Installers** (Python and every dependency inside; see `packaging/README.md`):
a `.dmg` for macOS, `KAOS-Setup.exe` for Windows, one executable file for
Linux. On first start the app shows what is still missing on the computer (Git,
an agent to think with) with an Install button for each; `kaos doctor fix` does the
same in a terminal and asks before each install.

Or with Python:

```bash
pip install 'kaos-harness[desktop]'
kaos doctor fix                   # check this computer; install what is missing, after asking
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

Select **Finish** to end an idle session and open the Learning panel if
learning is enabled. KAOS also reviews a conversation after three minutes
of inactivity, when you start another in the same project, and when you
close the app. In review mode proposed entries wait for your approval.

The window is a thin shell: agents, the sandboxed shell and everything else
that acts on the machine live in the Python process behind it, a normal
native program. That is where desktop control would go; it is not built yet.

The server binds to loopback only and every call needs a per-launch token
embedded in the page; requests with a non-loopback Host are refused.

Verified on macOS (a real Claude conversation end to end, and the native
window). See [Windows](#windows) for the native checks and the limits of shell isolation. The foot of the
sidebar shows which build is running: version, commit and date. A guide for
people using the app is in [app.md](app.md).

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
`kaos.yaml` it offers what is already on the machine (`kaos/harness/models.py`).

### Which models, in which order

```bash
kaos models            # the models on this machine and the order in use
kaos models choose     # pick them: type the numbers in the order you want
kaos models use claude:sonnet codex:gpt-6.2-sol     # or set the order directly
kaos models reset      # back to the default; forget resting models
```

You choose an **order**, not one model. KAOS thinks with the first. When that
model hits its limit or keeps failing, KAOS carries on with the next one in the
same conversation and goes back to the first when its limit has reset:

- a usage or rate limit moves on at once (no waiting);
- an overloaded service or a network blip gets one short retry, then moves on;
- a refused sign-in moves on and stays on the next model;
- the model that failed rests for the time the provider named, or five minutes
  when it named none; other KAOS sessions on the machine skip it meanwhile;
- when every model is resting, KAOS makes one real attempt on your first choice
  before it says so. A rest is an estimate and never locks you out on a guess.

The first interactive `kaos chat` asks once (Enter keeps the default: one model
per sign-in, so a second sign-in is already your fallback). The app asks in
onboarding and in Settings: click the models in the order you want. In a
conversation, `/model` shows the order and which model is answering, and
`/model 2 1` changes it from the next step. The order is a list of names in
`~/.kaos/models.json`; it is a preference, not a credential. With `models:` in
`kaos.yaml`, set `router.order: [a, b]` there instead.

| Model name | Runs | Needs |
| --- | --- | --- |
| `claude:claude-sonnet-5-5` (default), `claude:claude-opus-5-5`, `claude:claude-fable-5-2`, `claude:claude-haiku-5-5` | `claude --print` as a model only: KAOS's own system prompt, an empty directory, no tools, settings or MCP servers, and a schema-checked reply | Claude Code signed in |
| `codex:<slug>` for the four newest models your Codex CLI lists (`codex:default` when it has listed none) | `codex exec` as a model only: KAOS's own system prompt, an empty directory, its config, rules, MCP servers and tools switched off, a read-only sandbox, and a schema-checked reply | Codex CLI signed in |
| `gemini:auto` and the models `gemini --list-models` reports | `gemini -p` as a model only: KAOS's own system prompt, an empty directory, every tool denied by policy, no extensions or MCP servers, read-only (`plan`) mode, a JSON reply | Gemini CLI signed in |
| `claude-api` | the Anthropic API over httpx | `ANTHROPIC_API_KEY` |

Any other id works too: `claude:<id>`, `codex:<id>`, `gemini:<id>`. The vendor's
program is used as a model only; every read, edit and command goes through
KAOS's tools.

How tool calls travel. With Claude, the reply is structured: the CLI is given a
JSON schema (`text` plus `tool_calls`), so KAOS reads the calls from a checked
object and nothing is parsed out of prose. The same reply carries token counts
and the list-price cost, which `/usage` and the status line show. A Claude CLI
too old for `--json-schema` falls back to the earlier text format.

Codex and Gemini work the same way (`kaos/router/cli_models.py`), as far as
each CLI allows:

- **Codex** (`codex exec --json --output-schema`). The service checks the reply
  against the schema, and the reply carries token counts (Codex reports no
  cost). Your `~/.codex/config.toml` is not loaded, so none of its MCP servers,
  plugins, hooks or `notify` program run; only its `model` and
  `model_reasoning_effort` are passed on. Rules, project instructions, skills
  and web search are off, and so is every tool feature the CLI lists. For some
  models the CLI's catalog forces an `exec` tool and sub-agents whatever the
  flags say, so KAOS hands the catalog back with those switches off; the request
  then carries no tools at all. Two gaps: your global `~/.codex/AGENTS.md` has
  no off switch and still reaches the model, and if a CLI version refuses the
  catalog, those tools are offered again (they fail when called, in a read-only
  sandbox, and KAOS logs the attempt). `KAOS_CODEX_USER_CONFIG=1` loads your
  `config.toml` after all, for a custom model provider; its `notify` program
  then runs too.
- **Gemini** (`gemini -p --output-format json`). The CLI has no schema flag, so
  the JSON reply is asked for in the system prompt and checked by KAOS; a reply
  that is not that JSON is read as text. A deny-all policy file takes every tool
  out of the request, `GEMINI_SYSTEM_MD` replaces the system prompt, and
  extensions and MCP servers are off. The reply carries token counts. Gap: your
  global `~/.gemini/GEMINI.md` may still be loaded.
- A CLI too old for these flags (read from its `--help`) keeps the text format.

Each model step starts a CLI process, so this is slower per step than driving
the vendor's agent directly (`-a claude`, `-a codex`).

Verified on macOS with Claude and with Codex as the model (codex-cli 0.160.0:
live calls, and a real conversation that fixed a bug with six KAOS tool calls).
Gemini (0.72.0) has no login on the development machine: its request was
checked by running the real CLI offline against canned responses (system
prompt replaced, zero tools sent, reply and token counts parsed), and it has
not been run against the live service.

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
kaos chat --plan                  # look and propose a plan first; /go builds it
kaos chat -p "fix the failing test" --verify "pytest -q"    # headless; exit code = outcome
kaos chat --continue              # the most recent conversation in this folder
kaos chat --resume 3f9a2c1d       # by id, or the short id `kaos sessions` prints
kaos sessions                     # history, the improvement curve, what each used
kaos chat --budget 2m             # a ceiling: 2m or 500k tokens, $5, "40 calls"
kaos usage                        # today, the last 7 days, by project, by model
```

`kaos chat` opens a full-screen client in the style of Claude Code and
opencode (needs the `[ui]` extra; `--plain` gives a line-by-line prompt, which
is also what you get when output is piped):

- a scrolling transcript with streamed markdown and one line per tool call
  (spinner while it runs, ✓ or ✗ when it finishes, the error shown on failure)
- permission questions inline, with the diff for an edit: `y` yes, `a` always
  allow *that command* in this project, `n` no
- `/` opens a command menu that filters as you type; `@` completes a file to attach
- type while the agent works and your message is queued for the next turn
- end a line with `\` to keep typing on the next line
- `shift+tab` cycles the permission mode (ask → auto → readonly → plan)
- `esc` stops the agent now (the model call or command in flight is abandoned,
  and the turn stays on record so `/undo` reverts what you saw); `ctrl+c` twice
  (or `/exit`) finishes the session
- `ctrl+b` toggles the session panel: memory applied to this session, files
  changed, and lessons waiting for review
- the status line shows the model answering, tokens in and out, and cost
- a budget warning (80%) or stop (100%) appears as a `budget` line
- when you finish, a review screen lists what the session proposed to
  remember; tick what future sessions should be told

### Commands

One set of slash commands (`kaos/harness/commands.py`) works in the terminal
client, at the plain prompt, in the app's composer and, over ACP, in your
editor. `/help` lists them.

| Group | Commands |
| --- | --- |
| Conversation | `/help`, `/new`, `/resume`, `/rename <name>`, `/export [file]`, `/btw <question>` (a side question that is not added to the conversation), `/compact [what to keep]`, `/context`, `/usage` (also `/cost`, `/status`), `/budget [amount\|off]`, `/exit` |
| Model | `/model [numbers or names]`, `/agents` |
| Work | `/plan [task]` then `/go`, `/mode ask\|auto\|readonly\|plan`, `/permissions [allow\|deny\|remove <rule>]`, `/undo`, `/diff`, `/verify <command>`, `/good`, `/bad`, `/goal <what must be true>`, `/init`, `/memory`, `/review [agent] [focus]`, `/commit [message]`, `/push`, `/pr [title]`, `/issue <number or URL>`, `/tasks`, `/todo` |
| Team | `/second <agent>`, `/race <a,b> <task>`, `/converge <a,b> <task>`, `/swarm [n] [agents] <task>`, `/teamwork [reviewer] <task>`, `/boost [rounds] [challenger] <task>` |
| Your team | `/team` (shared memory and who is changing what), `/share [id\|all]`, `/sync`, `/handoff [to whom]`, `/pickup` |
| Learning | `/lessons`, `/dream`, `/accept <id\|all>`, `/reject <id>`, `/learn on\|off` |
| Connectors | `/connectors`, and `/<connector>:<prompt>` |

Some of these are for the KAOS agent only (`/btw`, `/compact`); under a vendor
agent KAOS says so, because that agent manages its own context.

- **`/plan`** switches to plan mode: the agent can read, search and run
  read-only commands (`git log`, `ls`, `grep`), and nothing else. It replies
  with a plan. `/go` returns to the mode you had and builds it.
- **`/goal`** keeps the agent working until something is true, for up to eight
  rounds. When a test command is known (`/verify`), the tests decide whether the
  goal is met, not the agent's word.
- **`/compact`** has the model summarise the older turns; the system prompt and
  the latest exchange stay as they are. In native sessions Kaos first estimates
  how much room the next request needs, including tool definitions and room for
  the answer. It uses reported input counts to adjust the estimate. As the
  window fills, Kaos shortens older built-in tool results first. The original
  results stay in the conversation during this step. A rejected request can
  retry with smaller excerpts without running those tools again.
  Automatic summarization still applies when the request view reaches 70% of
  the configured window or the provider continues to reject it.
  Set `harness.adaptive_context: false` in your configuration to disable
  adaptive excerpts. Keep the model's `max_context` aligned with the inference
  server. Kaos does not resize the server or change your spending limits.
- **`/review`** reviews the uncommitted changes read-only. Name an agent
  (`/review codex`) and that agent reviews an isolated copy instead.
- **`/commit`** asks the agent to commit this conversation's work. It never
  pushes.
- **`/push`** commits what is left and pushes the branch. On the default
  branch the agent asks you first.
- **`/pr [title]`** makes a branch if you are on the default one, commits,
  pushes and opens a pull request, then gives you its URL.
- **`/issue 42`** reads the issue and its comments, says what it will do,
  and does it on a new branch. `/pr` sends it when you are happy.

### Usage and budgets

Every model call is on the record, per agent: tokens in and out, the model
that answered, and the cost when the provider reported a real one. The calls
of the sub-agents (`task`), team workers (`/swarm`, `/teamwork`, `/boost`) and
reviewers a conversation starts are counted under that conversation.

```bash
kaos usage                 # today, the last 7 days, by day, project and model
kaos usage --days 30
kaos --json usage          # the same as JSON
kaos sessions              # each conversation, with what it used
kaos ls                    # every agent, with what it used
```

`/usage` in a conversation shows the same for that conversation, the app shows
it in the conversation list. Dollars appear only where a provider reported a
cost. A model you use through a sign-in (Claude Code, Codex, Gemini) counts
against your plan, not a bill, so KAOS shows its tokens and calls and never
adds a list price to a total.

A budget is a ceiling you set. KAOS enforces it, not the model.

```bash
kaos chat --budget 2m          # tokens: 2m, 500k
kaos chat --budget '$5'        # dollars (only counts real reported costs)
kaos chat --budget "40 calls"  # model calls
```

```yaml
# kaos.yaml
harness:
  budget:
    conversation: {tokens: 2_000_000}   # each conversation, with the agents it starts
    day: {usd: 20}                      # everything on this machine's database, per day
```

In a conversation, `/budget` shows where you are, `/budget 4m` sets or raises
the ceiling, `/budget off` removes it, and `/budget day <amount|off>` does the
same for the day's ceiling in this conversation. The app has the field in
Settings ("Budget per conversation").

- **At 80%** you get one warning.
- **At 100%** the turn stops before the next model call. A tool call that was
  already asked for finishes first; nothing is cut off midway. The conversation
  stays open, and KAOS says how to go on: `/budget 4m`, or `/budget off`.
- Sub-agents and team workers draw from the conversation's budget. When it is
  reached they stop too.
- The day's ceiling counts every recorded call since local midnight, the
  background measurement runs included. Those runs (`harness.auto.credit_per_day`)
  are skipped once the day's ceiling is used.
- A resumed conversation keeps the ceiling you last set for it.
- Only you change a budget: the flag, `/budget`, the app, kaos.yaml,
  `kaos budget`. The agent has no tool for it, and neither has an MCP client.
- With no budget set, nothing changes. Benchmark arms get none.

Limits to know about. A dollar ceiling cannot stop a sign-in model, which
reports no bill: use tokens or calls there (KAOS tells you when you set one).
A vendor agent (`-a claude`, `-a codex`) does not report its tokens per call,
so its own use is not counted; a ceiling is checked between its turns and
still holds for the KAOS-agent workers it is teamed with. `kaos consensus` run
by itself has no conversation to draw from and is not limited.

### Your team: shared memory, no collisions

For several people on one repository, each with their own KAOS and their own
subscription. There is no server and no account: everything travels through
git. The design is in `docs/roadmap/teams.md`.

#### Projects

A project is the folder you open (or several folders you group), with a name.
What KAOS learns is kept per project, so a folder inside a big repository has
its own memory. The first conversation in a folder makes its project.
`kaos project` shows it; `kaos project add <folder>` groups another folder
into it; `kaos project split` makes a folder inside a bigger project its own.

#### A team, its members and its projects

A team has a **team space**: a small private repository that holds who is on
the team, which projects it works on and what its agents learned in each. Your
code is not put there.

```bash
kaos team create "Payments"     # makes the private team space on your GitHub (asks first)
cd your-project && kaos team link        # this project is now one of the team's
kaos team invite their-github-name       # gives them access and prints the line to send
kaos team members
```

The person you invited runs the line you send them, `kaos team join <link>`.
After that, opening the same project on their computer is enough: KAOS
recognises it by its code repository and folder. The app's Team panel does all
of this with buttons: create, join, add this project, invite, remove.

- Only conversations in a project of the team share, and only into that
  project. Nothing from your other projects goes anywhere.
- What you share is committed and pushed to the team space at once, by KAOS,
  with your own git sign-in. A teammate gets it when their next conversation
  starts, or with `/sync`.
- `kaos team remove <name>` takes someone off: their access on GitHub and
  their line in the member list. What is already on their computer stays there.
- No GitHub command line tool? `kaos team create "Name" --url <an empty private
  repository>` uses a repository you made, and you give people access yourself.

**Whose GitHub is used.** Every person uses their own. KAOS never reads,
stores or passes on a GitHub sign-in: on each computer it runs that person's
own `git` and `gh`, as if they had typed the command. Nothing from your
account is in the app, in the join line, or in the team space.

- **Creating a team** makes one private repository. You choose where it
  lives: your own account, or an organisation you belong to
  (`kaos team create "Payments" --owner acme`, or the choice in the app's
  guide). A company's team belongs in the company's organisation, so it does
  not depend on one person's account.
- **Inviting** gives the other person's own GitHub account access to that one
  repository, nothing else of yours. They accept GitHub's invitation and work
  with their own sign-in from then on.
- **A teammate never acts as you.** Their pushes to the team space and to the
  code are theirs, under their name.
- **The agent's GitHub tools** (`github`, `git_push`) also use the sign-in of
  whoever is running that conversation, and cannot print a token or change
  account settings.

A team can also live inside one code repository (`kaos team init`, the
`.kaos/team/` folder): memory then travels with the code and is reviewed in its
pull requests, and everyone with the repository is on the team. That is the
simpler choice for one repository with no need for invitations.

What happens by itself in a team project:

| What | How |
| --- | --- |
| What KAOS learns is shared | Automatic sharing writes a file for each new active check, lesson or fact. Private team spaces push these files automatically. Repository teams commit them in `.kaos/team/memory/` and review them in the pull request. |
| [Teammates’ checks](project-checks.md#sharing-a-regression-test-with-a-teammate) run on your edits | KAOS imports matching default-branch definitions at conversation start. Review mode requires your approval. Commit any generated tests with the code and use the same project test command. |
| Teammates' lessons reach you | imported at the start of a conversation. A file on the default branch is in use; one that exists only on someone's unmerged branch waits as pending |
| Work stays off the default branch | the first change in a conversation moves it to a branch named after you and the task (`maria/fix-login-timeout`). Pushing the default branch is denied by the team file |
| You hear about overlap before it hurts | before the agent first changes a file, it is told if a teammate's pushed branch, or a conversation of theirs that is running now, changes the same file |
| Teammates hear about your work | while a conversation changes files, KAOS publishes the branch name and the file names (nothing else) to a git ref only you write. It is withdrawn when the conversation ends. `kaos team claims off` stops it for you |

Files in `.kaos/team/memory/` are added and never edited, with unique names,
so two people sharing at the same time cannot conflict in git. A correction
is a new file naming what it replaces.

- **`/team`** (or `kaos team`): the memory, who shared what, what the team
  disagrees on, and who has what in flight.
- **`/share`** lists what is not shared yet; `/share all` or `/share <id>`
  shares it now. Text that looks like a key, token or password is refused.
- **`kaos team forget <id>`** records a team removal. In the [team sync preview](project-checks.md#when-a-team-changes-a-requirement), older branches stop applying a shared check after fetching and syncing the reviewed removal. New checks still require matching reviewed files locally. For identical checks, Kaos preserves the existing local decision until the team withdraws the last reviewed copy. Check `review_incomplete` in `harness_team` before treating a missing check as retired. [Recover an incomplete review](project-checks.md#when-git-cannot-read-the-full-review).
- **`/sync`** fetches, imports the team's memory, trial-merges your branch
  with each overlapping branch in flight (nothing is changed), and when the
  default branch has moved asks the agent to bring your branch up to date.
- **`/handoff [to whom]`** writes a note (asked for, done, checked, not done,
  open questions) into `.kaos/team/handoffs/` on the branch. **`/pickup`**
  starts from the newest note and re-checks what it relies on.
- **When two people record different values for the same fact**, the newest
  is used and both are listed under "the team disagrees" until someone
  removes one.

`.kaos/team/team.json` holds the settings: `memory.share` (`auto`, `ask`,
`off`), `protect` (branches nobody pushes to directly), `claims`, `branches`,
and an optional `verify` suggestion, which each person still confirms once.
A team file can only make permissions tighter. It cannot add an allow rule,
a hook or a verify command that runs unconfirmed.

More:

- **Evidence from everyone.** Each member's KAOS reports, at most once a day,
  how often each team entry was used and how often the work then passed.
  When two or more people's numbers speak against an entry, `/team` says so
  and suggests `kaos team forget`. Nothing is removed by itself.
- **An organisation above the team.** `kaos team org <git URL>` names a
  repository with the same `.kaos/team/memory` layout (company standards).
  Its entries are read-only for the team and win over the team's facts on the
  same subject. KAOS keeps a copy under `~/.kaos/orgs/`, refreshed with your
  git sign-in.
- **`kaos team fold`** replaces the many small files with one file of what is
  current. Run it now and then and commit it as one change.
- **The app** has a Team panel: the memory with a forget button on each entry,
  share, disagreements, evidence, work in flight, and the claims switch.
- **Vendor agents** (Claude Code, Codex over ACP): when one changes a file,
  the conversation is moved off the default branch and you see the overlap
  notice at once. The agent gets it with your next message, because KAOS
  cannot add to that agent's own tool results.
- **Over MCP** (`kaos serve`): `harness_team` and `harness_team_in_flight`
  let any MCP client read the team's memory and ask who is changing a file.
- **`/issue 42`** also assigns the issue to you when nobody has it.

### Teams: swarm, teamwork, boost

Built on the consensus builder's isolated copies and blind reviewer
(`kaos/harness/team.py`). Tests decide first; an agent's opinion second.

- **`/swarm 3 <task>`**: a lead splits the task into independent units that
  touch different files. One worker per unit builds in its own copy of the
  project, at the same time. The changes are landed one by one (one that does
  not apply cleanly is kept out and named), your test command checks the result,
  and one repair round runs if it fails. A task that does not split is done as
  one unit. Give agents to mix them: `/swarm 4 claude,codex <task>`.
- **`/teamwork <task>`**: a lead writes up to six milestones. Each one is built
  in the conversation, reviewed by a second agent in an isolated copy, revised
  once, and must pass the tests before the next starts.
- **`/boost 3 <task>`**: one attempt, then up to three rounds in which a
  challenger tries to break it and the author fixes what is real.

Workers and reviewers get no connectors and no hooks. Every run is a row in
`consensus_runs`, and one `/undo`-style snapshot is taken before changes land.

### What the KAOS agent can do

| Tool | What it does |
| --- | --- |
| `read_file`, `glob`, `grep` | read and search the project |
| `write_file`, `edit_file` | change files (a diff is shown before you approve). When a language server is installed, the result lists the errors it found in that file (see below) |
| `diagnostics` | ask the language server again for one file's errors and warnings. Only there when a language server was found |
| `bash` | a sandboxed shell command; `background: true` starts a server or watcher and returns at once, `bash_output` reads what it printed, `bash_stop` ends it. Background commands end with the conversation |
| `git_status`, `git_diff`, `git_commit`, `git_branch` | everyday git in the sandbox; never `--no-verify` |
| `git_push`, `git_pull`, `git_fetch`, `git_remote` | the remote, with your own git sign-in (see below) |
| `github` | GitHub through your `gh` sign-in: pull requests (create, view, diff, checks, comment, review, merge), issues, Actions runs and workflows, repo view and fork, releases, search |
| `web_fetch` | read a public web page as text. Local and private addresses are refused; you approve each site once |
| `web_search` | search the web, no key needed. You approve it once per project. `harness.web_search: false` in `kaos.yaml` (or `KAOS_WEB_SEARCH=0`) switches it off. It reads a public search page and presents itself as a browser, because that page answers nothing else |
| `todo_write`, `todo_read` | the agent's task list, shown in the client (`/todo`) |
| `task` | hands a research question to a sub-agent with a fresh context. The sub-agent can look, not change; only its answer comes back. Several asked for in one step run at the same time |
| `mcp__<connector>__<tool>` | your connectors |

#### Git and GitHub

Shell commands run in a sandbox that cannot read your SSH keys or GitHub
token and cannot change git's config. Pushing and GitHub therefore have their
own tools. Each one runs `git` or `gh` directly, with your sign-in, after you
approve it:

- You are asked before every push, pull request, comment or merge, with the
  exact branch or `gh` command. "Always" saves a rule for that one action
  (`git:push*`, `github:pr create`). Reading (a pull request, its checks, an
  issue) does not ask.
- `/permissions deny git:push main` protects a branch. A deny rule holds in
  every mode, `auto` included.
- KAOS never reads the sign-in. If `gh` is missing or signed out the agent
  tells you the one command to run (`gh auth login`).
- Not available: anything that prints a credential (`gh auth`), changes the
  account (`gh secret`, `gh ssh-key`), deletes a repository, posts a local
  file (`--body-file`) or opens a browser.
- Because these run outside the sandbox, a `pre-push` hook of the repository
  runs there too, as it does when you push yourself. The agent's file tools
  cannot write `.git/hooks` or `.git/config`.
- Only a conversation you are in has these tools. Team workers, sub-agents,
  background runs and benchmark arms do not.

#### Errors right after an edit

When the KAOS agent changes a file, it is told at once what a language server
says about it: syntax errors, type errors, names that do not exist. It then
fixes them in the same turn instead of finding out from a failed test run.

```
edited app/models.py (1 replacement(s))

[language server (pyright): 1 error, 1 warning in app/models.py]
app/models.py:41:16 error "nmae" is not a known attribute of "User" [Pyright reportAttributeAccessIssue]
app/models.py:3:8 warning Import "os" is not accessed [Pyright reportUnusedImport]
```

- **Nothing to set up.** KAOS uses a server that is already on your PATH and
  never installs one. `kaos doctor` shows which were found.

  | Files | Server, first one found |
  | --- | --- |
  | `.py`, `.pyi` | `basedpyright-langserver`, `pyright-langserver`, `ruff server`, `pylsp` |
  | `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.mts`, `.cts` | `typescript-language-server` |
  | `.go` | `gopls` |
  | `.rs` | `rust-analyzer` |

- **It starts on the first edit** of a matching file, once per conversation,
  and ends with the conversation. You see one line when it does
  (`diagnostics: pyright`).
- **It never holds up an edit.** The agent waits at most 2.5 seconds for the
  answer (`harness.lsp: {wait: 4}` in `kaos.yaml`, or `KAOS_LSP_WAIT=4`). A
  server that crashes, hangs or is slow three times in a row is switched off
  for the rest of the conversation. The edit itself always succeeds.
- **It stays quiet when the file is clean.** Errors come first, then warnings,
  ten lines at most. Hints are left out.
- **It runs in the sandbox.** A language server loads the project's
  configuration and plugins, so it is started the way a shell command is:
  writes confined to the project, your credentials unreadable. On a machine
  with no sandbox it runs unconfined, like the agent's shell commands there.
- **Off switch:** `harness.lsp: false` in `kaos.yaml`, or `KAOS_LSP=0`.
- Only the KAOS agent in a conversation gets this. Sub-agents (they cannot
  edit) and benchmark arms do not; vendor agents over ACP bring their own.

The KAOS agent reads `AGENTS.md` and `CLAUDE.md` at the project root, and your
own `~/.kaos/AGENTS.md`, up to 24,000 characters in total. `/init` writes an
`AGENTS.md` for a project that has none. `@path` in a prompt attaches that file.

### Replies as they are written

The KAOS agent's text appears while the model writes it, in the terminal, the
full-screen client, the app and an editor over ACP. Nothing needs setting up.

| Model | Streams |
| --- | --- |
| a Claude sign-in (`claude_code`) | yes: the CLI's partial messages; only the `text` of the schema-checked reply is shown, never the tool-call JSON |
| the Anthropic API, an OpenAI-compatible API, a local server (vLLM, ollama, llama.cpp) | yes: server-sent events over httpx |
| Codex CLI, Gemini CLI, the Agent SDK provider, a plugin provider without `on_delta` | no: the reply arrives in one piece, as before |

- What is streamed is for reading only. The transcript, the journal, compaction
  and the usage totals take the finished reply, exactly as before.
- If a model fails after it wrote part of a reply and the next model in your
  order takes over, the partial text is withdrawn first (a `text_discard`
  event): the app and the full-screen client remove it, the terminal and an
  editor print a one-line note. The same happens if the finished reply is not
  what was streamed.
- Stopping a turn works while text is streaming.
- Summaries (`/compact`), `/btw`, sub-agents and benchmark arms do not stream.
- To get replies in one piece again: `harness.stream: false` in `kaos.yaml`, or
  `KAOS_STREAM=0`.

For a provider of your own, accept `on_delta` in `chat(...)` and call it with
each piece of text; `on_delta(None)` withdraws what you sent. `GEPARouter.route`
takes the same `on_delta`.

### Permissions

In `ask` mode the agent asks before a change, a command, a web fetch or a
connector's tool. Answering **always** saves a rule for that command in that
project, not for every command:

```
bash:git status*      the command, matched on its text
bash:pytest*
edit:*                file edits in this project
connector:linear      every tool of one connector
git:push*             pushing any branch (deny git:push main protects one)
github:pr create      one GitHub action
fetch:docs.python.org one web site
```

`/permissions` lists the rules; `/permissions allow bash:npm test*`,
`/permissions deny bash:git push*` and `/permissions remove <rule>` change them.
A `deny` rule wins in every mode except `auto`. A command made of several parts
(`a && b`, `a | b`) runs without a question only when every part is covered,
and a line with a substitution or a redirect to a file is matched exactly, never
by a pattern. Rules live in `~/.kaos/permissions.json` (owner-only) and are
written only when you answer or use the command; an agent cannot write them.

### Hooks: your own commands

`~/.kaos/hooks.json`, or `harness.hooks` in `kaos.yaml`:

```json
{"pre_tool":  [{"match": "bash", "command": "./scripts/guard.sh"}],
 "post_tool": [{"match": "edit_file|write_file", "command": "ruff check --quiet ."}],
 "turn_end":  [{"command": "afplay /System/Library/Sounds/Glass.aiff"}]}
```

A `pre_tool` hook that exits with code 2 blocks the call, and what it printed is
given to the agent as the reason. What a `post_tool` hook prints is added to the
tool's result, so the agent sees a linter's complaint right after its edit. A
`turn_end` hook's output is shown to you. Each gets a JSON object on stdin.
`pre_tool` and `post_tool` apply to the KAOS agent (vendor agents have their
own hooks); `turn_end` applies to every agent. Hooks are read only from those
two places, never from a project's files.

What every session gets, whatever the agent:

- **A real workspace.** One directory is the single source of truth, so the
  agent can run what it writes. Paths that escape it are refused.
- **A sandboxed shell** for KAOS-run commands (verification, the native
  loop's `bash`): writes are confined to the workspace and temp directories
  via `sandbox-exec` on macOS or `bwrap` on Linux. Inside it, the repository's
  `.git/hooks` and `.git/config` cannot be written and `~/.ssh`, `~/.aws`,
  `~/.gnupg`, `~/.config/gh`, `~/.netrc` and KAOS's saved connector sign-ins
  cannot be read. Commit, branch, status and diff work; `git config`,
  `git remote add` and `git push -u` are yours to run. Where neither works the
  mode is reported as `none`; it never claims a sandbox it does not have.
  `--sandbox-agent` wraps the whole vendor agent process in the same profile.
  Windows has no such mechanism: see [Windows](#windows).
- **Undo.** A shadow git repository outside your project snapshots the tree
  before every turn. Your own `.git` is never touched.
- **A journal.** Every prompt, reply, tool call, permission decision,
  command and verification lands in one SQLite file
  (`~/.kaos/kaos.db` by default, or `KAOS_DB`).
- **An outcome.** `--verify` / `/verify` runs your tests with `pipefail`;
  the exit code is recorded as pass or fail.

## Learning you can see

### Project checks

[![A JavaScript test catches a faulty subscription filter](images/digest.gif)](project-checks.md)

A correction can generate a regression test for the project’s own runner, an exact text check or a Python syntax check. A regression test must fail twice on the original behavior and pass twice on the edit. KAOS runs the check on later edits and can request one repair. Checks stay out of the memory preface. They use the selected learning mode. A conversation that learns or triggers a check skips the written reflection below.

[Supported phrases, scope, examples and limitations](project-checks.md) · [Implementation](../kaos/harness/checks.py)

### Neuroplasticity and MemRSI for checks

KAOS evaluates a deterministic check on the repair it triggered. The control is the original edit. The treatment is the agent’s repair. The verifier runs independently of the agent on both snapshots. The bank records an `EVALUATE` operation with the session, snapshot IDs, command fingerprint, any excluded test file and both outcomes. The operations replay in order, including a later decision to restore the check.

The rank is (improvements minus regressions) divided by (measured sessions + 2). This reduces the effect of a single result. Every matching active check still runs. At the end of a session the same cycle that reviews written lessons checks for three consecutive measured regressions. This lets KAOS retire a once-useful rule after requirements change. A quiet check keeps its rank.

[Measurement, eligibility and user controls](project-checks.md#how-kaos-evaluates-checks) · [Evaluation code](../kaos/harness/check_credit.py)

### Written lessons and facts

Learning runs by itself (`kaos/harness/autopilot.py`). When a session ends:

1. **It is scored.** If it changed files and nobody ran the tests, KAOS runs
   the project's known test command (`harness.verify` in `kaos.yaml`, or the
   last one a person ran here).
2. **The agent reflects.** It is shown a diagnostic report of its own run and
   asked for at most three durable lessons plus any repository facts worth
   keeping. They go into use from the next session.
3. **Keep or revert.** The dream cycle runs; failures seen in two or more
   sessions become entries; lessons the evidence argues against are retired.
   Two things count as evidence, and neither is hasty:
   - **measured to hurt**: negative credit after three with-and-without
     replays. One pair on pass or fail is mostly noise.
   - **a poor pass record**, but only when the conversations that were handed
     the lesson pass clearly less often (25 points) than this project's other
     conversations, of which there must be at least six. A lesson is handed to
     every conversation that matches it, so a run of failures about something
     else says nothing about the lesson.
4. **In the background**, when replay budget remains, a lesson can be replayed on its own task with
   and without it, inside the sandbox, and the difference recorded; a lesson
   is measured again until it has three runs. Both runs are handed the memory
   the task would really get, except everything else the replayed conversation
   itself taught: that would hand them the account of the fix. Each run's tool
   calls, tokens and model are recorded with the outcome. This uses your agent
   subscription; set `harness.auto.credit_per_day: 0` to switch it off. It
   never runs on a machine without a working sandbox.

A lesson that was rejected or deleted is not learned again under the same
words (case and punctuation ignored); you can reinstate the entry itself.

**The order is the reverse of the paper's.** MemRSI keeps a revision only
after it was shown to help. In `auto` mode KAOS puts a new lesson into use at
once and tests it afterwards; `review` mode holds it until you accept it.
Whether lessons improve results at all has not been measured here.

Every step is a logged operation with a reason, shown in the app's Learning
tab and in `kaos lessons`, and any of it can be overruled.

### How work is scored

Everything in the loop rests on one signal: did the project's tests pass after
a conversation changed files. KAOS needs the test command for that. You are
never asked for it. It comes from, in order:

1. `harness.verify` in `kaos.yaml`, else
2. the command you set for the project (`/verify <command>`, or "run tests" in
   the app), else
3. what KAOS read from the project itself.

For the third, KAOS looks once, when the first conversation in a project
starts, at the project's **last commit** (`make test`, `npm test`,
`uv run python -m pytest -q`, `cargo test`, `go test ./...`, or the command a
team file names). It says what it will use in one line and keeps that answer
in `~/.kaos/projects.json`. It reads the last commit and not the folder,
because the folder is what an agent may have just edited; and once settled it
does not look again, so an agent cannot change how its own work is judged.

A project with no tests is told so once. KAOS still learns there; it just
cannot score what it learned. `/verify <command>` sets a check at any time.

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

The first message selects written context once. Preview the project notes for a task with
`kaos lessons preview "Fix login retries"` or pass `preview_task` to the MCP
tool `harness_lessons`. The preview reports the selected entries and character
count. It does not record a use, run checks or call a model.

- The experimental selector requires a matching word or local alias for
  session-derived notes, even in a small project. An unrelated chat can receive
  no notes. A paraphrase can miss useful information. Search the full memory
  bank with `kaos lessons ls` when investigating a missing note.
- Project-wide lessons and facts stored without a source session remain eligible.
  Negative average credit after three or more paired measurements keeps an
  entry out of ordinary recall. Credit replays can still force the target.
- Kaos ranks eligible notes and fits up to six lessons, twelve facts and four
  related observations in 6,000 characters. It drops whole entries before
  attributing an outcome. Only delivered lessons and facts receive usage credit.
- Deterministic checks run separately against edits. They do not consume
  written memory slots. See [how we evaluate learning](roadmap/durable-checks.md).

### What a conversation is told about the project

With your first message the agent also gets a few plain facts
(`<kaos_project>`), and no method:

- **what done means**: the project's check command, when one is known
  (`harness.verify`, the one you confirmed, or the last one you ran);
- **the real limits**: how many tool steps one turn can take, and what is
  left of a budget you set, described as a ceiling and not a target.

Only conversations you are in get this block. Benchmark arms, background
replays, reviewers and workers are handed what they were handed before.

The limits are engineering choices. Matching uses words and local aliases.
The [offline recall audit](../benchmarks/recall/README.md) measures which notes
are included. Whether the change improves coding outcomes remains open (gate H6). Benchmark arms (`skills=False`) still get the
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
turn after each conversation. Each written lesson replay is two full agent runs (the task with
the lesson and without it), so `genius` can add sixteen agent runs a day.
Written lesson replays run in `auto` mode inside a sandbox. Checks use the
same replay allowance in both `auto` and `review` modes. A check comparison
runs project tests up to four times and makes no additional model calls. The levels and their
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
| Keep a revision only if a fixed evaluation improves | `review` mode holds a lesson until accepted; `auto` mode applies it first and tests it afterwards (three leave-one-out replays); hash-locked probes for mechanisms |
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
   If either run reports an empty or fully skipped suite, Kaos excludes the pair.
   In JSON, `trials` counts completed pairs, `skipped` counts excluded pairs and
   `delta` is null when none completed. The cost still includes every attempt.
   After an inconclusive evaluation, automatic replay defers that lesson for
   24 hours. In MCP, `harness_lessons` reports average `credit` and the number
   of completed evaluations in `credit_n`. A zero average means no net change.
   A null value means there is no measurement yet.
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
session is journaled and learns like any other. The editor also gets:

- the slash commands above, advertised as available commands (type `/usage`,
  `/plan`, `/swarm …` in the editor's prompt);
- the permission modes (ask, auto, read only, plan) as session modes;
- the KAOS agent's task list as the editor's plan view;
- `session/load`, to reopen a conversation KAOS has on record.

Reflection runs when the editor closes the connection, so an editor that kills
the process immediately will skip it. This path is covered by loopback tests
and has not yet been exercised from a real editor. MCP servers an editor passes
in `session/new` are not used yet; add them with `kaos connectors`.

## Benchmarks

`kaos.harness.harbor_agent:KaosAgent` runs the KAOS loop as a
[Harbor](https://www.tbench.ai/run) agent with its tools executing inside the
task container.

### Timing and local model experiments

On [three Terminal-Bench 2 development tasks](../benchmarks/terminal_bench/dev/speed-2026-12-12.md), KAOS with Sonnet 5.5 took 32.65 and 33.16 seconds. Claude Code took 99.55 seconds. All three runs passed all 13 tests. The difference was largest on a million-row transformation. Claude Code ran the program on the full file. KAOS tested a sample. Independent grading used the full file and ran outside the timer.

These experimental Harbor options require memory off and no MCP servers, review or completion check. They execute only in the task container. The default agent keeps its normal tool interface.

| Harbor argument | Behavior |
| --- | --- |
| `--ak profile=shell` | Accept one complete fenced shell block. A final marker ends the turn only if the command exits successfully. |
| `--ak profile=sampled` | Supply bounded samples of named data and allow completion after a previous successful command. This is the profile timed above. |
| `--ak profile=script` | Use Python blocks to perform the task. The model still has to write the output and check it. |
| `--ak profile=direct` | If a single new source path is identifiable, save the fenced source directly. Otherwise execute a Python generator. A file passing syntax checks can still fail the task. |

The three profiles that sample data use an in-container Python 3 process. They consider up to eight named paths under the current working directory. For each directory they inspect at most two entries from a bounded listing. They skip symlinks and hidden files and send at most 320 bytes per supported data file and 4,096 characters overall to the configured model. Use them only on benchmark data you intend to send to that model.

### Earlier development comparisons

No Terminal-Bench score is claimed. The probe registered in
[`benchmarks/terminal_bench/`](../benchmarks/terminal_bench/README.md) was
**retired unrun on 2026-12-10**: running the code showed it would not have
measured its claim (the page says why). A new probe gets a new lock.

The agent is developed on the development set only, under the rules in
[`benchmarks/terminal_bench/dev/`](../benchmarks/terminal_bench/dev/README.md):
evolve and held-out tasks kept apart, every change recorded with what it was
predicted to fix and what it fixed, and each comparison registered before it
runs. By default a trial ends when its model ends its turn. Two independent
switches can send it back to work: `completion_check` (the model verifies
every requirement by running something) and `review` (a second reader with a
fresh context reads the task and the record). Both are off by default. The
registered comparison of the four combinations
([results](../benchmarks/terminal_bench/dev/ablation-2026-12-10.results.json):
96 trials on 12 development tasks, Sonnet) found 28 of 48 trials passing with
the check against 29 without, and 29 of 48 with the reviewer against 28
without, at 67% and 30% more list-price cost. That run can see a large effect
and not a small one, it used one model, and half its tasks were chosen because
they had failed before. Turn a switch on with `--ak completion_check=true` or
`--ak review=true`.

`--ak profile=free` hands the model a description of its runtime in place of
rules, the shell as its only tool, calls that wait as long as it asks, and a
line of figures (context, tokens, time) after every result. It follows
Freehand (arXiv 2612.02442), which reports lower cost and higher scores from
such a harness with the strongest models and the reverse with smaller ones. It
is off by default. The comparison registered in
[`profiles-2026-12-10.json`](../benchmarks/terminal_bench/dev/profiles-2026-12-10.json)
([results](../benchmarks/terminal_bench/dev/profiles-2026-12-10.results.json):
96 trials on 12 development tasks, Sonnet 5.5 and Opus 5.5) found:

| | Sonnet 5.5 | Opus 5.5 |
|---|---|---|
| Trials passed, free against current | 15 against 16, of 24 | 20 against 19, of 22 pairs (22 against 19 of all 24) |
| List cost, free as a share of current | 77% | 57% |
| Pairs where free was the cheaper trial | 20 of 24 | 15 of 22 |
| Tokens per solved task, free as a share of current | 65% | 51% |
| Registered verdict on cost | cheaper | undecided (16 pairs were needed) |

The default did not change: the rule asked for a lower total and for most pairs
to be cheaper, and on Opus the total rests on a few long runs (the median pair
cost 81% as much). The run cannot show a difference in passes smaller than
about 4 trials of 24, it does not say which of the profile's four parts does
the work, and its tasks were chosen, not drawn from the whole benchmark. It is
not a Terminal-Bench score.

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

## Windows

The [Windows regression run](https://github.com/canivel/kaos/actions/runs/48994467295) exercised the Python and JavaScript checks on a native Windows runner. The test suite also verifies host file isolation, blocked loopback access and timeouts. Those tests cover command execution, not the native desktop window.

- **Automatic regression checks** use a [disposable AppContainer](project-checks.md#windows-regression-checks) for each clean copy. The runner must be accessible to the container. If it cannot launch, the check cannot be validated.
- **The shell is PowerShell.** `pwsh` (PowerShell 7) when it is installed, else
  `powershell.exe` (Windows PowerShell 5.1), started with `-NoProfile
  -NonInteractive -Command`. The `bash` tool keeps its name and its description
  tells the model which shell it has. Prefer Git Bash? Set it once:

  ```yaml
  harness:
    shell: bash        # or: set KAOS_SHELL=bash
  ```

  It is used when Git for Windows' `bash.exe` is found; WSL's `bash.exe` is
  never taken for it. Otherwise KAOS stays on PowerShell.
- **Ordinary shell commands are unsandboxed.** Windows has no `sandbox-exec` or `bwrap`, so the
  mode is `none` and `kaos up`, the app and the terminal client say so. A
  shell command can write anywhere your account can and can read your SSH
  keys. What still holds: the file tools only touch paths inside the
  workspace, refuse `.git/hooks` and `.git/config` (and names Windows reads as
  those, such as `config::$DATA` or `config.`), and the permission modes and
  rules apply as everywhere else. `strict` sandboxing refuses to start.
- **Background credit is disabled.** Background credit (replaying a task with and
  without a lesson) only runs inside a working sandbox, so on Windows it is
  off. Measure a lesson yourself with `kaos lessons credit`.
- **Plan mode and "always" rules are stricter under PowerShell.** Only a short
  list of cmdlets and aliases counts as read-only (`Get-ChildItem`,
  `Get-Content`, `Select-String`, `git status` …). A line with `( )`, `{ }`,
  `$`, `&` or a backtick is never read-only and an "always" answer saves that
  exact line, because PowerShell runs code in those places.
- **Stopping a command** ends its whole process tree with `taskkill /T /F`
  (timeouts, Esc, background commands, closing an agent). There is no polite
  stop first. A child whose parent already exited can be missed: `taskkill`
  finds a tree through its parents.
- **Owner-only files.** `permissions.json` and saved connector sign-ins are
  not given a mode (`chmod` means nothing on Windows). They are as private as
  the user profile that holds `KAOS_HOME` (`%USERPROFILE%\.kaos`); if you move
  `KAOS_HOME`, put it somewhere only you can read.
- **Programs.** `claude`, `codex`, `gemini`, `npx` and `gh` are found by their
  full path (`.cmd` and `.exe`). KAOS never starts a shell to run them. A
  `.cmd` program is run by `cmd.exe`, so KAOS refuses to pass it an argument
  that `cmd.exe` would read as syntax (`"`, `%`, `&`, `|`, `<`, `>`, `^`, `!`).
- **Your hooks** (`hooks.json`) run through `cmd.exe`, as any `shell=True`
  command does on Windows. Call `pwsh -File hook.ps1` from one if you want
  PowerShell.

## What is not built yet

- a Terminal-Bench score, and a probe that would justify claiming learning helps
  (the first one was retired unrun; see Benchmarks)
- whether project checks improve results across a representative set of coding tasks
- a probe for consensus against the best single agent at equal usage
- a probe for whether showing library skills to a session helps
- signed installers: the .dmg and the Linux executable are built and checked on
  arm64; the Windows Setup and the Intel macOS .dmg are built only by the
  packaging workflow, which has not run yet; nothing is code-signed
- streaming for a Codex, Gemini or Agent SDK model used by the KAOS agent (their
  replies still arrive in one piece; see "Replies as they are written")
- Windows is written and unit-tested but has not been run on a real machine
  (see [Windows](#windows))
- more than four sub-agents at a time (`task` calls asked for in one step run together, four at most)
- editor diagnostics (LSP) fed back to the agent
- MCP servers passed by an editor over ACP
- desktop (computer) control
- routing new tasks by consensus win rates (the rates are recorded, not yet used)
- Windows sandboxing (commands there run unsandboxed and say so)
