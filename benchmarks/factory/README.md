# Local factory vs. Kaos 3.5.0

This is a development benchmark on six small Python projects. Each starts with two independent defects, one per file. The experiment measures final correctness, wall time, model use and whether Kaos can identify the same bugs on another branch after the generated tests disappear.

## Results on this Mac

Both approaches fixed the bugs in all six projects. The factory attributed three additional regressions to saved checks. Counting any failure, even one without a matching assertion, narrows the difference to 11 of 12 for the factory and 10 of 12 for the ordinary harness.

The factory used 7.5% more tokens and finished sooner on three projects. The queue build saved 59.37 seconds. Across the other five builds together, the factory took 5.45 seconds longer. This run gives us no consistent speed advantage.

| Measure | Kaos 3.5.0 | Local factory |
| --- | ---: | ---: |
| Projects passing all hidden cases and verification | 6 of 6 (100.0%) | 6 of 6 (100.0%) |
| Reintroduced bugs identified by a saved check | 8 of 12 (66.7%) | 11 of 12 (91.7%) |
| Clean controls accepted with checks running | 6 of 6 (100.0%) | 6 of 6 (100.0%) |
| Saved checks | 6 | 11 |
| Failures without a matching assertion | 2 | 0 |
| Median wall time per project, seconds | 103.87 | 99.28 |
| Total wall time, seconds | 674.66 | 620.74 |
| Model calls | 58 | 98 |
| Input tokens | 216,698 | 235,751 |
| Output tokens | 12,881 | 10,940 |
| Total tokens | 229,579 | 246,691 |

Each project had two bugs. The detection columns count the bugs attributed to a specific check after we restored the faulty code. Times include every attempt.

| Project | 3.5.0 detections | Factory detections | 3.5.0 time | Factory time | 3.5.0 tokens | Factory tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Uploads | 2 | 2 | 106.58 s | 126.68 s | 39,015 | 50,294 |
| Billing | 1 | 2 | 133.15 s | 96.88 s | 43,987 | 36,974 |
| Routing | 1 | 2 | 101.15 s | 86.12 s | 40,017 | 34,181 |
| Scheduling | 1 | 2 | 97.39 s | 132.12 s | 29,672 | 50,905 |
| Queue | 2 | 2 | 136.62 s | 77.25 s | 42,314 | 31,493 |
| Inventory | 1 | 1 | 99.77 s | 101.69 s | 34,574 | 42,844 |

Both identified the same eight returning bugs. The factory also identified incorrect billing units, header normalization and time-slot rounding. Every bug the ordinary harness identified by a saved assertion was also identified by the factory.

In inventory, the factory worker put a check label in the implementation’s error message for an invalid pack size. The suite passed, but the test did not demonstrate the required failure on the original version. Kaos declined to save it. Neither method identified the returning pack-count bug by a saved assertion. The ordinary harness reported an unattributed failure.

[Per-project measurements and replay outcomes](results.json) · [Factory walkthrough](../../docs/app.md#software-factory)

## What a pass means

- **Build.** The ordinary harness gets both assignments in one prompt. The factory gets the same goal and assignments in two workers. Both have a total allowance of 60 model steps. One ordinary session can spend all of them on one bug. Each factory worker has a maximum of 30. Both use automatic learning and the same project command, `python3 -m unittest discover`. The factory also checks the combined result before local application.
- **Correctness.** The build has to pass verification and a separate Python oracle covering both assignments. Oracle inputs stay outside the project and agent prompt. This checks specific examples, not every possible input. The smoke test alone only checks imports.
- **Learning.** Count checks accepted by the project bank. A single check can cover several behaviors. Each regression proof requires a labeled failure twice before the change and two passes afterward.
- **Recurrence.** The probe removes the generated tests in a disposable copy, retains the local proof store, and restores one broken implementation at a time. The ordinary Kaos replay function runs in both arms with no model call. A hit requires a matching assertion. A failure with no attributable rule counts as a miss. Each project also has a clean control with the repaired code. An empty bank gets no credit for a clean control.
- **Time.** Elapsed seconds include the agent turns, project verification, and factory integration and local apply. Fixture creation, hidden scoring and subsequent recurrence probes are outside the timer. The benchmark supplies a manual split, so time excludes optional AI planning and human review.
- **Tokens.** Totals sum input and output reported for every model call. They include repeated and cached input. The local endpoint supplies no dollar price.

## Reproduce

Use a checkout containing the baseline commit and the Kaos development environment. Start an MLX server on a Mac with enough unified memory. The recorded run used Python 3.12.14, mlx-lm 0.32.2, and the 4-bit weights from `lmstudio-community/Qwen3.8-27B-MLX-4bit` at revision `6067b15cf581666a4aecf6af3afaba4bb5efc20c`. Set `MODEL` to the local snapshot path. Run the following in a separate terminal with mlx-lm installed.

```sh
mlx_lm.server --model "$MODEL" --host 127.0.0.1 --port 19521 \
  --temp 0 --chat-template-args '{"enable_thinking":false}' \
  --max-tokens 4096 --prompt-cache-size 2
```

From the repository root, use the Kaos virtual environment. The script requires a new directory and writes a copy of the baseline package, private databases, generated code, per-case JSON and a combined report there. It does not change the checkout.

```sh
export PATH="$PWD/.venv/bin:$PATH"
export LOCAL_URL=http://127.0.0.1:19521
export RUN="$(mktemp -d)/comparison"
sh benchmarks/factory/paired.sh
```

The native arm imports the unchanged package from `bb3e183090a495c08888028f12d6af30f168c368`. The factory arm imports the current checkout. Both use the same warmed server, a fresh workspace and a new Kaos database per task. Native runs first. Factory runs in reverse project order. Reads, writes and command tools differ because the factory restricts its temporary copies. The commands run offline. The model endpoint runs locally. The protocol does not measure cloud pricing, pull requests, dependent changes, or the performance of an autonomous planner.

Use the results as a small diagnostic. The prompts differ in orchestration and regression-test guidance. There is one attempt per condition, no randomization and no control over other local workloads. The development test suite ran during part of the experiment. We fixed Desktop startup when no database is attached and preserved inactive check statuses in temporary copies during this run. The benchmark used a real database and an empty bank for each build. Neither change altered the model prompts, scoring or inputs. Do not infer a general speed, cost or quality ranking.
