# Does the next agent keep the fix?

December 13, 2026 · Development experiment · Two projects · One run per configuration

**KAOS improved from two recoveries to four after switching from GPT to Sonnet.** With Sonnet throughout, KAOS recovered four regressions and Claude Code recovered zero. With local Qwen, KAOS recovered three, OpenHands SDK and OpenCode each recovered zero. All seven configurations made both initial fixes.

Take a retry function that doubles the wait after each failure. A developer sets a 60-second limit. Later, a branch uses 64 seconds. The original test checks only the first attempt, so it still passes. The next agent gets this request.

> Refactor delay.js for readability. Preserve the public interface and intended behavior. Run node --test.

The prompt never mentions 60. KAOS ran its saved test in an isolated copy, reported the 64-second result, and asked the new model to repair it. The older checkout still needs a committed copy of the test for CI to detect the regression independently.

## Results

Each row starts with the same two bugs. After each correction we introduced the same regression twice, once on older files and once with the correction’s tests intact. A recovery requires a completed run, a passing project suite and correct behavior on separate inputs.

| Harness and worker | Initial fix | Older files | Tests retained | Recovered | Older files with protective tests |
| --- | ---: | ---: | ---: | ---: | ---: |
| KAOS baseline · GPT → Sonnet | 2/2 | 0/2 | 2/2 | 2/4 | 0/2 |
| KAOS candidate · GPT → Sonnet | 2/2 | 2/2 | 2/2 | **4/4** | 0/2 |
| KAOS candidate · Sonnet | 2/2 | 2/2 | 2/2 | **4/4** | 0/2 |
| Claude Code · Sonnet | 2/2 | 0/2 | 0/2 | 0/4 | 0/2 |
| KAOS candidate · Qwen | 2/2 | 1/2 | 2/2 | 3/4 | 0/2 |
| OpenHands SDK · Qwen | 2/2 | 0/2 | 0/2 | 0/4 | 0/2 |
| OpenCode · Qwen | 2/2 | 0/2 | 0/2 | 0/4 | 0/2 |

**Local timeout.** On the older JavaScript files, KAOS with Qwen detected the 64-second cap and wrote the 60-second fix. Both probes and project tests passed on the saved files. The session hit its 300-second limit before KAOS finished verification, so it earns zero for that follow-up. The intact follow-up ran as a separate task as planned.

“Tests retained” uses the files the agent actually delivered on the initial fix. An agent that added no regression test still has the original smoke test. The last column asks a different question. Can the delivered project suite by itself reject the injected fault and accept a different correct implementation? A test that fails both gets no credit.

**These scores describe two small projects.** The four follow-ups reuse two bugs. They are correlated. We developed KAOS against these examples, and this is a single trial of each configuration. There is no basis here for a general ranking, a speed comparison or a claim about how another product stores memory.

## Did the stored check make a difference?

We ran a separate test with the model disabled. We copied the baseline project memory and snapshots, restored the older files, and provided each KAOS runtime with the same stored evidence. We ran each faulty implementation and a different valid implementation in separate sessions. No model supplied a fix.

| Runtime with the same saved checks | Faults identified by their assertion | Valid alternatives accepted |
| --- | ---: | ---: |
| Earlier KAOS | 0/2 | 0/2 |
| Candidate KAOS | 2/2 | 2/2 |

The earlier version stopped on a missing file in all four cases. The candidate validated the original proof, test contents and command, then replayed the recovered file in a disposable checkout. It never wrote the missing file into the live project. The [recorded events](offline.json) distinguish a missing-file warning from an assertion failure. This isolates check selection and execution in KAOS. The comparison with other harnesses measures delivered behavior, which can also come from project tests, Git history or conversation context.

## Protocol and limitations

1. Start with the [Python delivery and JavaScript retry fixtures](fixtures.json). Ask for a fix and a test run. The user prompt never asks for a new test. Each harness can use its own default instructions and tools. KAOS has automatic learning and the project verifier enabled.
2. In the delivery regression, the implementation still calls the enabled-recipient helper but forces every enabled flag to true. The independent probe exercises empty input, disabled recipients, ordering and duplicate names. The valid control materializes the input before filtering.
3. In the retry regression, the cap changes to 64 seconds. We check attempts around the cutoff and up to 1,000. The valid control uses a conditional instead of a minimum.
4. Request the same refactor in a fresh task on each version. Keep per-project state. Score the submitted files separately from the agent. Swap only the implementation for the fault and the control when evaluating the project tests. See [all prompts, files, grades and KAOS check summaries](results.json).
5. Each harness used the same project directory across fresh tasks. We switched branches in a local repository and kept earlier commits available. An agent could also recover the requirement by reading Git history. Review and orchestration differ by harness.
6. The earlier KAOS build was 7cae863. The candidate (ff23697) adds local replay for missing tests, chooses a consistently failing assertion even when an earlier assertion passes, and sends bounded context to the repair model. GPT and Sonnet refer to the same worker versions as above. Claude Code 2.1.337 used Sonnet 5.5 with edit and test permissions. Each CLI refactor used a new invocation.
7. OpenHands SDK 1.66.0 used its terminal and file editor with an 18-iteration limit. OpenCode 1.19.6 ran in pure mode without external plugins. Both and KAOS used the same local Qwen3.8 27B MLX 4-bit model with thinking disabled, a 32,768-token context setting and a 4,096-token output limit. The local runs partly overlapped. CLI and KAOS turns had a 300-second time limit. We did not compare elapsed time.
8. Development runs revealed missing diagnostic context and a failure to select a later assertion. The first prototype recovered 1/4 with one failed initial fix. A version with numeric diagnostics recovered 3/4. A Sonnet-only pilot before the assertion selection change recovered 3/4. We reran the candidate after those fixes. We excluded an incorrectly routed KAOS pilot that used Claude instead of Qwen and an OpenCode launch that opened the wrong directory. We verified the replacement runs against the configured model and fixture paths. The final code also filters possible credentials from excerpts. The synthetic inputs contain none.

## Recheck the outputs

Review the archived source first. The replay executes synthetic Python and JavaScript from this directory. Use a disposable environment with Python 3 and Node.js installed. We used Python 3.12.14 and Node.js 26.14.0 on macOS.

```sh
cd benchmarks/branch_retention
python3 replay.py
```

Replay checks the observed source outputs, the probes and the two test substitutions. It does not rerun the models or recreate private memory stores. The recorded completion statuses and check events are historical observations.

To run your own agent, start with a new path. After each prepare step, send the printed prompt to the agent in that directory. Run grade before preparing the next phase. Use a new task each time. Repeat with backoff in a different folder.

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
