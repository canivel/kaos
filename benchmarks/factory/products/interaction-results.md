# How Kaos checked state changes, competing choices and function calls

Private Kaos 4.0 evaluation, December 17, 2026. We ran 30 new Python and JavaScript projects once each with Kaos Factory, OpenHands and OpenCode. We also ran the previous Kaos planner on the same projects.

**Kaos finished the most projects within the budget. OpenCode produced the most sets of requested files that passed in isolation.** Generated checks detected one more seeded bug than the previous Kaos planner. Two fixes made after the trial caught two more bugs in replay. All three gains came from clearly documented relationships between inputs and outputs.

## First attempts

| Harness | Completed | Requested files passed in isolation | Median time | Generated tokens | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 83.3% | 83.3% | 20.93 s | 36,143 | 348,740 |
| OpenHands | 53.3% | 86.7% | 38.86 s | 79,778 | 4,939,483 |
| OpenCode | 36.7% | 90.0% | 52.55 s | 49,574 | 5,187,065 |

Each completion required a successful exit, only the requested file changes and passing smoke, project and hidden tests. The evaluator applied reviewable Kaos patches in disposable copies. **21 of the 30 Kaos attempts (70%) completed without a prediction dispute.** Four additional projects passed but a user would have to decide whether to accept a disputed prediction. The other harnesses had no equivalent review step in this test.

| Completed within budget | State changes | Competing choices | Multiple functions | Repairs | New builds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 80% | 90% | 80% | 73.3% | 93.3% |
| OpenHands | 50% | 60% | 50% | 60% | 46.7% |
| OpenCode | 20% | 50% | 40% | 40% | 33.3% |

Each area has ten projects. There were 15 repairs and 15 new builds. The runner cleared the model slot and rotated the harness order between projects. It used a separate directory for each attempt, the same local Qwen4-35B-A3B Q4_K_M weights, 24 calls and 180 seconds per attempt. We used OpenCode 1.19.6 and the OpenHands SDK and tools 1.66.0. The local model incurred no hosted API charges. Total tokens include repeated cached prompt content. Timing measures one machine, with regression tests running during part of the trial.

Kaos used 201 calls, OpenHands 440 and OpenCode 498. No attempt timed out. Seventeen OpenCode attempts and eight OpenHands attempts exhausted their call budgets with an unsuccessful exit. Of those, 16 OpenCode and all eight OpenHands submissions passed when we copied only the requested files into a clean project. Two more OpenHands submissions passed that way. Comparing completed runs alone overstates the difference in code quality.

## What the checks detected

We kept the correct solution and a deliberately faulty version outside each project. Both passed the project test. Only the correct solution passed the hidden tests. To receive credit, the same generated example had to pass on the correct solution and fail on the faulty one. A missing plan counts as a miss. We evaluated generated checks only for Kaos.

| Kaos planner | State changes | Competing choices | Multiple functions | All 30 |
| --- | ---: | ---: | ---: | ---: |
| Previous planner | 30% | 50% | 40% | 40.0% |
| Frozen first attempts | 40% | 50% | 40% | 43.3% |
| Follow-up replay on known projects | 40% | 60% | 50% | 50.0% |

The previous planner caught 12 bugs. The frozen build kept those 12 and caught one more. It proposed 106 correct answers out of 114, compared with 106 out of 115 previously. Both failed to generate a plan for the undo and redo project.

**The wording matters.** We deliberately wrote four projects per area with explicit, supported relationships. The earlier planner caught nine of those 12 bugs, the frozen build ten, and the follow-up all 12. On the other 18 projects, each version caught the same three bugs (16.7%). None of the six state bugs in that group were detected. We have no evidence yet of better detection from ordinary descriptions.

We also ran the deterministic rules alone, with no model predictions and one empty assignment per file. They produced 28 correct checks across the 12 explicitly documented projects, detected all 12 mutations and produced no checks on the remaining 18. This measures the supported rules under ideal slot availability.

### Why three outcomes changed

- **State changes.** A hopper starts at nine and holds at most 12. Adding six gives 12. Removing three then gives nine. Kaos joined two project assertions and caught a function that stopped after the first change.
- **Competing choices.** A race must break ties by arrival order. One order happened to agree with sorting by runner ID. The initial plan omitted the other order. The follow-up keeps both orders together when reversing the rows changes the required winner and the assignment has room.
- **Multiple functions.** The project asserted that 121 seconds rounds up to three minutes and that three minutes cost three cents. A generated check repeated the project's zero-second test. The follow-up reused that slot for the combined 121-second check. The original test still runs.

The follow-up changed three stored plans. Their 11 revised checks passed on the submitted code. We also ran those three builds again from scratch. All three produced exactly the revised examples, passed the original tests, detected their seeded bugs and had no prediction disputes. The 50% result combines the replay with the original unchanged plans. It needs another fresh comparison.

## What still failed

- **One planning failure.** Neither planner returned a usable assignment for undo and redo.
- **One hidden failure.** All three implementations failed the snapshot project. Kaos advanced through updates but never moved back when the next query asked about an earlier time.
- **Two unnecessary blocks.** The stack merge and scrolling text patches passed the hidden tests. The reference solutions disproved the failed model predictions. Both remain failures in the first-attempt score.
- **One useful block.** All three implementations returned a ticket for a request for zero tickets. The hidden tests missed it. Kaos withheld its patch after a generated example failed. The reference confirmed the expected empty list. OpenHands and OpenCode both passed the original tests and failed this extra check.
- **Four review requests on passing projects.** The reference contradicted predictions about battery charge, language fallback, whitespace and underscore handling. These cases still require a user decision.

We replayed all 106 reference-confirmed Kaos examples on each harness's submitted files. Only the two previously passing ticket implementations had additional failures. This supplemental check uses Kaos inputs and stays separate from scoring. Kaos withheld three patches, so their submitted files remained at the starting version. We inspected the withheld patches separately in temporary copies.

## Reproduce the trial

The original planner was `346331c`. The first-attempt implementation was `cb48b9c`, the frozen suite `d06e0d3` and the follow-up `4bb9be6`. These are small synthetic projects in two languages, evaluated on one model. The trial estimates completion under this budget. It cannot establish how often a production bug will be caught or how the harnesses compare at larger budgets.

[Run instructions](README.md#private-30-project-interaction-comparison) · [Project definitions](interactions.py) · [First attempts](interaction-results/scores.json) · [Matched report](interaction-results/results.json) · [Earlier planner](interaction-results/prior.json) · [Check audit](interaction-results/analysis.json) · [Supplemental checks](interaction-results/proposal_grade.json) · [Rules alone](interaction-results/isolated.json) · [Replayed plans](interaction-results/replay.json) · [Separate reruns](interaction-results/confirmation.json)
