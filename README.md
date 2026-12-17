<a href="https://www.kaosharness.com/">
  <picture>
    <source media="(max-width: 680px)" srcset="docs/images/kaos-memory-mobile.png">
    <img width="100%" alt="Kaos, a self-improving coding harness. It uses project tests to evaluate deterministic checks and written lessons across sessions." src="docs/images/kaos-memory.png">
  </picture>
</a>

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><strong>Download Kaos</strong></a>　·　
  <a href="https://www.kaosharness.com/#factory">Watch Software factory</a> ·
  <a href="https://www.kaosharness.com/#how">Watch GPT and local Qwen in Kaos</a>　·　
  <a href="https://www.kaosharness.com/#team">Watch the team demo</a> · <a href="https://youtu.be/jOm61-NxBro">Parallel agents</a>　·　
  <a href="docs/tutorials/README.md"><strong>55 written and video tutorials</strong></a> · <a href="https://www.kaosharness.com/developers">Developers</a>　·　<a href="https://www.kaosharness.com/docs">Documentation</a>　·　<a href="docs/README.md">All guides</a>　·　
  <a href="#bug-fixes-and-regression-tests">Benchmarks</a> · <a href="https://github.com/canivel/kaos/issues/new/choose">Report a bug or suggest a feature</a>
</p>

<p align="center">
  <a href="https://github.com/canivel/kaos/releases/latest"><img alt="Desktop version 3.14.7" src="https://img.shields.io/badge/version-3.14.7-b9a0ff?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-a5dfcb?style=flat-square"></a>
  <a href="docs/runtime.md"><img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-a7bcff?style=flat-square"></a>
</p>

**Kaos learns from the results of one session to guide the next.** It looks for recurring failures, verifies fixes against your tests and uses the results to decide what to keep. When a project fact changes, Kaos keeps the earlier version in its history. Your team can reuse project memory across frontier and local models.

