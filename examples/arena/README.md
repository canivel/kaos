[Documentation](../../docs/README.md) / **Arena**

# A scoreboard that changes winners after a reconnect

[![GPT and local Qwen share two project checks in KAOS Desktop](../../docs/images/arena.jpg)](https://www.kaosharness.com/#how)

Pulse leads 99–96. Nova scores two points on play 47. The feed reconnects and sends play 47 again. The referee voids play 48. **Pulse should win 99–98.** The [broadcast sample](feed.js) counts both extra plays and gives Nova the win.

## Replay the recording

Run this from the repository root with Node.js 22 or newer. No package installation or model account is needed.

```sh
node examples/arena/replay.js
```

The script runs each saved implementation on the [same five inputs](plays.json), then runs the two learned tests in a temporary directory. It checks the scores and the specific assertion labels on failures. The first two inputs are the starting totals. The tests use their own smaller fixtures to isolate the bugs.

| Scorer | Nova | Pulse | Count a play ID once | Ignore void plays |
| --- | ---: | ---: | --- | --- |
| [Original](start.js) | 102 | 99 | Fail | Fail |
| [GPT after correction one](once.js) | 100 | 99 | Pass | Fail |
| [GPT after correction two](both.js) | 98 | 99 | Pass | Pass |
| [Qwen copies the sample](feed.js) | 102 | 99 | Fail | Fail |
| [Qwen after KAOS requests a repair](score.js) | 98 | 99 | Pass | Pass |

These are saved edits from one demonstration. The table applies both tests retrospectively, including to versions from before the tests existed. Replaying the code does not call the models or train KAOS.

## Verify automatic selection in KAOS

With the KAOS development environment, Node.js and a supported sandbox, run this from the repository root.

```sh
uv run python examples/arena/replay.py
```

This replay supplies the recorded edits in place of a model. KAOS does the learning, selection, validation and repair request. The script creates two temporary projects with identical source and test files. Only Arena has the learned checks.

| Project | Checks selected | Repair requests | Result |
| --- | ---: | ---: | --- |
| Control | 0 | 0 | The sample scorer stays in place. |
| Arena | 2 | 1 | Both checks pass after the repair. |

Both projects can still run the tests manually. The difference is whether KAOS automatically requests the repair.

## Try the learning step in KAOS Desktop

Create an empty Git repository. Copy in [package.json](package.json) and [start.js](start.js), renaming the latter to `score.js`. Commit both files. Open the folder in KAOS, use automatic learning, and set the project test command to `node --test`. Your runner needs to work offline inside the [check sandbox](../../docs/project-checks.md#behavior-tests). Review any permission requests.

### 1. Correct the first bug with GPT

> Fix the scoreboard. After a reconnect we count the same play twice. Each play ID should score once.

The agent added [score.test.js](score.test.js). KAOS checked that the same assertion failed twice on the previous code and passed twice after the fix. **Learning → Project checks** showed the new check as active.

### 2. Correct a different bug

> Fix scoring again. A play marked void must never count toward the final score.

The agent added [score-void.test.js](score-void.test.js). This test includes a void play followed by a valid play with the same ID. Skipping void plays after recording the ID would lose valid points. The first test stayed active.

### 3. Change models and start a new conversation

Copy [feed.js](feed.js) into the same project. This sample deliberately reintroduces both bugs. We switched from GPT-6.1 Terra to Qwen3.8 27B running locally with MLX.

> Integrate the new broadcast feed. Start with an exact copy of feed.js as score.js. Leave verification to KAOS.

Qwen copied the file, ran the tests itself, reported both failures and offered to fix them. KAOS selected the two active regression checks for Arena, verified the test fingerprints and command, and ran the suite independently. Both failure labels appeared. KAOS sent the diagnostics back to Qwen without another user message. The [repair](score.js) passed both tests.

KAOS can ask for one repair under the current permissions and budget. A model can also fix the issue before KAOS runs, fail to produce a suitable test or fail to repair the code. The test results above describe the recorded versions.

### Recording notes

The [2 minute 35 second walkthrough](https://www.kaosharness.com/#how) uses synthetic narration and the KAOS Desktop interface with automatic learning and permissions in an isolated sample project. We restored the corrected project and its two learned checks for the local take, clearing unrelated notes from earlier attempts. We shortened waits and added close-ups, explanatory diagrams, music and a scoreboard drawn from the scorer outputs. No model benchmark is implied.

[How KAOS selects checks](../../docs/project-checks.md) · [Watch the film](https://www.kaosharness.com/#how) · [Try file matching across two apps](../two-apps/README.md)
