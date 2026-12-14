[Tutorials](README.md) / Software factory

# Keep a working test across builds

The festival board looks correct after a repair. The real question is what happens when another worker changes how the app counts guests next week.

[![Keep a working test across builds](../../website/assets/tutorials/factory-checks.webp)](https://www.kaosharness.com/learn/factory-checks)

**[Watch the narrated tutorial (0:37)](https://youtu.be/MHv93mlw5cQ?t=183)** · [Read online](https://www.kaosharness.com/guides/factory-checks) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/festival)

## Before you start

Complete the Festival build with learning enabled. The follow-up uses a scripted regression so you can see a repair.

## 1. Examine the evidence

Open the proposed ticket test. Check that the assertion fails on the original code and passes on the corrected version.

The original failure must identify the expected assertion. Unrelated setup failures do not establish a regression.

## 2. Keep the check

Apply the reviewed patch. Automatic learning activates qualifying checks. In review mode, open Learning and enable the proposed test.

Keep the project command and generated file unchanged. Commit the test with the implementation if other developers need it.

## 3. Request a refactor

Start a new build in the same project and ask for a simpler implementation of ticket counting. Leave the rule out of the instructions.

## 4. Inspect the repair

Look for the earlier test in the build evidence. If a draft counts every scan, inspect the failed assertion and the repaired patch.

To extend coverage, ask for a separate test of a new case against the same implementation. Inspect the proposed link to the original proof. Each accepted check has its own history.

## Check your result

The refactor still counts two guests. If a test is missing, check that it was accepted, its hash still matches and the original command is available.

Check that the saved test identifies the original failure. A passing build alone cannot establish that the test would catch the regression.
