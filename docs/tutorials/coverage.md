[Tutorials](README.md) / Deterministic learning

# Grow a regression suite over three changes

The first regression test protects one input. Later requirements can introduce a second and third boundary. Keep the original example while adding the missing cases.

[![Grow a regression suite over three changes](../../website/assets/tutorials/coverage.webp)](https://www.kaosharness.com/learn/coverage)

**[Watch the narrated tutorial (0:35)](https://youtu.be/AMWPqHhV3Hw?t=298)** · [Read online](https://www.kaosharness.com/guides/coverage) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/changelog)

## Before you start

Open examples/changelog. The recorded release notes example uses saved edits. Run its tests from a checkout with Node.js.

## 1. Protect the customer preview

Ask the agent to exclude draft items. Review the test against a fixture containing a draft and a published item.

## 2. Add a second decision

Include an internal dashboard in the input. Require that only public changes appear, and keep the original draft check active.

## 3. Try an old template

Restore the earlier template in a scratch copy. Inspect both failures and verify that the repair passes both tests.

## 4. Add a duplicate title

Ask for only the first copy of each title. Replay the three cases together to confirm that the earlier checks still hold.

```
node examples/changelog/replay.js
```

## Check your result

All three tests pass on the corrected implementation. The customer sees Offline maps and Faster search once each.

Rerun the earlier checks after each extension. A larger suite is useful only if it preserves the earlier behavior.
