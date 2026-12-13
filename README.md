<a href="https://www.kaosharness.com/">
  <picture>
    <source media="(max-width: 680px)" srcset="docs/images/kaos-memory-mobile.png">
    <img width="100%" alt="Kaos, a self-improving coding harness. It uses project tests to evaluate deterministic checks and written lessons across sessions." src="docs/images/kaos-memory.png">
  </picture>
</a>

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><strong>Download Kaos</strong></a>　·　
  <a href="https://www.kaosharness.com/#how">Watch GPT and local Qwen in Kaos</a>　·　
  <a href="https://www.kaosharness.com/#team">Watch the team demo</a> · <a href="https://youtu.be/jOm61-NxBro">Parallel agents</a>　·　
  <a href="docs/README.md">Documentation</a>　·　
  <a href="#can-a-new-session-recover-the-fix">Benchmarks</a>
</p>

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><img alt="Desktop version 3.4.1" src="https://img.shields.io/badge/version-3.4.1-b9a0ff?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-a5dfcb?style=flat-square"></a>
  <a href="docs/runtime.md"><img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-a7bcff?style=flat-square"></a>
</p>

**Kaos learns from the results of one session to guide the next.** It looks for recurring failures, verifies fixes against your tests and uses the results to decide what to keep. When a project fact changes, Kaos keeps the earlier version in its history. Your team can reuse project memory across frontier and local models.

- **Deterministic checks** run automatically on matching edits. When a check triggers a repair, Kaos can run independent project tests before and after the change. It ranks checks by the results and can retire a check that repeatedly causes regressions.
- Kaos ranks **written lessons** by relevance, recency and past results, then selects up to six for the next task. It can replay the same task with and without a lesson, then retire advice that consistently hurts results.

