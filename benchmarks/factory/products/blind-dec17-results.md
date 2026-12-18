# Six unseen projects, December 17

Private Kaos 4.0 evaluation. We tested the same Factory code as the previous 22-project replay. The [new projects](blind_dec17.py) were written after the last implementation change. We froze their requirements, tests, working references and deliberately broken references in `2b0b637` before the first model call. No product changes, reattempts or task replacements were allowed during this comparison.

**Kaos tied OpenHands on completion and finished one more project than OpenCode.** It took 65.5% less time than OpenCode and 77.3% less than OpenHands across the six attempts. OpenHands submitted working source on one additional project. The previous 100% score was a development replay. It did not predict first-attempt reliability here.

## First attempts

| Harness | Completed | Working files | Calls | Seconds | Tokens |
|---|---:|---:|---:|---:|---:|
| Kaos Factory | 33.3% | 33.3% | 45 | 101.27 | 91,903 |
| OpenCode | 16.7% | 16.7% | 109 | 293.87 | 918,374 |
| OpenHands SDK | 33.3% | 50.0% | 119 | 445.89 | 1,272,799 |

**Completed** requires a successful exit, changes limited to both requested files, valid syntax and passing visible and hidden tests within the budget. **Working files** measures the two submitted files in isolation. We grade them in a fresh copy even if an agent left extra files behind or kept working past its limit. A patch Kaos withheld internally earns no credit in either column.

| Project | Kaos | OpenCode | OpenHands SDK |
|---|---|---|---|
| Dependency scheduling | Passed | Hidden test failed | Hidden test failed |
| Pixel encoding | Blocked by generated check | Passed | Files passed, scope failed |
| Sensor analytics | Blocked by generated check | Hidden test failed | Passed |
| Storage accounting | Hidden test failed | Hidden test failed | Hidden test failed |
| Credit allocation | Passed | Hidden test failed | Passed |
| Editor history | Incomplete | Hidden test failed | Hidden test failed |

Each project changes a harness’s score by 16.7 percentage points. Each of the six projects had 64 generated scenarios plus fixed checks. The scenarios exercise the same code and are correlated. The unit of comparison is a project. This measures first attempts on newly authored work. It cannot rule out related material in a model’s training data.

## What the tests found

- **Dependency scheduling.** OpenCode returned an empty schedule for two packages that depend on each other. The contract requires `None` for a cycle. OpenHands could emit a schedule for a graph that still contained a cycle. Kaos handled both.
- **Pixel encoding.** The helper returns `[value, count]`. The packed stream reverses the order. Kaos’s planner incorrectly required the helper to reverse it too. The implementation was correct. OpenCode completed the task. OpenHands produced working files and left an extra test file.
- **Sensor analytics.** For the readings `[1, 9, 5]` with a two-reading window, OpenCode’s last median was 5. It should be 7. OpenHands passed. Kaos’s generated checks included an older reading and expected a median before the required number of observations. The worker had implemented both rules correctly.
- **Storage accounting.** All three implementations returned `/../..` for `/../a/.//b/../../..`. The path must remain rooted at `/` when there is no parent to remove. Kaos’s generated examples never tried to go above the root.
- **Credit allocation.** Kaos and OpenHands passed. Given two weights of zero and nine credits to distribute, OpenCode allocated one credit to each entry. The specification requires zero for both.
- **Editor history.** Kaos changed the undo pointer without restoring the text. Its visible acceptance test stopped submission. OpenCode deleted the entire buffer when asked to remove zero characters. OpenHands restored only `2` after deleting both characters of `x2` and undoing the deletion.

## How we tested

The model was local Qwen3-Coder-30B-A3B-Instruct. OpenCode was version 1.19.6 and OpenHands SDK was version 1.66.0. The Kaos runtime was unchanged from `f851fd1`. Each attempt started with the same brief, files and visible test for its project, a fresh home and a cleared model slot. Three projects used Python and three used JavaScript. Sensor analytics and editor history required extending existing modules. The rest started with empty or comment-only files.

The runner rotated harness order. It allowed 24 model calls and 180 seconds per attempt, including planning. It ran a single harness at a time. Total seconds include failed attempts and exclude independent grading. Tokens include prompt context, including reused context, and generated tokens. This local test did not measure a hosted API bill.

The working reference for every task passed all the checks. Each deliberately broken version passed the visible test and failed the hidden grader. We used one seeded fault per project to evaluate Kaos's own checks. Hidden checks also test other faults, so detecting a seeded fault is a separate outcome from completing a project.

## Why acceptance checks need more work

The Kaos planner made nine predictions. Six agreed with the reference. Three wrong predictions blocked two otherwise working patches. In isolated workspaces, we applied those two withheld patches to the original starters and verified every grading step. This diagnostic did not change the original submissions. The sensor project used all 24 calls and stopped on a generated check. No attempt timed out.

| Source of answers | Examples matching the working reference | Seeded faults detected |
|---|---:|---:|
| Model-generated expected values | 6 of 9 | 0 of 6 |
| Recorded calls on the working reference | 14 of 14 | 0 of 6 |
| Additional nearby calls on the working reference | 35 of 35 | 0 of 6 |

The captured examples use the reference itself to establish expected values. Repeating them checks consistency. It does not show that the planner chose inputs that exercise the failure. The six faults returned partial schedules for cycles, skipped empty pixel rows, dropped valid zeros, counted sibling paths with a shared prefix, reversed tied allocation and recorded edits that did nothing. A particular input may be outside a project's valid domain. No case distinguished the faulty variant even before filtering for domain validity.

Next, prioritize verification of model-proposed answers before they can block valid work. Preserve project tests and approved checks. Measure how often new inputs catch independently written faults, including the risk of rejecting working implementations. Repeat on another frozen set before claiming an improvement.

## Reproduce

Use the [matched runner setup](README.md#what-stays-fixed). The first command below verifies the [recorded scores](blind-dec17-scores.json) without model calls. For a new run, choose an empty trial directory. Run generated code only inside the documented sandbox. The last command evaluates the [planner and capture checks](blind-dec17-checks.json) in offline copies with synthetic references and no additional model calls.

```sh
P=benchmarks/factory/products
python "$P/blind_dec17.py" --report "$P/blind-dec17-scores.json"
python "$P/blind_dec17.py" --controls
python "$P/blind_dec17.py" "$RUN/dec17"
python "$P/blind_dec17.py" --report "$RUN/dec17" "$RUN/dec17-scores.json"
python "$P/blind_dec17_checks.py" "$RUN/dec17"
```
