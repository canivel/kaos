# Kaos recordings

This folder is outside the Vercel project. The source cuts and alternate sizes stay here for editing. All playback uses YouTube. See the [website guide](../website/README.md#tutorials) for updating timestamps, images and captions.

| Topic | YouTube | Cover |
| --- | --- | --- |
| Desktop | [11 chapters](https://youtu.be/PYU2wTi6sEw) | [JPG](covers/desktop-cover.jpg) |
| Software factory | [9 chapters](https://youtu.be/MHv93mlw5cQ) | [JPG](covers/factory-cover.jpg) |
| Deterministic learning | [10 chapters](https://youtu.be/AMWPqHhV3Hw) | [JPG](covers/learning-cover.jpg) |
| Agent runtime | [10 chapters](https://youtu.be/3_MW8PBnXk0) | [JPG](covers/runtime-cover.jpg) |
| Memory and evaluation | [8 chapters](https://youtu.be/2xiTj8Rql1Q) | [JPG](covers/memory-cover.jpg) |
| Integrations | [4 chapters](https://youtu.be/bRwTiRc-vfs) | [JPG](covers/integrations-cover.jpg) |
| Festival demo | [5 chapters](https://youtu.be/0xy1PuGa4o8) | [JPG](covers/festival-cover.jpg) |

## Development preview

[Schedule a fix and review the result](queue.mp4) · [Captions](queue.vtt) · [Thumbnail](covers/queue-cover.jpg)

Suggested YouTube title: Schedule a bug fix in Kaos Software Factory and check the result

A file transfer counts the same chunk twice. Follow a sample issue from the desktop queue to a verified patch. Learn when Kaos starts work and what to check before approving a change. This walkthrough uses a simulated GitHub issue and a scripted worker. The desktop queue, reproduction and test results are real. Recorded from a development build.

[Turn two fixes into a reusable check](repeat.mp4) · [Captions](repeat.vtt) · [Thumbnail](covers/repeat-cover.jpg)

Suggested YouTube title: How Kaos learns a check from two JavaScript fixes

A camera importer and an album importer both save duplicates when a delivery repeats. Watch two scripted workers make the same fix, review the rule in Learning and see a third edit fail and recover. The app runs the project tests and the deterministic checks. [Try the photo library example](../examples/photo-library).

[Review a browser fix on the iPhone simulator](companion.mp4) · [Captions](companion.vtt) · [Thumbnail](covers/companion-cover.jpg)

**Review a duplicate upload fix on the Kaos iPhone simulator**

A lost reply saves the same photo twice. Follow a reviewer from a single-use invitation to the two browser screenshots that show what changed. A scripted worker made the edit. Chrome replayed the upload against a local SQLite database. The host revokes the simulator’s access and the screenshots disappear. This development build requires a simulator and a local host.

[Try a staged release and roll it back](rollout.mp4) · [Captions](rollout.vtt) · [Thumbnail](covers/rollout-cover.jpg)

**Test a local release with 10% of visitors and roll it back in Kaos**

Stage two applied browser builds, send a small share of local visitors to the second version and restore the original files. This example uses the desktop preview on a development computer. It does not change a production deployment.
