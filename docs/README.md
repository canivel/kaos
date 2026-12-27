[![Kaos documentation](images/guide.png)](../README.md)

[**Get the app**](app.md#install)　·　[**Watch a session**](https://www.kaosharness.com/#how)　·　[**Run the example**](../examples/arena/README.md)　·　[**Command reference**](cli-reference.md)

[Run Software Factory from Slack](slack-factory.md) · Set up a personal DM, give a team access to one project and test a shared check on a disposable whiteboard.

## New in Kaos 4.0

[Check a chain of functions](factory-examples.md#check-a-chain-of-functions) · [Review a proposed answer](factory-examples.md#check-a-proposed-answer) · [Inspect the benchmarks](benchmarks-4.md)

## Kaos 4.1

[Project conversations](private-workspace.md) · [Verify session isolation](factory-examples.md#check-isolation-across-dependent-workers) · [Deployments](private-deployments.md) · [Five-project comparison](benchmarks-41.md)

## Learn with Kaos

[![Kaos planning a software factory build](../website/assets/tutorials/planning.webp)](https://www.kaosharness.com/learn/planning)

**[Browse 55 illustrated tutorials](tutorials/README.md)** · [Read by topic](https://www.kaosharness.com/docs#articles) · [Search the video lessons](https://www.kaosharness.com/tutorials)

Start with [your first project](tutorials/install.md), [a supervised edit](tutorials/edits.md) or [a check that follows you across models](tutorials/cross-model.md). Each guide includes a narrated video, English captions and a result you can verify.

## In development

[Catch a missing boundary case](factory-cases.md) · [Watch the walkthrough](https://youtu.be/caY03zxhx0Q)

[Test a requirement with generated examples](factory-examples.md) · [Private evaluation](../benchmarks/factory/products/outcome-results.md)

[Let the model divide a build](factory-planning.md) · [Edit an assignment](factory-planning.md#try-two-requests)

[Retry a failed acceptance check](factory-recovery.md) · [Watch the walkthrough](https://youtu.be/EszPOHLsgbg)

[Create, combine and pin Factory patterns](factory-modules.md) · [Skip patterns once](factory-modules.md#decide-when-to-reuse-it)

[Chat-based Factory checks](factory-verification.md) · [Local Data Science workflow](factory-demand.md)

## New in 3.10

[Review a rule learned from two builds](tutorials/photo-import.md) · [Check a plan before running it](tutorials/preflight.md) · [Inspect the benchmark](learning-310.md) · [Read the development log](kaos-builds-kaos.md)

[Feature list](features.md) · [Project workflow roadmap](roadmap/factory-modules.md)

## Software Factory in 3.9

[Link one Linear ticket using your MCP connection](factory-39.md#link-a-linear-issue-through-mcp) or [watch a GitHub label](factory-39.md#watch-for-a-known-regression).

[Read the 240-run development benchmark and team replay results](../benchmarks/factory/preview.md)

[Release requirements through 4.0](roadmap/releases-39-41.md) · [Harness and Software Factory priorities](roadmap/harness-factory-priorities.md)

[Schedule a fix, intervene and inspect the result](factory-39.md) · [Narrated demo](https://youtu.be/-1KsyJFTXXA) · [Compare workflows with Devin](devin-comparison.md)

[Factory 3.9 compared with 3.8](../benchmarks/factory/december-results.md) · Factory 3.9 passed 80.0% of the cases, up from 73.3% in 3.8. It used 63.1% fewer tokens per successful change, including tokens spent on failures.

## Kaos 3.8

- [Reproduce a lost upload response in Chrome](factory-38.md) and compare the original with the proposed change.
- [Watch a saved browser check stop a regression](tutorials/browser-replay.md).
- [Resolve conflicting checks and copy one to another project](tutorials/rule-review.md).
- [Link a GitHub issue and publish a tested draft](factory-38.md#from-github-issue-to-draft).

### Factory controls

[Search the guides](https://www.kaosharness.com/docs) · [Create a plan in your browser](https://www.kaosharness.com/developers#plan) · [CLI](cli-reference.md#kaos-factory) · [MCP](mcp-integration.md#coding-harness-12)

1. [Add another regression case](project-checks.md#extend-a-factory-check) while keeping the original test.
2. [Choose between two models](app.md#choose-a-model-from-past-results) using past acceptance results for the project.
3. [Resume a build](app.md#pause-and-resume) from completed patches and verify the combined result again.

The [3.8 regression run](../benchmarks/factory/README.md#kaos-38-regression-run) passed 15 of 16 projects and identified 30 of 32 returning bugs. See the per-project results, the missed delay cap and the follow-up acceptance test.

## Bug fixes and regression tests

We asked Kaos and OpenCode to fix 49 small Python and JavaScript bugs using the same local Qwen3-Coder 30B model. Each request identified the file and described the expected behavior.

**Development retest.** We used the failures to improve Kaos and reran it against all 49 saved OpenCode attempts. The figures measure progress on familiar tasks.

| Harness | Bugs fixed | Fixed with a regression test that caught a second fault | Time per fix | Est. cost per fix |
| --- | ---: | ---: | ---: | ---: |
| Kaos | **98.0%** | **77.6%** | **8.28 s** | **0.1099¢** |
| OpenCode | 73.5% | 24.5% | 85.08 s | 1.1860¢ |

A fix had to pass the project tests and unseen examples. The regression test also had to accept the correct implementation. Both percentages use all 49 tasks. Time and estimated token cost include failed attempts. We ran the model locally and applied the same token prices to both harnesses.

[Compare each task and recompute the scores](../benchmarks/matched/paired-results/README.md) · [How Kaos verifies small fixes](project-checks.md#small-bug-fixes)

### Desktop and roadmap

- [Manage desktop updates](app.md#software-updates). Kaos downloads compatible app updates in the background and applies them on the next launch.
- [Software factory](app.md#software-factory). Connect tasks, reassign a failed change and verify the result. [Watch a ticket scanner fail and recover](https://www.kaosharness.com/#factory) or [compare against the single agent](../benchmarks/factory/README.md). [Read the full proposal](roadmap/software-factory.md).
- [Devin and Kaos Software Factory](devin-comparison.md). Compare how both products deliver a change and catch a recurring bug on a teammate’s next task.

## Can a new session recover the fix?

We gave each agent the same 12 bugs to fix. Then we brought each bug back twice. In a new session we asked for a refactor without mentioning the bug. **The score is the percentage of 24 refactors that fixed the bug again.**

| Harness | Same model for both | Harness retention | Kaos 3.4.1 retention |
| --- | --- | ---: | ---: |
| Codex CLI | GPT-6.1 Terra | 20.8% | 75% |
| Claude Code | Sonnet 5.5 | 8.3% | 91.7% |
| OpenHands SDK | Qwen3.8 27B | 8.3% | 79.2% |
| OpenCode | Qwen3.8 27B | 0% | 79.2% |

Compare the two percentages in each row. Each pair used the same model on the same projects. Half the refactors included the tests from the first fix. The two Qwen rows share the same Kaos run.

[Inspect each submission](../benchmarks/branch_retention/extended.json) · [Run the benchmark](../benchmarks/branch_retention/README.md) · [How Kaos checks older branches](project-checks.md#when-the-branch-predates-the-test)

### Earlier comparison of five harnesses on 15 bugs

We ran five harnesses on the same 15 bug fixes with local Qwen3-Coder 30B. Each harness got one attempt per bug. A fix counted when the agent finished and passed the project tests and all unseen cases.

<!-- matched -->
| Harness | Fixed | Correct code | Regression caught | Time per fix | Est. cost per fix |
| --- | ---: | ---: | ---: | ---: | ---: |
| OpenCode | 93.3% | 93.3% | 40% | 52.1 s | 0.64¢ |
| Kaos | 80% | 80% | 73.3% | 85.8 s | 1.86¢ |
| Claude Code | 73.3% | 80% | 40% | 64.3 s | 1.19¢ |
| Codex CLI | 73.3% | 80% | 40% | 89.3 s | 2.55¢ |
| OpenHands SDK | 73.3% | 86.7% | 13.3% | 60.8 s | 1.52¢ |

OpenCode finished the most fixes and had the lowest time and estimated cost per fix. Kaos led on regression protection. On 73.3% of the tasks, it completed the fix and left tests that rejected a known fault and accepted a reference solution. The next highest rate was 40%.

“Correct code” includes submissions that passed both sets of checks even if the agent stopped early. Each percentage uses all 15 tasks. The ledger prompt was ambiguous and all five missed it.

We used a development build of Kaos. In a follow-up with a 60-step limit for both harnesses, Kaos finished 73.3% of fixes and OpenHands finished 86.7%. [See both runs](../benchmarks/matched/README.md#follow-up-on-the-same-15-projects).
<!-- end matched -->

Time and estimated cost per fix include failed attempts. We divided each total by the number of correct fixes. The model ran locally. We applied the same reference rates to all input and output tokens. These small projects measure one model on one machine.

[See timings and token counts](../benchmarks/matched/results.json) · [Reproduce all 75 runs](../benchmarks/matched/README.md)

## Start with a project

| [01　Set up Kaos](app.md) | [02　Correct a mistake](project-checks.md) | [03　Verify the result](../examples/arena/README.md) |
| --- | --- | --- |
| Choose your agent and open a folder. | See a generated test fail on the original code. | Compare five versions of the scoreboard across two models. |
| [Install and connect →](app.md#install) | [Inspect a check →](project-checks.md#inspect-a-check) | [Replay the checks →](../examples/arena/README.md#replay-the-recording) |

[![The Kaos Learning panel shows the original failure and the passing edit.](../website/assets/digest.png)](project-checks.md)

## Choose what to keep

| Project knowledge | Where it lives | How to use it |
| --- | --- | --- |
| A bug that should stay fixed | Regression test in your project | [Use your existing test runner](project-checks.md#behavior-tests) to check observable results. |
| A required number or flag | [Settings check](project-checks.md#settings) | Check a JSON, TOML or YAML field even if the keys move. |
| A deprecated path or phrase | Exact text check | [Scan code, docs and configuration](project-checks.md#exact-text) with no test setup. |
| A prohibited import or call | Local project check | [Check a later edit](project-checks.md) without adding a rule to every prompt. |
| A bug a teammate already fixed | [Team check sync](project-checks.md#sharing-a-regression-test-with-a-teammate) | [Run two sessions](../examples/team-board/README.md#replay-automatic-sync) and see the second one catch the regression. |
| A repository convention | Written lesson | [Replay a task](harness.md#learning-you-can-see) with and without the advice. |
| A required tool version | Project fact | [Review memory](app.md#a-conversation) and update it as the project changes. |
| A sequence you reuse | Procedure | [Save a working approach](harness.md#procedures-successful-work-becomes-a-skill) for a later task. |

## Work with your agent

- **Choose a client**　[Desktop](app.md) · [Terminal](app.md#the-terminal-client) · [Editor](harness.md#use-it-from-an-editor)
- **Configure a project**　[Models and agents](harness.md#bring-your-own-agent) · [Costs and limits](app.md#costs-and-limits) · [Connectors](harness.md#connectors)
- **Review changes**　[Sessions](harness.md#sessions) · [Consensus](harness.md#consensus) · [Team memory](app.md#teams)
- **Troubleshoot**　[Model failures](harness.md#when-a-model-call-fails) · [Windows](harness.md#windows) · [Build and installer checks](../packaging/README.md)

## Developer reference

| Area | Guides |
| --- | --- |
| Clients and APIs | [Harness settings](harness.md) · [CLI](cli-reference.md) · [MCP tools](mcp-integration.md) · [Python](runtime.md#python-library) |
| Runtime | [Developer examples](runtime.md) · [Architecture](architecture.md) · [SQLite schema](schema.md) · [Checkpoints](checkpoints.md) |
| Memory | [Cross-agent search](memory.md) · [Skill library](skills.md) · [Ranking and pruning](neuroplasticity.md) · [Shared log](shared-log.md) |
| Operations | [Dashboard](dashboard.md) · [Deployment](deployment.md) · [Meta-Harness](meta-harness.md) |
| Tutorials | [Local models](tutorial-local-agents.md) · [Autoresearch](tutorial-autoresearch.md) · [Use cases](use-cases.md) · [Code examples](../examples/) |

The base runtime runs on 5 dependencies. The router supports **7 providers**. The MCP server exposes 74 tools. [All 30 SQLite tables](schema.md) are documented with their roles and indexes.

## Evidence and research

[Terminal-Bench 2 development runs](../benchmarks/terminal_bench/dev/speed-2026-12-12.md) compare agent time on three tasks and document the local model failures. [The paired learning experiment](../benchmarks/terminal_bench/dev/loops-2026-12-12.md#does-a-learned-rule-help-on-the-next-edit) measures how a saved check changes later edits.

[Project checks vs. written lessons](../benchmarks/project_checks/README.md) · [Previous development comparisons](../benchmarks/terminal_bench/dev/README.md) · [Evaluation protocol](falsifiable-eval.md)

[Design decisions](concepts.md) · [Research criteria](philosophy.md) · [Credits and citations](credits.md)
