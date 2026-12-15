# Software factory compared with a single Kaos agent

[Factory 3.9 compared with 3.8 on 40 new requests](december-results.md) · Factory 3.9 passed 80.0% of the cases, up from 73.3% in 3.8. It used 63.1% fewer tokens per successful change, including tokens spent on failures.

[Kaos 3.9 development results and team replay](preview.md) cover 240 additional attempts on the feature matrix. The original 16-project benchmark below measures a different workload.

We ran 16 small Python projects with two bugs each on the same local Qwen3.8 27B model. Six projects came from the preview and ten were new. A project had to pass its own tests and separate examples for both bugs. We then removed the generated tests and brought back one bug at a time.

| Workflow | Projects passed | Returning bugs identified | Total tokens | Median project time |
| --- | ---: | ---: | ---: | ---: |
| Kaos 3.5 single agent | 87.5% | 50% | 768,864 | 158.2 s |
| Kaos 3.6 factory | 87.5% | 87.5% | 187,637 | 41.3 s |

Saved checks identified 28 of 32 returning bugs in the factory and 16 in the single agent. The factory used 75.6% fewer tokens. A returning bug counts only if the original build passed and an active check identified the specific failure. Generic failures and empty check banks earn no credit. Both percentages use all projects or all faults.

We supplied the assignments and ran four projects at a time on one Mac. Times include verification. They exclude planning and human review. This is a development benchmark with one run per project and workflow. The single agent ran first. Other local testing and video processing overlapped parts of the comparison. Machine load, prompt caching, the order of execution and parallel access to the same endpoint can all affect timing. These results do not establish a speedup for arbitrary projects or cloud models.

