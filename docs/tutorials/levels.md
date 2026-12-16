[Tutorials](README.md) / Software factory

# Archive · Evaluate and restore a specialist

Archived through 3.14.5. New Factory builds use model-planned assignments. Photo import, field notes and species lookup all handle bird names. Follow one change from two independent fixes to a reviewed specialist version. Then see what Kaos does when a different specialist fails.

[![Archive · Evaluate and restore a specialist](../../website/assets/tutorials/levels.webp)](https://www.kaosharness.com/learn/levels)

**[Watch the narrated tutorial (1:01)](https://youtu.be/_Ss6cjJxmqs?t=0)** · [Read online](https://www.kaosharness.com/guides/levels) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-levels.md)

## Before you start

Archived through 3.14.5. New Factory builds use model-planned assignments. Open Specialist evolution in a trusted project.

## 1. Choose who approves changes

In this wildlife survey app, the same bird appears under different names. I choose Review so I can approve each improvement. The workers are scripted. The tests really run.

In Software Factory, open Specialist evolution and check the folder. In Controls, select Review, choose a daily limit and save. The limit counts worker evaluations. In Advanced, give each worker one file, a model and a separate final acceptance test. Select specialists and inspect the plan before starting.

## 2. Check a new example

Photo import and field notes both switched to canonical names. Before the next edit, Kaos predicted the same fix for species lookup. A separate test with a barn owl confirmed it.

An active project check already identifies the old call. Two applied changes in different files demonstrate the correction. For species lookup, Kaos records a prediction before the worker edits the file. The output must match exactly and pass the new case. Repeating a previous input gives no additional confirmation.

## 3. Use the verified correction

I promote this version. Next time this specialist sees the same call, Kaos can correct it in the draft. The project still has to pass its tests.

In Specialists, select Species lookup. Inspect the proposed change from names.display to names.canonical, review the supporting results and choose Promote version. Only a matching draft in this project can use the correction. Use Restore baseline to remove the revision.

## 4. See what counted

Here’s another specialist. Observation history reached level one after six distinct results. For each one, the test passed twice with the change and failed twice without it.

Select Observation history and expand How Kaos evaluates this specialist. The score includes verified results, repeatability, tests with the change removed, efficiency and your feedback. Choose Yes or No on a verified delivery, or withdraw your feedback. Hide levels if you prefer just the results.

## 5. Recover from a failure

Offline sync failed its test. Kaos stopped using that specialist and switched back to a standard draft. I can review the failure and restore the baseline when I’m ready.

Select Offline sync and inspect the failed result. A failed evaluation suspends reuse. Check Activity for changes. Restore baseline clears the revision for future selections. It leaves applied files alone. Choose Off in Controls to stop further evolution.

## Check your result

Confirm the reviewed correction becomes active and the failed specialist shows Rolled back.

The example uses scripted workers and real project tests. Use a trusted checkout. Kaos repeats your acceptance command in temporary copies. A level measures local results for this project, model and assignment.
