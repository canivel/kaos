# How Kaos divides a build

In Software Factory, describe what should work. The model you’ve connected reads a temporary copy of the project and proposes one to six workers. Each gets a task and the project goal. Kaos handles permissions, verification and review.

In the private 4.0 trial, the model can include [executable examples](factory-examples.md) for Python and JavaScript. Review them with the assignments. Kaos runs the examples after combining the changes.

## Try two requests

[How your model divides a Factory build](tutorials/adaptive.md) · [Watch the walkthrough](https://youtu.be/TIF-EUXx7I8)

Open a trusted project in **Software Factory**. In **Simple**, choose **Plan and build** to start the workers automatically. To see the plan before any edits, switch to **Advanced** and choose **Suggest plan**.

> Round each refund to the nearest cent before adding it to the total.

A single calculation can stay with one worker. Check that the tests include several refunds where rounding each amount gives a different answer from rounding their sum.

> Import offline survey observations, show them on a map and sync the two.

One possible plan lets the importer and map run in parallel. Sync waits for both so it can use their code. The model may choose fewer workers if the same file handles all three responsibilities.

![The Import and Map workers can start together. Sync uses their results.](../website/assets/factory/worker-plan.webp)

1. Click a name in the plan to jump to its assignment. Check the work and the files it covers.
2. To change the order, edit the **After** boxes. If Sync only needs Import, clear **After 2**. Kaos updates the order immediately. Resolve circular dependencies before starting.
3. Review the model, project test and final acceptance test. For example, record a sighting offline, restart and reconnect twice. Check that the map contains exactly one pin.
4. Start the build. Each worker edits an isolated copy. Review the combined diff, tests and any supported preview before applying changes.

## When verification runs no tests

If the runner reports that it found no tests or skipped the whole suite, Factory stops the build. Check the test command, working directory and required fixtures. Run the command yourself to confirm it executes at least one test before restarting. An inconclusive acceptance command gives neither model routing credit nor a reason to send the task to a fallback model. A custom verification script can still use its exit code without printing a test summary.

## Reuse the work

Choose **Save as pattern**. Remove private details and filenames that only make sense here. The pattern stores descriptions, expected results, review criteria and dependencies. In Simple the planner can combine, skip or split steps. In Advanced, **Use pattern** loads the steps as editable assignments. Choose **Skip patterns for this build** to plan directly from the request and files.

A saved pattern guides the next plan. A [deterministic check](factory-cases.md) tests actual behavior. Keep the regression test for the offline duplicate even if the next build has different workers.

## If planning fails

Simple can use one worker for the entire request when the model returns an unusable split. Advanced keeps the existing assignments for editing. A missing runner, a denied permission or a failed test still needs attention. Planning uses model calls. Check the proposed commands and budget before starting.

Earlier builds with specialist profiles remain in history. Starting with 3.14.6, use a fresh plan for a new run. Older patterns with fixed profiles need a fresh review. Open the pattern and save it with new match phrases, or pin the reviewed version again. Previously queued profile-based plans stop before launching a worker. Review any output paths from the old plan and add explicit tests for required outputs. An old profile’s file restrictions do not transfer to an ordinary assignment.

[CLI instructions](cli-reference.md#kaos-factory) · [MCP inspection](mcp-integration.md#inspect-a-build-plan) · [Project patterns](factory-modules.md)
