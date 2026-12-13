# KAOS Desktop 3.3.0 · Terminal-Bench 2 smoke test

December 12, 2026 · [Plan](desktop-3.3.0-mini.json) · [Per-trial results](desktop-3.3.0-mini.results.json)

**KAOS and Claude Code both passed all three tasks with Claude Sonnet 5.5.** Claude Code finished faster on every task. KAOS used fewer tokens overall and cost more at the CLI’s estimated list prices.

With local Qwen3 8B, neither harness completed a task. OpenHands passed 8 of 13 individual tests. KAOS passed 3 of 13 and timed out on two tasks. The partial counts help locate problems. They carry no partial benchmark credit.

## Claude Sonnet 5.5

Both agents passed all 13 verifier tests. Times measure agent execution only. Setup and verification are excluded. Input includes cache reads.

| Task | KAOS time | Claude Code time | KAOS tokens | Claude Code tokens |
| --- | ---: | ---: | ---: | ---: |
| Log counts by date range | 23.54 s | 12.83 s | 37,919 | 56,466 |
| Async concurrency and cancellation | 88.90 s | 16.18 s | 41,861 | 37,801 |
| Vim macros for one million rows | 117.20 s | 46.28 s | 34,705 | 54,964 |
| **Total** | **229.64 s** | **75.29 s** | **114,485** | **149,231** |

| Usage across three tasks | KAOS | Claude Code |
| --- | ---: | ---: |
| Input | 104,296 | 145,480 |
| Cache reads included in input | 68,858 | 127,770 |
| Output | 10,189 | 3,751 |
| Estimated list cost | $0.2504 | $0.1211 |

KAOS used 23.3% fewer tokens. Cache reads accounted for 66% of KAOS input and 88% of Claude Code input. KAOS generated 2.7 times as many output tokens. The CLI figures estimate list prices. Both agents used the existing subscription.

The KAOS tool journal accounts for roughly 144 of its 230 seconds. A single command that ran Vim on the full file and compared the output took 89 seconds. On the async task, two commands that exercised cancellation took another 47 seconds. The timings include the execution environment and model access. KAOS called Claude CLI 2.1.337 on the host with its tools off. Claude Code 2.1.346 ran inside the container. Only one timed run per task was collected.

## Local Qwen3 8B, 4-bit

KAOS and OpenHands SDK 1.66.0 used the same MLX server, one at a time. The cells show how many verifier tests passed. The benchmark gives credit only for a full pass.

| Task | KAOS tests | KAOS time | OpenHands tests | OpenHands time |
| --- | ---: | ---: | ---: | ---: |
| Log counts | 0/2 | 360 s, timeout | 1/2 | 101.63 s |
| Async concurrency | 1/6 | 360 s, timeout | 3/6 | 160.54 s |
| Vim macros | 2/5 | 145.16 s | 4/5 | 363.72 s |

OpenHands detected a loop and stopped on the first two tasks. The log counts were incorrect. The async code failed concurrency, concurrency limit and cancellation tests. On Vim, OpenHands produced macros that met the structural checks, but the output differed from the expected file.

The first KAOS Vim trial stopped when a model request reached its 180-second limit. That trial is listed as void. I restarted MLX and increased the client timeout to the existing 480-second task limit for one infrastructure retry. The model then issued a malformed tool call. The verifier found no usable macros. Both attempts received zero reward. Token totals for the local pair are incomplete because Harbor returned no usage for the timed-out runs.

## What needs attention

1. **Repeated commands.** On the log task KAOS issued the same command 75 times in a row during the agent phase. On the async task it repeated a three-command sequence across 82 calls. In a retrospective check, looking for three identical cycles of tool inputs and outputs, ignoring KAOS timer and repeat notes, flagged these runs at calls 6 and 21. No successful Sonnet trace triggered the rule. This analysis was done after scoring. A separate trial would be needed to measure whether an intervention helps.
2. **Cancellation.** The KAOS journal recorded four tool calls on the log task and nine on the async task starting after Harbor ended the agent phase. The verifier may have overlapped with those calls. Both trials count as failures regardless of partial test results. A regression test reproduced a pending model request after cancellation. The local follow-up fix cancels and awaits the pending turn before returning. It passed the 20 Harbor adapter tests in isolation. All measured runs used the released version.
3. **Time budget.** KAOS read the original 900 or 1,200 seconds from the task definition. Harbor enforced 360 or 480 seconds. For future shortened runs, pass the effective limit to KAOS with `--ak time_budget_sec=360` or `--ak time_budget_sec=480` as appropriate.

## Scope and reproduction

The [registration](desktop-3.3.0-mini.json) at `a6e8644` pins the three development task snapshots. These tasks were selected for coverage. Some had been used in previous KAOS development. With one attempt per cell the scores are useful for debugging and too small to rank harnesses. Compare rows within a model. The OpenHands comparison uses local Qwen because the available Claude login supports the Claude CLI.

- KAOS release `desktop-v3.3.0` at `e138864`, current profile, memory off. Harbor 0.28.0 ran each unmodified local task in Docker with Colima on Apple silicon. Each row has matching task checksums.
- Shared Harbor flags were `-p <task> -n 1 -r 0 --agent-timeout-multiplier 0.4`. Use `-a kaos.harness.harbor_agent:KaosAgent --ak profile=current --ak memory=off --ak kaos_config=<path>` with the project’s [Sonnet configuration](../bench.kaos.yaml) or a local OpenAI-compatible endpoint. Claude Code used `-a claude-code -m anthropic/claude-sonnet-5-5`. OpenHands used `-a openhands-sdk --ak version=1.66.0 -m openai/default_model` with the local chat completions endpoint.
- MLX LM 0.32.2 served `mlx-community/Qwen3-8B-4bit` with thinking disabled. The server default temperature was zero. Each harness kept its own generation settings. The results file includes the model revision, task checksums, raw result hashes, timing, exceptions and usage fields. It excludes conversations, credentials and task content.
- The benchmark adapter had learning disabled. A separate run of [check evaluation tests](../../../tests/test_check_credit.py) and the [team retirement test](../../../tests/test_harness_shared.py) passed 20/20 using controlled edits. This verifies implementation behavior. The effect of memory on coding success remains unmeasured.
