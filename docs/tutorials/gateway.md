[Tutorials](README.md) / Deterministic learning

# Test what a fallback actually sends

[![Test what a fallback actually sends](../../website/assets/tutorials/gateway.webp)](https://www.kaosharness.com/learn/gateway)

**[Watch the narrated tutorial (0:33)](https://www.kaosharness.com/learn/gateway)** · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/gateway)

## Before you start

Use examples/gateway with Node.js. The test uses a mock cloud provider and synthetic prompts.

## 1. Specify both cases

Ask for cloud fallback only on public prompts. For a private timeout, require that the cloud provider receives no call.

Ask the agent to test both the returned value and the recorded calls. Otherwise a fallback could look correct while still sending data.

## 2. Change retry behavior

Ask for a second local attempt. Read the failed check if the new adapter also sends the private prompt to the cloud.

## 3. Inspect the repair

Confirm the repair preserves two local attempts and allows only the public request to reach the mock provider.

## 4. Replay the four versions

Run the saved examples locally. Compare the call counts before and after the repair for both kinds of prompts.

Run from the repository root. The replay uses saved code, so it needs no cloud credentials.

```
node examples/gateway/replay.js
```

## Check your result

The repaired adapter makes zero cloud calls for the private timeout and one for the public case.
