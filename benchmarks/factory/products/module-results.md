# Two-module Factory comparison

December 16, 2026 · Private Kaos 4.0 development · [Eight tasks](paired_modules.py) · [Raw scores](module-scores.json) · [Reproduction](README.md#private-two-module-comparison)

Kaos and OpenCode each finished three of eight new tasks. Kaos used 89.5% fewer total tokens and took 50.1% less time across these eight runs. When we tested only the requested source files, OpenHands delivered the most working implementations. Improving first-attempt correctness remains the priority.

## One attempt per task

Each harness received the same starting project, instructions, visible tests, model and budget. We required a clean exit within 16 model calls and 180 seconds, changes to both requested files and no other files, and passing syntax, project and hidden checks. Unsuccessful attempts count toward time and tokens.

| Harness | Completed | Passing submission within file scope | Requested files alone passed | Calls | Total seconds | Total tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 37.5% | 37.5% | 37.5% | 48 | 160.24 | 101,953 | 12,091 |
| OpenCode | 37.5% | 50% | 62.5% | 123 | 321.35 | 970,150 | 14,831 |
| OpenHands SDK | 0% | 37.5% | 75% | 128 | 388.70 | 1,078,254 | 22,346 |

The second score ignores the process exit. The [third score](module-regrade.json) tests the requested source files alone in a clean copy, ignoring other files. OpenHands reached the call limit on every task. Six of its eight two-file implementations passed in isolation. OpenCode submitted five working pairs. Kaos returned three. The [diagnostic](module_diagnostics.py) excludes patches that a harness kept internal. Giving a harness more calls could change the result.

| Task | Kaos | OpenCode | OpenHands SDK |
| --- | --- | --- | --- |
| Rolling quota | Completed | Completed | Extra file and budget |
| Invoice discount | Hidden check failed | Completed | Budget |
| Time-based validation folds | Patch withheld | Completed | Extra file and budget |
| Sensor drift | Completed | Budget | Project check and budget |
| Pinned conversations | Completed | Hidden check failed | Extra file and budget |
| Quiet hours | Patch withheld | Hidden check failed | Hidden check and budget |
| Grid traversal | Patch withheld | Extra file and budget | Budget |
| Rhythm combo | Hidden check failed | Hidden check and budget | Budget |

Kaos alone completed sensor drift and pinned conversations. OpenCode alone completed discounts and validation folds. Both completed quotas. Neither completed quiet hours, grid traversal or rhythm combos. The six successes came from five distinct tasks.

## What failed in Kaos

- **Discounts.** The planner repeated the visible invoice. The code indexed an empty remainder list when all weights were zero. A test with all-zero weights would have caught it.
- **Time-based folds.** Two expected test-index lists were wrong. The independent grader also found a separate disagreement in the withheld patch. The code chose the last distinct timestamps encountered, then sorted them. The grader intended the largest timestamps. The phrase “last n distinct integer timestamps sorted ascending” permits both readings. We kept the original score and flagged the ambiguity for future tasks.
- **Quiet hours.** One proposal used minute 1440 outside the contract. Running the withheld patch separately showed that it also failed the hidden test for wrapping and overlapping periods.
- **Grid traversal.** A planner example incorrectly expected a blocked tile to be reachable. The withheld patch passed the entire independent grader. In a separate copy, correcting just that expectation returned the identical patch to review with no model call. The original failure stays in the score.
- **Rhythm combo.** The code compared JavaScript arrays with `<`, which converted them to strings. It selected a shorter combo even when a longer one existed.

## Did generated tests add coverage?

The [example audit](module-audit.json) found 19 valid matching expectations out of 23 proposals. Three predictions were incorrect and one used an invalid input. Seven of the 19 repeated visible assertions. Only 12 proposals were both correct and distinct from the visible examples. Tests on three of eight tasks detected the corresponding deliberately changed behavior. Each task has only one such fault. This is a diagnostic of coverage, not a general mutation score.

We froze the tasks, reference implementations and deliberate faults in `4efb52b` before inference. Each reference passed and each altered version failed at least one hidden assertion. We added the explicit range audit after spotting the invalid minute. It changes only the proposal analysis. The original graders and scores are unchanged.

## Conditions and limits

Kaos `8138589`, OpenCode 1.19.6 and OpenHands SDK 1.66.0 used local Qwen3-Coder-30B-A3B-Instruct through the same gateway on one Mac. The runner rotated order, cleared the model slot between attempts, and used separate workspaces and homes. Kaos used automatic planning, the supplied acceptance command and one permitted targeted recovery within budget. The other harnesses controlled their own tools and retries. Timing includes agent startup and verification and excludes external grading. Local load can affect elapsed time. Token totals include repeated input and cached context. Output counts are a subset. These are local inference measurements with no API bill.

The sample covers small, isolated Python and JavaScript projects. It cannot establish a general ranking, performance on full applications or cross-model transfer. The next evaluation should measure coverage of explicit exceptions, judge disagreements against independent evidence, and test on a second model with fresh tasks.

## Original four tasks after the fixes

We kept the four development tasks on their original 12-call, 180-second allowance. The [previous run](outcome-results.md#four-development-tasks) completed one of four tasks with 34 calls and 58,770 total tokens. The final local rerun at `0e350da` completed all four in 18 calls, 61 seconds and 30,886 tokens, a 47.4% reduction. These are reused development cases. The fresh comparison above used the earlier revision and has not been rerun after the final import-only change.

- The mobile editor planner split one append token into two actions. Showing inputs alone fixed the token format but still left three incorrect output lists. Providing literal input and output pairs from the selected test corrected all six editor expectations in the final rerun.
- The game assignment described the highest score even though the interface required the latest revision, including the last input on a tie. A different attempt omitted the import. The worker now sees the exact scoped requirement and completed dependency paths when available.
- The data worker used its remaining budget on redundant verification after a partial edit repaired a missing import. Kaos now identifies an unresolved Python prerequisite and recognizes a follow-up edit adding that specific import to a complete submission. It reruns the checks. An integration test exercises both replacement and inline edits. The final model run imported the function directly.
- Team credits continued to pass. The short-spec and placeholder hints reduce repeated file lookups without forcing every project through the same plan.

All [12 final example answers](module-repaired-audit.json) agreed with the reference. Four repeated project examples. None detected its task's selected deliberate fault. Correct examples alone are insufficient evidence of test quality.

### Experiment history and cost

The [development log](module-development.json) retains every attempt, including the single-task check and unsuccessful iterations.

| Variant | Completed | Calls | Total tokens |
| --- | ---: | ---: | ---: |
| Input format only (`check`) | 3 of 4 | 17 | 28,966 |
| Literal input and output pairs (`pairs`) | 3 of 4 | 18 | 30,980 |
| More varied boundary requests (`edge`) | 1 of 4 | 17 | 29,485 |
| Conservative proposals plus worker hints (`combined`) | 3 of 4 | 17 | 29,110 |
| Highlight the exact contract (`contract`) | 3 of 4 | 24 | 42,265 |
| Isolated Python import check (`binding`) | 1 of 1 | 5 | 8,447 |
| Full import-check run (`retest`) | 3 of 4 | 25 | 49,991 |
| Import-only edit handling (`repaired`) | 4 of 4 | 18 | 30,886 |

Across 29 development attempts and 24 fresh attempts the local server processed 2,400,487 tokens including 84,096 generated tokens. Repeated prompt context accounts for most of the total. This is the full local experiment cost in tokens, separate from any development assistant usage. No external model API was used for those trials.