[Per-project results and replay outcomes](expanded-results.json) · [Festival example](../../examples/festival) · [Desktop guide](../../docs/app.md#software-factory)

## Ten new projects only

| Workflow | Projects passed | Returning bugs identified | Total tokens | Median project time |
| --- | ---: | ---: | ---: | ---: |
| Kaos 3.5 single agent | 80% | 40% | 530,516 | 169.9 s |
| Kaos 3.6 factory | 80% | 80% | 154,398 | 45.7 s |

## What changed

In the six-project preview, the inventory code passed its correctness tests. The learned check missed the regression when the old implementation returned just the pack count. The worker had put the assertion label in a size-zero exception. The task specified a positive size. Kaos could not link the valid-input failure to that label.

For a small assignment with explicit source and new test paths, Kaos now requests both files together. It asks for a valid counterexample, rejects assertion labels in proposed implementation code and verifies the labeled failure against the original version. If a proposal fails validation, Kaos can fall back to the normal tool loop. This avoids repeated file reads, command output and tool definitions when a short verified proposal works.

In this run, the inventory check used ten units and a pack size of three. It checked the return type and the expected result `(3, 1)`. Restoring either inventory defect triggered the corresponding saved check. The replay tests the original defect. A different defect can still escape detection.

| Measure across all projects | Single agent | Factory |
| --- | ---: | ---: |
| Projects verified and correct | 14 | 14 |
| Individual functions passing hidden examples | 30 | 29 |
| Returning bugs identified | 16 | 28 |
| Clean controls with checks running on successful builds | 13 | 14 |
| Checks saved on successful builds | 13 | 28 |
| Model calls | 176 | 103 |
| Input tokens | 732,267 | 174,902 |
| Output tokens | 36,597 | 12,735 |

Both workflows passed the same 14 projects. Both capped the exponent in the backoff task. The prompt was ambiguous. The hidden example capped the resulting delay, so neither workflow earned credit for that project even though both passed their own tests.

On the text task the single agent mishandled a zero-length snippet and reached its turn limit. The factory stopped a repeating tool loop while the snippet worker was checking that edge case. Its other worker finished, but Kaos withheld the whole patch. The function counts above score the resulting project files, including the untouched originals in that blocked build. The factory spent 96,260 tokens on this one project. The hidden line-break inputs initially used literal backslashes. We corrected the fixtures and rescored the saved implementations for both workflows. No prompts changed.

## Reproduce the expanded run

Use the environment below with port 19523 and a prompt cache size of 16. Keep the server running between arms. Install the project dependencies as described in the main README. The scripts write temporary projects outside the checkout. The audit reruns the hidden cases against the saved files in a sandbox and reports any differences in scoring.

```sh
export PATH="$PWD/.venv/bin:$PATH"
export RUN="$(mktemp -d)/comparison"
export LOCAL_URL=http://127.0.0.1:19523
export PYTHONPATH="$PWD" KAOS_FACTORY_EXPANDED=1
for arm in native factory
do
  sh benchmarks/factory/batch.sh "$arm"
  KAOS_HOME="$RUN/audit" python benchmarks/factory/audit.py "$RUN" "$arm"
done
python benchmarks/factory/report.py "$RUN"
```

An interrupted process stopped the second factory group before search finished. We restarted that entire four-project group from fresh folders and used the complete batch. The reported totals exclude the interrupted batch. The paired comparison uses a manual split with two independent workers and no replacement model or optional acceptance commands. The [integration tests](../../tests/test_factory.py) and [recorded example](../../examples/festival) exercise dependencies, reassignment and acceptance separately.

## Six-project preview

The figures below describe the earlier preview before the focused proposal path. This was a development benchmark on six small Python projects. Each starts with two independent defects, one per file. The experiment measures final correctness, wall time, model use and whether Kaos can identify the same bugs on another branch after the generated tests disappear.

### Preview results on this Mac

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

## Reproduce the six-project preview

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

The native arm imports the unchanged package from `bb3e183090a495c08888028f12d6af30f168c368`. To reproduce the preview, use the factory at `2553ff7`. The factory arm imports the current checkout. Both use the same warmed server, a fresh workspace and a new Kaos database per task. Native runs first. Factory runs in reverse project order. Reads, writes and command tools differ because the factory restricts its temporary copies. The commands run offline. The model endpoint runs locally. The protocol does not measure cloud pricing, pull requests, dependent changes, or the performance of an autonomous planner.

Use the results as a small diagnostic. The prompts differ in orchestration and regression-test guidance. There is one attempt per condition, no randomization and no control over other local workloads. The development test suite ran during part of the experiment. We fixed Desktop startup when no database is attached and preserved inactive check statuses in temporary copies during this run. The benchmark used a real database and an empty bank for each build. Neither change altered the model prompts, scoring or inputs. Do not infer a general speed, cost or quality ranking.

## Factory regression run

We reran the factory in 3.6.0 and 3.7.0 on December 14, 2026. Each version got one run on the same 16 projects, two assignments per project, with local Qwen3.8 27B and four projects in flight. Both versions received the same task descriptions and suite commands. The separate examples were withheld. We replayed each bug after removing generated tests.

| Factory | Functions correct | Projects passed | Returning bugs identified | Median project time | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3.6.0 | 93.75% | 87.5% | 87.5% | 30.44 s | 115,515 |
| 3.7.0 | 96.88% | 93.75% | 93.75% | 43.47 s | 99,598 |

The denominator is 32 for functions and returning bugs, 16 for projects. Both versions passed all supplied suites. A project also had to pass the hidden examples for both functions before either returning bug counted. All 14 and 15 eligible clean controls respectively passed with checks running. The 3.6.0 run missed interval overlap and filename extension. The 3.7.0 run applied a cap to the exponent instead of the delay. The project suite and generated test agreed on the wrong answer.

The 3.7.0 run used 13.8% fewer tokens and took longer at the median. These are known tasks with variable model responses and other local tests running. This run checks for regressions. It cannot isolate a speed improvement, a routing effect or a change in model quality. The older comparison with the single agent above used a separate run.

[All rows and scores](v37-results.json) · [Scoring code](compare_versions.py). Run the factory batch and audit described above from each version in separate directories, then collect the audited results from 3.7.0.

```sh
KAOS_FACTORY_EXPANDED=1 PYTHONPATH="$PWD" python benchmarks/factory/compare_versions.py /path/to/3.6-run /path/to/3.7-run
```

### Separate feature checks

- **Acceptance.** Replaying the missed delay patch with an independent command that requires `delay(5, 7) == 7` and `delay(3, 0) == 0` rejected it. A scripted replacement passed. The original score stays unchanged.
- **Coverage.** We asked the local model to support HTTP 425 in the accepted retry function. It proposed a new sibling test in one call (311 input and 221 output tokens). The original proof replayed, the previous suite passed twice, and the new assertion failed twice before the change and passed twice afterward. This follow-up stopped at review.
- **Recovery.** A controlled process exit during the second of two dependent assignments started workers A, B, A, B on 3.6.0 after a fresh run. On 3.7.0 resuming started A, B, B. Both final patches passed the same acceptance command before review. This counts worker starts, not money or tokens saved.
- **Routing.** In a controlled test with two scripted editors and a real acceptance command, two applied runs each needed the replacement. The third started with the replacement and passed on its first attempt. This tests the selection logic. It does not rank providers.

[Integration tests](../../tests/test_factory.py) · [Client and routing tests](../../tests/test_factory_clients.py)

## Kaos 3.8 proof timing

On this Apple silicon Mac, the median for four offline test executions fell from 1.0734 seconds in series to 0.6055 seconds with each old and new pair running concurrently. All 40 pairs produced the expected labeled failure on the old code and passed on the new code twice. [Raw timings](proof-38.jsonl) include every pair.

This microbenchmark uses one generated assertion and a constant result fixture per request. It measures sandbox startup and proof execution. It excludes the model, planning and ordinary build time. Other workloads, including local inference, were running. The order of serial and parallel trials varies by task. AppContainer stays serial.

~~~sh
KAOS_HOME="$(mktemp -d)" PYTHONPATH=. python benchmarks/factory/proof_speed.py --out timing.jsonl
~~~

## Feature matrix

[Forty requests](features.py) span eight small generated Python repositories. Each request starts with three different stub return values. The 120 variants per arm are related observations. A setup pilot exercised the timestamp request. Treat this as a development workload.

The four arms are a single session, Swarm, Factory with learning off and Factory with automatic learning. Each gets the same task, model, eight model calls and a 480-second ceiling. Swarm spends part of that allowance on planning. A success requires project verification, an exact two-file change and correct results on independent examples outside the project. Errors and timeouts count as failures. Report successful-run timing and token medians separately from coverage. Local model contention affects elapsed times.

Start the MLX server described above. Set LOCAL_URL to its base URL and OPENAI_API_KEY to local. Use an empty output directory and set PYTHONPATH to the selected Kaos checkout. Run the scoring tools with 3.8.

~~~sh
JOBS=3 python benchmarks/factory/matrix.py "$RUN" single swarm
JOBS=2 python benchmarks/factory/matrix.py "$RUN" without factory
python benchmarks/factory/score_matrix.py "$RUN"
python benchmarks/factory/transfer.py "$RUN" > transfer.jsonl
~~~

The transfer probe uses only passing Factory variants with saved checks. It commits their test and rule into a temporary Git repository and compares new local memories with and without team import in the same clean clone. It restores the original stub and records detection and clean controls. It measures automatic replay, not the developer's ability to find a bug by running the suite manually. It is separate from the registered team-memory study.

### Results and team replay

The 3.7.1 single agent and Swarm ran against the 3.8 Factory release candidate. The 3.8 snapshot predates the chat changes. Each workflow ran 120 variants with local Qwen3.8 27B MLX 4-bit, temperature zero and thinking disabled. We alternated workflow order. Five concurrent jobs shared one Mac initially. After a model server outage we retained 34 completed runs, discarded the outage outputs and finished the remaining 446 with four workers and a server restart every 20 runs. We counted three individual model errors as single-agent failures. Time includes contention.

| Workflow | Tests and independent examples passed | Also exact files | Median seconds, all runs | Median seconds, exact passes | Median tokens, exact passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3.7.1 single agent | 85 (70.8%) | 22 (18.3%) | 266.3 | 200.8 | 21,983 |
| 3.7.1 Swarm | 6 (5%) | 6 (5%) | 154.4 | 197.1 | 23,065.5 |
| 3.8 Factory, learning off | 102 (85%) | 102 (85%) | 127.2 | 125.7 | 9,167.5 |
| 3.8 Factory, automatic learning | 93 (77.5%) | 88 (73.3%) | 63.3 | 55.7 | 611.5 |

The two-file rule accounts for 63 single-agent misses, including solutions with a differently named test. Swarm had to plan and implement within eight calls. A run could reach the call limit and still pass if the saved files worked. The time and token medians for exact passes describe different subsets. Tokens include model input and output.

Learning off had the highest correctness. Automatic learning also changes how Factory generates a patch and its test. This comparison measures both changes together. For example, the automatic worker treated a ride count as a list. Its test matched that assumption. The separate fare examples used integers and exposed the mistake. Use an independent acceptance test when input types or boundaries matter.

Of 88 exact automatic passes, 77 saved a check (64.2% of all 120 attempts). With team import, fresh clones caught 77 of 77 restored stubs and flagged zero working versions. Without import, the same clones had no applicable local checks and raised no automatic alerts. Both had the same tests on disk. This measures replay of the original fault. New failure modes need separate evaluation.

[480 attempts](feature-results.jsonl) · [120 transfer records](transfer-results.jsonl) · [Scoring code](score_matrix.py)

## Kaos 3.8 regression run

We ran the same 16 projects again on one Mac with local Qwen3.8 27B. Each version had one attempt per project. We audited the saved implementations against separate examples. For a returning bug to count, the project had to pass both assignments and the saved check had to identify that specific bug after the generated tests were removed.

| Factory | Projects passed | Returning bugs identified | Model calls | Tokens across all attempts | Median elapsed |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3.7.1 | 81.25% | 81.25% | 88 | 124,684 | 124.37 s |
| 3.8.0 | 93.75% | 93.75% | 41 | 39,932 | 87.06 s |

3.8 passed scheduling and text handling, which failed on 3.7.1. Checks identified 30 of 32 reintroduced faults, with no false alarms on the 15 passing projects. 3.7.1 identified 26, with no false alarms on its 13 passing projects. The model shared the machine with other jobs. These runs measure familiar tasks under different loads. Use the [paired timing test](#kaos-38-proof-timing) for the cost of running proof commands.

Both runs capped the exponent. With attempt 5 and cap 7, the implementation returns 32. Its own tests pass. The requirement caps the delay at 7. A separate acceptance command [rejects this patch](#separate-feature-checks). Replaying a generated test reliably cannot establish that the model chose the right requirement.

[Per-project scores and replay results](v38-results.json) · [Recheck implementations](audit.py) · [Scoring rules](report.py)

## Local preview benchmarks

Run these from the project root. Both use the standard library and local data.

- `PYTHONPATH=. python benchmarks/factory/demand.py` evaluates 12 rolling periods in the UCI household series. It recomputes seasonal error and replays predictions from accepted artifacts. [Recorded results](demand-results.json) include the blocked periods. [Method and limitations](../../docs/factory-demand.md).
- `PYTHONPATH=. python benchmarks/factory/check_drafts.py` measures test target selection and one timing change on 16 synthetic repository layouts. Twenty-five iterations per fixture measure warm latency. The repetition count is separate from the number of distinct cases.

These checks do not compare agents or measure model token usage.
