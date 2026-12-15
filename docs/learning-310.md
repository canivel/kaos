# Review a rule learned from two accepted builds

Suppose a retry inserts a duplicate event. A worker changes `client.submit(event)` to `client.submit_once(event)` in the checkout code. Later, another worker makes the same change in the billing code. Kaos can suggest a rule for new calls in the same directory. You review both examples before enabling it.

[Try the runnable photo import example](tutorials/photo-import.md) · [Watch the two fixes and the third edit](https://youtu.be/mgcuNJKuRrk)

## Reproduce the behavior

1. Open a project where the old function appends events and the new one stores each event once. Keep the same verification command for both builds. Choose automatic learning or review.
2. In the first build, assign the checkout fix. Give Kaos a separate acceptance test that submits events 1, 1 and 2. It should observe exactly the sequence 1, 2. Review and apply the first verified change.
3. Perform the same migration in a different file in the same directory. Require another independent acceptance test. Review and apply it. In **Learning**, inspect the proposed check and its two build references.
4. Confirm the old method really is wrong throughout that scope. If it is still appropriate for some calls, leave the proposal pending. Otherwise activate it.
5. Try a third change that uses the old call. Inspect the file and line that triggered the check. A comment about the old call should stay quiet. A [runnable regression](../tests/test_repeated_transfer.py) tests both outcomes in a new Git clone.

The learner considers a narrow edit to a qualified call. It needs separate applied builds, different source files, the same verification command and a passing independent acceptance test. It ignores test files and requires the same call arguments. Repeated text in a conversation cannot activate a rule.

## Correct a false alarm

If an active check reports the wrong behavior, inspect the most recent event. Select **Flag false alarm** in Learning. Kaos suspends that rule for review. Older event IDs cannot flag a newer event. Review the original intent before restoring it. Measured wins, losses, evaluation time and manually reported errors are separate signals.

From the CLI, run `kaos factory evidence --cwd .` to find the entry and event IDs. Review them, then run `kaos factory false-alarm ENTRY_ID EVENT_ID --cwd . --approve`. Use `kaos factory patterns --cwd .` for recurring tool categories and skill combinations. A pattern is a frequency count. It grants no permissions.

## What we tested

The [call-matching experiment](../benchmarks/factory/recurrence.py) uses eight migrations across 16 suffixes. It compares the detected calls with a literal search for the old method followed by a parenthesis. The [results](../benchmarks/factory/recurrence-results.json) cover 640 positive source fragments and 1,024 negative controls. The matcher detected all 640 with zero false alarms on these examples. Literal matching found 384 calls and flagged 640 controls.

These are generated fragments. Python uses its syntax tree. Other languages use packaged lexers and a qualified-call pattern. A matching name can refer to a different type, which is why activation still requires review. The Git transfer test uses scripted edits and real verification commands. It does not establish behavior across different live model providers.

## When the first worker fails

For a job with one assignment, set its acceptance command to a test of observable behavior. Save a fallback model if you want Kaos to try a second model within your budget. A rejected worker's files are discarded. The second worker starts from the original files and has to pass the test. Kaos runs the acceptance command again on the combined changes.

If the single assignment covers all the changed files, both passes qualify the applied change as one observation. Two attempts to fix one file still count as one build. For a plan with multiple workers, supply a project-wide acceptance command. A test of one worker's changes cannot establish that the combined project works.

## Replay cost

The [scan benchmark](../benchmarks/factory/replay_scale.py) reads scoped checks from SQLite and scans temporary TypeScript files. Every file includes comments that mention the old method. Half of the actual calls still use that method. The benchmark checks the exact rule, file and line of every expected hit on every scan.

| Active checks | Changed files | Expected hits | First scan | Median of seven further scans | Peak Python allocations on a separate warm scan |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 32 | 2 | 16 | 29.8 ms | 2.0 ms | 67 KiB |
| 128 | 8 | 64 | 39.2 ms | 13.2 ms | 232 KiB |
| 256 | 16 | 128 | 69.9 ms | 40.6 ms | 458 KiB |

[Raw samples](../benchmarks/factory/replay-scale-results.json) are from one Mac with other work running. Each size starts a new process. The first scan includes lexer loading and excludes interpreter startup, creating the files and seeding the database. The memory measurement uses Python's allocation tracer and excludes native memory. These timings cover local scans only. Run `python -m benchmarks.factory.replay_scale` from the repository root.

## Local model trials

We used two small Python projects. In the warehouse project retries were creating duplicate parcel receipts. In the podcast project retries were publishing the same clip twice. Each project had two entry points to fix. Every test submitted items 3, 1 and 3 and required the result to be 3, 1 in that order.

| Configuration | Applied changes out of four | Proposals out of two | Successful transfers out of two | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| Qwen3 0.6B alone | 0 | 0 | 0 | 11,151 |
| Qwen3.8 27B alone | 4 | 2 | 2 | 26,383 |
| 0.6B with 27B fallback before the fix | 4 | 0 | 0 | 38,920 |
| 0.6B with 27B fallback after the fix | 4 | 2 | 2 | 42,611 |

The first small-model run left two files unchanged and renamed two functions. All four jobs failed safely. In the fallback trials the small model failed each worker acceptance test. The 27B model made all four accepted edits each time. Before the fix, the learner missed both migrations because it looked only for a project-wide acceptance command. The retest used the same tasks in new repositories. Starting with the larger model used fewer tokens here.

The [driver](../benchmarks/factory/live_learning.py) gives single-model jobs six calls and a project-wide acceptance command. Fallback jobs share twelve calls and use the equivalent worker-level test. The script approves known proposals only in the fixture, checks each rule in a separate Git clone and verifies that a comment produces no alert. It injects three negative evaluations to exercise retirement, then restores the check. The [run records](../benchmarks/factory/live-learning-results.json) include model revisions, failures and usage. These are two local models from the same family. This experiment does not measure learning across providers or how often a real team should retire a rule.

To reproduce, run two local OpenAI-compatible servers using the recorded model revisions. Set temperature to zero and disable thinking in the chat template. From the repository root, choose a new output directory for each run.

```sh
python -m benchmarks.factory.live_learning out/small small --port 19861
python -m benchmarks.factory.live_learning out/large large --port 19862
python -m benchmarks.factory.live_learning out/fallback small --port 19861 --fallback-port 19862 --fallback-model large
```

## When a worker adds a file outside the assignment

On a later fallback run, a general instruction to put new coverage in another file conflicted with “Edit only episode.py.” The proposed podcast patches fixed the behavior and included extra test files. Neither qualified for application. We removed the unconditional instruction and added a second check that compares the worker’s actual changed paths with an explicit single-file directive.

| Same two projects, each in a new checkout | Applied changes | Verified transfers | Total tokens including rejected work |
| --- | ---: | ---: | ---: |
| Conflicting instruction | 2 of 4 | 1 of 2 | 53,115 |
| Revised instruction and path check | 4 of 4 | 2 of 2 | 43,015 |

[Run records](../benchmarks/factory/scope-evidence.json) include both trials. In the second run both imported checks caught a later violation and ignored a comment. Both also retired and restored under controlled conditions. This is a targeted retest on known tasks. The token counts describe these runs only. The [assignment benchmark](../benchmarks/factory/assignment_checks.py) separately checks explicit protected test edits before the worker starts.
