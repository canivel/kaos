# When should a Factory worker stop?

Private Kaos 4.0 engineering study, December 17, 2026. We read the source at the versions used in the [42-project comparison](sequence-results.md), recorded local tool calls and graded the submitted files independently.

## What the other harnesses do

* OpenCode 1.19.6 [checks recent calls](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/session/processor.ts#L353-L379) for the same tool and arguments. Three matches trigger a permission decision. Its [edit tool](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/tool/edit.ts#L178-L207) returns the diff and language server diagnostics. The [session](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/session/prompt.ts#L1278-L1304) distinguishes tool use from a completed response.
* OpenHands SDK 1.66.0 distinguishes [repeated observations](https://github.com/OpenHands/software-agent-sdk/blob/v1.66.0/openhands-sdk/openhands/sdk/conversation/stuck_detector.py#L181-L218), [recurring errors](https://github.com/OpenHands/software-agent-sdk/blob/v1.66.0/openhands-sdk/openhands/sdk/conversation/stuck_detector.py#L357-L407) and cycles. Its [terminal](https://github.com/OpenHands/software-agent-sdk/blob/v1.66.0/openhands-tools/openhands/tools/terminal/definition.py#L175-L196) reports a completed command's exit code even on silent success. The [agent](https://github.com/OpenHands/software-agent-sdk/blob/v1.66.0/openhands-sdk/openhands/sdk/agent/agent.py#L268-L293) discards actions following a finish request in the same batch.

Kaos already [compares calls and results](../../../kaos/harness/loop_guard.py). The two expensive workers changed their shell commands after writing the requested files. Lowering the repeat threshold would still allow those commands and could interrupt useful polling.

## What we changed

In Kaos, a silent foreground command that succeeds now reports exit code zero. A shell message cannot end an assignment. For an eligible single native worker, consecutive successful writes to every file in the declared set trigger an [isolated project check](../../../kaos/harness/factory_finish.py). The changed paths must match exactly. Draft edits, shell activity and mixed batches clear the submission record. A failed check returns control to the worker. Full turns, hooks, issue work, specialist roles, procedures and builds without a separate direct acceptance script stay on the regular path.

The coordinator still runs its own checks. Ending an assignment cannot approve a patch, save a prediction as a rule or grant permission. The new behavior adds no model calls for verification.

The planner also checks whether a single assignment omitted an explicitly requested interface. It can restore a missing file only when the goal requests all contracts in a named specification and the file list, project inventory and documented interfaces agree. Ordinary constraints on input mutation or dependencies no longer cancel this check. A conflicting file restriction still prevents expansion.

## Four known failures

The original comparison exposed these projects. These are diagnostic repeats. The handoff and scope changes are in `e391264`. The capacity projection is in `f14095d`. We added it after the caption, shipping and editor repeats, before the parcel task, then repeated the caption task. We used the unchanged build at `9bc900c` as a local control. OpenHands and OpenCode both finished the caption and editor tasks on our repeat. OpenHands used nine and 15 calls respectively. OpenCode used seven and nine.

* **Shipping fees.** The worker wrote both files, ran a silent check, then tried additional assertions and exhausted 24 calls. Its withheld code failed the hidden tests. With the new handoff, four calls produced a passing submission.
* **Captions.** The unchanged worker used 16 calls and the first revision used six. Both produced correct code that Kaos withheld. The planner expected one unit of squared unused width. The project test already established that the first line was “hi us” at width five. It filled the line exactly. The specification excludes the final line, so the correct answer was zero. With the calculation in place, the rerun passed all checks and detected the planted bug. It used draft edits and 17 calls. We found no speed gain on this task.
* **Parcel loads.** The original planner omitted the second file. One predicted partition dropped an input. Kaos now checks that flattening a documented lossless partition reproduces the input in order. It can calculate remaining capacity from the groups in a project assertion. Both files passed in seven calls.
* **Undo and redo.** The original comparison found a stale return value after undo. The unchanged control passed this time in eight calls. The revised worker also passed, in nine calls. We cannot attribute this recovery to the changes.

## Independent checks

[Cross-function checks](../../../kaos/harness/language_checks.py) can now calculate a sequence of lengths from project assertions covering every prefix. Missing observations, ambiguous text lengths and conflicting saved expectations prevent the derivation. Capacity calculations use confirmed groups and an explicit limit. They never take expected values from a worker's implementation.

On the 42 previous projects, deterministic generation alone produced 42 checks that all passed on the reference solutions. They detected 16 of 42 seeded faults (38.1%), up from 14 (33.3%). The two additional detections were captions and parcel loads, both known cases. This result excludes planner guesses. It measures a different capability from completing a project.

## Fresh comparison

We froze [six new projects](handoffs.py) in `5c3451d` and used Kaos `f14095d` for all six first attempts. Three were repairs. Three started with empty functions. The projects included 60 hidden output assertions and checks for input mutation. This is a smaller sample than the preceding 42-project trial. Each harness had the same project files, local Qwen4-35B-A3B Q4_K_M model, temperature zero, seed 42, 24-call maximum and 180-second deadline. The harnesses rotated order on one model slot. Regression tests ran concurrently, so timing is descriptive.

| Harness | Completed | Files passed in isolation | Calls | Input tokens | Generated tokens | Median seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kaos | 83.3% | 83.3% | 31 | 36,543 | 6,701 | 20.0 |
| OpenCode 1.19.6 | 50.0% | 83.3% | 93 | 936,651 | 8,585 | 37.6 |
| OpenHands SDK 1.66.0 | 50.0% | 83.3% | 94 | 1,041,844 | 14,725 | 48.5 |

A completion requires a successful exit, the requested scope, and passing smoke, project and hidden checks. The isolated grade copies only the requested files into a clean project, regardless of exit status. Prompt counts include cached context and do not represent a bill. This trial used no paid inference API.

| Project | Kaos | OpenCode | OpenHands |
| --- | --- | --- | --- |
| Event waiting list | Passed with review | Passed | Passed |
| Playlist history | Withheld, incorrect | Call limit, incorrect | Call limit, correct files |
| Sensor readings | Passed | Passed | Passed |
| Relay timestamps | Passed | Call limit, correct files | Call limit, correct files |
| Stock corrections | Passed | Passed | Passed |
| Radio windows | Passed | Call limit, correct files | Call limit, incorrect |

Kaos finished five projects and the other harnesses finished three each. **All three produced correct files on five projects.** Both competitors exhausted the call allowance on the same three tasks. In Kaos the runner applied reviewable patches in a disposable copy. The waiting list implementation was correct, but a prediction incorrectly removed a guest for an admission that happened before the guest arrived. Four Kaos submissions (66.7%) passed without an unresolved prediction.

The generated checks matched the reference on 29 of 30 examples and detected four of six seeded faults. Without any planner predictions, the deterministic checks alone produced three correct checks on the waiting list and detected none of the six planted bugs. Most of the coverage here still depends on the planner.

### Additional input coverage

After scoring, we ran a [separate deterministic sweep](handoff_sweep.py) over 4,559 input sequences across the same six projects. The sweep compares both functions with independent calculations and checks input preservation. The reference implementations passed and the six deliberately faulty implementations failed. The same five projects per harness passed the isolated grade. The extra inputs do not increase the number of independent projects.

### Playlist repair after scoring

The playlist needed distinct tracks ordered by their last play. Updating an existing JavaScript Map entry kept the track's original position. The helper returned the correct history, and the caller returned the right members in the wrong order. Kaos correctly withheld this patch. Its original retry rule required an independently derived answer.

In `78b3207`, a documented ordering relationship can justify one retry when enabled. Kaos checks for a declared dependency, a tested helper, matching signatures, the same distinct values and repeatable evidence from isolated calls. It gives the caller the input and the ordering problem. It keeps the expected answer private. Changing, unsupported or contradictory evidence cannot authorize this retry.

In a separate repeat, only the caller ran again. All six planned checks and the hidden tests passed without a dispute. The run took 12 calls, including recovery. The repaired code also passed all 781 playlist sequences. The original score above still counts this as a failed submission.

## Reproduce locally

Use the isolated Mac and local model setup in the [benchmark guide](README.md). The comparison used the frozen build above. The audit and sweep commands are available in the current private checkout.

```sh
P=benchmarks/factory/products
python "$P/handoffs.py" --controls
python "$P/handoffs.py" "$RUN/fresh"
python "$P/handoffs.py" --report "$RUN/fresh"
python "$P/decision_audit.py" --handoffs "$RUN/fresh"
python "$P/replay_interactions.py" isolate --handoffs
python "$P/handoff_sweep.py" "$RUN/fresh"
```
