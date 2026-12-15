[Tutorials](README.md) / Software factory

# Block a returning upload bug

A worker simplifies a handler and accidentally moves the upload key inside the retry loop. Nobody mentioned duplicate photos in the new request. The saved browser check still runs.

[![Block a returning upload bug](../../website/assets/tutorials/browser-replay.webp)](https://www.kaosharness.com/learn/browser-replay)

**[Watch the narrated tutorial (0:38)](https://youtu.be/MHv93mlw5cQ?t=264)** · [Read online](https://www.kaosharness.com/guides/browser-replay) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-38.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/photo-retry)

## Before you start

Complete the photo upload tutorial with Automatic learning. The follow-up edit is scripted to reintroduce the bug.

## 1. Start from a verified fix

Your first fix is in the project. The next developer wants to simplify the upload handler. They don't mention retries.

Choose New build and select the same project. You can change the worker model.

## 2. Look for the saved scenario

Open Browser checks. The photo scenario is active. Leave the new scenario field empty. Kaos selects the saved check automatically.

Use the same project test command. Start the build without adding any scenario JSON.

## 3. See why it stopped

The ordinary smoke test passed. But the revised handler saved two photos again, so Kaos blocked the patch before it reached the project.

Inspect the failed step and the combined diff. Your project still contains the earlier working version.

## 4. Verify another repair

Restore the stable upload key in a new build. Check that the retry produces one saved photo before you apply the patch.

Retire the scenario only if the requirement has changed. You can enable a retired scenario again from the project plan.

```
kaos factory scenarios
```

## Check your result

The failed build leaves upload.js unchanged. Active scenarios run again on the next build.

If the scenario is missing, check the selected project and learning mode. Pending scenarios need approval before automatic replay.
