# Retry a failed acceptance check

[Watch the bird journal walkthrough](https://youtu.be/EszPOHLsgbg) · [Follow the steps](tutorials/recovery.md)

You want one entry per species in a bird journal. Worker 1 cleans up names. Worker 2 uses that function to save sightings. Both files load successfully. Saving the first bird fails because the journal calls a function it forgot to import.

![The retry summary shows that Kaos kept worker 1 and repeated worker 2](../website/assets/tutorials/recovery.webp)

## Try it in a trusted project

1. Open Software Factory. In Simple, select **Retry once** if the project has separate verification and acceptance tests. In Advanced, open **Verification plan → Advanced** to set both commands yourself.
2. Give each worker a clear responsibility. Use **After 1** when the second assignment needs the first worker’s output.
3. In Advanced, select **Retry once** under **Run limits**. Confirm the model, budget and commands, then start the build.
4. Check the summary. Kaos keeps unaffected checkpoints, repeats the selected worker from its original inputs and rebuilds any dependent assignments. It runs the checks again on the combined result. Inspect the patch before applying.

For this example, the project test simply imports both files. The final acceptance command runs a separate script.

```python
from journal import record

first = record([], "tern")
second = record(first, " Tern ")
assert second == ["tern"]
assert record(second, "Heron") == ["tern", "heron"]
```

The [desktop test](../scripts/factory_recovery_smoke.py) supplies scripted edits and executes the checks in a disposable project. You can use other languages, file names, commands and dependencies.

## What can run again

Retry is optional. There is one extra attempt per affected assignment within the existing build budget. A retry requires an acceptance command distinct from the project check. For a failing combined check with exit code 1, Kaos uses the worker number, a single worker, or a stack trace pointing to one worker’s files. A routing hint does not count as evidence against a specialist.

The worker receives a general diagnostic such as a missing dependency. The retry instruction excludes the test command, expected answers and raw logs. Like other project files, a test stored in the checkout may still be readable by the model. Use separate, withheld evaluation cases to measure generalization.

Ambiguous ownership, overlapping edits that needed reconciliation, exhausted budgets and failed retries stop automatic recovery. Scheduled runs, issue jobs, checkpoint rechecks and affected workers already retried or undergoing evolution need separate review. Individual worker checks still use the fallback configured for that assignment.

## Let General finish a file earlier

For a native General assignment that starts with `Edit only PATH.` and has a separate final check, a complete file submitted with `write_file` can finish the worker after the project check passes. Partial edits continue normally. Final checks still run on the combined patch. Choose **Keep General workers running** under the advanced verification settings for longer workflows. Omit the single-file directive for a multi-file assignment.

## CLI and MCP

```sh
kaos factory simple "Prevent duplicate sightings" --cwd . --retry-acceptance --approve
kaos factory show RUN_ID --summary
```

The first command spends model calls and runs project commands in temporary copies. For a trusted JSON plan passed to `kaos factory run`, set `"retry_acceptance": true` to enable recovery or `"full_turns": true` to keep General workers running after a full-file submission. Both options default to false. Read `diagnosis` and `recovery` with `harness_factory_show`. The MCP response omits raw logs and cannot approve a retry.
