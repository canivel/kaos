[Tutorials](README.md) / Agent runtime

# Compare two checkpoints and restore one

A later edit breaks a working result. Compare checkpoints to see exactly what changed before you decide which state to restore.

[![Compare two checkpoints and restore one](../../website/assets/tutorials/checkpoints.webp)](https://www.kaosharness.com/learn/checkpoints)

**[Watch the narrated tutorial (0:30)](https://youtu.be/3_MW8PBnXk0?t=94)** · [Read online](https://www.kaosharness.com/guides/checkpoints) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/checkpoints.md)

## Before you start

Use the practice gate agent only. Save unfinished work elsewhere before restoring a checkpoint. Run each command separately.

## 1. Record the baseline

Save a checkpoint before changing the rule. Copy the checkpoint identifier and label it as your baseline.

```
kaos checkpoint AGENT_ID --label baseline
```

## 2. Save a second state

Replace the rule with a deliberately wrong version, then take a second checkpoint. List both identifiers.

```
kaos write gate /rule.txt "count every scan"
kaos checkpoint AGENT_ID --label revised
kaos checkpoints AGENT_ID
```

## 3. Compare versions

Compare the first checkpoint with the second. The report should identify the rule file as modified.

Replace FIRST_ID and SECOND_ID with checkpoint IDs. AGENT_ID identifies the agent that owns both.

```
kaos diff AGENT_ID --from FIRST_ID --to SECOND_ID
```

## 4. Restore and verify

Restore the first checkpoint, then read the file. It should again say to count each ticket once.

```
kaos restore AGENT_ID --checkpoint FIRST_ID
kaos read gate /rule.txt
```

## Check your result

The agent file contains the original rule. The copy previously exported to your computer stays independent.

Preserve the current state before restoring an earlier one. Check the restored files against a known result.
