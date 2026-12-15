[Tutorials](README.md) / Deterministic learning

# Turn a bug into a regression test

A bug report describes an outcome. A regression test makes that outcome observable every time the code changes. Start by identifying the smallest input that exposes the failure.

[![Turn a bug into a regression test](../../website/assets/tutorials/behavior.webp)](https://www.kaosharness.com/learn/behavior)

**[Watch the narrated tutorial (0:38)](https://youtu.be/AMWPqHhV3Hw?t=0)** · [Read online](https://www.kaosharness.com/guides/behavior) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/digest)

## Before you start

Use examples/digest with Node.js, a supported sandbox and learning enabled. The same process works with other languages through the project runner.

## 1. Choose a learning mode

Use Automatic to activate verified tests immediately, or Ask me first to review each proposal. Make sure Changes lists the right test command.

```
npm test
```

## 2. State the failure

Ask Kaos to fix the weekly digest so it excludes people who unsubscribed and keeps active subscribers in order.

Allow a focused new test file. The runner must print a distinctive assertion label on failure so Kaos can verify why it failed.

## 3. Read the proof

Inspect the generated test and its replay. The named assertion must fail twice on the original and pass twice on the correction.

An unavailable sandbox, a missing runner or a flaky test can prevent validation. Fix that problem before relying on the check.

## 4. Review future changes

Open Learning, then Project checks. Enable a pending check if needed and run Check session changes after another edit.

Commit the verified test with the fix. Review the agent diff if a later repair fails. Avoid changing the runner during this exercise.

## Check your result

A later edit that reintroduces an unsubscribed recipient fails the saved test. A passing edit needs no repair.

Keep the expected output independent of the function under test. Otherwise both can change together and continue to agree.
