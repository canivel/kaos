# Can Kaos verify a calculation across functions?

Private Kaos 4.0 trial, December 17, 2026. We tested 42 new projects, including 21 repairs and 21 new implementations. Each project had two Python or JavaScript files. The first 14 tracked state over time. The next 14 combined functions. The last 14 tested how well the checks transferred to other tasks and different wording.

**The two previous false blocks cleared.** On the [earlier projects](prose-results.md), Kaos had blocked a reading tracker and a transit card implementation. The new planner calculated repeated visits from the starting position and the full sequence of page changes. It computed savings from the supplied costs and the project's confirmed charges. Both builds passed without a dispute and both check sets caught the deliberately faulty versions. We kept these two known projects out of the new trial.

## First attempts on 42 fresh projects

| Harness | Completed | Requested files passed separately | Median time | Generated tokens | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 73.8% | 73.8% | 19.77 s | 54,807 | 528,937 |
| OpenHands | 66.7% | 95.2% | 35.14 s | 108,994 | 6,740,775 |
| OpenCode | 47.6% | 81.0% | 37.19 s | 66,767 | 6,753,282 |
| Previous Kaos | 71.4% | 71.4% | 19.92 s | 56,311 | 564,937 |

Kaos completed 31 projects, OpenHands 28 and OpenCode 20. Kaos finished eight that OpenHands missed, and OpenHands finished five that Kaos missed. Against OpenCode the split was 13 and two. We used a shared limit of 24 model calls and 180 seconds per attempt. A completion required a successful exit, only the requested files changed, and passing smoke, project and hidden tests.

The runner applied Kaos patches awaiting review in a disposable copy. Eight successful Kaos builds still had a disputed prediction. **23 of 42 (54.8%) succeeded without that review.** This trial has no equivalent approval step for the other harnesses.

OpenHands had the highest passing rate when we copied just the requested files into clean projects. Forty OpenHands submissions passed, compared with 34 from OpenCode and 31 from Kaos. OpenCode exhausted the call allowance and exited unsuccessfully 21 times. Fourteen of those submissions passed independently. For OpenHands the counts were ten and nine. No attempt timed out. A withheld Kaos patch leaves the original files in the submission. We graded the withheld patches separately.

| Completion by area | State changes | Linked functions | Transfer | Repairs | New builds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 71.4% | 78.6% | 71.4% | 57.1% | 90.5% |
| OpenHands | 64.3% | 57.1% | 78.6% | 66.7% | 66.7% |
| OpenCode | 42.9% | 50.0% | 50.0% | 47.6% | 47.6% |

The previous Kaos build completed 30 projects, including 18 without a prediction dispute. The new build gained the improving-rounds and brightness projects and lost the undo editor. The net difference was one project. Eight correct patches had been withheld in the previous trial on these same projects, compared with six on the new build. One previously blocked project passed and another stopped in a tool loop. The lower count alone overstates the improvement.

The eleven failed Kaos attempts included six correct patches blocked by incorrect predictions, two other withheld patches that failed the independent grade, two workers that repeated tool calls and one undo implementation that failed hidden tests. In the undo case, four model predictions correctly identified failures. Accepting the disputes would have allowed incorrect code through.

## What the generated checks caught

Every project has an independent reference solution and a copy with one deliberate fault. Both pass the visible project assertion. Only the reference passes the hidden tests. A detection requires the same proposed check to pass on the reference and fail on the faulty copy. We graded proposed checks for Kaos only. We also ran the 141 reference-confirmed checks across all three sets of submissions. None revealed another failure on a previously passing submission.

| Kaos checks | State | Linked functions | Transfer | Overall |
| --- | ---: | ---: | ---: | ---: |
| Previous Kaos | 35.7% | 78.6% | 50.0% | 54.8% |
| First attempts | 42.9% | 85.7% | 50.0% | 59.5% |
| Revised checks on the same plans | 50.0% | 92.9% | 64.3% | 69.0% |

The previous version detected 23 of 42 faults. Kaos initially detected 25, retaining all 23 previous detections and adding the reserve tracker and improving-rounds tasks. We inspected failures, changed the checks and replayed the saved plans. The revised checks kept those 25 and caught four more. The number of answers that matched the reference went from 141 of 163 to 152 of 164. These replay results measure known cases. A new trial is necessary to assess transfer.

## What changed after the comparison

When a helper and caller compete for three slots, Kaos now considers both functions before using remaining slots. It can replay a disputed input without using the submitted prediction or the patch's output as evidence. It recognizes additional bounded operations on rolling windows, ordered queues, numeric limits, repeated costs and quantities calculated over consecutive events.

We applied the revised checks to the exact patches originally withheld. All six that passed the independent grade also passed the revised checks. Both that failed the grade still failed at least one check. In the overtime example, two shifts could conceal a bug. After reaching the limit, each of two additional identical shifts should contribute the same amount of overtime. The implementation incorrectly reported cumulative overtime for each shift. The third shift exposed the difference.

With empty example slots and no model, the previous rules created eight checks and caught no faults. The first-attempt rules created 27 and caught eight. The revised rules created 40 and caught 14. All the generated answers in this separate experiment matched the reference. These measurements exclude the planner's proposals and do not represent whole builds.

We generated new plans and builds for all eight projects whose checks changed. All eight passed the project and hidden tests without a prediction dispute. This includes the six previously blocked correct patches, the overtime calculation and the improving-rounds task. Both original false blocks passed again. We did not substitute reruns for first attempts. The two tool loops, undo failure and incomplete packing change remain failures in the original comparison.

The revised implementation passed 790 regression tests, two checks of the saved comparison data, 18 website tests and the desktop planning smoke test.

## Trial conditions and limits

The previous Kaos package was `edadc21`. We froze the updated implementation at `d8c6ecc` and the new projects at `b9fbddd` before the comparison. We changed the checks in `d63aa9c` afterward. We ran OpenCode 1.19.6 and OpenHands SDK and tools 1.66.0. All 168 first attempts used local Qwen4-35B-A3B Q4_K_M weights, one server slot, temperature zero and seed 42. The three current harnesses rotated order. The previous Kaos build ran afterward. Total tokens include cached prompt content. These runs used no paid model API. Other tests ran during parts of the trial, so timings can vary.

These are small synthetic projects with explicit interfaces and one visible example. Several deliberately use supported wording. One run per project and a single local model limit what we can conclude. The trial measures behavior within the stated budget. It cannot establish performance on production repositories or other models. The final revision still needs an independent comparison on new projects.

## Evidence

- [Run instructions](README.md#private-42-project-state-and-composition-trial) and [project definitions](sequences.py)
- [126 first attempts](sequence-results/scores.json), [combined scores](sequence-results/results.json) and [42 previous-build attempts](sequence-results/baseline.json)
- [Previous checks](sequence-results/prior.json), [first-attempt checks](sequence-results/analysis.json) and [additional checks across submissions](sequence-results/proposal_grade.json)
- Isolated rules from [the earlier build](sequence-results/base-isolated.json), [the frozen comparison](sequence-results/frozen-isolated.json) and [the follow-up](sequence-results/final-isolated.json)
- [Revised plans](sequence-results/replay.json), [original withheld patches retested](sequence-results/held.json) and [new builds on the changed projects](sequence-results/confirmation.json)
- The two original false blocks [before this trial](sequence-results/recheck.json) and [after all revisions](sequence-results/finalknown.json)
