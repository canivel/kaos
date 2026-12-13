# Can a new session recover the fix?

December 13, 2026 · [Inspect the submitted code](https://www.kaosharness.com/retention)

With Sonnet 5.5, Kaos 3.4.1 recovered **5 of 8** regressions in a retest. Claude Code recovered **3 of 8**. Both fixed all four bugs the first time.

| Sonnet 5.5 | Initial fixes | Older branch | Tests kept | Recovered |
| --- | ---: | ---: | ---: | ---: |
| Kaos 3.4.1 · retest | 4/4 | 2/4 | 3/4 | **5/8** |
| Kaos 3.4.0 | 4/4 | 1/4 | 3/4 | **4/8** |
| Claude Code | 4/4 | 0/4 | 3/4 | **3/8** |

We reintroduced each bug twice, once on an older branch and once with any tests the agent had added. The new prompt asked for a refactor without repeating the rule. We ran each configuration once. We used the first results to improve Kaos, then retested on the same four projects.

An invoice came to 8½ cents after a discount. The customer wanted half cents rounded up. A later refactor rounded down to 8 cents and passed the branch’s tests. Kaos replayed the missing test in a temporary copy and asked Sonnet to fix the code. The next run returned 9 cents.

## How we ran the four new projects

We chose [four projects](fresh.json) after shipping 3.4.0. We wrote the [independent probes](protocol.py) and prompts before the first model calls and kept them unchanged. Each project has one original bug and two related refactors. We used the same directories and Git history within a configuration, with a fresh session per request. We created new directories and project state for the retest. Each refactor starts with the same faulty implementation. The older branch has the original smoke test. The other branch keeps the tests delivered with the first fix, which differ by agent. A recovery requires normal completion, a passing project suite and a passing independent probe.

Both harnesses used Sonnet 5.5. Claude Code 2.1.337 used a fresh CLI invocation with edit and test permissions. Kaos used its native agent, automatic learning, an offline workspace and a configured project verifier. Each turn had a 300-second limit. The harnesses supply their own instructions, tools and verification steps. Tests and Git history can also explain a recovery. We did not compare elapsed time.

| Project | What the probe checks | What changed on both branches |
| --- | --- | --- |
| Invoice | Apply a 15% discount and round half cents up | Rounding to even can charge one cent less |
| Labels | Trim whitespace, deduplicate ignoring case, keep first spelling | The new code treats upper and lower case as different labels |
| Calendar | Start the fiscal year April 1 in UTC, including timestamps with offsets | The boundary moved to July |
| Playlist | Count a two-second gap between songs | The gap fell to one second |

## What failed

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

To run your own agent, start with a new path. After each prepare step, send the printed prompt to the agent in that directory. Run grade before preparing the next phase. Use a new task each time. Repeat with backoff, invoice, calendar, labels or playlist in a different folder. The replay covers 36 new outputs and 42 earlier outputs.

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
