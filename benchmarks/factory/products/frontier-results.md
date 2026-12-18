# What Kaos caught on 24 new projects

Private Kaos 4.0 evaluation, December 17. We gave each harness 12 repairs and 12 new implementations, split evenly between Python and JavaScript. Each project required two files. We held back a reference solution, additional tests and a copy of the solution with one specific bug.

**Kaos completed 22 of 24 projects. Eighteen needed no decision about a disputed prediction.** In a separate audit, the generated checks caught 11 of the 24 deliberately introduced bugs. The previous planner caught exactly the same 11.

## First attempts

| Harness | Completed | Completed without a prediction dispute | Requested files passed in isolation | Median elapsed time | Generated tokens | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 91.7% | 75.0% | 91.7% | 22.12 s | 32,758 | 271,367 |
| OpenHands | 50.0% | 50.0% | 79.2% | 43.87 s | 66,042 | 4,101,510 |
| OpenCode | 33.3% | 33.3% | 66.7% | 42.03 s | 39,943 | 3,732,957 |

Every run used the same local Qwen4-35B-A3B Q4_K_M weights, a 24-call budget and a 180-second limit. The runner rotated the order, cleared the model slot between attempts and kept each project in a separate directory. The 72 attempts ran once each. The timing includes the harness and model. Total tokens count cached prompt content again. These numbers measure local processing, with no hosted API spend.

**Completed** requires a successful exit, changes limited to the two requested files and passing smoke, project and hidden tests. The evaluator applied reviewable Kaos patches inside disposable copies. A Kaos user must explicitly accept a disputed prediction before applying the patch. The other two harnesses have no equivalent prediction gate. The column without a dispute measures that specific interruption. It says nothing about a team's usual code review.

**Requested files passed in isolation** grades only those files in a clean copy. This lets us see when a harness left a working solution despite an unsuccessful exit or an extra file. It adds eight working solutions for OpenCode and seven for OpenHands. Eleven unsuccessful OpenCode runs and eight unsuccessful OpenHands runs used all 24 calls. No run timed out. Kaos used 152 calls in total, OpenHands 370 and OpenCode 371.

## What changed in bug detection

A generated example earns credit only if it passes the reference and fails the deliberately faulty copy. Each faulty copy passed the visible project test. One example caught a bus scheduler that made someone wait until tomorrow even though the bus was leaving at the exact time of their query. Another checked that reading a cache entry moves it to the most recent position.

The generated answers were right on 95 of 104 calls. Three calls could not run. Replaying the 95 reference-confirmed calls against all three harnesses exposed no additional failures in previously passing files. This supplemental test uses inputs from Kaos and stays separate from the original comparison.

**The 45.8% detection rate on this set and 33.3% on the [earlier 18](branch-results.md) come from different tasks.** Running the previous planner on the same 24 projects produced identical assignments and checks. None of the new projects combined a qualifying project example with the explicit conditions needed to trigger a different probe. The comparison provides no evidence of an overall detection gain on unseen tasks.

On the original 18 development projects, rerunning the final planner increased detection from **six to nine bugs (33.3% to 50.0%)**. It retained all six earlier detections. The new cases used shifts sharing one endpoint, paths differing only by letter case and four separate islands of equal size. The new input suggestions applied to the first two projects. The mapping run produced an additional test without a new input suggestion. We cannot attribute that third detection to the input generator. The final planner got 72 of 77 answers right, compared with 68 of 72 in the original run. We used these projects to develop the changes.

[Five planning experiments](frontier-results/experiments.json) compared broader prompts, smaller examples, competing answers, input changes across many functions and more selective input changes. Asking for a competing answer produced 14 errors. Changing numeric limits and timestamps produced two additional mistakes in the selective experiment. We kept narrower suggestions that reuse the structure of a project example. [Final development scores](frontier-results/final-plans.json) contain the grades for each project.

The strongest changes require evidence from a project. For example, given an explicit integer comparison and a compatible project test, Kaos can calculate the answers on both sides of the cutoff and exactly at the cutoff. A separate property test checked six comparison operators across 600 generated rules. Each rule had one incorrect planner prediction and two shifted cutoffs that the original project example missed. The new checks corrected all 600 predictions and detected all 1,200 shifted cutoffs. This narrow generator test cannot estimate performance on arbitrary requirements.

## Which interruptions were avoidable?

The first 24 Kaos attempts produced four projects with disputed predictions and two withheld patches. Both withheld patches passed every project and hidden test in isolation. They remain failures in the original score.

| Project | Why Factory interrupted | Result after the follow-up |
| --- | --- | --- |
| Inventory | The predicted rows were sorted by name instead of amount. | The declared columns, sort keys and project example supported reordering. |
| Anagram families | A proposed group had one entry despite a minimum of two. | Kaos set aside that prediction and reported the gap. |
| Usage billing | The planner supplied two arguments to a three-argument function on three calls. | Kaos set aside those calls after checking the signature and project assertion. |
| Calendar gaps | The prediction included gaps shorter than the minimum length. | A decision is still required. |
| Mirrored strings | Two predictions applied the wrong transformation. | A decision is still required. |
| Passing streaks | The planner picked the later of two equal streaks. | The correct patch is still withheld. |

After the trial, we added three checks on planner proposals. They require a documented interface and corroborating project data. They run before implementation and use no extra model call. No change was made to the user's assertions, manual examples or saved checks.

We rescored all 24 plans. Three changed, so we ran their saved patches through Factory again and repeated those three builds from scratch. **All three reruns passed without a prediction dispute.** The combined replay leaves two disputes and one false block. It preserved the 11 detections. Of the original 104 proposed calls, four were set aside and one was reordered, leaving 96 correct answers among 100 executable calls. Setting aside an invalid prediction adds no coverage. These follow-ups reused known projects, so the table above keeps the original scores.

## Evidence and scope

The [24 projects](frontiers.py) were fixed at `ac87152`, the benchmark build at `c9adcd1`, the earlier planner at `2cc0599` and the follow-up at `4a23985`. These are small, synthetic projects on one machine with one local model. One project changes a percentage by 4.2 points. The comparison measures harness outcomes at this budget. Only Kaos was evaluated for generated-check detection.

[Run instructions](README.md#private-24-project-decision-comparison) · [First attempts](frontier-results/scores.json) · [Paired outcomes](frontier-results/results.json) · [Check audit](frontier-results/analysis.json) · [Prior planner](frontier-results/prior.json) · [Source replay](frontier-results/proposal_grade.json) · [Follow-up replay](frontier-results/confirmed-replay.json) · [Three reruns](frontier-results/confirmation.json) · [Cutoff tests](frontier-results/properties.json)
