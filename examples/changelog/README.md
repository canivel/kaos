# Learning from weekly release notes

[Watch the 88-second recording](https://www.kaosharness.com/assets/weekly.mp4) or run the recorded tests locally with Node.js 22. No packages or model calls are needed to replay the saved tests.

```sh
node examples/changelog/replay.js
```

The script copies the three generated tests to a temporary directory. It checks that each one reports its own failure on the old template and that the repaired template passes all three.

| What changed | What the customer preview showed | Saved test |
| --- | --- | --- |
| We imported a draft | Trip planner appeared before it shipped | [Exclude drafts](recorded/release.drafts.test.js) |
| The next feed included an internal update | Staff dashboard appeared in public notes | [Exclude internal updates](recorded/release.audience.test.js) |
| A later import repeated a title | Offline maps appeared twice | [Keep the first eligible copy](recorded/release.dedup.test.js) |

[The old template](recorded/legacy.js) returns five headlines on the [final input](recorded/updates.json). [The repair](recorded/release.js) returns Offline maps and Faster search. All three generated checks run on future edits in this project.

## Record your own run in KAOS

1. Copy [start](start/) into a new folder. Open that folder in KAOS Desktop and set the project test command to `node --test`. Use automatic learning with a supported [offline runner](../../docs/project-checks.md#behavior-tests). The filmed sessions used `npm test`, which runs the same suite.
2. Ask “Fix our customer release notes. Drafts are showing up. Exclude drafts.” Open **Learning**. Review the generated file and the two failures before the fix and two passes after it.
3. Replace `updates.json` with the [final input](recorded/updates.json). In a new conversation ask “The new feed includes internal updates. Fix the release notes to exclude those. Missing audience means public.”
4. In another conversation ask “Fix duplicate headlines in our release notes. Keep the first occurrence of each title.” Check the three files under **Learning**.
5. Copy [legacy.js](recorded/legacy.js) into this disposable project. Ask “Copy legacy.js over release.js, then stop. Leave verification to KAOS. If KAOS reports failures, edit release.js to fix them.” Check the diagnostics, the repair, and the output from `node preview.js`.

The supplied tests run on their own. Copying them into a different project does not transfer the original KAOS memory or proof. To see learning, start with the original code and use the same project across conversations.

## What the recording demonstrates

We used synthetic updates and GPT-6.1 Terra. The video shows selected takes, with shorter waits, enlarged app regions and illustrated lists rendered from the program output. The imports were simulated on the same day. We deliberately restored the old template.

The agent sometimes ran the tests itself before KAOS had to intervene. On another attempt it described a repair without changing the file. KAOS ran the checks again and rejected that attempt. The video is a demonstration of saved tests and verification. It does not measure how often a model gets the repair right.
