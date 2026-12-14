[Tutorials](README.md) / Deterministic learning

# Evaluate, retire and restore checks

[![Evaluate, retire and restore checks](../../website/assets/tutorials/retire.webp)](https://www.kaosharness.com/learn/retire)

**[Watch the narrated tutorial (0:37)](https://www.kaosharness.com/learn/retire)** · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md)

## Before you start

Use a project with an active check and a separate approved test command. The example shows a measured regression after changing a codec.

## 1. Open Learning

Find the check and read its original evidence. Select Ask me first if you want to decide when to retire a rule.

## 2. Read the comparison

Kaos can run the same independent tests before and after a repair. Passing before and failing after counts as a regression.

A failure followed by a pass counts as an improvement. Two passes are neutral. Two failures are skipped. Kaos records at most one result per conversation for a check.

## 3. Decide whether to retire

Three consecutive measured regressions in separate conversations trigger retirement in Automatic mode. In review mode choose Keep or Retire.

Inspect or undo any bad edit yourself. Retirement stops local selection. A project test runner can still discover a test file on disk.

## 4. Review the history

Use Restore when the rule is valid again. The new evaluation period starts fresh and previous results remain in history.

Replace CHECK_ID with the identifier shown by the first command. If results are missing, check the replay budget, sandbox and runner.

```
kaos lessons
kaos lessons show CHECK_ID
```

## Check your result

The local status matches your decision. Retirement on your machine leaves each teammate’s decision unchanged.
