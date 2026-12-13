[![Kaos documentation](images/guide.png)](../README.md)

[**Get the app**](app.md#install)　·　[**Watch a session**](https://www.kaosharness.com/#how)　·　[**Run the example**](../examples/arena/README.md)　·　[**Command reference**](cli-reference.md)

## Benchmark results

We asked each agent to fix a bug, then reintroduced it on two branches. In a fresh session we asked for a refactor without repeating the rule. With Sonnet 5.5, Kaos recovered **5/8** and Claude Code **3/8**. With GPT-6.1 Terra, Kaos recovered **6/8** and Codex CLI **2/8**.

| Model | Harness | First fix | Older branch | Tests kept | Recovered |
| --- | --- | ---: | ---: | ---: | ---: |
| Sonnet 5.5 | Kaos 3.4.1 | 4/4 | 2/4 | 3/4 | **5/8** |
| Sonnet 5.5 | Claude Code | 4/4 | 0/4 | 3/4 | **3/8** |
| Sonnet 5.5 | Kaos 3.4.0 | 4/4 | 1/4 | 3/4 | **4/8** |
| GPT-6.1 Terra | Kaos 3.4.1 | 4/4 | 3/4 | 3/4 | **6/8** |
| GPT-6.1 Terra | Codex CLI | 4/4 | 0/4 | 2/4 | **2/8** |
| Local Qwen3.8 27B | Kaos development build | 2/2 | 1/2 | 2/2 | **3/4** |
| Local Qwen3.8 27B | OpenHands SDK | 2/2 | 0/2 | 0/2 | **0/4** |
| Local Qwen3.8 27B | OpenCode | 2/2 | 0/2 | 0/2 | **0/4** |

The older branch has only the original smoke test. The other branch keeps any tests the agent added. Sonnet and GPT worked on the same four projects. Local Qwen used two earlier projects. A Kaos run with Qwen timed out after writing a correct fix and counted as a miss. We ran each configuration once and used these examples to develop Kaos. Compare harnesses within each model group.

The [leaderboard](https://www.kaosharness.com/#benchmarks) separates [first fixes](https://www.kaosharness.com/?area=fixes#benchmarks) from recovery in a fresh session. Choose a harness to compare with Kaos on the same model. Expand its row to see each test. [Speed](https://www.kaosharness.com/?area=time#benchmarks) and [estimated cost](https://www.kaosharness.com/?area=cost#benchmarks) cover three separate terminal tasks.

[Inspect all 102 submissions](https://www.kaosharness.com/retention) · [GPT results](https://www.kaosharness.com/retention#gpt) · [Local Qwen results](https://www.kaosharness.com/retention#qwen) · [Run the benchmark](../benchmarks/branch_retention/README.md) · [How Kaos checks older branches](project-checks.md#when-the-branch-predates-the-test)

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

The base runtime runs on 4 dependencies. The router supports **7 providers**. The MCP server exposes 68 tools. [All 30 SQLite tables](schema.md) are documented with their roles and indexes.

## Evidence and research

[Terminal-Bench 2 development runs](../benchmarks/terminal_bench/dev/speed-2026-12-12.md) compare agent time on three tasks and document the local model failures. [The paired learning experiment](../benchmarks/terminal_bench/dev/loops-2026-12-12.md#does-a-learned-rule-help-on-the-next-edit) measures how a saved check changes later edits.

[Project checks vs. written lessons](../benchmarks/project_checks/README.md) · [Previous development comparisons](../benchmarks/terminal_bench/dev/README.md) · [Evaluation protocol](falsifiable-eval.md)

[Design decisions](concepts.md) · [Research criteria](philosophy.md) · [Credits and citations](credits.md)
