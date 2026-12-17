# What to improve next in Kaos

December 16, 2026 · [Release scope](releases-39-41.md) · [Learning policy](durable-checks.md)

**First, make Factory prove the part of the request that matters to the user.** Then reuse that proof when the next change could break it. A useful measure of improvement is how often the next developer gets a working change on the first attempt, with the old behavior intact and no extra reminder.

This is the engineering order for the harness and Software Factory. The [private 4.0 release requirements](releases-39-41.md#one-40-release) still apply. The priorities below are estimates based on the consequences of a failure, the evidence available and how much of Kaos would benefit. The experiments have no assigned release dates.

**Private implementation update.** [Generated examples](../factory-examples.md), project replay, planning limits, a five-step regression test and receiving-host validation are available locally. The [matched experiments](../../benchmarks/factory/products/outcome-results.md) found six incorrect expectations on one project. The [next eight two-file tasks](../../benchmarks/factory/products/module-results.md) exposed three incorrect expectations, an invalid input and seven duplicates. Next, measure whether proposed tests cover untested conditions and reduce false blocks without overriding owner tests. Require an independent check for expected outputs and track the additional token cost. Keep browser and simulator journeys, cross-model repair trials and managed rollout open.

[The 24-task trial](../../benchmarks/factory/products/acceptance-results.md) found that a second model prediction eliminated some wrong answers and dropped useful tests. Keep it optional. Evaluate new input generation on unseen projects next. Count a clean result only when the entire proposed set accepts the reference and detects the fault. Separate new features from refactors with a trusted starting version.

The [private two-module comparison](../../benchmarks/factory/products/independent-results.md) separates agent completion, submitted code quality and regression detection. A proposed test can accept the right code and still miss a bug. Next, improve coverage on new projects with no trusted implementation, measure whether an input is valid for the documented domain and repeat the comparison on larger repositories. Keep ordinary project tests independent from model proposals.

## Evidence from this checkout

- **Verification.** In all eight [Factory controls](../../benchmarks/factory/products/transfer_controls.py), the deliberately broken implementation passed the visible test. A separate grader rejected every broken implementation and accepted all eight references. These examples were designed to expose that gap. They cannot estimate how often a real project has a weak test.
- **Browser example.** [The upload test](../factory-38.md) used to accept a single key reused for every upload. That prevented duplicate retries but lost the second intentional upload. The revised example checks both actions. In Chrome, both the simulated store and the local SQLite service rejected the original bug and the single-key workaround. Two correct alternatives passed. This change applies to the example. General automatic generation of such tests remains open.
- **Learning.** An [offline replay](../../benchmarks/branch_retention/README.md#when-two-saved-tests-are-missing) exposed an attribution gap. Separate integration tests reproduced failures in chat and combined Factory verification. When two saved tests were absent, the harness sometimes knew the suite failed but could not identify the assertion. In the local revision, attribution improved from 42 to 53 of 53 faulty submissions with Sonnet checks. GPT checks stayed at 53. Both accepted all 55 valid submissions. The 11 differences came from just two projects. This measures diagnosis. Whether a model uses the diagnosis to fix more bugs remains open.
- **Cost.** The diagnostic adds no initial instructions or model calls. A qualifying failure can require two more local test commands. Measure that time alongside the model retries it might save.

## Work in order of expected impact

| Order | Change | Why now | First decision |
| --- | --- | --- | --- |
| 1 | Prove each important user outcome | A passing smoke test can leave the requested feature unusable. Every Factory build faces this risk. | Can an independent check catch a plausible broken implementation and accept two correct implementations? |
| 2 | Measure whether a saved check helps on the next edit | A wrong check can block valid work in every later session. The paired replay fixed one known diagnosis gap locally. | Does a short failure report raise the independent repair rate without blocking a valid refactor? |
| 3 | Avoid repeated work during recovery | A single failure can repeat planning, several workers and a full suite. Kaos already has checkpoints. | Can the same result be obtained with fewer turns and lower total cost per accepted change? |
| 4 | Test a running product after successive changes | A build can start once and fail after a restart, reconnect or upgrade. | Does each new change preserve every previously accepted journey that still applies? |
| 5 | Let teams reuse a check after local validation | A shared mistake can affect many repositories. This depends on the evidence in steps 1 and 2. | Can the receiving project independently verify the behavior and undo a bad revision? |

### 1. Start with a real request

> Let two players join the same browser game. If one loses their connection, keep their progress when they rejoin.

Factory should derive an editable list of outcomes during planning. In Simple, use the available project tools and run approved checks automatically. In Advanced, let the developer change the runner, conditions and budget. Preserve a project-defined command for unfamiliar stacks. If a prerequisite is missing, identify it before spending model calls.

| Requested outcome | Evidence outside the worker's control | A broken variant the check must catch |
| --- | --- | --- |
| Two people share one session | Two isolated clients join. An action on one changes the state observed by the other. | Both clients show separate copies of the same starting state. |
| Progress survives a disconnect | Earn points, drop the connection, reconnect and compare the score and player count. | The reconnect creates a second player or resets the score. |
| Different players stay independent | A new player joins after the reconnect and starts with their own score. | Everyone receives the reconnecting player's progress. |

Build on [existing acceptance commands](../factory-recovery.md) and [preview detection](../factory-results.md). First connect an approved browser journey and a custom command to their respective outcomes in the plan. Keep the assessor and fixtures outside the editable checkout. Bind each result to the combined revision, runner and check version. Record **verified**, **failed** or **unverified** with a reason and a way to reproduce it. Keep worker smoke results separate. A changed requirement needs review before changing the acceptance test. Never let a worker weaken the test to pass.

### 2. Make learning earn its place

Use the same example after a teammate replaces the networking library. Preserve the player and score checks. Discard assumptions about the library. Keep the proof and its scope outside the model context. Show a short mismatch only on failure. Save proposed changes as candidates, replay them against both good and bad examples and keep the previous version available for rollback.

The next experiment is a blinded comparison of a generic suite failure and a precise diagnosis on the same failing edit. Include ambiguous failures, two unrelated failing tests, changed requirements and an intentional valid refactor. Score accepted repairs, wrong repairs, false blocks, extra commands and time. Require no incorrect attribution in the controls. [Review how Kaos validates and retires checks](../project-checks.md).

### 3. Spend fewer turns on the same failure

First record which attempts repeat an unchanged test, input revision and failure. Separate waiting for permissions, environment failures, model retries and verification time. Then test skipping an identical retry when its inputs cannot have changed. Preserve explicit retries for flaky services. Use [scoped recovery](../factory-recovery.md) when the failed outcome identifies a worker. If several edits interact, recheck the combination before assigning blame. Keep the worker count [model-selected](../factory-planning.md).

Compare against the current planner and a single worker, charging planning and retries to the same budget. A proposed target is 15% fewer calls per independently accepted change with no drop in completed tasks, no more false blocks and no increase in cost or 95th-percentile elapsed time. We have yet to measure the savings.

### 4. Follow a project for five changes

Run the initial feature, a refactor, a dependency change, a failure recovery and a changed requirement in sequence. Each step starts from the last result. Keep the same evaluator interface across projects. For SaaS, check that retries do not duplicate a record. For mobile, reopen the app offline. For data science, reserve later data, check for leakage and compare the served result with the evaluated model. For a game, run the reconnect example above. Skip unsupported environments explicitly and report their count. Start with local test fixtures and use no production customer data.

### 5. Verify a shared check before it can block work

Extend [team check versioning](../team-runners.md) with evidence from the receiving workspace. Evaluate an imported change in observation mode until the local project demonstrates that it catches the fault and permits valid alternatives. Keep executable content subject to local trust and permissions. Record the exact revision, conflicts, last useful detection and rollback decision. Exercise a stale version, a revoked revision and two teams with different requirements. A check that rarely fires may still protect a critical behavior.

## What informed the ranking

These papers and engineering reports describe other systems. Their results do not establish a Kaos advantage.

| Evidence | Consequence for Kaos |
| --- | --- |
| [TestSuiteBench](https://arxiv.org/abs/2610.13065) reports that 88% of generated tests passed on reference implementations while mutation scores stayed below 60%. A [process adherence study](https://arxiv.org/abs/2612.12229) measured only 38.4% to 52.5% adherence across four models in its original conditions. | Test whether the grader actually rejects bad behavior. Enforce measurable requirements in the runner. |
| [Verified Experience](https://arxiv.org/abs/2612.07455) found larger benefits for repeated procedures than for adapted tasks. [REM](https://arxiv.org/abs/2610.27377) studies selective exposure to prior experience. | Test exact recurrence, a new implementation and an unrelated project separately. Compare failure-only evidence with automatic prompt injection. |
| [TurnCost](https://arxiv.org/abs/2610.15093) found a strong association between turns and cost. It did not prove that removing turns preserves success. [Cursor](https://cursor.com/blog/scaling-agents) describes separate planning and execution at scale. | Measure the cost of delegation before adding workers. Keep the number of agents flexible. |
| [Multi-step SWE](https://arxiv.org/abs/2611.07166) follows 69 chains of dependent changes. [OpenAI](https://openai.com/index/harness-engineering/) describes launching a separate app per worktree. [Cognition](https://docs.devin.ai/work-with-devin/browser-previews) shows the running app in a preview. | Keep a launchable revision and replay earlier user journeys after each edit. |
| [Anthropic](https://www.anthropic.com/research/harness-design-long-running-apps) separates creation and evaluation. [Google](https://developers.googleblog.com/en/the-anatomy-of-harness-engineering-how-to-evaluate-iterate-and-guard-ai-coding-agents/) evaluates individual behaviors. [xAI](https://grok.com/news/reinvent-the-sdlc-around-superintelligence) emphasizes verification an agent can run. | Use independent deterministic graders where possible. Ask a person to judge subjective requirements. Avoid a mandatory second model call. |
| [OpenHands](https://www.openhands.dev/blog/analyzing-and-improving-openhands-index) documents an evaluation flaw. [OpenCode](https://opencode.ai/docs/compaction) keeps recent context alongside summaries. | Audit grader integrity and control what history each harness receives. Distinguish same-session recall from durable learning. |

## How to decide whether the change helped

1. Run the inexpensive [paired replay](../../benchmarks/branch_retention/README.md#when-two-saved-tests-are-missing) and [Factory controls](../../benchmarks/factory/products/README.md) first. Require every good control to pass and every broken control to fail for the intended reason. Never treat a timeout, missing dependency or empty suite as success.
2. Freeze fresh tasks, independent graders and budgets before tuning. Start with eight unseen repositories, two per project type, and five dependent changes each. Keep a second set untouched for confirmation. This pilot can expose failures. A close result requires more independent repositories.
3. Compare current Kaos and one change at a time. For learning, compare off, checks only, notes only and both. Run the smallest pilot on a local model. Expand only after it passes and a spending limit is set.
4. For an external comparison, pin Kaos, OpenCode and the OpenHands SDK, the same model version and settings, starting revisions, time, call limit, allowed tools and environment. Randomize order. Use separate clean workspaces. Retain only each harness's intended project memory across a sequence. Record unsupported configurations. Repeat with a second model family before claiming transfer.
5. Report completed journeys, regressions on later changes, false blocks, inconclusive results, human interventions, elapsed time and full cost per success including failures. Count uncached input, cached input and output separately. Show paired wins and losses with uncertainty grouped by repository. Publish no ranking from the diagnostic replay.

Defer a language rewrite until profiling identifies a runtime bottleneck. Keep fixed specialist roles, permanent prompt expansion and automatic merging out of these experiments.
