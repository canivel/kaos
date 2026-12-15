[Tutorials](README.md) / Software factory

# Turn two photo import fixes into a check

A camera and an album importer both save duplicate photos on retry. Fix each path separately and let Kaos propose a check for the next importer.

[![Turn two photo import fixes into a check](../../website/assets/tutorials/photo-import.webp)](https://www.kaosharness.com/learn/photo-import)

**[Watch the narrated tutorial (0:46)](https://youtu.be/mgcuNJKuRrk?t=0)** · [Read online](https://www.kaosharness.com/guides/photo-import) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/learning-310.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/photo-library)

## Before you start

Copy examples/photo-library into a new folder. Install Node.js and choose Automatic or Review first in Learning. The video uses scripted edits with real test runs.

## 1. One photo, two requests

A photo upload finishes, but the reply gets lost. When the phone retries, the app saves a second copy. A successful request alone would never catch this bug.

Run the smoke test, then the camera acceptance command. The latter should fail. Three deliveries contain just two distinct IDs.

```
node --test smoke.test.cjs
node acceptance.cjs camera
```

## 2. Two verified fixes

We fixed two different files. Both now use the method that saves each photo once. Each fix passed its own retry test before we applied it.

In Factory, use the smoke command for both builds. Change library.save(photo) to library.saveOnce(photo) in camera.cjs. Use the camera command for final acceptance. Review and apply, then repeat in album.cjs with the album command.

```
node acceptance.cjs album
```

## 3. Review the proposed check

Open Learning. Kaos found the same change in two builds and proposed a check. Review the examples and decide whether every call in this folder should follow it.

Keep the two edits to one line each. Use Open build 1 and Open build 2 to review the evidence. Choose Enable only if the old call is wrong across this scope.

## 4. Catch a later mistake

After approval, a later edit uses the old method. Kaos flags the exact line. If that call was intentional, flag the false alarm to pause the rule for review.

Ask for a drag-and-drop importer in drop.cjs. A correct first attempt stays quiet. To reproduce the warning in a scratch copy, have the agent use the old call. Inspect the reported line and any repair.

```
kaos factory evidence --cwd .
```

## Check your result

The second build proposes a rule for review. Once enabled, a new call to the old method triggers a check.

If the old method still belongs in some files, leave the proposal pending. A method name alone cannot tell you what every caller needs.
