# Factory implementation and test quality

Private Kaos 4.0 development · December 16, 2026 · [Run the comparison](README.md#ten-matched-tasks-and-higher-call-limit)

## How the first attempts compare

On 22 small two-file projects Kaos finished within the limits most often. OpenCode wrote working code most often. A submission can pass the tests on its requested files even if the agent kept running, changed extra files or exhausted its allowance. See the individual trials below before drawing conclusions about a particular revision.

| Harness | Completed within the rules | Requested files passed | Total seconds | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| Kaos Factory | 59.1% | 59.1% | 236.53 | 66,473 |
| OpenCode | 54.5% | 90.9% | 926.35 | 2,870,903 |
| OpenHands SDK | 22.7% | 59.1% | 1,185.98 | 3,755,021 |

This is a history of four batches across several Kaos revisions. It includes exactly one first attempt per project and harness. The completion difference between Kaos and OpenCode is one project. The first ten projects had a tighter call limit. On the twelve with the higher limit, OpenCode led on completion at 83.3%, followed by Kaos at 75% and OpenHands at 41.7%. A single model, small samples and different limits make an overall ranking uncertain.

## First attempts on ten projects

All three harnesses used the same local Qwen3-Coder-30B-A3B-Instruct model, instructions, files and visible tests. The outside grader checked both requested files and ran additional tests that the agents could not see. Each harness had 16 model calls and 180 seconds per task. We rotated their order. Each project started clean. The tasks and hidden checks were frozen in `8d03460` before generation.

| Harness | Completed | Requested files passed | Hit call limit without finishing | Calls | Total seconds | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 40% | 40% | 0% | 30 | 97.93 | 20,613 |
| OpenCode | 20% | 80% | 80% | 154 | 411.30 | 1,221,339 |
| OpenHands SDK | 0% | 50% | 100% | 160 | 446.81 | 1,332,494 |

**Completed** requires a successful exit, correct file scope, syntax checks, the project assertion and all hidden checks. **Requested files passed** tests the submitted modules by themselves in a clean copy, including when the agent kept working after writing the files. We never count unpublished internal patches as submissions. The limit stopped eight OpenCode runs and every OpenHands run. OpenCode produced the most working source on the first attempt.

All attempts count toward time and token totals. Tokens include model input and output, including reused context. This measures local workload. It cannot establish an API price. We used OpenCode 1.19.6 and OpenHands SDK 1.66.0. [Review the original scores](independent-scores.json).

## What changed on the same projects

We inspected the failures and replayed **all ten Kaos tasks** for each revision. We reused the original comparison scores to limit local inference. The following table is a development record. Selecting these same tasks for tuning means the final score cannot establish general performance.

| Revision | Completed | Calls | Total seconds | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| First attempt, `6c7f4f9` | 40% | 30 | 97.93 | 20,613 |
| Input shape and retry diagnosis, `b2264ce` | 60% | 31 | 93.09 | 21,245 |
| Extra model review, `0a5cccb` | 50% | 46 | 122.68 | 42,168 |
| Dependency context, `115866e` | 60% | 32 | 100.74 | 23,830 |
| Compare input types, `faeca7f` | 90% | 31 | 99.63 | 22,760 |
| Explicit tie handling, `d9d6d35` | 100% | 31 | 100.51 | 22,558 |
| Inspect unresolved assertions, `7359587` | 90% | 32 | 102.25 | 24,290 |
| [Read static JavaScript object keys](independent-retest.json), `f32f9c8` | 100% | 31 | 98.56 | 22,760 |

One trial asked the model to review potential boundary mistakes. It spent nearly twice as many tokens and completed one fewer task than the previous version. We removed that step. Before the tie handling change we also tested the failing draft merger alone twice. The first change failed. The second passed. Neither single-task check contributes to the table.

Allowing more inspection on unfamiliar assertions caused one regression. In a cart project the planner skipped a visible example containing `{a:4}`. It then predicted a total that disagreed with valid code. The updated parser reads unquoted property names in literal JavaScript objects without running the assertion. It rejects computed keys, duplicate keys and expressions. We tried the cart alone once before repeating all ten tasks.

The revised planner keeps valid assignments when a proposed Python dictionary uses integer keys that JSON cannot represent. It checks the number of arguments and flags proposed input structures that differ from a matching visible test. A visible example can represent only one of several legal formats. A developer can still enter a different example explicitly. The scheduler can use an offline call to isolate an incorrect value and select a prerequisite for the one optional retry. These changes leave the external tests and grading rules intact.

In the draft merger, two records could share a version. The model kept the earlier record even though the specification required the later one. The worker now gets a short explanation of how equality affects a minimum or maximum when a requirement specifies the winning order. The same change applies to Python and JavaScript.

The benchmark covers small, two-module Python and JavaScript projects on one local model with a single attempt per harness and task. It does not establish reliability on larger repositories, other models or unrestricted sessions.

## Did the generated checks catch a wrong implementation?

We held the calls from `d9d6d35` constant for this comparison. Each of the ten projects had an independent working implementation and a deliberately broken version that still passed the project assertion. We ran the Kaos examples against both. The [probe scores](independent-probes.json) include the older project suite as a regression check. We compared only faults the visible test missed.

| Source of expected results | Ten projects | Earlier 22 eligible projects |
| --- | ---: | ---: |
| Capture the original calls on a known-good version | 10% | 50% |
| Also capture the previous nearby suggestions | 30% | 68.2% |
| Also capture the revised nearby suggestions | 90% | 72.7% |

Without a working version, the planner’s expected answers detected only **10%** of these ten faults. All 16 predictions agreed with the reference output, but one example used a string as an experiment seed where the specification requires an integer. Matching a value alone cannot establish that an example is valid. That input earned no detection credit.

The reference experiment needs a trusted implementation and an explicit decision to preserve its behavior. Kaos runs calls twice in separate offline copies. It can suggest equal neighboring values, repeated or reordered records and thresholds drawn from a numeric series. These inputs can be invalid for a particular application. We excluded invalid calls identified by the domain checks. No more than three suggestions per assignment were allowed. A proposal that changes an existing bug into a permanent check is a risk. Review the calls and the answers before enabling them.

One alternative caught 17 of 22 earlier faults, but lost a previous detection for package loading. We chose the version that retained all previous detections. The ten-project set still misses incorrect sorting by signed instead of absolute experiment deltas. These are development measurements on specific faults. We have not established equivalent coverage for new projects without a trusted reference.

## Four fresh projects with more time for model calls

The next run used four new projects and raised the allowance to 24 calls per project for all three harnesses. The time limit remained 180 seconds. None ran out of calls. [Original scores](extended-scores.json) · [Kaos development replay](extended-retest.json)

| Harness | Completed | Requested files passed | Calls | Total seconds | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 75% | 75% | 24 | 65.26 | 30,041 |
| OpenCode | 75% | 100% | 68 | 181.81 | 558,043 |
| OpenHands SDK | 25% | 50% | 77 | 238.17 | 734,224 |

Kaos and OpenCode tied on complete submissions. OpenCode had working packet reassembly code but also created an extra file. Kaos accepted a packet with an empty payload and ignored the next valid packet. All three completed the classification metrics project. Kaos and OpenCode also completed the scheduling and game movement tasks.

We repeated the entire set for each Kaos revision. Shorter planning fixed packet handling but introduced a bad prediction about reduced fractions. Asking the planner to use smaller inputs left only two completions. A second prediction on numerical examples repeated the same arithmetic error. We removed that extra call. Kaos now keeps read access during planning when the visible assertion cannot be resolved to a documented call. The shorter path checks that the relevant modules have no active code before skipping additional inspection on these larger budgets.

| Development run | Completed | Model calls | Tokens |
| --- | ---: | ---: | ---: |
| Plan directly from documented stubs | 75% | 12 | 9,152 |
| Request smaller inputs | 50% | 10 | 7,371 |
| Review numerical predictions | 75% | 13 | 9,547 |
| Require a matching visible example for short planning | 100% | 15 | 13,921 |

The final full replay at `f32f9c8` used the same 15 calls and 13,921 tokens in 44.12 seconds. It equaled OpenCode’s requested-file result. The seven generated examples on those four projects detected none of their four seeded faults. The additional tests outside the project remain essential.

## Rechecking the JavaScript fix on the fourteen known projects

With `f32f9c8`, all 14 reruns completed in 142.68 seconds using 46 calls and 36,681 tokens. The first ten retained their 16-call allowance. The other four retained their 24-call allowance. OpenCode and OpenHands did not run again on these projects.

We generated 64 additional input pairs per project and [checked every saved submission](independent-randomized.json) in a fresh offline workspace. Each pair tested a component and the integrated behavior. Both had to agree with the reference and leave their inputs unchanged. Missing submissions received zero. This check looks only at requested files, regardless of exit status or extra files.

| Submission | Input pairs passed | Pairs matching the reference |
| --- | ---: | ---: |
| Kaos, first attempts | 54.8% | 491 of 896 |
| OpenCode, first attempts | 89.4% | 801 of 896 |
| OpenHands SDK, first attempts | 74.2% | 665 of 896 |
| Kaos, development replay | 100% | 896 of 896 |

The inputs were new. The projects were familiar, and inputs for a project exercise the same code. These 896 comparisons cannot be counted as independent project trials.

We also [reran the fault checks](replay-probes.json) with the inputs from `f32f9c8`. All 22 predictions returned the expected value on the working implementations. None detected a seeded fault. Preserving additional nearby inputs on a trusted version detected eight faults on the first ten projects and one on the next four. A passing Factory build still needs independent tests. The result for a trusted version does not apply when building from scratch.

## First attempts after the JavaScript fix

We froze four more projects at `a419d52` and their supplemental inputs at `c06334a` before running the three harnesses. Each had 24 calls and 180 seconds. Nobody exhausted either allowance. [Original scores](unseen-scores.json) · [Input pairs](unseen-randomized.json) · [Generated checks](unseen-probes.json)

| Harness | Completed | Requested files passed | Input pairs passed | Calls | Seconds | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 75% | 75% | 74.2% | 12 | 38.76 | 8,158 |
| OpenCode | 75% | 100% | 99.2% | 68 | 181.33 | 562,265 |
| OpenHands SDK | 25% | 75% | 96.9% | 82 | 302.80 | 992,735 |

Kaos completed downtime accounting, inventory and animation. OpenCode completed downtime accounting, search and animation. Its inventory files passed the isolated tests, but the run changed files outside the assignment. OpenHands completed search. All three missed the same two input pairs on animation. Their interpolated values differed from the reference by less than 0.000000000000001. The table retains the original exact comparisons.

### Why search failed

The specification groups adjacent letters and digits into a single word. Kaos proposed three words for `hello123world`. Its implementation kept the input together, so the proposed test blocked submission and all 64 search input pairs received zero. The planner’s four original examples missed every seeded fault and one rejected working code. Capturing nearby inputs on a trusted version detected the outage fault.

Two planning hints still generated incorrect splits. We removed them. The planner now checks a narrow class of proposals against a single documented maximal-run rule before implementation. It can join fragments only if their characters already agree with the required output in order. It leaves ambiguous rules and protected cases alone. This handles a subset of text transformations. It cannot generally resolve a disagreement between a model and a specification.

With `e4716f3` the [complete Kaos replay](unseen-retest.json) passed all four tasks in 34.50 seconds, using 12 calls and 8,158 tokens. It matched 254 of 256 input pairs. The revised search example accepted the reference but still missed the seeded fault. This development result follows three diagnostic runs on search alone. Those runs are excluded from both tables.

## Four fresh projects after the text partition fix

At `5cfe933` we froze four projects for the `e4716f3` implementation. Each had 64 generated scenarios in the hidden test in addition to fixed checks. The visible test passed on each intentionally broken reference. The hidden test rejected every broken reference. The allowance stayed at 24 calls and 180 seconds per task. [First attempts](confirmation-scores.json) · [Test cases](confirmation_products.py)

| Harness | Completed | Requested files passed | Calls | Seconds | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 75% | 75% | 12 | 34.57 | 7,661 |
| OpenCode | 100% | 100% | 66 | 151.92 | 529,256 |
| OpenHands SDK | 75% | 75% | 77 | 198.21 | 695,568 |

All three completed the cache and audio mixer. OpenHands missed the URL slug project. Kaos missed the event histogram. OpenCode completed all four with the strongest submitted code. Kaos used the least time and the fewest tokens. These figures include all failed attempts.

For the histogram, the planner estimated `[2, 2, 1]` when all five events belonged in the first bin. The worker returned `[5, 0, 0]`. A bad proposed answer prevented submission. When a visible test maps a flat numeric series and several numeric settings to a numeric list, the revised planner now asks the model to change one input and check every output element. The independent grader and the project test still run. The diagnostic rerun of the histogram alone passed in three calls.

## Testing the change across all projects

The first version of the numerical hint at `583fbb5` completed all 22 known projects. The supplemental tests found a regression on 14 of 64 scheduling input pairs. A helper returned a tuple for the first interval when no merge occurred. It returned a list for merged intervals, so the original hidden examples had missed the inconsistency.

The broader instruction changed the examples chosen for nested records. We narrowed the numerical hint to a single nonempty flat series, at least two scalar numeric parameters and a flat numeric result. We excluded booleans, mixed inputs and structured records. A change in what the planner asks the workers to do can affect code quality. The narrower instruction does not guarantee that all Python functions will return the required container. Keep the independent type checks.

The [full development replay](final-replay.json) at `f851fd1` passed 22 of 22 projects in 214.94 seconds with 70 calls and 52,668 tokens. We kept the original call limits for each group. On the eighteen projects with supplemental input checks, Kaos reproduced the earlier 896 and 254 matching pairs, for 1,150 of 1,152 overall. The two exact floating-point mismatches remain. The four most recent projects ran their 64 additional scenarios each inside the hidden test.

These projects informed development. The replay cannot establish a first-attempt lead on new projects. The next evaluation should include existing codebases and independent tests for behavior that the planner overlooks. Use `python benchmarks/factory/products/check_trials.py` to verify the saved totals.
