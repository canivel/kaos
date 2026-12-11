# Teams: shared memory and shared work without conflicts

Status (2026-12-09): **all four phases are built** (team file, shared memory,
branch per conversation, overlap notices, `/sync`, claims, handoffs, shared
evidence, organisation layer, folding, MCP tools, the app's Team panel).
What remains is under "Not done yet". How to use it: `docs/harness.md`,
"Your team".

Later the same day the model changed (see `docs/harness.md`, "Projects" and "A
team, its members and its projects"): a project is the folder a person opens,
and a team is a private repository of its own (a team space) with members,
invitations and one or more projects. The in-repository layout described below
still works and is the simpler option for a single repository.

Decisions taken (2026-12-09): git in the repository is the only transport;
sharing is automatic; live claims are on; a branch per conversation is on.

## What this is for

Several people work on one repository. Each has their own machine, their own
KAOS and their own subscription. Today each KAOS learns alone: a lesson one
person's agent learned on Monday is unknown to a colleague's agent on Tuesday,
and two agents can spend an afternoon changing the same file.

The goal is three things, in this order:

1. **One memory.** What any member's agent learns about the project reaches
   everyone's agent.
2. **No collisions.** Before an agent changes a file, it knows whether someone
   else is already changing it, and work lands through branches and pull
   requests, never through two people writing the same branch.
3. **One configuration.** The project's rules (how to verify, which branch is
   protected, which connectors it uses) are set once for the team.

## What we learned from the references

- **Claude Code request #38536** asks for a team memory pool, a one-action
  "promote this to the team", an audit trail (who, what, when) and privacy
  (the engineer chooses what is shared). The comments add three points this
  plan adopts:
  - keep durable memory apart from live coordination state;
  - give shared items `observed_at`, `status`, `supersedes` and
    `needs_verification`, so nobody inherits a stale finding as current truth;
  - provenance and audit belong in the first version, not a later one.
- **The data-team article** (read only through a search summary; the page
  itself refused the fetch) reports that one flat shared profile failed because
  the model could not settle contradictions between members, and that layers
  worked: company standards, then team, then the person, with a rule for which
  layer wins.
- The workarounds people built (handoff bundles in git, a `memory.md` in the
  repository) all use **git as the transport**. That fits KAOS: local-first,
  no server, and the team already has GitHub.

## Design in one paragraph

Team memory lives **in the repository**, under `.kaos/team/`, as small files
that are only ever added, never edited. It travels with `git pull` and is
reviewed in pull requests like code. Each KAOS imports those files into its
local bank, where the existing selection and rendering code handles them. Live
"who is working on what" travels separately, on git refs each member alone
writes to. No server, no account, no new credential.

## 1. Team memory

### Where it lives

```
.kaos/team/
  team.json                    project id, name, policies (section 3)
  memory/2026-12/<op-id>.json  one bank operation per file
  handoffs/<id>.md             handoff notes (section 2)
```

One file is one operation on the bank, the same ADD / UPDATE / STATUS
operations `kaos/harness/bank.py` already validates and logs:

```json
{"op_id": "01JF…", "operation": "ADD", "layer": "record", "kind": "lesson",
 "text": "Run `make codegen` before the tests; they import generated files.",
 "author": "maria", "observed_at": "2026-12-09T14:02:11Z",
 "evidence": {"outcome": "pass", "credit": 0.4, "uses": 6, "wins": 5},
 "supersedes": null, "needs_verification": false, "area": "build"}
```

### Why this cannot conflict

- A file name is a unique id, so two people never write the same file.
  Git merges additions of different files without a conflict, on any branch,
  on GitHub's merge button too.
- Nothing is edited. A correction is a new file that names what it
  `supersedes`. A removal is a new STATUS file.
- The bank is rebuilt by replaying operations in id order (ids sort by time).
  The bank's executor is deterministic, so every member computes the same
  memory from the same files.
- When two people record different values for the same fact, both are kept.
  The later one is current, the earlier one is marked superseded, and the
  pair is listed under "the team disagrees" for a person to settle. This is
  the contradiction case the flat shared profile could not handle.

### Layers and which one wins

| Layer | Where | Who writes | Wins over |
| --- | --- | --- | --- |
| Organisation (optional) | a repository named in `team.json` | its maintainers | nothing below can override a rule marked `required` |
| Team | `.kaos/team/` in the project | any member, through a pull request | personal, when both speak to the same subject |
| Personal | `~/.kaos/kaos.db`, as today | you and your agent | only your own conversations |

"What I observe now" still wins over all memory; the memory block already says
so and that does not change.

### How something becomes team memory

- **Automatic proposal.** When a personal lesson has earned its place (the
  conversation passed its check, or measured credit is positive), KAOS offers
  it: "Share with the team? `y`". One key. `/share <lesson>` does the same on
  request.
- **A secret check first.** Text that looks like a key, token or password is
  refused.
- **Sharing writes one file** and stages it. It reaches other people when the
  branch is merged, so the pull request review is the team's approval. No
  second approval system.
- **What a teammate's KAOS trusts.** Files on the default branch are active.
  Files that exist only on someone's unmerged branch are pending on your
  machine, the same `pending` state lessons have today.

### What stays out of team memory

- Model order, subscriptions, permission allow rules, hooks, and personal
  lessons not shared. These stay per person.
- Anything that could change the evaluator: a verify command, a permission
  rule or a hook can never arrive through a memory file. Team memory is text
  that enters the existing `<kaos_memory>` block, which already tells the model
  it is background and not instructions.

### Evidence across the team

First version: use and win counts stay on each machine; a shared entry carries
the evidence its author had when sharing. Later: each member periodically adds
one small evidence file, and an entry that loses for several members is
proposed for retirement. Only a person (or `autopilot.cycle` in `auto` mode,
as today) retires anything.

### Removing something

`kaos team forget <id>` adds a STATUS file, which every member's bank applies
on the next pull. If the text itself must disappear (a leaked secret), the
file is deleted and the history rewritten, which is ordinary git work the
command explains but does not do for you.

## 2. Working at the same time without collisions

Live state is separate from memory: it is short-lived and wrong an hour later.

### Step 1: branches by default (no new infrastructure)

In a team project a conversation that changes files works on its own branch,
`<member>/<short-task>`, created on the first edit. The default branch gets a
`git:push <default>` deny rule from the team configuration. Work lands by
`/pr`. Two people therefore never write the same branch, and a conflict can
only appear at merge time, where it is visible.

### Step 2: know before you edit

Before the agent's first change to a file in a conversation, KAOS checks the
file against what the team has in flight:

- branches pushed to the remote (`git diff --name-only` against the default
  branch, after a fetch at the start of the conversation);
- open pull requests (`gh pr list --json files`), when `gh` is signed in.

If someone else's branch touches the same file, the agent and you are told
once: "Maria's branch `maria/limits` (pull request #12, updated 20 minutes
ago) also changes `kaos/router/gepa.py`." It is a notice, not a lock. The
agent is told to read their change first and keep its own change small there.

