# What KAOS is built on

KAOS is a coding harness: the program around a model that gives it a
workspace, tools, limits and memory. This page says what we believe a harness
should do, where each belief came from, and what our own tests said about it.

Two rules hold for everything below.

- A belief is a design choice until a test says otherwise. Where we have no
  measurement, the page says so.
- For registered tests we commit the tasks, setups, decision rule and predictions before the run. We label exploratory comparisons separately. We publish failures alongside successes.

## 1. A harness should be lean

Instructions and tool descriptions take up model context. Local checks run outside the prompt. Asking an agent to write a regression test uses model tokens. A failed check can still cost an additional repair attempt.

**Where it came from.** Freehand (arXiv 2612.02442) reports that with the
strongest models a harness with one shell tool, a short description of the
runtime in place of rules, and the model's own choice of timeouts cost less
and scored higher than the vendors' harnesses, and that the order reversed
with smaller models. Anthropic's "Unhobbling agent harnesses" makes a related
point: tell the model what done means and what its real limits are, then get
out of its way.

**What we tested.**

| Idea | Result | Decision |
| --- | --- | --- |
| A completion check: the model must verify every requirement before it may stop | 28 of 48 trials passed with it, 29 without, at 67% more cost | off by default |
| A reviewer: a second reader with a fresh context reads the task and the record | 29 of 48 with it, 28 without, at 30% more cost | off by default |
| `profile=free`: a description for a prompt, the shell only, the model's own timeouts | Sonnet: 77% of the cost, 15 passed against 16. Opus: 57% of the cost, 20 passed against 19, one pair short of the registered rule | switch, off by default |
| KAOS beside Claude Code, same model, same tasks | passes level as far as the run can show; KAOS used about a quarter of the tokens per solved task and cost more at list price | found a cost fault, see below |

The files are in
[`benchmarks/terminal_bench/dev/`](../benchmarks/terminal_bench/dev/README.md).
All of these ran on 12 chosen development tasks. None is a benchmark score.

**What that changed.** Two features that looked like obvious improvements are
off, because they cost more and passed no more. The comparison with Claude
Code showed that fewer tokens is not the same as lower cost: Claude Code read
95% of its input from the service's cache, and KAOS paid nearly the full price
for its context on every call. `reuse_session` (a switch on a `claude_code`
model in `kaos.yaml`) keeps one conversation open with the model so the
earlier part is read from cache. Its effect on a full comparison is not
measured yet.

## 2. What belongs in project memory

For an explicit Python correction, KAOS can save a local syntax check. Written lessons and facts cover conventions that still need explanation. We compare both approaches in the [transfer study](../benchmarks/project_checks/README.md).

[![The difference between checking a call and verifying its result](images/workflow.png)](project-checks.md)

[Lauren Tan’s talk on enforceable rules](https://www.youtube.com/watch?v=O_zcc6Xl12g&t=416s), discussed in [Matthew Berman’s video](https://www.youtube.com/watch?v=wxKtyHbCT1w&t=1044s), explains why a correction can belong in code. [Freehand](https://arxiv.org/abs/2612.02442) and [Anthropic’s harness study](https://claude.dev/blog/unhobbling-agent-harnesses/) discuss when fixed instructions can get in a model’s way.

**Where it came from.** MemRSI (arXiv 2611.36706) keeps memory as a bank of
entries changed only through validated operations, each with its source, and
keeps a revision only when it was shown to help. Self-Improvement Memory
(arXiv 2611.18856) separates the tasks a system learns on from the tasks it is
scored on, and records every change with what it was meant to fix.

**What KAOS does.**

- **A lesson is one rule.** After a conversation the agent may propose at most
  three, each with where it came from. Project facts are kept apart from
  lessons.
- **A conversation is handed a fixed few.** Six lessons, twelve facts and four
  earlier notes at most, chosen for the task. The conversation says what was
  chosen and about how many tokens it cost.
- **Every change is a logged operation** with a source and a reason, shown in
  the app and reversible. Nothing is learned out of sight.
- **KAOS can test a written lesson.** In the background, one lesson a day is replayed on
  its own task with and without it. A lesson is retired only after three such
  replays argue against it, or when the conversations that were handed it pass
  clearly less often than the project's others.
- **A rejected rule stays rejected.** The same words are not learned again
  unless a person reinstates the entry.
- **The loop cannot grade itself.** It cannot edit the check command, the
  evaluator or the way memory is read. The check command is read once from the
  project's last commit, never from what an agent wrote.

**What the comparison leaves open.** Four tasks cannot establish whether
lessons improve results in general. In
`auto` mode a lesson goes into use at once and is tested afterwards, which is
the reverse of MemRSI's order; `review` mode holds it until you accept it.

## 3. The model is yours

KAOS drives the agent you already pay for: Claude Code, Codex, Gemini CLI,
opencode, OpenHands and Copilot over the Agent Client Protocol, or its own
agent on a model you choose. The vendor's program holds the sign-in. KAOS
never reads, stores or passes on a subscription credential, and a CLI used as
a model runs with its own tools switched off, so everything it does goes
through KAOS's permissions, journal and sandbox.

## 4. Everything is on the record

Each conversation lives in one SQLite file: every model call with its tokens,
every tool call with its input and output, every file change as a snapshot
that can be undone. Commands run in a sandbox where the system has one.
Auditing an agent is a query. Since 2026-12-11 each model call also records
how much of its input was fresh, written to cache or read from cache, which
model served it and how long it took.

## 5. A person decides

Permissions, budgets, the order of models, the depth of learning, a team's
shared memory and every sign-in are set by a person. Nothing an agent outputs
can change them. The loop may suggest; it does not apply its own suggestion.

## 6. Nothing ships on a claim

A mechanism that is supposed to improve results must pass a test it could
fail, registered and hash-locked before it runs
([falsifiable-eval.md](falsifiable-eval.md)). In the cycle that introduced
the rule, six candidates were tested and none shipped. The first
Terminal-Bench probe was retired unrun when reading its code showed it would
not have measured its claim. No benchmark score is claimed anywhere in this
repository.

## What we do not know yet

- whether learned rules change results for a frontier model
- whether team memory beats personal memory (the probe is registered, not run)
- how KAOS compares with opencode and OpenHands (they sign in with an API key
  only, and the comparison so far used a subscription)
- what `reuse_session` does to cost and passes over a full comparison
- any score on a full benchmark

## Papers

- Freehand, arXiv 2612.02442
- MemRSI, arXiv 2611.36706
- Self-Improvement Memory, arXiv 2611.18856
- Anthropic, "Unhobbling agent harnesses"
