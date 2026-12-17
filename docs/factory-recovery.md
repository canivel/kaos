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

Retry is optional. There is one extra attempt per affected assignment within the existing build budget. In 3.x a retry requires an acceptance command distinct from the project check. Private 4.0 also supports an unchanged project test. For a failing combined check with exit code 1, Kaos uses the worker number, a single worker, or a stack trace pointing to one worker’s files.

The worker receives a general diagnostic such as a missing dependency. The retry instruction excludes the test command, expected answers and raw logs. Like other project files, a test stored in the checkout may still be readable by the model. Use separate, withheld evaluation cases to measure generalization.

Ambiguous ownership, overlapping edits that needed reconciliation, exhausted budgets and failed retries stop automatic recovery. Scheduled runs, issue jobs, checkpoint rechecks and affected workers already retried need separate review. Individual worker checks still use the fallback configured for that assignment.

## When the final test cannot import a name

[Retry one worker when an import fails](tutorials/missing-export.md) · [Watch the walkthrough](https://youtu.be/BjmRFUG8Hgo)

Suppose a bird journal should expose `record`. The worker implements the right behavior under a different name. The project check imports the module successfully, but the first line of the final test fails.

```python
from journal import record
```

Kaos 3.14.6 can identify the worker who changed `journal.py` even though the failure happened in the test file. A direct named JavaScript import such as `import { record } from './journal.mjs'` works the same way with Node.

1. Put the required public name in your project interface or assignment. Give the final check its own script and invoke it directly, for example with `python3 -B acceptance.py` or `node acceptance.mjs`.
2. Leave **Retry once** off to inspect the diagnosis first. Select it before the build to let Kaos retry within the existing budget. The usual limits on retries still apply.
3. Look for the worker number in the result. When recovery runs, inspect **Retry** and **Kept** to see whose work was repeated. Kaos repeats dependent assignments if their input changed.
4. Review the new patch and both checks before applying. The worker gets a reminder to check spelling and exports. Kaos leaves the expected name, path and test output out of that reminder. The worker may still read files in its workspace.

The matching logic looks for a single direct import, a recognizable interpreter error and one owner of the changed module. It does not follow package aliases or resolve arbitrary import graphs. Wrappers, custom error formatting, additional output and indirect imports can prevent this match. Other diagnostics still apply. The hint cannot promote or demote an agent.

For an isolated walkthrough from a source checkout with Playwright and Chrome available, run `KAOS_SMOKE_MISSING_EXPORT=1 PYTHONPATH=. python scripts/factory_recovery_smoke.py`. This uses scripted workers, real checks and a temporary project. The default walkthrough still shows the missing dependency example above.

## When a different worker produced the bad input

In the private 4.0 preview, a single visible assertion can identify the worker that owns a documented function. If that worker depends on others, Kaos can run their own planned examples in the sandbox. A failure pointing to just one prerequisite redirects the retry to that worker and rebuilds its dependents. Ambiguous results leave the original target in place.

This requires **Retry once** and stays within the original budget. For a literal project assertion, Kaos can replay the public call offline and report where the values first differ. For example, `result[0][1] is too high` identifies the second field of the first record. This hint omits the returned data and test logs. The check still runs on the combined result and the build still requires review. An example can be wrong, so inspect both the example and the implementation if the retry fails.

## Finish a verified file earlier

For a native assignment that starts with `Edit only PATH.` and has a separate final check, a complete file submitted with `write_file` can finish the worker after the project check passes. Partial edits continue normally. Final checks still run on the combined patch. Choose **Keep workers running** under the advanced verification settings for longer workflows. Omit the single-file directive for a multi-file assignment.

In a multi-worker plan with a separate final test, a single path on the planner’s closing `Files:` line can also qualify for this handoff. That line does not restrict edits. Kaos still requires a complete write to that file alone and a passing project check. It skips the shortcut for generated smoke tests and issue builds.

## CLI and MCP

```sh
kaos factory simple "Prevent duplicate sightings" --cwd . --retry-acceptance --approve
kaos factory show RUN_ID --summary
```

A separate acceptance command is optional for this retry. An unchanged project test can identify the worker through a direct import and a single literal assertion, including a Python test that runs Node with `check=True`. Kaos uses a short description of the difference and keeps the raw output local. Ambiguous ownership, denied reads and failing saved checks do not justify a project assertion retry.

The first command spends model calls and runs project commands in temporary copies. For a trusted JSON plan passed to `kaos factory run`, set `"retry_acceptance": true` to enable recovery or `"full_turns": true` to keep General workers running after a full-file submission. Both options default to false. Read `diagnosis` and `recovery` with `harness_factory_show`. A matched export failure includes `"reason": "missing_export"` and a worker number. The reason identifies the first failure on a retry, even when the final result passes. The MCP response omits raw logs and cannot approve a retry.