`/team` shows the same picture on request: who has what in flight, by file.

### Step 3: see the conflict before the pull request

`/sync` fetches, replays the branch on the current default branch, and runs a
trial merge against each in-flight branch that overlaps (`git merge-tree`,
which changes nothing). A real textual conflict is reported with both sides.
The agent can then resolve it with the project's verify command as the judge.
The same check runs before `/pr`.

### Step 4: live claims for work that is not pushed yet

Pushed branches miss what someone started ten minutes ago. For that, each
member's KAOS publishes a small claim: member, branch, a one-line task, the
files touched so far, started-at, a heartbeat. It is pushed to a ref only that
member writes, `refs/kaos/claims/<member>`, so pushes cannot collide. Others
fetch `refs/kaos/claims/*` at the start of a conversation and every few
minutes. A claim with no heartbeat for an hour is ignored.

This is opt-in per team, because it shows task summaries to everyone who can
read the repository.

### Handoffs

`/handoff [to whom]` writes a note: what was asked, what is done, what was
checked and how, what remains, open questions, the branch, and
`observed_at`. It goes in the pull request description when one exists, else
in `.kaos/team/handoffs/` on the branch. `/pickup` (or `kaos chat --pickup`)
starts a conversation from the newest handoff on the branch. Findings in a
handoff are marked "as of" their time, and the agent is told to re-check
anything it depends on.

