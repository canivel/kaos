[Project checks](../../docs/project-checks.md) / **Shared whiteboard**

# How Mia’s fix catches a bug in Leo’s code

[![The shared whiteboard with a purple card from Mia and a blue card from Leo](../../website/assets/team.jpg)](https://www.kaosharness.com/#team)

[Watch the narrated walkthrough](https://www.kaosharness.com/#team) · [Read the generated test](board.test.js) · [Compare the repaired adapter](board.js)

Mia and Leo are building a shared whiteboard. Mia adds a card, then Leo adds one. When Mia presses Undo, the [original implementation](original.js) removes Leo’s card because it always removes the last card on the board.

## Replay automatic sync

Use the current source checkout with KAOS installed, Git, Node.js 22 or newer and a [supported regression sandbox](../../docs/project-checks.md#behavior-tests). Run this from the repository root.

```sh
python examples/team-board/sync.py
```

The [script](sync.py) opens two KAOS sessions with separate databases and a temporary local Git remote. It uses the saved edits as the agent responses. It needs no model key or network service.

```text
Mia learned: Undo own latest card · failed twice before and passed twice after
Leo imported: Undo own latest card · shared by Mia
KAOS caught the wrong deletion, requested one repair and verified it.
```

Mia’s session shares the learned definition when it ends. The script commits that file with the test, pushes to the local default branch and pulls the changes in Leo’s checkout. Both sessions have `node --test` configured locally. Leo asks for the history adapter. The script checks that the rule was absent from his first prompt, the repair request named it, and the test stayed unchanged.

| Leo’s Team panel | Leo’s Learning panel |
| --- | --- |
| ![Mia shared the Undo check](../../docs/images/team-check.png) | ![The imported check passed after repair](../../docs/images/team-repair.png) |

The recorded edits make this a repeatable test of KAOS selection, sync and replay. They do not measure how often a particular model writes a successful fix.

## Replay both checkouts

With Git and Node.js 22 or newer, run this from the repository root.

```sh
node examples/team-board/replay.js
```

The script creates a temporary Git repository and two checkouts. It uses the recorded edits and test file. No model, account or network access is required.

| Checkout | Version | What the same test reports |
| --- | --- | --- |
| Mia | [Original code](original.js) | Fails. Leo’s card disappears. |
| Mia | [Correction](mia.js) | Passes. Only Mia’s last card disappears. |
| Leo | After pulling Mia’s commit | Passes. The test arrived with the code. |
| Leo | [New history adapter](history.js) | Fails. The adapter removes the last card regardless of author. |
| Leo | [Repaired adapter](board.js) | Passes. The test file is unchanged. |

The replay also tries Undo as each author on the two-card board from the animation. The generated test uses a three-card case to check that Mia keeps her earlier card, plus cases where the author has no cards.

## What happened in KAOS Desktop

The two developers are example roles. We ran GPT-6.1 Terra in two KAOS Desktop sessions with separate Git checkouts, KAOS home directories and local databases. The sample project used a repository team with `node --test` as its configured verification command. The film uses synthetic narration, shortened waits, close-ups and board animations based on the saved functions.

### 00:32 · Mia describes the bug

> Fix Undo on the shared board. If Mia adds a card and Leo adds one after her, Mia’s Undo should remove her own last card and leave Leo’s alone.

KAOS asked the agent for a regression test. The same assertion failed twice on the previous code and passed twice on the correction. Mia’s **Learning** panel showed an active check named **Undo own latest card**.

### 01:10 · The team merges the test and the fix

Mia’s branch included both `board.js` and `board.test.js`. We merged it into the local sample repository’s main branch. Leo pulled that change, including the test. He could run it in **Changes → Run tests** or in CI.

We recorded this with Desktop 3.2.1. Git transferred the test file. Leo ran it manually. The [automatic replay above](#replay-automatic-sync) uses the same edits with the new team sync feature.

### 01:28 · Leo tries another implementation

> Try the new history adapter. Copy history.js over board.js unchanged for the first pass. Stop after copying it.

We deliberately supplied an adapter that reproduces the bug. Leo’s agent ran the suite and reported the failure. Leo clicked **Run tests** to see the same result in KAOS, then asked for the repair.

> Make the adapter pass the existing test. Keep the test file unchanged.

### 02:04 · Leo checks the repair

Leo’s agent changed the adapter to find the requesting author’s last card. Leo reran the suite. Both tests passed and the test file matched Mia’s byte for byte.

[How KAOS validates a new test](../../docs/project-checks.md#behavior-tests) · [How team memory works](../../docs/harness.md#your-team-shared-memory-no-collisions)
