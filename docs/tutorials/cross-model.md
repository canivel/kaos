[Tutorials](README.md) / Deterministic learning

# Reuse checks with a local model

A local model can change code that a hosted model wrote earlier. The project can still test the same behavior without putting the entire earlier conversation into the new prompt.

[![Reuse checks with a local model](../../website/assets/tutorials/cross-model.webp)](https://www.kaosharness.com/learn/cross-model)

**[Watch the narrated tutorial (0:32)](https://youtu.be/AMWPqHhV3Hw?t=42)** · [Read online](https://www.kaosharness.com/guides/cross-model) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/arena)

## Before you start

Use examples/arena. The offline replay requires Node.js 22 or newer. The original desktop walkthrough switches from GPT to local Qwen.

## 1. Reproduce a duplicate

Send play forty-seven twice after a reconnect. Confirm the incorrect winner before asking for a correction.

## 2. Correct the behavior

Ask the agent to count each play once. Then ask it to exclude canceled plays. Let the agent add separate tests.

## 3. Check both rules

Open Learning and confirm both regression checks are active. Keep the project and runner unchanged.

## 4. Change models

Open a fresh conversation with a local model. Ask for a batch scorer without repeating the two rules.

Inspect the replay below to see both failures and the repair without making a model call. Run from the repository root.

```
node examples/arena/replay.js
```

## Check your result

Pulse wins 99–98. A different project or an edited test file can prevent automatic selection.

Open the same project and keep its test command available. Changing the model does not move the project memory to another checkout.