### Tasks

No task board is built. GitHub issues are the board: `/issue 42` assigns the
issue to you and comments that work started, which is the claim other people
and their agents see.

## 3. Team configuration

`.kaos/team/team.json`, committed, reviewed like code:

```json
{"project_id": "01JF…", "name": "payments",
 "memory": {"share": "ask"},
 "protect": ["main"],
 "verify": "make test",
 "claims": false,
 "organisation": null}
```

- **`verify`** is a suggestion. Each person confirms it once on their machine
  before auto-verify uses it. This keeps the existing rule: a verify command
  comes from a person, never from a file an agent could have changed.
- **`protect`** becomes deny rules. A team file can only make permissions
  tighter. It can never add an allow rule, because a pull request could then
  grant itself permission.
- **Connectors** stay as they are: the project's `.mcp.json`, approved per
  person.
- **Hooks** stay out, as today: never from a project's files.
- **Identity** is the git author name, plus an id derived from it. No account.
- **`project_id`** replaces the absolute path as the bank scope for team
  entries, so the same project in different folders is one project.

## 4. What it looks like for a person

- **Starting a team:** `kaos team init`. It writes `.kaos/team/`, protects the
  default branch, and says "commit this and your team has it".
- **Joining:** nothing. `kaos chat` in a repository that has `.kaos/team/`
  says "This project has a team memory: 14 lessons from 3 people" and uses it.
- **Daily:** `/share`, `/team`, `/sync`, `/handoff`, `/pickup`, next to `/pr`
  and `/issue`, which exist now. The app gets a Team panel with the same
  things.
- **People on Claude Code or Codex without `kaos chat`:** the KAOS MCP server
  gets read tools for team memory and a propose tool that stores `pending`,
  in line with the current rule for `harness_*` tools.

## 5. Build order

| Phase | What | Depends on |
| --- | --- | --- |
| 1 | `team.json`, `kaos team init`, memory files, import into the bank, `/share`, secret check, disagreement list | nothing |
| 2 | branch per conversation, in-flight notice before edits, `/team`, `/sync` with trial merges | the GitHub tools (done) |
| 3 | handoffs and `/pickup`; claims refs (opt-in) | phase 2 |
| 4 | shared evidence, retirement proposals, organisation layer, compaction of old files, MCP tools | phase 1 in use |

**Probe.** Phases 1 to 3 are plumbing. The claim "team memory makes a
teammate's agent better" is a mechanism claim and needs its own hash-locked
probe before any number is stated: the same held-out tasks with and without a
second member's lessons, with a kill gate for "no better than personal memory
alone".

## 6. Risks

| Risk | Answer |
| --- | --- |
| A shared lesson is wrong and now misleads everyone | provenance on every entry; `needs_verification`; local leave-one-out credit still measures it; `forget` reaches everyone on the next pull |
| A pull request plants instructions in memory | entries are active only once merged to the default branch after review; they render as background text; they cannot carry a command, rule or hook |
| A secret is shared | secret check before the file is written; removal procedure documented |
| Thousands of small files | sharded by month; phase 4 folds old months into one snapshot file in a single commit |
| Claims leak what people are working on | off by default; same audience as the repository |
| Stale handoff taken as truth | `observed_at` shown; the agent is told to re-check |

## Not done yet

- The binding run of the team-memory probe (`benchmarks/team_memory/`). It is
  pre-registered and its self-test passes; no claim that team memory improves
  results is made until it has run.
- A check against GitHub itself: everything was tested against local
  repositories.
- A vendor agent is told about overlap with the next message, not inside the
  edit that triggered it.

## How the built version differs from the plan above

- **Sharing is automatic** (`memory.share: auto`): every active lesson and
  fact is shared at the end of a conversation, not only proven ones. An entry
  whose conversation did not pass a check carries `needs_verification`.
- **Claims carry the branch and file names only**, not a task line, because
  they are published without asking.
- **Claims are on** for a new team; one person can switch theirs off.
