# How often did Factory finish a correct change?

Private Kaos 4.0 evaluation, December 17. We gave each harness the same nine new two-file projects, five in Python and four in JavaScript. Four projects started with a bug. Five needed a new implementation.

**Kaos finished seven projects correctly. Six passed without a disputed prediction.** OpenCode and OpenHands each finished five correctly. A developer who retrieved source files after an unsuccessful exit would have had more working solutions from both competing harnesses.

## Same local Qwen4 model

| Harness | Correct completion | Without a prediction dispute | Requested files passed in isolation | Median time | Generated tokens | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 77.8% | 66.7% | 77.8% | 21.02 s | 12,880 | 98,999 |
| OpenCode | 55.6% | 55.6% | 100% | 26.61 s | 14,171 | 1,375,227 |
| OpenHands | 55.6% | 55.6% | 88.9% | 27.13 s | 21,556 | 1,425,691 |

A completion required a successful exit, only the requested files changed, and passing smoke, project and hidden tests. We applied reviewable Kaos patches only in disposable copies. The second column of percentages excludes successful Kaos patches that still needed a human decision. The other harnesses have no Kaos prediction review step.

Kaos finished captions, hotkeys, cooldown and panel wiring where both others missed completion. Both others finished the classifier and ballot tasks where Kaos failed. That gives Kaos two more completions on nine attempts against each competitor. All three finished the manifest, purchasing and alarm tasks.

- OpenCode reached the 24-call limit four times. All four sets of requested files passed when copied into clean projects.
- OpenHands used all 24 calls three times. Its requested files passed on every task except panel wiring. No local attempt timed out.
- Total tokens count the full input on every call, including cached context, plus output. The much smaller difference in generated tokens matters when estimating actual work. These counts do not measure a bill.

Each task had one attempt per harness, 180 seconds and 24 calls. Harness order rotated. We used local Qwen4-35B-A3B Q4_K_M, llama.cpp b13414 and the [same serving configuration as the previous run](transfer-dec17-results.md). The [tasks](decisions.py) were frozen at `511652e` before inference, with Factory code at `ba00c5e`. All nine reference implementations passed. Each seeded bug passed the visible test and failed a hidden test. The runners kept reference code and hidden tests outside the project. These results describe a small set of synthetic projects. One task changes the completion rate by 11.1 percentage points.

## What the generated checks missed

Kaos proposed 27 examples. **21 expected answers were correct, and valid examples exposed two of nine deliberately introduced bugs.** Those two were in the manifest and ballot projects. One project had no proposals. The runner monitored 24 calls for changes to caller inputs and observed none.

| Project | What happened |
| --- | --- |
| Threshold selection | The patch changed the README outside the requested scope. The selection code also kept the first tied candidate when a smaller one came later. One separate prediction about classification counts was wrong. |
| Editable ballots | The correct tally reached the minimum of two. A generated example predicted no winner. The original broken function returned that same answer, so Kaos withheld the patch to prevent a possible regression. The withheld patch passed independent grading. It earns no completion credit. |
| Alarm periods | All four generated expectations were wrong. The code passed independent tests, but applying it still required explicit review. |

## Separate Claude Code run

Claude Code with Opus 5.5 completed **nine of nine** through the signed-in Max subscription. Median time was 22.28 seconds. It used 75 native turns and generated 20,208 tokens across the nine projects. This run used a different model and up to 24 native turns per project. A native turn can involve different work from a local model call.

Claude Code left an empty `.claude` directory tree in every project. The original strict directory check rejected all nine. We regraded all 36 attempts with the same exception for empty directories. Unexpected files and symlinks still fail the scope check. All nine native runs passed and the local scores stayed the same. Both grades are in the [replay data](decision-results/regrade.json).

## Development tests and subsequent fixes

We reused the [previous 12 projects](transfer-dec17-results.md) to develop the new checks. Correct predicted answers increased from 36 of 47 to 44 of 46. Detection increased from four to seven seeded bugs. Correct completions stayed at nine. Median time fell from 21.13 to 17.99 seconds, while total tokens increased from 90,113 to 101,796. The nine new projects show that the higher detection rate did not carry over. A later five-project development check passed three, including the previously missed counter task.

After the nine-project comparison, we changed how Factory handles file-limited requests and explicit tie rules. The classifier rerun passed scope and hidden tests in three calls, down from five. It still needed review for a wrong prediction. This repeat stays separate from the first attempts. We did not relax the ballot safeguard.

We also replayed optional **Try nearby inputs** against trusted implementations from all 21 projects. The first revision detected 18 of 25 temporary comparison changes and missed a valid coordinate boundary. The revised selection matched the original 19 of 25 and stopped proposing a zero penalty from a record label. The original zero penalty was outside the allowed domain and accounted for the only lost difference against a seeded bug. A trusted implementation can produce stable answers for invalid requests. Review proposed inputs before enabling them.

The next test should measure whether a project can provide explicit input constraints and independent examples that reject bad predictions before they block correct work. Recheck against new projects before drawing conclusions about general performance.

## Evidence

[How to reproduce the comparison](README.md#private-decision-boundary-comparison) · [Matched attempts](decision-results/scores.json) · [Paired outcomes](decision-results/results.json) · [Check audit](decision-results/analysis.json) · [Native subscription results](decision-results/native.json) · [Development attempts](decision-results/replay.json) · [Development audit](decision-results/replay-audit.json) · [Focused repeats](decision-results/repeats.json) · [Trusted capture](decision-results/trusted-capture.json)