[How Kaos selects project memory](docs/harness.md#written-lessons-and-facts) · [How it verifies a check](docs/project-checks.md#behavior-tests) · [What we measured](https://www.kaosharness.com/evidence)

## Can a new session recover the fix?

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

For example, an older branch moved the start of the fiscal year from April to July. Both GPT refactors passed the original tests. [Codex CLI kept July](https://www.kaosharness.com/retention#run=4-calendar-branch). [Kaos replayed the missing test](https://www.kaosharness.com/retention#run=3-calendar-branch), caught the wrong year and verified the April 1 repair.

The older branch has only the original smoke test. The other branch keeps any tests the agent added. Sonnet and GPT worked on the same four projects. Local Qwen used two earlier projects. A Kaos run with Qwen timed out after writing a correct fix and counted as a miss. We ran each configuration once and used these examples to develop Kaos. Compare harnesses within each model group.

[Harness leaderboard](https://www.kaosharness.com/#benchmarks) · [Inspect all 102 submissions](https://www.kaosharness.com/retention) · [GPT results](https://www.kaosharness.com/retention#gpt) · [Local Qwen results](https://www.kaosharness.com/retention#qwen) · [Replay the grades](benchmarks/branch_retention/README.md) · [Terminal-Bench tasks](#three-terminal-bench-2-tasks-with-sonnet-55)

## How one developer’s correction helps the team

[![Mia and Leo share a whiteboard. Undo should remove only the current author’s latest card.](website/assets/team.jpg)](https://www.kaosharness.com/#team)

Mia presses Undo and deletes Leo’s card. She tells her agent to remove only her own latest card. Leo later replaces the history adapter. His version brings the bug back.

| What each developer does | What Kaos does |
| --- | --- |
| **Mia corrects Undo.** | Checks that [the new test](examples/team-board/board.test.js) fails twice on the old code and passes twice on the fix. |
| **The team merges the fix and test.** | Shares the check definition through the linked team space or a reviewed file in the code repository. Leo’s next session imports it automatically. |
| **Leo changes how the board stores history.** | Runs the project suite. The new adapter deletes the wrong card. Kaos sends the failure to Leo’s agent, requests one repair and verifies the same test again. |

| Team · Leo’s checkout | Learning · After Leo’s edit |
| --- | --- |
| ![Kaos imported Mia’s Undo check and selects it automatically](docs/images/team-check.png) | ![The same check passed after the repair in Leo’s session](docs/images/team-repair.png) |

In the replay, Leo’s prompt was “Use the history adapter to store board changes.” It said nothing about Undo. The check ran because it belonged to the project. The model saw the failure when it needed to fix the code.

**[Replay automatic sync in two Kaos sessions](examples/team-board/README.md#replay-automatic-sync)** · [Set up team checks](docs/project-checks.md#sharing-a-regression-test-with-a-teammate) · [Watch the original team walkthrough](https://www.kaosharness.com/#team)

The automatic replay uses recorded edits and real Kaos sessions. Desktop 3.3.0 includes automatic sync. In the original Desktop 3.2.1 recording, Leo runs the shared test manually.

## What happens when the project changes?

A viewer used to require AVIF images. A new camera needs JPEG. The old check still asks the agent to replace JPEG with AVIF. The repair satisfies that check and breaks the viewer.

<table>
<tr><td width="43%"><img src="docs/images/check-retirement.png" alt="Learning shows one improvement, three regressions and a Restore button for the retired format check."></td>
<td>

In [this replay](tests/test_check_credit.py), Kaos runs the viewer test twice on each version of the edit.

- **First repair** · The test goes from failing to passing. Kaos keeps the check.
- **After the camera change** · The test passes before each repair and fails afterward. Three consecutive measured sessions give the same result.
- **Next session** · Automatic learning has retired the check locally. The JPEG setting stays in place.

In review mode, you decide whether to keep or retire it. A check can stay unused indefinitely. You can restore it in **Learning**.

[How Kaos evaluates checks](docs/project-checks.md#how-kaos-evaluates-checks)

</td></tr>
</table>

## How checks work across frontier and local models

[![GPT and local Qwen use the same two checks in the Arena project](docs/images/arena.jpg)](https://www.kaosharness.com/#how)

A reconnect delivers the same play twice. The scoreboard names the wrong winner. We tell GPT to count each play ID once. Kaos asks for a test and verifies that it fails twice on the old code and passes twice on the fix. A second correction adds a test for void plays.

In a fresh conversation we ask **local Qwen** to integrate a sample feed. Its scorer counts every play. We never mention the two rules. Kaos recognizes the project, runs both checks, sends the failures to Qwen and verifies the repair. The score goes from **102–99 to 98–99**.

A written reminder depends on the model following it. The tests run locally, even if the model overlooks the rule. Each new verified test extends what the project checks without adding another instruction to every prompt.

[Watch the narrated walkthrough](https://www.kaosharness.com/#how) · [Replay all five versions](examples/arena/README.md) · [Read the repaired scorer](examples/arena/score.js) · [Try two apps in one project](examples/two-apps/README.md)

| What you need | What Kaos checks |
| --- | --- |
| Preserve behavior across edits | [Regression tests](docs/project-checks.md#behavior-tests) run with the project’s command. The generated test file can run in your CI. |
| Preserve report settings | [Field checks](docs/project-checks.md#settings) keep required values in JSON, TOML and YAML. [Change a field in your browser](https://www.kaosharness.com/#settings). |
| Keep old endpoints out of guides | [Exact text](docs/project-checks.md#exact-text) matches quoted phrases in files with the same extension and directory scope. |
| Keep private prompts local on timeout | [Replay a gateway edit](examples/gateway/README.md) that restores cloud fallback for private prompts, then see Kaos request a repair. |

Automatic regression validation requires an offline test suite that runs in a clean copy. Kaos uses sandbox-exec on macOS, bubblewrap on Linux and a disposable AppContainer for Windows regression checks. You can review evidence and disable a check in **Learning**.

## Get the desktop app

| [Mac · Apple silicon ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-macos-arm64.dmg) | [Mac · Intel ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-macos-x86_64.dmg) | [Linux · x86_64 ↓](https://github.com/canivel/kaos/releases/latest/download/kaos-linux-x86_64) | [Windows · Experimental ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-Setup.exe) |
| --- | --- | --- | --- |
| Drag Kaos to Applications | Drag Kaos to Applications | Make the file executable and run it with `app` | Run the installer |

Bring Git and a signed-in coding agent, API key or local model. Python is included. macOS builds are not notarized. The Windows installer is unsigned, and ordinary Windows shell commands run without a sandbox. [Installation and limitations](docs/app.md#install) · [Release checksums](https://github.com/canivel/kaos/releases/latest)

<details>
<summary><strong>Run from source, use the terminal or connect an editor</strong></summary>

Use Python 3.11 or newer from the repository root.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[desktop,mcp]'
kaos doctor fix
kaos app
```

Run `kaos chat` inside a project for the terminal client. Use `kaos acp` for an [ACP-compatible editor](docs/harness.md#use-it-from-an-editor). The desktop release can be newer than the package on PyPI.

</details>

## What the next conversation gets

![The Learning panel shows a failed test and the successful repair](docs/images/digest-repair.png)

| When you need to… | What Kaos does |
| --- | --- |
| Review a repair | [Project checks](docs/project-checks.md) can request one repair under the same permissions and budget, then check the result. |
| Keep project knowledge available across models | [Written memory](docs/harness.md#learning-you-can-see) selects up to six lessons for a task. Project facts, such as a required tool version, are stored separately. |
| Find out why a change happened | [Session history](docs/app.md#a-conversation) records calls, edits and test outcomes. Inspect a diff, undo a turn or trace a check to the correction that created it. |
| Compare two solutions | [Consensus](docs/harness.md#consensus) runs agents in separate Git worktrees. Your tests help decide which change to keep. |

Kaos works with Claude Code, Codex, Gemini CLI, Copilot, opencode and OpenHands. You can also run the Kaos agent with its own tools on a model you choose. [Agent setup](docs/harness.md#bring-your-own-agent)

## Run models in parallel

[![Two GPT workers and one Claude worker on a dashboard](docs/assets/parallel-agents.png)](https://www.kaosharness.com/#agents)

[Watch the incident dashboard demo](https://www.kaosharness.com/#agents) · [Set up parallel agents and dictation](docs/app.md)

Two GPT workers calculate latency and remove email addresses while Claude groups open alerts. Each works in a separate Git checkout. Kaos combines their changes and runs the project test. Simple view shows chat and worker progress. Advanced view adds tool calls and commands.

## What the checks can prove

In the [earlier comparison](benchmarks/project_checks/README.md), an agent used the right helper but marked every recipient as enabled. A syntax check passed. A generated test now catches that specific mistake by checking who receives the message. We published the [coverage comparison and its limitations](benchmarks/regression_checks/README.md), including a missed JSON regression.

[Read all 16 trials](benchmarks/project_checks/README.md) · [Earlier Claude Code comparisons](benchmarks/terminal_bench/dev/README.md) · [Methods and limits](https://www.kaosharness.com/evidence)

## Three Terminal-Bench 2 tasks with Sonnet 5.5

We timed the agent while it counted log events, implemented async cancellation and wrote Vim macros to transform one million rows. Each run passed all 13 independent tests.

| Agent | Log counts | Async tasks | Vim macros | Total |
| --- | ---: | ---: | ---: | ---: |
| Kaos sampled · run 1 | 6.46 s | 14.34 s | 11.85 s | **32.65 s** |
| Kaos sampled · run 2 | 10.01 s | 12.36 s | 10.79 s | **33.16 s** |
| Claude Code | 12.83 s | 19.15 s | 67.57 s | **99.55 s** |

The experimental Kaos profile reads a small input sample and lets the model implement and test in one command. Claude Code checked all million rows itself. Kaos tested a sample. The independent verifier processed the whole file for both. We excluded setup and grading from agent time.

We developed this profile on these three tasks with memory off. The [full report](benchmarks/terminal_bench/dev/speed-2026-12-12.md) includes the two slower Kaos runs. This small sample cannot rank agents across Terminal-Bench.

### How did local models do?

With the same experimental direct profile, **Qwen3 8B solved 0/3 tasks** and **Qwen3.8 27B solved 2/3**. The 27B model got the log counts right and passed every async cancellation test. Both ran locally with four-bit weights. Each had one attempt per task. In an [earlier comparison](benchmarks/terminal_bench/dev/desktop-3.3.0-mini.md), OpenHands SDK with Qwen3 8B solved 0/3. [See the local results and failure analysis](benchmarks/terminal_bench/dev/speed-2026-12-12.md#local-qwen3-8b).

### What changes when learning is on?

In [a separate experiment](benchmarks/terminal_bench/dev/loops-2026-12-12.md#does-a-learned-rule-help-on-the-next-edit), a new session copied an obsolete billing rule from a deployment template. Kaos detected the wrong rounding mode and requested a repair without putting the old conversation in the prompt. With learning on, Sonnet fixed all three stale templates. With learning off, it copied all three mistakes. Both setups passed the already-correct control.

[Compare each task on the website](https://www.kaosharness.com/#speed) · [Inspect the trial data](benchmarks/terminal_bench/dev/speed-2026-12-12.results.json)

## Build with Kaos

The [Python runtime](docs/runtime.md) provides isolated agent filesystems, checkpoints, a local SQLite journal and 68 MCP tools. Start with `kaos demo --print` to explore the runtime without a model.

[Developer reference](docs/README.md#developer-reference) · [Architecture](docs/architecture.md) · [Examples](examples/) · [Credits and citations](docs/credits.md) · [MIT license](LICENSE)
