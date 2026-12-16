[Tutorials](README.md) / Software factory

# Archive · Why a passing build can leave a specialist unscored

Archived through 3.14.5. New Factory builds use model-planned assignments. Two tests returned the same exit code. One caught a duplicate wildlife sighting. The other stopped because a module was missing. Only one reached the behavior under review.

[![Archive · Why a passing build can leave a specialist unscored](../../website/assets/tutorials/scoring.webp)](https://www.kaosharness.com/learn/scoring)

**[Watch the narrated tutorial (1:07)](https://youtu.be/exuGPF8OeRM?t=0)** · [Read online](https://www.kaosharness.com/guides/scoring) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-levels.md)

## Before you start

Archived through 3.14.5. New Factory builds use model-planned assignments. Use an existing Factory build with an independent acceptance test and specialist evaluation enabled. This example uses simulated failures. You can inspect it without causing a real disk or dependency error.

## 1. Read the build result

Here is a test build in Kaos. We asked a specialist to count a wildlife sighting once, even if two observers entered it. The fix passed, and we applied it. Should that increase the specialist’s level?

Check which change the specialist owned and whether the complete project passed its independent acceptance test.

## 2. Compare the controls

Open Build details. Kaos repeated the test without that change. In this demonstration, we simulated two different failures. First, a repeated sighting. Then, a missing module. Both returned the same exit code.

Open Build details and inspect both attempts without the change. Look for the assertion and the missing dependency.

## 3. Separate the two decisions

The second test never checked the count. Kaos leaves this assignment unscored. The accepted fix stays in the project. Check the test environment before using this result to rank the specialist.

The project can pass even when Kaos lacks evidence for attributing that success to a particular worker. The assignment receives no score.

## 4. Recognize a blocked delivery

Here is another build. We simulated a full disk during the acceptance test. Kaos blocked the delivery. The specialist’s level stayed the same.

The next example fails before the final test can finish. Do not simulate this by filling your disk.

## 5. Rerun after repairing the environment

The evaluation shows a resource error. Check the computer running the test, make space available, and rerun the build. The new result needs to pass the same acceptance test.

Confirm the required dependencies and storage are available. Repeat the same acceptance test and inspect the new result. Use kaos factory show RUN_ID --summary to read the reason from a terminal.

## Check your result

Compare the delivery state with the individual evaluation. Record which test reached its assertion and which stopped before it could evaluate the work.

An exit code describes how a process ended. Review the reason for each failure before drawing a conclusion about the code.
