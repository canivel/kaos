[![KAOS. A coding harness that learns from your corrections. Desktop, terminal and editor.](docs/images/kaos.png)](https://www.kaosharness.com/)

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><strong>Download KAOS</strong></a>　·　
  <a href="https://www.kaosharness.com/#how">Watch the 52-second demo</a>　·　
  <a href="docs/README.md">Documentation</a>　·　
  <a href="benchmarks/regression_checks/README.md">Evaluation</a>
</p>

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><img alt="Desktop version 3.2.0" src="https://img.shields.io/badge/version-3.2.0-b9a0ff?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-a5dfcb?style=flat-square"></a>
  <a href="docs/runtime.md"><img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-a7bcff?style=flat-square"></a>
</p>

KAOS can turn a correction into a **regression test** using your project’s own tools. It checks code, configuration and data in any language your test runner supports. It can also learn exact text checks for documentation and source files.

## Who gets the weekly digest?

> Fix the weekly digest. It still sends to people who unsubscribed. Keep active subscribers in order.

[![The KAOS desktop agent creates a JavaScript test, catches a regression and verifies its repair](docs/images/digest.gif)](https://www.kaosharness.com/#how)

The original JavaScript test checks two active subscribers. The agent adds a test that includes people who opted out. KAOS verifies that it fails twice against the original code and passes twice after the fix.

In another conversation, we deliberately turn the subscription flags into strings. The string `"false"` is truthy in JavaScript. The original test passes, the new test fails, and KAOS asks the agent for one repair.

**[Run the digest example →](examples/digest/README.md)**　[Watch the 52-second recording](https://www.kaosharness.com/#how)　[How KAOS validates tests](docs/project-checks.md#behavior-tests)

| What you need | What KAOS checks |
| --- | --- |
| Preserve behavior across edits | [Regression tests](docs/project-checks.md#behavior-tests) run with the project’s command. The generated test file can run in your CI. |
| Preserve report settings | [Field checks](docs/project-checks.md#settings) keep required values in JSON, TOML and YAML. [Change a field in your browser](https://www.kaosharness.com/#settings). |
| Keep old endpoints out of guides | [Exact text](docs/project-checks.md#exact-text) matches quoted phrases in files with the same extension and directory scope. |
| Stop direct database calls in Python | [Syntax checks](examples/customer_directory/README.md) catch the same call in a second file. [Watch the CSV walkthrough](https://www.kaosharness.com/assets/session.mp4). |

Automatic regression validation needs a working macOS or Linux sandbox and an offline test command that works in a clean copy. You can review evidence and disable a check in **Learning**.

## Get the desktop app

| [Mac · Apple silicon ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-macos-arm64.dmg) | [Mac · Intel ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-macos-x86_64.dmg) | [Linux · x86_64 ↓](https://github.com/canivel/kaos/releases/latest/download/kaos-linux-x86_64) | [Windows · Experimental ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-Setup.exe) |
| --- | --- | --- | --- |
| Drag KAOS to Applications | Drag KAOS to Applications | Make the file executable and run it with `app` | Run the installer |

Bring Git and a signed-in coding agent, API key or local model. Python is included. macOS builds are not notarized. The Windows installer is unsigned, and Windows commands run without a sandbox. [Installation and limitations](docs/app.md#install) · [Release checksums](https://github.com/canivel/kaos/releases/latest)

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

| When you need to… | What KAOS does |
| --- | --- |
| Review a repair | [Project checks](docs/project-checks.md) can request one repair under the same permissions and budget, then check the result. |
| Keep project knowledge available across models | [Written memory](docs/harness.md#learning-you-can-see) selects up to six lessons for a task. Project facts, such as a required tool version, are stored separately. |
| Find out why a change happened | [Session history](docs/app.md#a-conversation) records calls, edits and test outcomes. Inspect a diff, undo a turn or trace a check to the correction that created it. |
| Compare two solutions | [Consensus](docs/harness.md#consensus) runs agents in separate Git worktrees. Your tests help decide which change to keep. |

KAOS works with Claude Code, Codex, Gemini CLI, Copilot, opencode and OpenHands. You can also run the KAOS agent with its own tools on a model you choose. [Agent setup](docs/harness.md#bring-your-own-agent)

## What the checks can prove

In the [earlier comparison](benchmarks/project_checks/README.md), an agent used the right helper but marked every recipient as enabled. A syntax check passed. A generated test now catches that specific mistake by checking who receives the message. We published the [coverage comparison and its limitations](benchmarks/regression_checks/README.md), including a missed JSON regression.

[Read all 16 trials](benchmarks/project_checks/README.md) · [Earlier Claude Code comparisons](benchmarks/terminal_bench/dev/README.md) · [Methods and limits](https://www.kaosharness.com/evidence)

## Build with KAOS

The [Python runtime](docs/runtime.md) provides isolated agent filesystems, checkpoints, a local SQLite journal and 68 MCP tools. Start with `kaos demo --print` to explore the runtime without a model.

[Developer reference](docs/README.md#developer-reference) · [Architecture](docs/architecture.md) · [Examples](examples/) · [Credits and citations](docs/credits.md) · [MIT license](LICENSE)
