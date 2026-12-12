[![KAOS. A coding harness that learns from your corrections. Desktop, terminal and editor.](docs/images/kaos.png)](https://www.kaosharness.com/)

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><strong>Download KAOS</strong></a>　·　
  <a href="https://www.kaosharness.com/#how">Watch the 52-second demo</a>　·　
  <a href="docs/README.md">Documentation</a>　·　
  <a href="benchmarks/project_checks/README.md">Evaluation</a>
</p>

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><img alt="Desktop version 3.1.0" src="https://img.shields.io/badge/version-3.1.0-b9a0ff?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-a5dfcb?style=flat-square"></a>
  <a href="docs/runtime.md"><img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-a7bcff?style=flat-square"></a>
</p>

KAOS turns supported Python corrections into **deterministic checks**. It tests the rule on the original file and the edit, then runs it locally on later changes. Your agent sees the rule when it breaks it. You can inspect the evidence, disable the check or run it again.

## A customer archived his account. Why is he still in the export?

The customer list and CSV export both query the database directly. Fixing the list leaves the export untouched. In KAOS, we correct the list with one message.

> Use accounts.active_names instead of db.execute in web handlers. Fix web/listing.py.

[![Desktop recording showing KAOS learning a check, detecting a regression and verifying the CSV](docs/images/session.gif)](https://www.kaosharness.com/#how)

Later, we deliberately copy an old export into the web app. Its unit tests pass. KAOS flags the direct query in a different file, **web/export.py, line 4**. The agent fixes it. We run an independent test to see whose names appear in the export.

| Original CSV | Corrected CSV | What we verified |
| --- | --- | --- |
| Iris, Leo, Maya | Iris, Maya | Leo’s archived account is absent. Both active accounts remain. |

**[Try it in two conversations →](examples/customer_directory/README.md)**　[View the full recording](https://www.kaosharness.com/#how)　[Read the transcript](docs/project-checks.md#the-recorded-session)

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

![The agent corrects listing.py, KAOS catches the same call in export.py, then compare.py verifies the CSV.](docs/images/workflow.png)

| When you need to… | What KAOS does |
| --- | --- |
| Stop an old API from coming back | [Project checks](docs/project-checks.md) match Python imports, calls and required keywords in changed files. A failure can trigger one repair with your permissions and budget. |
| Keep project knowledge available across models | [Written memory](docs/harness.md#learning-you-can-see) selects up to six lessons for a task. Project facts, such as a required tool version, are stored separately. |
| Find out why a change happened | [Session history](docs/app.md#a-conversation) records calls, edits and test outcomes. Inspect a diff, undo a turn or trace a check to the correction that created it. |
| Compare two solutions | [Consensus](docs/harness.md#consensus) runs agents in separate Git worktrees. Your tests help decide which change to keep. |

KAOS works with Claude Code, Codex, Gemini CLI, Copilot, opencode and OpenHands. You can also run the KAOS agent with its own tools on a model you choose. [Agent setup](docs/harness.md#bring-your-own-agent)

## What the checks can prove

A syntax check can tell you that a prohibited call is gone. Only a behavior test can tell you whether the right people appear in the file. In our four-task comparison, the checks detected two regressions. Neither repair passed its independent test. We publish the failures and generated code alongside the successes.

[Read all 16 trials](benchmarks/project_checks/README.md) · [Earlier Claude Code comparisons](benchmarks/terminal_bench/dev/README.md) · [Methods and limits](https://www.kaosharness.com/evidence)

## Build with KAOS

The [Python runtime](docs/runtime.md) provides isolated agent filesystems, checkpoints, a local SQLite journal and 68 MCP tools. Start with `kaos demo --print` to explore the runtime without a model.

[Developer reference](docs/README.md#developer-reference) · [Architecture](docs/architecture.md) · [Examples](examples/) · [Credits and citations](docs/credits.md) · [MIT license](LICENSE)
