[Tutorials](README.md) / Software factory

# Reject a patch that passes weak tests

A festival scanner sees A17, B42 and A17 again. A test that checks only adjacent duplicates will pass the wrong fix. A separate acceptance case can expose the mistake.

[![Reject a patch that passes weak tests](../../website/assets/tutorials/acceptance.webp)](https://www.kaosharness.com/learn/acceptance)

**[Watch the narrated tutorial (0:33)](https://youtu.be/MHv93mlw5cQ?t=73)** · [Read online](https://www.kaosharness.com/guides/acceptance) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/festival)

## Before you start

Use the reviewed Festival plan. The example uses scripted edits and real isolated test runs, so the first attempt fails predictably.

## 1. Set an independent test

For the first worker, add the acceptance command. It checks a ticket scanned twice with a different ticket in between.

Set If this worker fails to a recovery model. The command runs outside the worker prompt. Review all commands, approve the temporary copies and start the build.

```
python3 acceptance_test.py
```

## 2. Inspect the rejection

Open the first attempt. It only removed adjacent duplicates, so the independent test still counted three guests.

Read the assertion and exit status. A denied permission or unavailable sandbox needs attention before a retry can help.

## 3. Follow the retry

The approved replacement starts from a fresh copy with the same prerequisites. It can make one new attempt.

Check that the replacement counts unique IDs across the entire list. A real model may solve this on its first attempt.

## 4. Verify the combined result

Expand the final output. With eight hundred places and two distinct guests, the board must show seven hundred ninety-eight places left.

Verify both the suite and board acceptance results before applying. Leave a failed build unapplied and revise the task.

## Check your result

The worker acceptance and combined tests pass. The source directory remains unchanged until you choose Apply.

Give the test a sequence the implementation has to handle correctly. A second copy of the same weak assertion adds little evidence.
