[Tutorials](README.md) / Software factory

# Turn a goal into a build plan

Two entrances share a guest list. To show remaining capacity, one worker needs to count guests and another needs to know the venue limit. The board depends on both results.

[![Turn a goal into a build plan](../../website/assets/tutorials/planning.webp)](https://www.kaosharness.com/learn/planning)

**[Watch the narrated tutorial (0:33)](https://youtu.be/MHv93mlw5cQ?t=37)** · [Read online](https://www.kaosharness.com/guides/planning) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/festival)

## Before you start

Copy examples/festival outside the repository. Make sure Python 3 and a built-in Kaos model are available. The planner reads a temporary project copy.

## 1. Choose a trusted folder

Open Software factory and select your Festival copy. Set the goal to show how many people can still enter.

Inspect the test files before approving commands. The copies exclude ignored dependencies such as node_modules and virtual environments.

## 2. Follow the planner

Choose Suggest plan. Expand Live activity to see the model, elapsed time and project lookups as they arrive.

Stop preserves your draft. Close Factory to work elsewhere, then reopen it while Kaos stays open. A plan still needs your approval.

## 3. Edit the assignments

Compare the proposal with the three tasks in the sample plan. Separate ticket counting, capacity and the combined board.

The remaining frames use the reviewed sample plan. Replace its model names with available models. Use at most four assignments.

## 4. Set execution order

On the board assignment, select After one and After two. This makes it wait for both prerequisite patches.

Use the first command for the combined test suite and the second for final acceptance. Check the project root before continuing.

```
python3 -m unittest discover
python3 board_test.py
```

## Check your result

The two independent tasks can start together. The board depends on both, and no worker has run before approval.

Check which files each worker owns. If two assignments change the same component, combine them or define a dependency before starting.
