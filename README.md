[![KAOS. A coding harness that learns from your corrections. Desktop, terminal and editor.](docs/images/kaos.png)](https://www.kaosharness.com/)

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><strong>Download KAOS</strong></a>　·　
  <a href="https://www.kaosharness.com/#how">Watch KAOS check a second app</a>　·　
  <a href="docs/README.md">Documentation</a>　·　
  <a href="benchmarks/regression_checks/README.md">Evaluation</a>
</p>

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><img alt="Desktop version 3.2.1" src="https://img.shields.io/badge/version-3.2.1-b9a0ff?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-a5dfcb?style=flat-square"></a>
  <a href="docs/runtime.md"><img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-a7bcff?style=flat-square"></a>
</p>

KAOS can turn a correction into a **regression test** using your project’s own tools. It checks code, configuration and data in any language your test runner supports. It can also learn exact text checks for documentation and source files.

## How a correction in one app changed the next one

[![KAOS catches Google Fonts on lines 7 and 8 of the new invoice tracker](docs/images/two-apps.jpg)](https://www.kaosharness.com/#how)

We asked the agent to remove Google Fonts from a reading list. KAOS verified the edit and saved two exact text checks. Then we opened a different folder in the same KAOS project and asked for an invoice tracker. We never mentioned the font rule in that conversation.

The first draft added Google Fonts again. KAOS flagged lines 7 and 8, asked the agent for a repair and checked the result. The repaired app made zero external requests in our separate offline browser test.

[Watch the 64-second demo](https://www.kaosharness.com/#how) · [Replay both apps](examples/two-apps/README.md) · [Inspect the first draft](examples/two-apps/invoices-before.html#L7-L9) · [Compare the repair](examples/two-apps/invoices-after.html#L8) · [Try a behavior test](examples/changelog/README.md)

| What you need | What KAOS checks |
| --- | --- |
| Preserve behavior across edits | [Regression tests](docs/project-checks.md#behavior-tests) run with the project’s command. The generated test file can run in your CI. |
| Preserve report settings | [Field checks](docs/project-checks.md#settings) keep required values in JSON, TOML and YAML. [Change a field in your browser](https://www.kaosharness.com/#settings). |
| Keep old endpoints out of guides | [Exact text](docs/project-checks.md#exact-text) matches quoted phrases in files with the same extension and directory scope. |
| Stop direct database calls in Python | [Syntax checks](examples/customer_directory/README.md) catch the same call in a second file. [Watch the CSV walkthrough](https://www.kaosharness.com/assets/session.mp4). |

Automatic regression validation requires an offline test suite that runs in a clean copy. KAOS uses sandbox-exec on macOS, bubblewrap on Linux and a disposable AppContainer for Windows regression checks. You can review evidence and disable a check in **Learning**.

## Get the desktop app

| [Mac · Apple silicon ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-macos-arm64.dmg) | [Mac · Intel ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-macos-x86_64.dmg) | [Linux · x86_64 ↓](https://github.com/canivel/kaos/releases/latest/download/kaos-linux-x86_64) | [Windows · Experimental ↓](https://github.com/canivel/kaos/releases/latest/download/KAOS-Setup.exe) |
| --- | --- | --- | --- |
| Drag KAOS to Applications | Drag KAOS to Applications | Make the file executable and run it with `app` | Run the installer |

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