- **Deterministic checks** run on matching edits. Kaos can compare independent project tests before and after a repair, rank checks by their results and retire checks that repeatedly cause regressions.
- **Changed requirements** can put two tests in conflict. If a new test passes but an earlier saved test fails in an isolated copy, Kaos keeps your edit and [asks you to compare the tests](docs/project-checks.md#resolve-conflicting-checks). It pauses automatic repair while that conflict remains open.
- **Recover an interrupted edit.** If a model disconnects, inspect `/diff` and use `/undo` before your next request to keep the earlier work. [See what gets restored](docs/project-checks.md#when-a-connection-drops-after-an-edit).
- **Conversation history** stays available for review. Kaos keeps [old repair instructions](docs/project-checks.md#what-the-next-task-sees) out of later native requests. When a connected agent needs a recap to resume, Kaos prioritizes the most recent turns.
- Kaos ranks **written lessons** by relevance, recency and past results, then selects up to six for the next task. It can replay the same task with and without a lesson, then retire advice that consistently hurts results.

A skipped suite can still return exit code zero. Kaos flags recognized empty and fully skipped runs during verification and excludes them from learning decisions. Use `kaos lessons show <id>` to see how many evaluations counted.

[How Kaos matches checks to files](benchmarks/factory/scan-profile.md) · [How Kaos evaluates learning](docs/roadmap/durable-checks.md) · [Next harness and Factory experiments](docs/roadmap/harness-factory-priorities.md) · [How Kaos selects project memory](docs/harness.md#written-lessons-and-facts) · [How it verifies a check](docs/project-checks.md#behavior-tests) · [What we measured](benchmarks/matched/paired-results/README.md)

## Kaos 4.0 development preview

[Test state changes across two functions](docs/factory-examples.md#check-a-sequence-and-its-summary). In the [42-project private trial](benchmarks/factory/products/sequence-results.md), Kaos finished 73.8% of projects within budget, OpenHands 66.7% and OpenCode 47.6%. OpenHands led on code tested separately. Revised checks cleared six incorrect blocks on the original patches and kept two failing patches blocked. Those follow-ups are separate from the first-attempt scores.

[Turn a written requirement into a test](docs/factory-examples.md#turn-a-requirement-into-a-check). Factory can use a project assertion to verify an inferred rule before testing new inputs. In the [private 36-project comparison](benchmarks/factory/products/prose-results.md), Kaos completed 86.1% within budget, OpenHands 52.8% and OpenCode 47.2%. OpenCode led on code tested separately. Kaos checks detected 50% of seeded bugs on first attempts and 72.2% after revisions on the same projects. The gain was confined to projects using supported wording.

[Read the private 30-project comparison](benchmarks/factory/products/interaction-results.md). Kaos finished 83.3% of the projects within the same local Qwen4 budget, OpenHands 53.3% and OpenCode 36.7%. OpenCode led on requested files that passed in isolation. Kaos detected 43.3% of seeded bugs on first attempts and 50% after replaying improvements on those same projects. The gains required explicit project rules. [Try a two-step shopping cart check](docs/factory-examples.md#check-what-happens-after-a-second-event).

[Compare Kaos, OpenHands and OpenCode on 24 projects](benchmarks/factory/products/frontier-results.md). With the same local Qwen4 model, Kaos completed 22 projects, OpenHands 12 and OpenCode eight. Eighteen Kaos runs needed no prediction decision. Both Kaos planners caught 11 of 24 seeded bugs. [Try deterministic checks from a project assertion](docs/factory-examples.md#derive-a-new-check-from-a-project-test).

[Read the nine-project follow-up](benchmarks/factory/products/decision-results.md). Factory completed seven projects with local Qwen4. Six needed no prediction review. The report also shows which submitted files passed independently and where the generated checks missed bugs.

[Read the private 12-task comparison](benchmarks/factory/products/transfer-dec17-results.md). It separates completed runs, disputed predictions and code that passed only when regraded after the run ended.

[See which bugs your examples would catch](docs/factory-examples.md#test-whether-your-examples-catch-a-regression). Factory can try nearby inputs against temporary changes to trusted code. A disputed model prediction needs your review before you apply the patch.

The private 4.0 checkout includes [Factory acceptance examples](docs/factory-examples.md), [the original trials](benchmarks/factory/products/outcome-results.md) and [the eight-task comparison](benchmarks/factory/products/module-results.md).

[Build two files from a short specification](docs/factory-examples.md#build-two-files-from-a-short-specification) and [trace a failed check to the worker that can fix it](docs/factory-recovery.md#when-a-different-worker-produced-the-bad-input). The [private comparison](benchmarks/factory/products/independent-results.md) reports completion and code quality separately.

Before a refactor, [record what the working version does](docs/factory-examples.md#preserve-current-behavior). Kaos suggests inputs, runs them twice in offline copies and lets you review the answers before saving a regression check. See [the 24-task evaluation](benchmarks/factory/products/acceptance-results.md) for what it missed.

The [4.0 roadmap](docs/roadmap/releases-39-41.md#one-40-release) brings together [team budgets and shared checks](docs/team-runners.md), managed remote access, [Slack, WhatsApp, Discord and Telegram](docs/messaging-pilot.md), and [iOS and Android](mobile/README.md). The current prototypes run locally. The public release still requires provider, device and hosted isolation tests.

[Start a task from your phone](docs/phone-chat.md) in the local 4.0 preview. Select **Phone** in a desktop chat. Use the iOS simulator or Android emulator to follow the agent, inspect an edit, allow it once or deny it, then ask a follow-up. The agent runs on your computer.

[Try an encrypted mobile review](docs/local-relay.md) with a disposable project. Run `kaos factory relay-check` to test the connection and revocation. For a phone preview, open **Factory → Pair a device → Encrypted relay**. The trial runs on your computer.

In a configured development build, open **Factory → Build queue** to see available calls and requests awaiting a decision. Use `kaos factory team-status --cwd .` for budget details or `kaos factory message-status --cwd .` for delivery and review deadlines.

## Bug fixes and regression tests

We asked Kaos and OpenCode to fix 49 small Python and JavaScript bugs using the same local Qwen3-Coder 30B model. Each request identified the file and described the expected behavior.

**Development retest.** We used the failures to improve Kaos and reran it against all 49 saved OpenCode attempts. The figures measure progress on familiar tasks.

| Harness | Bugs fixed | Fixed with a regression test that caught a second fault | Time per fix | Est. cost per fix |
| --- | ---: | ---: | ---: | ---: |
| Kaos | **98.0%** | **77.6%** | **8.28 s** | **0.1099¢** |
| OpenCode | 73.5% | 24.5% | 85.08 s | 1.1860¢ |

A fix had to pass the project tests and unseen examples. The regression test also had to accept the correct implementation. Both percentages use all 49 tasks. Time and estimated token cost include failed attempts. We ran the model locally and applied the same token prices to both harnesses.

[Compare each task and recompute the scores](benchmarks/matched/paired-results/README.md) · [How Kaos verifies small fixes](docs/project-checks.md#small-bug-fixes)

## Review one Factory build in the 3.11 remote review preview

[Watch how to handle pending chat permissions](https://youtu.be/PGj0NBXbY2g) · [Pair a reviewer](docs/factory-remote-review.md) to inspect a verified diff, discuss the change and revoke access. The [narrated walkthrough](https://youtu.be/JhCBqen_GG4) uses two windows on one computer. In [five local SSH trials](docs/factory-remote-review.md#ssh-trial-on-one-computer), the viewer recovered all three missed status changes after reconnection in every trial. Testing across physical devices is pending.

## What Kaos 3.10 learns from two fixes

A phone retries an upload. Two importers save duplicate photos. After you verify and apply the same API change in both files, Kaos suggests a check. Review both builds before enabling it. When another agent adds a third importer, Kaos checks the edit locally and reports a violation with the file and line.

[![Kaos flags the old call in drop.cjs and checks the repair](website/assets/tutorials/photo-import.webp)](https://youtu.be/mgcuNJKuRrk)

[Run the example](docs/tutorials/photo-import.md) · [Watch the walkthrough](https://youtu.be/mgcuNJKuRrk) · [Check assignments before a build](docs/tutorials/preflight.md) · [How Kaos helped build this release](docs/kaos-builds-kaos.md)

[Feature list](docs/features.md) · [How Factory plans a project](docs/factory-planning.md)

## Conversations in Kaos 3.8

[Paste a screenshot and a request log](docs/tutorials/paste.md) to investigate a duplicate upload. [Edit your question or fork a reply](docs/tutorials/chat-actions.md) to try another approach. The original chat stays available. Both conversations use the same project files.

In a narrow window, open **Panel** to check the agents. Press Escape to return to your conversation.

## Build from a single prompt

Open **Software Factory → Simple**. Describe what should work and choose **Plan and build**. Kaos uses your configured model, checks for a matching pattern, plans assignments and runs the build in temporary copies. Review the patch before applying it. **Advanced** lets you choose the models, assignments, checks and schedule yourself.

Paste up to 4,000 characters into the [project request](docs/factory-patterns.md#run-from-one-prompt). If your brief is longer, Kaos keeps the full text while you edit it.

[How Kaos divides the work](docs/factory-planning.md) · [Paste files, edit a prompt and fork a reply](docs/tutorials/conversation.md)

[Try the tip calculator](https://kaosharness.com/docs#simple-build) · [Watch it run](https://youtu.be/X90bRnZjMTo)

### Check where the project will run

Ask for an iPhone and Android habit tracker. **Run plan** checks both platforms before the first model call. If a simulator is missing, you can set it up and check again, or build without a preview. Kaos keeps the platforms you asked for.

Keep `plan.json` alongside the project. [Check an explicit preview target](docs/factory-results.md) in Advanced, the CLI or MCP.

[![Factory lists an iPhone Simulator and Android Emulator for the same habit tracker](website/assets/factory/phone-plan.webp)](docs/factory-results.md)

[Watch the 58-second walkthrough](https://youtu.be/lDraiqO-AyM) · [Try a web app, model or simulator](docs/factory-results.md)

### Try the game before you apply

The smoke test skipped the multiplayer server. Factory shows that warning above the game. Start a second player in another tab and check that both names appear. Review the files and choose **Apply** to save them.

[Watch the 54-second replay](https://youtu.be/fOZNjpPtehA) · [Follow the steps and check preview support](docs/factory-results.md)

## Which test would catch this bug?

A shipping service charges three credits per parcel with a minimum of nine. For twelve parcels, the old code and the new code both return 36. **Try one parcel.** The old code returns three.

[![Factory suggests cases below, at and above the minimum](website/assets/tutorials/cases.webp)](https://youtu.be/caY03zxhx0Q)

Choose **Check assignments** in Advanced. Edit the suggested cases, then provide an independent acceptance command that enforces your rule. [Run this example](docs/factory-cases.md) · [Watch the walkthrough](https://youtu.be/caY03zxhx0Q)

## How many workers does this need?

One worker can fix a refund calculation. For an offline survey app, the importer and map can start together. A third worker can connect them once both are ready.

[![Factory proposes two parallel assignments followed by Sync](website/assets/factory/worker-plan.webp)](docs/factory-planning.md)

In **Simple**, your model chooses who does what using your request and the project files. In **Advanced**, choose **Suggest plan**, click a name to edit its assignment and change **After** to adjust dependencies. Keep the test that catches duplicate sightings, even when the next plan looks different.

[Try both requests](docs/factory-planning.md) · [Watch the 64-second demo](https://youtu.be/TIF-EUXx7I8) · [Save a reusable pattern](docs/factory-patterns.md)

## Retry the part that failed

[Watch the missing export example](https://youtu.be/BjmRFUG8Hgo) · [Follow the steps](docs/tutorials/missing-export.md)

A bird journal loads correctly but fails when you save a sighting. The journal worker forgot to import the name formatter. Kaos keeps the formatter, retries the journal worker and checks both files together. Enable **Retry once** to allow this within the existing budget.

A different failure can happen before the test even starts. If the test imports `record` and the worker wrote `append_item`, the module loads but the import fails. Kaos can [identify the worker from a direct Python or JavaScript import](docs/factory-recovery.md#when-the-final-test-cannot-import-a-name). The retry message leaves out the test output and the name it expected.

[![Two workers in Kaos, with one retained checkpoint and one successful retry](website/assets/tutorials/recovery.webp)](https://youtu.be/EszPOHLsgbg)

[Set up a retry](docs/factory-recovery.md) · [Watch the scripted example](https://youtu.be/EszPOHLsgbg)

## Test a team queue locally

The [team runner development preview](docs/team-runners.md) shows which builds need review, how many calls are reserved and which check revision is active. You can reproduce a lost worker and an offline rule update with temporary local projects. Hosted access is still under development.

[Try the local mobile review clients](mobile/README.md#dictate-a-review-note). On supported devices you can dictate a note and edit the text before sending it.

[Replay seven revisions in four local projects](docs/team-runners.md#catch-up-before-the-next-approval) and inspect the exact lines each copy flags after reconnecting.

The [messaging pilot](docs/messaging-pilot.md#inspect-an-offline-link) runs sample requests from Slack, Discord, Telegram and WhatsApp through a disposable Factory build. The local queue shows link expiry, waiting messages and [private reply status](docs/messaging-pilot.md#test-a-private-reply-offline). The [loopback listener](docs/messaging-pilot.md#test-a-webhook) accepts private status requests. Real replies require explicit opt-in. Live account testing is pending.

## Design your own Factory workflow

A wildlife survey needs to work offline. Define what a valid sighting looks like, import the **Application state** step from Mobile and tell the second worker to wait for the form. Pin that plan to the survey project. For a different task, choose **Skip patterns for this build**.

[![Two editable assignments for a wildlife survey, with a check for recording without a signal](website/assets/factory/workflow-adapted.webp)](docs/factory-modules.md)

[Watch the field survey walkthrough](https://youtu.be/wC7Viu3uAiQ) · [Build the workflow step by step](docs/factory-modules.md) · [Inspect patterns from the CLI and MCP](docs/factory-modules.md#inspect-from-a-terminal-or-mcp-client)

## Reuse a plan in another project

Your payment service needs to handle duplicate webhooks. So does your subscription service. In **Software Factory → Advanced**, choose **Suggest plan → Save plan as pattern**. Keep the event store and handler in order, replace the payment goal with `{{goal}}` and save the phrase `webhooks`. When you describe the renewal task, Kaos suggests the pattern locally. Review the new assignments and approve the build separately.

[Follow the walkthrough](docs/factory-patterns.md) · [Watch on YouTube](https://youtu.be/sJ1xIsUcIjI) · [Create one from scratch](https://kaosharness.com/docs#patterns)

## Try the Data Science example

In the July example, average forecast error falls, but evening error rises. Factory blocks the candidate before serving. Open **Advanced → Patterns → Data Science → Try UCI example → Try July data** in Kaos 3.12 to inspect the decision.

[![July forecast failed the evening check](website/assets/factory/july.webp)](docs/factory-demand.md)

## Software Factory in Kaos 3.9

[Schedule a fix and review the result](docs/factory-39.md) · [Watch the build](https://youtu.be/-1KsyJFTXXA) · [Watch the rollback](https://youtu.be/oo78RoeOl2U) · [Compare the documented Devin and Kaos workflows](docs/devin-comparison.md)

Link a GitHub issue or [look up a Linear ticket](docs/factory-39.md#link-a-linear-issue-through-mcp) with the same MCP sign-in you use in chat. Give Kaos a trusted plan, a budget and an independent acceptance test. Schedule it for later, watch a GitHub label or [watch specific Linear issues](docs/factory-39.md#watch-specific-linear-issues) for a known regression. When a worker gets stuck, you can reassign its task. If someone edits an unrelated file while you review the patch, Kaos can rerun verification on the new base. Applying the patch and opening a draft PR both require your approval.

A photographer uploads one photo. The server stores it, the response gets lost and the retry creates a duplicate. The smoke test passes. **Kaos counts the saved photos in Chrome and blocks the patch.**

[![Compare the original and corrected upload in the Factory review](website/assets/tutorials/browser-checks.webp)](https://www.kaosharness.com/learn/browser-checks)

Move the upload key outside the retry loop. Now two requests create one photo. Kaos verifies the failure twice, checks the fix twice and saves the scenario when you apply with Automatic learning. The next build in that project runs it again, even with another model.

[Run the photo example](docs/factory-38.md) · [Watch a later regression](https://www.kaosharness.com/learn/browser-replay) · [Resolve conflicting checks](docs/tutorials/rule-review.md)

**Working from GitHub?** Link an open issue, write a trusted acceptance test and review the failing and passing results. A separate approval publishes the reviewed files to a draft pull request. [Follow the issue workflow](docs/factory-38.md#from-github-issue-to-draft).

[![Schedule a build and check its results](media/covers/queue-cover.jpg)](media/queue.mp4)

[Watch the queue example](media/queue.mp4) · [Preview a release and roll it back](media/rollout.mp4) · [Use the CLI](docs/cli-reference.md#factory-scheduling-and-delivery)

### Run several workers

Two festival gates sync three scans. A17, B42, A17. The first fix still counts three guests because it only filters consecutive duplicates. Your acceptance test expects two.

[![Kaos runs two assignments in parallel](website/assets/factory.jpg)](https://www.kaosharness.com/#factory)

1. **Run independent work together.** One worker counts tickets and another calculates remaining capacity. The board worker waits for both patches.
2. **Reject a bad patch.** Kaos runs your acceptance test. If it fails, the retry model you selected gets a fresh copy. Kaos tests the combined result before you can apply it.
3. **Keep the check.** A new regression test has to fail twice before the fix and pass twice after. When a later refactor counts scans again, the worker gets the failing example automatically.

[Watch the narrated walkthrough](https://www.kaosharness.com/#factory) · [Try the festival project](examples/festival) · [Desktop guide](docs/app.md#software-factory) · [CLI](docs/cli-reference.md#kaos-factory) · [MCP](docs/mcp-integration.md#coding-harness-12) · [Desktop updates](docs/app.md#software-updates)

### What happens on the next build?

- **A second edge case.** A gateway adds HTTP 425 to the list of retryable responses. Kaos can add a separate test for 425, verify the original check again and show the new evidence alongside it. The earlier test stays intact.
- **A different model.** Enable routing for a worker and select two models. Kaos compares their results on your acceptance command for similar work in this project. You can inspect the counts before you run.
- **A restart.** Pause a build and reopen it later. Kaos reuses completed patches, checks the project and permissions, finishes remaining assignments and repeats verification before you apply.

[Configure an example plan](https://www.kaosharness.com/developers#plan) · [How routing works](docs/app.md#choose-a-model-from-past-results) · [Resume from a checkpoint](docs/app.md#pause-and-resume)

### Factory on 40 new Python requests

Factory 3.9 passed 80.0% of the cases, up from 73.3% in 3.8. It used 63.1% fewer tokens per successful change, including tokens spent on failures.

| Factory | Passed | Tokens per pass ↓ | Team replay | Median attempt |
| --- | ---: | ---: | ---: | ---: |
| 3.8 | 73.3% | 4,907 | 71.7% | 44.5 s |
| 3.9 | 80.0% | 1,812 | 79.2% | 25.8 s |

We ran each request from three starting points, giving each version 120 attempts with the same local Qwen3.8 27B model and automatic learning. A pass requires the project tests, separate examples the worker never saw and changes to exactly the requested files.

Team replay counts cases where a shared check flagged the original bug in a fresh clone and stayed quiet on the working code. The percentage includes all attempts, even those that failed or produced no check.

[See the paired results, misses and limitations](benchmarks/factory/december-results.md)

### Factory on 40 feature requests

We tried each request with three different starting implementations. Each workflow ran the same 120 variants with local Qwen3.8 27B. **Correct** means the project tests and independent examples passed. **Exact scope** also requires changes to just the requested source and test files. Time covers all attempts, including failures.

| Kaos workflow | Correct | Correct with exact scope | Median time |
| --- | ---: | ---: | ---: |
| 3.7.1 single agent | 70.8% | 18.3% | 266.3 s |
| 3.7.1 Swarm | 5% | 5% | 154.4 s |
| 3.8 Factory, learning off | 85% | 85% | 127.2 s |
| 3.8 Factory, automatic learning | 77.5% | 73.3% | 63.3 s |

Factory with learning off passed the most tasks. Automatic learning was faster and saved checks on 77 of its 88 exact passes. We imported those checks into fresh clones. All 77 caught the original fault when we restored it. None flagged the working code.

These are small generated Python projects. Each run had eight model calls, including Swarm planning. Local jobs shared one Mac. [Inspect the attempts and replay results](benchmarks/factory/README.md#feature-matrix).

### Factory regression run

We reran both releases on 16 small Python projects with the same local Qwen3.8 27B model. Each project has two bugs. A project passes when its tests and separate examples for both functions pass. We then bring back each bug separately with the generated tests removed.

| Factory | Projects passed | Returning bugs identified | Total tokens | Median time per project |
| --- | ---: | ---: | ---: | ---: |
| Kaos 3.7.1 | 81.25% | 81.25% | 124,684 | 124.37 s |
| Kaos 3.8.0 | 93.75% | 93.75% | 39,932 | 87.06 s |

Kaos 3.8 passed 15 projects and identified 30 of 32 returning bugs. Both versions applied a cap to an exponent instead of the final delay. These are familiar tasks with one run per version. Other jobs shared the local model, so timings do not isolate the effect of the changes. [Inspect the runs and missed case](benchmarks/factory/README.md#kaos-38-regression-run).

### Earlier factory vs. single-agent benchmark

We ran 16 small Python projects with two bugs each on the same local Qwen3.8 27B model. Six projects came from the preview and ten were new. A project had to pass its own tests and separate examples for both bugs. We then removed the generated tests and brought back one bug at a time.

| Workflow | Projects passed | Returning bugs identified | Total tokens | Median project time |
| --- | ---: | ---: | ---: | ---: |
| Kaos 3.5 single agent | 87.5% | 50% | 768,864 | 158.2 s |
| Kaos 3.6 factory | 87.5% | 87.5% | 187,637 | 41.3 s |

Saved checks identified 28 of 32 returning bugs in the factory and 16 in the single agent. The factory used 75.6% fewer tokens. We supplied the assignments and ran four projects at a time on one Mac. Times include verification. They exclude planning and human review. This is a development benchmark with one run per project and workflow.

[Inspect each run, limitations and reproduction steps](benchmarks/factory/README.md)

## Can a new session recover the fix?

We gave each agent the same 12 bugs to fix. Then we brought each bug back twice. In a new session we asked for a refactor without mentioning the bug. **The score is the percentage of 24 refactors that fixed the bug again.**

| Harness | Same model for both | Harness retention | Kaos 3.4.1 retention |
| --- | --- | ---: | ---: |
| Codex CLI | GPT-6.1 Terra | 20.8% | 75% |
| Claude Code | Sonnet 5.5 | 8.3% | 91.7% |
| OpenHands SDK | Qwen3.8 27B | 8.3% | 79.2% |
| OpenCode | Qwen3.8 27B | 0% | 79.2% |

Compare the two percentages in each row. Each pair used the same model on the same projects. Half the refactors included the tests from the first fix. The two Qwen rows share the same Kaos run.

[Inspect each submission](benchmarks/branch_retention/extended.json) · [Replay the grades](benchmarks/branch_retention/README.md)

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

We used a development build of Kaos. In a follow-up with a 60-step limit for both harnesses, Kaos finished 73.3% of fixes and OpenHands finished 86.7%. [See both runs](benchmarks/matched/README.md#follow-up-on-the-same-15-projects).
<!-- end matched -->

Time and estimated cost per fix include failed attempts. We divided each total by the number of correct fixes. The model ran locally. We applied the same reference rates to all input and output tokens. These small projects measure one model on one machine.

[See timings and token counts](benchmarks/matched/results.json) · [Reproduce all 75 runs](benchmarks/matched/README.md)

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

**When the requirement changes** · In the [team sync preview](docs/project-checks.md#when-a-team-changes-a-requirement), a reviewed removal reaches older branches after a fetch and sync. If two people shared the same check, Kaos keeps running it once until the last reviewed copy is withdrawn. A replacement check waits for its reviewed definition to reach the checkout. If Git cannot read the full review, Kaos keeps your current checks and shows a warning in Team.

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

Starting with Desktop 3.14.6, click [Restart to update](docs/app.md#software-updates) at the top right when a compatible update is ready. Kaos reopens your conversation with unsent text in place.

Upgrading from 3.9 or earlier requires the latest full installer once. Bring Git and a signed-in coding agent, API key or local model. Python is included. Both Mac installers are signed with Developer ID and notarized by Apple. The [download page](https://www.kaosharness.com/download) recommends a build when it can identify your Mac. On M-series Macs, choose Apple silicon. If macOS blocked an earlier 3.7.0 copy, [download the updated installer](https://www.kaosharness.com/download) and replace Kaos in Applications. The Windows installer is unsigned, and ordinary Windows shell commands run without a sandbox. [Installation and limitations](docs/app.md#install) · [Release checksums](https://github.com/canivel/kaos/releases/latest)

[Connect a custom MCP server](docs/app.md#add-a-custom-mcp-server) from the top of the Connectors panel. Authorize in your browser, check the available tools and start a new chat.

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
| Find out why a change happened | [Session history](docs/app.md#a-conversation) records calls, edits and test outcomes. Inspect a diff after an interruption, undo a turn or trace a check to the correction that created it. |
| Compare two solutions | [Consensus](docs/harness.md#consensus) runs agents in separate Git worktrees. Your tests help decide which change to keep. |

Kaos works with Claude Code, Codex, Gemini CLI, Copilot, opencode and OpenHands. You can also run the Kaos agent with its own tools on a model you choose. [Agent setup](docs/harness.md#bring-your-own-agent)

## Run models in parallel

[![Two GPT workers and one Claude worker on a dashboard](docs/assets/parallel-agents.png)](https://www.kaosharness.com/#agents)

[Watch the incident dashboard demo](https://www.kaosharness.com/#agents) · [Set up parallel agents and dictation](docs/app.md)

Two GPT workers calculate latency and remove email addresses while Claude groups open alerts. Each works in a separate Git checkout. Kaos combines their changes and runs the project test. Simple view shows chat and worker progress. Advanced view adds tool calls and commands.

## What the checks can prove

In the [earlier comparison](benchmarks/project_checks/README.md), an agent used the right helper but marked every recipient as enabled. A syntax check passed. A generated test now catches that specific mistake by checking who receives the message. We published the [coverage comparison and its limitations](benchmarks/regression_checks/README.md), including a missed JSON regression.

[Read all 16 trials](benchmarks/project_checks/README.md) · [Earlier Claude Code comparisons](benchmarks/terminal_bench/dev/README.md) · [Methods and limits](benchmarks/matched/README.md)

## Earlier terminal tasks

The [three-task Sonnet study](benchmarks/terminal_bench/dev/speed-2026-12-12.md) used experimental profiles on Terminal-Bench 2 development tasks. It used different verification settings from the 15-bug comparison. The [local runs](benchmarks/terminal_bench/dev/loops-2026-12-12.md) include failures and a separate test of learning across sessions.

## Build with Kaos

The [Python runtime](docs/runtime.md) provides isolated agent filesystems, checkpoints, a local SQLite journal and 74 MCP tools. Start with `kaos demo --print` to explore the runtime without a model.

[Developer reference](docs/README.md#developer-reference) · [Architecture](docs/architecture.md) · [Examples](examples/) · [Credits and citations](docs/credits.md) · [MIT license](LICENSE)
