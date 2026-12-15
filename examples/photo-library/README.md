# When the same fix happens twice

Two importers write to the same photo library. Normal imports pass. Retrying a delivery creates a duplicate. This example uses Node.js and the development branch of Kaos. Work on a copy of this folder.

1. Run `node --test smoke.test.cjs` and `node acceptance.cjs camera`. The first command passes. The second shows an extra photo.
2. In Software factory choose this folder, enable learning and use the smoke command for verification. Ask the worker to fix the duplicate in `camera.cjs` by calling the existing idempotent method. Set final acceptance to `node acceptance.cjs camera`. Review and apply a one-line change from `library.save(photo)` to `library.saveOnce(photo)`.
3. Start a new build for `album.cjs` with `node acceptance.cjs album` as final acceptance. Keep the same verification command. Apply the corresponding one-line change.
4. Open Learning in a conversation for this folder. Inspect both builds behind the pending check. Enable it if every importer in this folder should use the same API.
5. Ask another model to add a drag-and-drop importer in `drop.cjs`. If the new edit includes `library.save(`, the check flags it. A correct first attempt needs no intervention.

The inference currently requires a single changed line containing the same qualified call substitution in each file. Extra edits in the file, a renamed variable or a different verification command prevent a match. This example demonstrates review of a recurring pattern. It does not require Kaos to infer the complete business rule from two examples.
