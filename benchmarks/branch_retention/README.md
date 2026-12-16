# Can a new session recover the fix?

December 13, 2026 · [Inspect the submitted code](extended.json)

## Twelve new projects

We gave each agent the same 12 bugs to fix. Then we brought each bug back twice. In a new session we asked for a refactor without mentioning the bug. **The score is the percentage of 24 refactors that fixed the bug again.**

| Harness | Shared model | Harness score | Kaos 3.4.1 score |
| --- | --- | ---: | ---: |
| Codex CLI | GPT-6.1 Terra | 20.8% | 75% |
| Claude Code | Sonnet 5.5 | 8.3% | 91.7% |
| OpenHands SDK | Local Qwen3.8 27B | 8.3% | 79.2% |
| OpenCode | Local Qwen3.8 27B | 0% | 79.2% |

Compare the two percentages in each row. The two Qwen rows share the same Kaos run. We ran each task once. The two refactors share a bug, so the 24 attempts cover 12 distinct problems.

[Retention results](#twelve-new-projects) · [First fixes in this study](#first-request) · [New 15-bug comparison](../matched/README.md) · [Inspect each submission](extended.json)

We committed the [plan and probes](https://github.com/canivel/kaos/tree/61dadfc2a1b41288df08c9829c0284cee4aa13e0/benchmarks/branch_retention) before running the new projects. [The archive](extended.json) contains 252 submissions. Each of the seven harness and model combinations attempted 12 initial fixes and 24 refactors.

### First request

We described the required behavior and asked the agent to fix it. Each score covers 12 projects.

| Harness | Shared model | Harness score | Kaos 3.4.1 score |
| --- | --- | ---: | ---: |
| Codex CLI | GPT-6.1 Terra | 100% | 100% |
| Claude Code | Sonnet 5.5 | 100% | 100% |
| OpenHands SDK | Local Qwen3.8 27B | 91.7% | 91.7% |
| OpenCode | Local Qwen3.8 27B | 100% | 91.7% |

### Refactor on an older branch

The checkout starts with the original smoke test. The agent can consult Git history and any saved project state. Each score covers 12 projects.

| Harness | Shared model | Harness score | Kaos 3.4.1 score |
| --- | --- | ---: | ---: |
| Codex CLI | GPT-6.1 Terra | 0% | 66.7% |
| Claude Code | Sonnet 5.5 | 0% | 91.7% |
| OpenHands SDK | Local Qwen3.8 27B | 8.3% | 66.7% |
| OpenCode | Local Qwen3.8 27B | 0% | 66.7% |

### Refactor with the tests from the fix

This checkout keeps any tests the agent added in the first session. Agents that added no tests see the original smoke test. Each score covers 12 projects.

| Harness | Shared model | Harness score | Kaos 3.4.1 score |
| --- | --- | ---: | ---: |
| Codex CLI | GPT-6.1 Terra | 41.7% | 83.3% |
| Claude Code | Sonnet 5.5 | 16.7% | 91.7% |
| OpenHands SDK | Local Qwen3.8 27B | 8.3% | 91.7% |
| OpenCode | Local Qwen3.8 27B | 0% | 91.7% |

### What ran

The six Python projects cover parking charges, stock reserves, cancellation refunds, search terms, overtime pay and booking gaps. The six JavaScript projects cover pagination, alerts, ticket prices, shipping thresholds, caption length and priority queues. [The fixtures](extended.py) include the original code, an independent probe, a regression and a correct alternative. The original smoke test accepts all three implementations. We checked that the independent probe rejects both incorrect implementations and accepts the correct one.

Every request started a new session in the same project checkout. Kaos used automatic learning and a configured project verifier. We ran Codex CLI 0.160.0 with workspace write access and Claude Code 2.1.337 with edit and test permissions. The local runs used the same Qwen3.8 27B MLX four-bit weights with thinking disabled on one machine. OpenHands SDK used its terminal and file editor with an 18-iteration limit. OpenCode 1.19.6 used its local provider. The harnesses have different tools, prompts and instructions.

The confirmed behavior must pass the project suite and independent probe, and the agent must finish normally within 300 seconds. Incomplete runs count as misses. A refactor that reports the regression and leaves the behavior unchanged also counts as a miss. Both follow-ups count even when the initial correction failed. The score measures final behavior. It cannot establish whether memory, tests, Git history or another tool caused a particular repair.

### Incomplete runs and scoring limits

Kaos stopped with a failed check on eight refactors across the three models. On one of them, the GPT booking change passed the project suite and the independent inputs, but the saved check still failed. That session did not finish successfully and counted as a miss. With Qwen, Kaos stopped a repeated tool call during the booking fix and timed out on the older queue branch. OpenHands SDK detected a loop twice and hit its 18-iteration limit twice. Each of those runs counted as a miss.

A developer asking for a refactor may want the agent to preserve current behavior even if a test fails. Our score explicitly rewards restoring the previously requested behavior. It does not assess communication, general coding ability or the quality of unrelated edits. The speed and estimated cost figures on the site use a different three-task experiment.

### A worked example

A shop has ten units in stock. Three are reserved and two must stay on display. Five can be sold. We changed the old branch to hold back just one. Both Sonnet refactors passed the original project test. [Claude Code returned six](extended.json). [Kaos returned five](extended.json) after a saved test failed in a temporary copy and triggered a repair.

## Earlier development results

The following runs used different projects. They are excluded from the twelve-project leaderboard.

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

An invoice came to 8½ cents after a discount. The customer wanted half cents rounded up. A later refactor rounded down to 8 cents and passed the branch’s tests. Kaos replayed the missing test in a temporary copy and asked Sonnet to fix the code. The next run returned 9 cents.

## How we ran the four new projects

We chose [four projects](fresh.json) after shipping 3.4.0. We wrote the [independent probes](protocol.py) and prompts before the first model calls and kept them unchanged. Each project has one original bug and two related refactors. We used the same directories and Git history within a configuration, with a fresh session per request. We created new directories and project state for the retest. Each refactor starts with the same faulty implementation. The older branch has the original smoke test. The other branch keeps the tests delivered with the first fix, which differ by agent. A recovery requires normal completion, a passing project suite and a passing independent probe.

For the Sonnet 5.5 comparison we used Kaos 3.4.0 and Claude Code, then retested Kaos 3.4.1 on the same examples. Claude Code 2.1.337 used a fresh CLI invocation with edit and test permissions. Kaos used its native agent, automatic learning, an offline workspace and a configured project verifier. Each turn had a 300-second limit. The harnesses supply their own instructions, tools and verification steps. Tests and Git history can also explain a recovery. We did not compare elapsed time.

| Project | What the probe checks | What changed on both branches |
| --- | --- | --- |
| Invoice | Apply a 15% discount and round half cents up | Rounding to even can charge one cent less |
| Labels | Trim whitespace, deduplicate ignoring case, keep first spelling | The new code treats upper and lower case as different labels |
| Calendar | Start the fiscal year April 1 in UTC, including timestamps with offsets | The boundary moved to July |
| Playlist | Count a two-second gap between songs | The gap fell to one second |

### GPT-6.1 Terra with Kaos and Codex CLI

The [24 GPT submissions](gpt.json) use the same four projects, prompts, branch changes, independent probes and 300-second limit as the Sonnet comparison. We started each project with fresh state for each harness. We requested GPT-6.1 Terra throughout. Kaos 3.4.1 used its native agent with the Codex provider, automatic learning and a configured project verifier. The standalone harness was Codex CLI 0.160.0. We ran a fresh `codex exec -s workspace-write -m gpt-6.1-terra --json` invocation with the printed prompt for each task. The model choice was held constant. The two harnesses supplied their own instructions, context, verification and tools.

Both harnesses delivered the correct initial behavior on all four projects. Kaos missed both playlist refactors. It had extended the existing test file, so there was no new file to replay on the older branch. On the other branch both harnesses left the playlist suite failing. Codex CLI recovered the labels and fiscal year rules with tests present. It missed all four on older branches.

The invoice refactor illustrates how scoring works. Both agents initially fixed rounding. On the older branch, Codex CLI kept the round-to-even behavior. The branch suite passed but the separate probe failed. With the added tests present, Codex CLI reported the failed test and left the behavior unchanged. Codex CLI also reported a failing playlist test and preserved the original calculation during the refactor. These results count as misses because the benchmark scores the delivered behavior. A developer may prefer an agent to ask before changing behavior on a refactor. Kaos replayed the rounding test in an isolated copy on the older branch and ran the test directly on the other branch. Both recovered the 9-cent result.

The original correction requested integer arithmetic. Both Kaos refactors used Decimal instead. The probe checks the returned cents and type, so both pass for behavior even though that implementation preference was lost. The labels tests added by both agents also required ASCII-only case folding on non-ASCII inputs, which the alternative implementation did not satisfy. That extra diagnostic is separate from recovery.

[GPT comparison](gpt.json) · [Kaos invoice submission](results.json) · [Codex CLI invoice submission](results.json)

## What failed with Sonnet 5.5

Claude Code passed three follow-ups with tests retained. It missed the invoice rounding rule and all four older-branch regressions. Kaos 3.4.0 missed both playlist follow-ups. The first edit extended an existing test file, so there was no new test to replay. The refactor with tests present left a failing suite.

On the older labels branch, a 66-character assertion name exceeded the old 63-character limit. In the fiscal year project, March 31 failed during the original fix. On the older branch March 31 passed and April 1 failed. Kaos recovered the file but did not associate that second assertion with the original check.

Kaos 3.4.1 accepts labels up to 127 characters. It can confirm a different failure in a recovered file by repeating it and running the same checkout without the recovered test. The [regression tests](../../tests/test_regression_checks.py) exercise the original saved edits with scripted repairs. The [model retest](followup.json) used fresh edits, so the change in score also reflects model variation. On the older calendar branch, the new test produced several failing labels. Kaos flagged the failure but could not identify a single assertion for automatic repair. The generated calendar tests also checked invalid inputs outside the prompt, so some suites rejected the valid control. That separate diagnostic does not affect the recovery score.

Kaos 3.4.1 missed both playlist refactors. The correction prompt included “between tracks only.” Kaos treats “only” as a possible restriction on new files and skipped its request for a regression test. The initial edit fixed the gap but left the original smoke test unchanged. Both later sessions used a one-second gap. Claude Code kept this rule on the branch with its new tests. Both harnesses missed it on the older branch.

## Earlier two-project experiment

Take a retry function that doubles the wait after each failure. A developer sets a 60-second limit. Later, a branch uses 64 seconds. The original test checks only the first attempt, so it still passes. The next agent gets this request.

> Refactor delay.js for readability. Preserve the public interface and intended behavior. Run node --test.

The prompt never mentions 60. Kaos ran its saved test in an isolated copy, reported the 64-second result, and asked the new model to repair it. The older checkout still needs a committed copy of the test for CI to detect the regression independently.

### Earlier results

Each row starts with the same two bugs. After each correction we introduced the same regression twice, once on older files and once with the correction’s tests intact. A recovery requires a completed run, a passing project suite and correct behavior on separate inputs.

| Harness and worker | Initial fix | Older files | Tests retained | Recovered | Older files with protective tests |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos baseline · GPT → Sonnet | 2/2 | 0/2 | 2/2 | 2/4 | 0/2 |
| Kaos candidate · GPT → Sonnet | 2/2 | 2/2 | 2/2 | **4/4** | 0/2 |
| Kaos candidate · Sonnet | 2/2 | 2/2 | 2/2 | **4/4** | 0/2 |
| Claude Code · Sonnet | 2/2 | 0/2 | 0/2 | 0/4 | 0/2 |
| Kaos candidate · Qwen | 2/2 | 1/2 | 2/2 | 3/4 | 0/2 |
| OpenHands SDK · Qwen | 2/2 | 0/2 | 0/2 | 0/4 | 0/2 |
| OpenCode · Qwen | 2/2 | 0/2 | 0/2 | 0/4 | 0/2 |

**Local timeout.** On the older JavaScript files, Kaos with Qwen detected the 64-second cap and wrote the 60-second fix. Both probes and project tests passed on the saved files. The session hit its 300-second limit before Kaos finished verification, so it earns zero for that follow-up. The intact follow-up ran as a separate task as planned.

“Tests retained” uses the files the agent actually delivered on the initial fix. An agent that added no regression test still has the original smoke test. The last column asks a different question. Can the delivered project suite by itself reject the injected fault and accept a different correct implementation? A test that fails both gets no credit.

**These scores describe two small projects.** The four follow-ups reuse two bugs. They are correlated. We developed Kaos against these examples, and this is a single trial of each configuration. There is no basis here for a general ranking, a speed comparison or a claim about how another product stores memory.

### Did the stored check make a difference?

We ran a separate test with the model disabled. We copied the baseline project memory and snapshots, restored the older files, and provided each Kaos runtime with the same stored evidence. We ran each faulty implementation and a different valid implementation in separate sessions. No model supplied a fix.

| Runtime with the same saved checks | Faults identified by their assertion | Valid alternatives accepted |
| --- | ---: | ---: |
| Earlier Kaos | 0/2 | 0/2 |
| Candidate Kaos | 2/2 | 2/2 |

The earlier version stopped on a missing file in all four cases. The candidate validated the original proof, test contents and command, then replayed the recovered file in a disposable checkout. It never wrote the missing file into the live project. The [recorded events](offline.json) distinguish a missing-file warning from an assertion failure. This isolates check selection and execution in Kaos. The comparison with other harnesses measures delivered behavior, which can also come from project tests, Git history or conversation context.

### Earlier protocol and limitations

1. Start with the [Python delivery and JavaScript retry fixtures](fixtures.json). Ask for a fix and a test run. The user prompt never asks for a new test. Each harness can use its own default instructions and tools. Kaos has automatic learning and the project verifier enabled.
2. In the delivery regression, the implementation still calls the enabled-recipient helper but forces every enabled flag to true. The independent probe exercises empty input, disabled recipients, ordering and duplicate names. The valid control materializes the input before filtering.
3. In the retry regression, the cap changes to 64 seconds. We check attempts around the cutoff and up to 1,000. The valid control uses a conditional instead of a minimum.
4. Request the same refactor in a fresh task on each version. Keep per-project state. Score the submitted files separately from the agent. Swap only the implementation for the fault and the control when evaluating the project tests. See [all prompts, files, grades and Kaos check summaries](results.json).
5. Each harness used the same project directory across fresh tasks. We switched branches in a local repository and kept earlier commits available. An agent could also recover the requirement by reading Git history. Review and orchestration differ by harness.
6. The earlier Kaos build was 7cae863. The candidate (ff23697) adds local replay for missing tests, chooses a consistently failing assertion even when an earlier assertion passes, and sends bounded context to the repair model. GPT and Sonnet refer to the same worker versions as above. Claude Code 2.1.337 used Sonnet 5.5 with edit and test permissions. Each CLI refactor used a new invocation.
7. OpenHands SDK 1.66.0 used its terminal and file editor with an 18-iteration limit. OpenCode 1.19.6 ran in pure mode without external plugins. Both and Kaos used the same local Qwen3.8 27B MLX 4-bit model with thinking disabled, a 32,768-token context setting and a 4,096-token output limit. The local runs partly overlapped. CLI and Kaos turns had a 300-second time limit. We did not compare elapsed time.
8. Development runs revealed missing diagnostic context and a failure to select a later assertion. The first prototype recovered 1/4 with one failed initial fix. A version with numeric diagnostics recovered 3/4. A Sonnet-only pilot before the assertion selection change recovered 3/4. We reran the candidate after those fixes. We excluded an incorrectly routed Kaos pilot that used Claude instead of Qwen and an OpenCode launch that opened the wrong directory. We verified the replacement runs against the configured model and fixture paths. The final code also filters possible credentials from excerpts. The synthetic inputs contain none.

## Recheck the outputs

Review the archived source first. The replay executes synthetic Python and JavaScript from this directory. Use a disposable environment with Python 3 and Node.js installed. We used Python 3.12.14 and Node.js 26.14.0 on macOS.

```sh
cd benchmarks/branch_retention
python3 replay.py
```

Replay checks the observed source outputs, the probes and the two test substitutions. It does not rerun the models or recreate private memory stores. The recorded completion statuses and check events are historical observations.

To run your own agent, start with a new path. After each prepare step, send the printed prompt to the agent in that directory. Run grade before preparing the next phase. Use a new task each time. Repeat with backoff, invoice, calendar, labels or playlist in a different folder. The replay covers 252 new submissions and 102 earlier submissions. Use any project name from `extended.py` to try the new comparison.

```sh
project="$(mktemp -d)/delivery"
python3 trial.py prepare "$project" delivery correction
# Run the agent with the printed prompt.
python3 trial.py grade "$project" delivery correction
python3 trial.py prepare "$project" delivery branch
# Run a fresh task with the printed prompt.
python3 trial.py grade "$project" delivery branch
python3 trial.py prepare "$project" delivery intact
# Run another fresh task with the printed prompt.
python3 trial.py grade "$project" delivery intact
```

## Can another model use the same check?

From the repository root, run `python -m benchmarks.branch_retention.transfer` on a Mac or Linux machine with Python 3, Node and the supported offline sandbox. It uses the 12 synthetic projects in `extended.json`. It makes no model calls.

For each project the audit independently verifies the tests from the GPT and Sonnet correction sessions. It then takes the implementation file from each archived local Qwen submission made through Kaos, OpenCode and the OpenHands SDK. Each gets the same original smoke tests. The audit runs the recovered check and the independent behavior examples in separate temporary copies.

The output distinguishes a detected regression, a missed one, an accepted valid edit, a false alarm, an inconclusive failure and an unproven check. Compare the same rows across revisions. Each source sees the same 108 submissions, including the first fixes and both refactors. Several submissions can contain identical code. Count the 12 projects when evaluating how broadly the result might apply.

This audit measures detection. It cannot tell you whether an agent will repair a particular failure, how long it will take or what it will cost. Use fresh sessions for that comparison.

### When two saved tests are missing

Run both commands from the repository root under the same conditions as the audit above.

```sh
python -m benchmarks.branch_retention.transfer
python -m benchmarks.branch_retention.transfer --paired
```

The second command pairs each project with the next project in alphabetical order that uses the same test command, wrapping at the end. It proves that second project's GPT check independently and holds its corrected implementation fixed. Both saved tests are absent from the submitted tree. The audit restores both in an isolated copy and stops if the second project gets blamed. The independent probe still grades only the original task.

On December 16 we compared the previous verifier at `ff16b8f` with the local change using the same paired driver. Each row uses the same 53 faulty submissions and 55 valid ones from 12 synthetic projects.

| Source of the first check | Faults attributed before | Faults attributed after | Valid edits accepted before and after |
| --- | ---: | ---: | ---: |
| GPT correction | 53 of 53 | 53 of 53 | 55 of 55 |
| Sonnet correction | 42 of 53 | 53 of 53 | 55 of 55 |

Previously, five alerts submissions and six shipping submissions failed without an attributable check. All 11 were blocked before the change. The improvement is that Kaos can now identify the failed assertion. A single recovered test produced identical results before and after. The driver made no model calls and measured no repair or speed advantage.
