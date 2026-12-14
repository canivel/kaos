[Tutorials](README.md) / Deterministic learning

# Share a check with a teammate

One developer fixes Undo so it removes only their own card. A teammate changes the history adapter in a different checkout. The shared test should catch a regression there too.

[![Share a check with a teammate](../../website/assets/tutorials/teams.webp)](https://www.kaosharness.com/learn/teams)

**[Watch the narrated tutorial (0:36)](https://youtu.be/AMWPqHhV3Hw?t=188)** · [Read online](https://www.kaosharness.com/guides/teams) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/team-board)

## Before you start

Both developers need the same project, compatible test environments and access to the team. Use the shared whiteboard sample.

## 1. Link the project

Choose the project folder and open Team. Create or join a private team, link the project and invite the other developer.

Accept the GitHub invitation before joining. For a repository team, run kaos team init and merge the generated team directory instead. Use team claims to announce files in progress.

## 2. Capture Mia’s correction

Ask the agent to make Undo remove only Mia’s last card. Turn on automatic learning and automatic sharing for new checks.

Review definitions and literal values before sharing. Share earlier private checks manually from Team.

## 3. Commit the test

Commit the generated test with the fix. If using a repository team, include the new team memory files in the same review.

Private team definitions sync separately. Repository teams use .kaos/team/memory/ on the default branch. Pull the code and tests on the second computer.

## 4. Verify on Leo’s machine

Start a fresh conversation and check Team and Learning. Try a refactor that would undo the last card regardless of its owner.

Check test hashes, line endings, command and sandbox if replay is skipped. From a source checkout with Git and Node.js 22, run the local sync example.

```
python examples/team-board/sync.py
```

## Check your result

Mia’s undo leaves Leo’s card on the board, even after the refactor. In review mode, enable the incoming check before testing it.

Commit the test and its team record together. A fingerprint on its own cannot recreate the missing test in a new checkout.
