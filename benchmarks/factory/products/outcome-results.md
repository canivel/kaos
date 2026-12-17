# Factory acceptance experiments

December 16, 2026 · Private 4.0 development build · [All 26 attempts](outcome-results.json)

We tested Kaos Factory, OpenCode 1.19.6 and the OpenHands SDK 1.66.0 with one local Qwen3-Coder-30B-A3B-Instruct model. All three received the same task, starter files, visible tests and model settings. The harnesses had separate working folders and no access to the independent grader. We required a clean exit within budget, changes restricted to the requested files and passing smoke, visible and hidden tests. Total time and tokens include unsuccessful attempts. Tokens include input sent on repeated calls and output. They are not a dollar estimate.

[Follow the subsequent eight-task comparison and acceptance fixes](module-results.md).

## Two new single-module tasks

We froze the [two tasks](holdout.py) before running them once per harness. Each allowed 16 calls and 180 seconds. All three passed the outage-duration task. The notification task decided both paired comparisons.

| Harness | Completed | Submitted code passed checks | Calls | Total seconds | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 100% | 100% | 29 | 52.61 | 67,006 |
| OpenCode | 50% | 50% | 29 | 79.86 | 232,853 |
| OpenHands SDK | 50% | 100% | 29 | 85.74 | 238,907 |

OpenCode missed an equal-sequence read-state change. OpenHands left passing code on disk but exhausted its model allowance and exited unsuccessfully. Kaos and OpenHands had identical functional scores on these two tasks. Each harness used 29 calls. Kaos sent fewer input tokens. Concurrent local tests and normal machine load can affect elapsed time. Two tasks and one model do not support a general speed or quality ranking.

## Four development tasks

The [two-file tasks](outcomes.py) had a tighter limit of 12 calls and 180 seconds each. The initial planner used four to six calls per task and produced no executable examples. The gateway enforced 12 calls for all three harnesses, but the first Kaos adapter told its planner it had 24. We aligned the internal allowance and the gateway on the reruns. Only Kaos was tuned and rerun. Keep these results separate from the two fresh tasks.

| Attempt | Completed | Submitted code passed checks | Calls | Total seconds | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial Kaos | 0% | 0% | 45 | 81.50 | 73,310 |
| OpenCode | 0% | 50% | 48 | 124.98 | 352,495 |
| OpenHands SDK | 0% | 75% | 48 | 113.99 | 348,889 |
| Kaos with bounded planning | 0% | 0% | 34 | 85.18 | 58,498 |
| Kaos with the explicitly requested short specification | 25% | 25% | 34 | 76.55 | 58,770 |

Kaos completed billing reconciliation. The other builds had a missing import in the game, a budget stop on the data feature and incorrect generated expectations for the mobile editor. Factory does not submit an unverified internal patch. Other harnesses can leave partially completed work in the checkout. The secondary column evaluates only the submitted files, ignoring the process exit code. No partial patch earned a completion.

We found an error in the hidden data-science test after the first run. The available values at time two are 1 and 9. The median is 5. We corrected the original expectation of 1, tested all six reference implementations, regraded the saved submissions and retained every original exit code. [Reference controls](outcome_controls.py)

## Did the generated tests check the right thing?

We evaluated the planner's proposed inputs separately from the workers' code. For each task we ran the same examples against an independent reference and one deliberately changed behavior. We chose these diagnostic changes after seeing the tasks. [Audit driver](audit_examples.py)

| Task | Examples matching the reference | Changed behavior caught |
| --- | ---: | --- |
| Team credits | 2 of 2 | No, accepting Boolean amounts went undetected |
| Game reconnect | 2 of 2 | No, equal revisions were untested |
| Time-aware prediction | 2 of 2 | Yes, excluding observations at the cutoff |
| Mobile undo | 0 of 6 | No, the proposed expectations were invalid |
| Notification state | 3 of 3 | Yes, keeping the first row on a tie |
| Outage duration | 3 of 3 | Yes, double-counting an overlap |

Twelve of 18 answers were correct. Only three of six tasks had an example that distinguished the selected fault. The six errors came from the same undo contract. The planner treated an append as two separate actions. The reference implementation rejected those expectations too. Treat generated examples as reviewable evidence. Keep owner tests and independent graders. The later review and recheck UI received scripted tests. It did not change any benchmark score.

## Reproduce locally

Use the [isolated Mac setup](README.md#what-stays-fixed) and start the local model once. Choose empty trial folders. The first two commands use no model.

~~~sh
python benchmarks/factory/products/outcome_controls.py
python benchmarks/factory/products/continuity.py
python benchmarks/factory/products/outcomes.py "$RUN/development"
python benchmarks/factory/products/holdout.py "$RUN/followup"
python benchmarks/factory/products/audit_examples.py "$RUN/development" "$RUN/followup"
~~~

The continuity test uses scripted changes in four small projects. In each project Factory applied a correction, an alternative implementation and a version-file change, blocked a restored bug, and allowed a changed requirement after explicit retirement. This exercises local verification and persistence. Real UI journeys, production services and cross-model repair quality remain open.

The current checkout includes diagnostics and owner-test precedence added after the measurements. Use these cases for regression testing and reserve fresh repositories for the next comparison.
