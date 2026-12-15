# Review a rule learned from two accepted builds

Suppose a retry inserts a duplicate event. A worker changes `client.submit(event)` to `client.submit_once(event)` in the checkout code. Later, another worker makes the same change in the billing code. Kaos can suggest a rule for new calls in the same directory. You review both examples before enabling it.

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
