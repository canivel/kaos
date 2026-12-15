[Tutorials](README.md) / Software factory

# Catch a duplicate photo upload

One click sends two upload requests. The server saved the first photo, but its reply never reached the browser. A retry should recover the result without creating another copy.

[![Catch a duplicate photo upload](../../website/assets/tutorials/browser-checks.webp)](https://www.kaosharness.com/learn/browser-checks)

**[Watch the narrated tutorial (0:39)](https://youtu.be/MHv93mlw5cQ?t=223)** · [Read online](https://www.kaosharness.com/guides/browser-checks) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-38.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/photo-retry)

## Before you start

Use a copy of examples/photo-retry with scenario.json kept outside the worker folder. Install Node, Chrome and the browser runner. The video uses scripted edits with real Chrome checks.

## 1. Simulate a lost response

A customer uploads one photo. The server saves it, but the reply never arrives. In Browser checks, choose Use photo example.

Enter python3 -m unittest discover as the suite. Ask the worker to keep the same upload key across retries. Choose Automatic learning, review the plan and start the build.

```
kaos factory browser-install --approve
```

## 2. Inspect the original

Select the failed upload step. The browser retried the request. Two copies were saved because the app generated a different key on every attempt.

The simulator accepts the first POST to /uploads and drops its response. The check counts distinct writes separately from requests.

## 3. Check the fix

Select the final step under Combined. Both attempts now use the same key. Two requests produced one saved photo.

Compare the original and combined screenshots. Inspect upload.js in the patch. Both the visible text and the stored count have to agree.

## 4. Apply and remember

After two failures on the original and two passes on the patch, apply the fix. Kaos saves the scenario for later builds in this project.

Review first keeps it pending. With learning off, the scenario runs once for this build and is never saved.

## Check your result

The build shows Applied and the browser check appears in the next plan.

Generate the upload key once per photo. Reusing a single key across different photos would introduce a separate bug.
