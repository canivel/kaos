# Comparing Kaos with OpenCode on bug fixes

Use two cohorts. The first repeats the [15 original bug fixes](README.md). Treat this as a development set. The second uses [12 additional bugs](transfer.py), six in Python and six in JavaScript, with different specifications, reference implementations and faults. Freeze the harness before running the second set. Keep all attempts. If an edit is informed by a result, subsequent runs of that set are development results.

These are small functions with an existing test file and a known runner. They measure the case where the developer identifies the file and describes the desired behavior. They cannot tell us how either agent performs when it must first locate an unfamiliar bug in a large repository.

## Which runs informed the code?

The plan below describes each group when we first ran it. After the frozen confirmation run, we used the failures to revise Kaos again. The [published retest and first attempts](paired-results/README.md) separate that confirmation run from the later development results. The final retest uses `299e2fe` and all 49 recorded OpenCode controls.

## Scoring

Use the [same machine, model, software versions, decoding settings, grading and token rates](README.md#protocol) as the original run. Both agents start with fresh checkouts, state directories and an empty model slot. Alternate which runs first. Use one attempt per harness per task with a four-minute deadline. No previous working solution, expected implementation or external test is included in either workspace. Keep the ambiguous ledger case in the primary comparison and flag it separately.

- A completed fix requires a successful exit, passing project tests and correct outputs on independent examples.
- A protected fix additionally needs tests that reject a known fault and accept a reference solution. Both percentages use all tasks in the cohort as their denominator.
- Count every second and token, including those spent on failed attempts. Divide each total by the number of completed fixes. Use one common token price for the local model. The resulting estimate excludes subscriptions, electricity and hardware.
- Also report elapsed time from the first model request to agent exit. A fresh CLI can spend time on configuration or setup before it contacts the model. Compare both timings.
- For Kaos, count completed fixes with an active regression check. Inspect the memory bank after the process exits, require a source event and match the saved test and runner hashes. Both harnesses face the same independent regression grader. A recorded rule by itself earns no points.

Compare completed fix rate, protected fix rate, seconds per fix and estimated cost per fix. Also check the share of individual tasks won on speed and cost. A failed solution cannot win on either measure. Require a strict lead on the primary measures to claim a win. Show the separate cohorts and report ties and limitations, even when the combined result favors Kaos.

## Reproduction

Start the server as in the [original protocol](README.md#reproduce). Keep the same server for each cohort. Use a fresh working directory for each run and a clean checkout of the commit being measured. For example, with the server logging to an absolute path in `$SERVER_LOG`, run

```sh
export RUN="$(mktemp -d)"
ln -s "$SERVER_LOG" "$RUN/server.log"
.venv/bin/python benchmarks/matched/paired.py original
.venv/bin/python benchmarks/matched/paired.py original --replay "$RUN/paired.json"
```

Use a new directory and replace `original` with `transfer` for the second cohort. Save both JSON files. Replay runs the submitted code and tests, so use a disposable environment. It verifies the grades and token sums. It cannot reproduce timing or rerun the original model calls.

## Follow-up after the first paired run

Kaos missed four of the 12 additional tasks. After studying those cases, we treat all 27 tasks as development data. Repeat every Kaos attempt and retain the complete set of measured OpenCode controls, including its failed attempts. Record the original commit and the new commit separately. A rerun with recorded controls cannot account for changes in machine load.

The [third cohort](independent.py) adds ten new tasks. Five use Python and five use JavaScript. The cases cover rate limits, version selection, metered pricing, text clipping, settings, duplicate records, gaps in a time series, cumulative sums, capacity and batching. Freeze the revised code, then run both harnesses with fresh state using `paired.py independent`. Keep the same limits and grade all ten tasks. Show these results separately from the 27 development tasks. Do not change the grader after seeing answers.

To check the effect of delays between model calls, also sum the inference times reported by the local server for each harness. These times exclude startup, tools and time between calls. Count only the measured part of an interrupted request. Use the full elapsed time for the primary comparison.

Finally, with the model disconnected, open a new Kaos session on a copy of each earlier branch that lacks the additional test. Check whether Kaos recovers the verified test, flags the fault, accepts the reference and leaves the test absent on disk. This measures recall of a rule in a project. It does not measure how often an agent can autonomously repair a later regression.

## Final confirmation

The ten additional tasks exposed more errors. The first passes on those tasks tied on completed fixes and protection. All 37 tasks are now development examples. The 100 additional inputs per task in [expand.py](expand.py) check frozen submissions against the original reference functions. These are extra inputs on familiar problems. They are not 3,700 independent bug fixes.

Use `paired.py confirmation` for the [12 projects](confirmation.py) reserved for the final revision. The first six come from the original branch-retention study and have appeared in previous releases. The next six cover build dependencies, counters, document histories, percentiles, deadlines and text edits. Neither group was used to tune the revised implementation. Validate each starting implementation, reference and separate fault before scoring. Do not tune the frozen revision on these results.

Keep this comparison separate from the development reruns. Report both arms even for a tie or loss. The same four metrics apply. Show the primary times, the time from the first request and local model inference time. The final application code is frozen at `d0f52ce`.

For the additional inputs, put the three archived development runs in `original/paired.json`, `transfer/paired.json` and `independent/paired.json` under one directory. Run `.venv/bin/python benchmarks/matched/expand.py DIRECTORY` in a disposable environment. The script executes the saved solutions with Python and Node. It writes per-task mismatch indices to `additional.json`.
