[Tutorials](README.md) / Desktop

# Approve an edit and check the diff

A proposed change may solve the right problem in the wrong file. Compare the proposed edit with the actual diff before you accept the result.

[![Approve an edit and check the diff](../../website/assets/tutorials/edits.webp)](https://www.kaosharness.com/learn/edits)

**[Watch the narrated tutorial (0:33)](https://youtu.be/PYU2wTi6sEw?t=103)** · [Read online](https://www.kaosharness.com/guides/edits) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/festival)

## Before you start

Open examples/festival in a disposable copy. This lesson uses a scripted model with real Kaos file tools and tests.

## 1. Describe one change

In Ask mode, request that each ticket count once across all gates. Name the file so the scope is clear.

Use “Count each ticket ID once across all gates in admissions.py.” Leave the test files unchanged.

## 2. Review the request

Inspect the proposed write and its path. Choose Allow for this one edit, or Deny if the request is wrong.

Always saves a project rule. Stop or press Escape if you need to interrupt the turn.

## 3. Compare the lines

Open Changes. Counting every scan would count a second visit twice. The new code counts distinct ticket IDs.

Read the recap under your request. Expand the file count to confirm that only admissions.py changed in this turn. Choose Review changes and tests to inspect the current conversation diff in either Simple or Advanced view.

## 4. Run the acceptance test

Enter the acceptance command and choose Run tests. Check that a second scan at another gate leaves the guest count unchanged.

Run this in the Festival directory. You can use Undo turn to reverse the last edit. Review the diff again after undoing a turn.

```
python3 acceptance_test.py
```

## Check your result

The acceptance test passes and the diff changes admissions.py. Check the project path and Python installation if the command fails to start.

Check for deleted assertions and changes outside the requested component. Run the original tests as well as any new ones.
