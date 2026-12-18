# Matched product tasks

[Kaos 4.0 results](../../../docs/benchmarks-4.md) · [Independent checks across functions](linked-results.md) · [Recompute the summary](release_report.py)

[When should a Factory worker stop?](harness-study.md) covers the OpenCode and OpenHands source review, diagnostic repeats and six new projects with independent grading.

[42 new projects with state and dependent functions](sequence-results.md) compares first attempts and tests the same withheld code again after changing how Factory checks predictions.

[36 new projects described in ordinary English](prose-results.md) compares Kaos with OpenHands, OpenCode and the previous Kaos build. It separates first attempts from tests of changes made afterward.

[Private comparison on 30 interaction projects](interaction-results.md) separates completed attempts, source quality and detection of seeded faults.

[Earlier trial with 24 projects](frontier-results.md) compares first attempts and audits the checks separately.

[Six unseen projects, December 17](blind-dec17-results.md) compares the private Kaos Factory with OpenCode and OpenHands on first attempts. It also checks whether the generated tests detected six seeded faults.

[Private 4.0 acceptance check evaluation](acceptance-results.md) covers 24 tasks and includes local reproduction steps.

This development benchmark measures implementation from a supplied contract. It does not measure workflow discovery, equivalent planning quality, long-term learning, or the ability to ship a full product. Each category has two tasks. A single task changes the overall success rate by ten percentage points.

| Area | Task one | Task two |
| --- | --- | --- |
| SaaS | Isolate tenant usage, handle retries and display cost units correctly in a browser | Migrate, restore and reconcile seats |
| Mobile app logic | Queue offline edits and process versioned acknowledgments | Restore navigation after a persisted data upgrade |
| Game logic | Collect rewards once in 3D and resume a checkpoint | Replay fixed steps with variable frame times |
| AI research | Match paired seeds and accept null results | Audit a claimed ablation effect |
| Data Science | Respect observation and arrival times when serving predictions | Reject a candidate that harms a required subgroup |

The mobile and game tasks use JavaScript modules. The other tasks use the Python standard library. These are small integration contracts. They do not exercise a physical device, rendering performance or a real training run.

## What stays fixed

Use an isolated Mac without credentials or private files. The runner executes generated code. Use the [matched runner prerequisites](../../matched/README.md), a separate OpenHands Python environment in `OH_PYTHON`, OpenCode on PATH, Chrome and playwright-core on NODE_PATH. Run from the repository root. Use one local model server, one slot, the same model weights, a fresh checkout and a fresh home per attempt.

```sh
export PYTHONPATH="$PWD"
export RUN="$(mktemp -d)"
MODEL=/absolute/path/to/model.gguf sh benchmarks/matched/server.sh &
# Wait until http://127.0.0.1:19518/health returns OK.
python benchmarks/factory/products/compare.py "$RUN/trials" costs seats offline upgrade checkpoint replay paired ablation late slices
python benchmarks/factory/products/report.py "$RUN/trials"
```

Each arm receives the same user request, interface descriptions in README.md, starting files, smoke test and visible acceptance test. Adaptive Factory asks its planning model to choose the number of workers, file assignments and prerequisites. Planning counts against the same time and call limits as the build. The General control receives a fixed sequence of assignments, one per file. OpenCode and the OpenHands SDK decide how to divide the request. Use the revision that produced a historical report to reproduce older comparisons.

The gateway fixes sampling, caps each response at 4,096 tokens and allows 24 inference requests in 300 seconds. One harness runs at a time. The runner shuffles the order once with seed 313 and rotates it per task, clearing the model slot between runs.

## How to read the report

A pass requires a clean exit, exactly the allowed changes, a passing syntax check, acceptance test and hidden checks. The cost dashboard also has to pass a Chrome journey and a stored-row check. An incomplete Factory run cannot submit its provisional patch. A timeout counts as a failed attempt even if partial work is visible on disk. A failed scope check prevents later checks from running. The hidden inputs are outside the generated project, but are public in this source tree after publication.

Time includes process startup and harness verification. It excludes external grading. Seconds and tokens per success include the cost of failed attempts. Prompt tokens include cached context. If any meter is incomplete the report omits token comparisons. Local inference has no measured API bill. Do not translate token counts into dollar savings.

Keep new trials in a new folder. The runner skips completed attempts when resuming an interrupted batch. Do not mix versions or replace a product failure with a retry.

## Transfer tasks for 3.13.1

This separate batch has eight tasks. One pass changes a harness’s result by 12.5 percentage points. Five exercises correspond to the bundled workflows. The remaining three use unfamiliar domains. They all start with two named source files. The benchmark measures implementation after file assignment. It does not evaluate whether a planner would choose these assignments.

| Task | Project | Behavior checked |
| --- | --- | --- |
| licenses | SaaS | Count simultaneous reservations per workspace, including touching time windows and duplicate reservations |
| shortcuts | Mobile | Restore a toolbar when apps were removed or installed twice and the selected shortcut disappears |
| maze | Game | Find the shortest walk around obstacles and detect unreachable goals |
| frontier | AI research | Eliminate dominated model configurations without dropping equally good configurations |
| buckets | Data Science | Weight calibration errors by bin size and handle probabilities on bin boundaries |
| gallery | Museum records | Reconstruct room inventories after delayed and simultaneous updates |
| captions | Video editing | Render overlapping captions without duplicate lines or boundary glitches |
| freight | Logistics | Preserve parcel order when splitting loads and reject oversized parcels |

In the isolated environment above, first exercise the graders without running a model. Every reference must pass. Each deliberately incorrect implementation must pass the visible check and fail its independent check.

```sh
python benchmarks/factory/products/transfer_controls.py
python benchmarks/factory/products/test_transfer.py
```

With the same server configuration as above, run the four harnesses on all eight tasks. Use a new trial folder and keep the project directories and submissions alongside the score files until the report is generated.

```sh
python benchmarks/factory/products/transfer_tasks.py "$RUN/transfer"
python benchmarks/factory/products/transfer_report.py "$RUN/transfer" > "$RUN/transfer-results.json"
```

Read the `summary` array for the comparison and `attempts` for the evidence.

- **Strict completion** requires a clean exit, exact file scope and passing syntax, visible and independent checks. Seconds and tokens per success use strict completion.
- **Functional completion** also counts a cleanly exited submission if extra files were the only scope violation and the requested outputs pass all checks in a fresh project with the extras removed. The diagnostic copies only the requested files. It verifies that their contents match the recorded submission and that the original instructions and tests stayed intact. It never rescues an incomplete run, modified tests or a missing required edit.

The report checks the task and grader fingerprints against the matching source revision. It leaves the original scores unchanged. The diagnostic runs generated code, so use the same isolated machine as the original benchmark. After these cases become public or inform a change, use them for regression testing and reserve new tasks for independent evaluation.

## Private two-module comparison

See the [private comparison and failure analysis](module-results.md). The [paired suite](paired_modules.py) includes eight new tasks, two per domain. Each requires integration across two files. The inputs exercise request quotas, invoice discounts, chronological folds, missing sensor readings, pinned messages, quiet hours, grid traversal and rhythm scoring. Neither mobile devices nor rendered games are part of this test.

Use the isolated environment above. Keep the server log and score folders separate. Validate the reference solutions and the eight deliberately broken variants before running the model. The final two commands audit saved data without calling a model.

~~~sh
python benchmarks/factory/products/paired_modules.py --controls
python benchmarks/factory/products/paired_modules.py "$RUN/fresh"
python benchmarks/factory/products/module_report.py "$RUN/fresh"
python benchmarks/factory/products/audit_examples.py "$RUN/fresh"
~~~

Each harness gets 16 model calls and 180 seconds per task. The runner rotates order, clears the server slot between runs and uses one working folder per attempt. All agents see the same requirements, smoke command and acceptance command. Kaos uses the project's acceptance command during planning and opts into one targeted retry under the same budget. The independent grader checks exact file scope, smoke, project tests and hidden cases. A clean exit is required for completion. Report submitted code separately to distinguish a budget stop from incorrect code. Count tokens from unsuccessful attempts.

The planner audit replays generated examples against the reference solution and one fixed fault per task. An example only detects the fault if it passes on the reference and fails on the changed behavior. An unavailable function or failed evaluation is inconclusive. Reference agreement and detection measure different properties.

For a secondary diagnostic, use `python benchmarks/factory/products/module_diagnostics.py "$RUN/fresh"`. This runs the two requested files alone in a fresh offline copy of each starting project. It excludes any extra files, retains the complete independent tests and never changes the completion score. A nonzero exit or an extra file can cost a completion even if the requested modules work.

## Ten matched tasks and higher call limit

The [private results](independent-results.md) separate three questions. Did the harness finish successfully? Did the two requested files pass without the rest of the submission? Did the planner's examples detect the seeded faults?

Use the same isolated Mac, local server and environment as above. Select a fresh output directory for each run. The benchmark executes generated code. The 16-call run uses [ten independent products](independent_products.py). A separate [four-task replication](extended_products.py) allows 24 calls per harness. Both have a 180-second timeout per attempt.

```sh
P=benchmarks/factory/products
python "$P/independent_products.py" --controls
python "$P/extended_products.py" --controls
python "$P/unseen_products.py" --controls
python "$P/unseen_inputs.py" --controls
python "$P/independent_products.py" "$RUN/matched"
python "$P/independent_report.py" "$RUN/matched" --save "$RUN/matched-scores.json"
python "$P/audit_examples.py" "$RUN/matched"
python "$P/extended_products.py" "$RUN/extended"
python "$P/independent_report.py" "$RUN/extended" --extended --save "$RUN/extended-scores.json"
python "$P/unseen_products.py" "$RUN/unseen"
python "$P/unseen_products.py" --report "$RUN/unseen" "$RUN/unseen-scores.json"
python "$P/unseen_inputs.py" "$RUN/unseen"
```

To repeat only the development arm on all ten tasks with the same limits, keep those scores separate. The reporter will reject an incomplete matched set.

```sh
python "$P/independent_products.py" "$RUN/local" ledger drafts samples cooldown rollouts cart shifts chapters retention medals --arms adaptive
python "$P/independent_report.py" --replay "$RUN/local" --save "$RUN/local-scores.json"
```

Use a saved scores file in place of a trial folder to recalculate totals without running submitted code. The original run folders are required to independently recheck the submissions.

For the supplemental input checks, run the following in the same isolated environment. These commands run submitted code against reproducible inputs without any calls to a model.

```sh
python "$P/independent_inputs.py" "$RUN/matched"
python "$P/independent_inputs.py" "$RUN/local" --replay
python "$P/independent_inputs.py" "$RUN/extended" --extended
python "$P/acceptance_reference_trial.py" "$RUN/local" --planned
python "$P/acceptance_reference_trial.py" "$RUN/local" --planned --nearby
```

The last two commands use synthetic reference implementations in disposable projects. They explicitly approve a capture for this controlled trial. They never apply or enable the captured examples in a user's project.

### Audit saved comparisons

Run `python "$P/check_trials.py"` to recalculate the four first-attempt comparisons and three development replays. It checks the contract hashes, harnesses, budgets and input fingerprints without executing a submission. To regrade the actual files, use the original run directories with the commands above.

The slug, cache, audio and event grid tasks each include 64 additional hidden scenarios. Use the commands below for a fresh run.

```sh
python "$P/confirmation_products.py" --controls
python "$P/confirmation_products.py" "$RUN/confirmation"
python "$P/confirmation_products.py" --report "$RUN/confirmation" "$RUN/confirmation-scores.json"
```

The outage, inventory, phrase and animation projects use their own controls. An earlier test set also has a task named `inventory`. Pass `--unseen` when auditing this group. The audit checks the contract hash when a score file is present.

```sh
python "$P/audit_examples.py" "$RUN/unseen" --unseen
python "$P/acceptance_reference_trial.py" "$RUN/unseen" --unseen --planned
python "$P/acceptance_reference_trial.py" "$RUN/unseen" --unseen --planned --nearby
```

These last two commands require the same synthetic, trusted reference implementations as the other capture trials. A known-good version gives the checker expected answers. A new project has no such source of answers.

### Private Qwen4 transfer comparison

Use the environments above and a new private output folder. Set `MODEL` to the first Q4_K_M shard and `BENCH_MODEL=qwen4-35b-a3b` in both terminals. Start `sh benchmarks/matched/server.sh` in one terminal. Keep these files outside any submitted project. In the other terminal run

```sh
P=benchmarks/factory/products
python "$P/transfer_dec17.py" --controls
python "$P/transfer_dec17.py" "$RUN/matched"
python "$P/transfer_dec17.py" --report "$RUN/matched" "$RUN/scores.json"
```

The 12 contracts cover six Python and six JavaScript projects. Four start with faulty code. Each harness gets one attempt per task with 180 seconds and 24 calls, including planning and any recovery. The grader checks changed files, syntax, the visible test and independent withheld tests. A timed-out submission cannot count as a completion. Audit any disputed predictions separately before interpreting a reviewable patch as an unattended success.

The separate development check `python "$P/transfer_mutations.py"` uses trusted references and the visible input. It prints how many temporary comparisons the example detects before and after optional strengthening. It never preloads the competing agents or their databases.

For a separate native Claude Code baseline, use the signed-in Max subscription after completing the Qwen4 matrix. Run `python "$P/subscription_baseline.py" "$RUN"` to verify the account first. Add `--run-subscription` to submit the same synthetic projects to Claude Code with Opus 5.5. The runner excludes provider keys from the environment, checks native subscription status before each task, uses restricted tools and regrades the files offline. Each task gets up to 180 seconds and 24 Claude Code turns. Claude Code turns and gateway calls are different units. This comparison changes both the model and harness. It cannot isolate a harness effect.

Use `python "$P/transfer_regrade.py" "$RUN"` to reproduce the [uniform offline regrade](transfer-dec17-results.md#separate-claude-code-baseline) without using a subscription or calling a model. This requires the original trial directories. The sanitized results retain both the strict directory checks and the replay that ignores empty directories.

### Private decision-boundary comparison

[See the nine-project results](decision-results.md), including separate grades for correct completion, prediction review and the requested files in isolation.

Use the same local Qwen4 server and isolated runner described above with a fresh `RUN` path. The nine [decision projects](decisions.py) include four repairs and five new implementations. A reference and a one-fault variant must both pass the visible check. Only the reference may pass the hidden tests. The original 12 transfer projects are development examples for this iteration.

```sh
P=benchmarks/factory/products
python "$P/decisions.py" --controls
python "$P/decisions.py" "$RUN/matched"
python "$P/decisions.py" "$RUN/matched" --report > "$RUN/results.json"
python "$P/decision_audit.py" "$RUN/matched" > "$RUN/analysis.json"
```

The last step checks whether a proposed example passes the reference and fails the faulty implementation. It also grades withheld patches offline. These diagnostics never turn a failed attempt into a completion.

For the separate Claude Code baseline, check the native Max subscription with `python "$P/subscription_baseline.py" "$RUN" --suite decisions`. Add `--run-subscription` to run the nine tasks. No API key is needed. Regrade the complete matrix without inference with `python "$P/transfer_regrade.py" "$RUN" --suite decisions`. A Claude Code turn and a local gateway call represent different amounts of work.

To check optional regression suggestions without any model calls, run these commands in the isolated test environment.

```sh
python "$P/transfer_mutations.py" --suite decisions --check-faults
python "$P/transfer_mutations.py" --suite transfer --check-faults
```

Each run starts with the first visible assertion on a trusted reference implementation. It reports separately how many temporary comparison changes were detected and whether the selected calls distinguish the seeded bug. Inspect the actual inputs before counting a detected difference as a valid test.

### Private 18-project comparison

The [results](branch-results.md) separate successful runs, patches needing human review, requested files graded in isolation and the subsequent regression experiments. Use an empty `RUN` folder with the [local Qwen4 setup](#private-qwen4-transfer-comparison) and the offline Mac runner. For the original comparison use revision `a309da5`. The supplemental replay tool and follow-up fixes were added later. Keep the original trial directories.

```sh
P=benchmarks/factory/products
python "$P/branches.py" --controls
python "$P/branches.py" "$RUN/matched"
python "$P/branches.py" "$RUN/matched" --report
python "$P/decision_audit.py" "$RUN/matched" --branches
```

With the current private checkout, run the following diagnostics without calling a model.

```sh
python "$P/review_assertions.py" "$RUN/matched"
python "$P/transfer_mutations.py" --suite branches --check-faults
```

The first command replays only reference-confirmed examples against the submitted source files. It uses one-based indices in the flattened original proposal list. The second command measures optional capture against trusted implementations. In `branch-results/trusted-capture.json`, each record gives the number of temporary changes tried, changes detected and whether the separate seeded fault was detected. Model prompts, raw logs and private project data are excluded from the evidence.

### Private 42-project state and composition trial

Follow the [local Qwen4 setup](#private-qwen4-transfer-comparison) on an isolated Mac. Set `RUN` to a fresh directory and keep the server exclusive to the trial. Use the current benchmark scripts, with the first-attempt Kaos implementation from `b9fbddd`. The runner resets the single model slot and rotates harness order. Run all commands sequentially. The score includes a project test and hidden tests for each attempt. See the [measurements and limitations](sequence-results.md).

```sh
set -e
P=benchmarks/factory/products
python "$P/sequences.py" --controls
python "$P/sequences.py" "$RUN/matched"
python "$P/sequences.py" "$RUN/matched" --report > "$RUN/results.json"
python "$P/decision_audit.py" "$RUN/matched" --sequences > "$RUN/analysis.json"
python "$P/review_assertions.py" "$RUN/matched" --sequences > "$RUN/proposal_grade.json"
mkdir "$RUN/base"
git archive edadc21 kaos | tar -xf - -C "$RUN/base"
python "$P/prose_baseline.py" "$RUN/prior" --sequences --source "$RUN/base"
python "$P/prose_baseline.py" "$RUN/prior" --sequences > "$RUN/baseline.json"
python "$P/decision_audit.py" "$RUN/prior" --sequences > "$RUN/prior.json"
```

To review changes after the comparison, keep the trial directory and use the Kaos package from `d63aa9c`. The first three commands require no model. The fourth generates new plans and code for every changed project. Use trusted trial data only. Keep these results separate from the initial scores.

```sh
python "$P/replay_interactions.py" isolate --sequences > "$RUN/final-isolated.json"
python "$P/replay_interactions.py" replay --sequences > "$RUN/replay.json"
python "$P/sequence_audit.py" "$RUN" > "$RUN/held.json"
python "$P/replay_interactions.py" rerun --sequences
```

### Private 36-project language comparison

Follow the [local Qwen4 setup](#private-qwen4-transfer-comparison) on an isolated Mac with no credentials. Set an empty directory in `RUN`. Use `1baf30e` for the first attempts. Each task has a visible test, a separate hidden test, a known solution and a modified solution that passes only the visible test. Run the controls first. All four sets of runs share the model and must use the gateway one at a time.

```sh
set -e
P=benchmarks/factory/products
python "$P/prose.py" --controls
python "$P/prose.py" "$RUN/matched"
python "$P/prose.py" "$RUN/matched" --report > "$RUN/results.json"
python "$P/decision_audit.py" "$RUN/matched" --prose > "$RUN/analysis.json"
python "$P/review_assertions.py" "$RUN/matched" --prose > "$RUN/proposal_grade.json"
mkdir "$RUN/base"
git archive ec573d8 kaos | tar -xf - -C "$RUN/base"
python "$P/prose_baseline.py" "$RUN/prior" --source "$RUN/base"
python "$P/prose_baseline.py" "$RUN/prior" > "$RUN/baseline.json"
python "$P/decision_audit.py" "$RUN/prior" --prose > "$RUN/prior.json"
```

Keep the same trial directory and use `3695a22` for the follow-up. The first command rechecks the saved plans without inference. The second runs new Kaos builds on every changed plan and one separate repair case. Use only your own trusted trial artifacts. The reruns are separate from the [first-attempt comparison](prose-results.md).

```sh
python "$P/replay_interactions.py" replay --prose > "$RUN/replay.json"
python "$P/replay_interactions.py" rerun --prose --also packetbits
```

### Private 30-project interaction comparison

The [report](interaction-results.md) describes the scoring and limitations. For the frozen trial use `d06e0d3`, the [local Qwen4 setup](#private-qwen4-transfer-comparison) and a fresh directory in `RUN`. Use the isolated Mac runner with no credentials. Keep the local model and gateway exclusive to the trial. The three harnesses get identical projects, up to 24 calls and 180 seconds each. Only the planner comparison uses the archived package.

```sh
set -e
P=benchmarks/factory/products
python "$P/interactions.py" --controls
python "$P/interactions.py" "$RUN/matched"
python "$P/interactions.py" "$RUN/matched" --report > "$RUN/results.json"
python "$P/decision_audit.py" "$RUN/matched" --interactions > "$RUN/analysis.json"
python "$P/review_assertions.py" "$RUN/matched" --interactions > "$RUN/proposal_grade.json"
mkdir "$RUN/base"
git archive 346331c kaos | tar -xf - -C "$RUN/base"
python "$P/plan_comparison.py" "$RUN/prior" --interactions --source "$RUN/base"
python "$P/plan_comparison.py" "$RUN/prior" --interactions > "$RUN/prior.json"
```

Use the follow-up revision for the commands below. The first two evaluate the relationships alone and replay the saved plans in temporary copies without a model. Use only your own trusted trial artifacts. The last command runs one additional Kaos attempt for each changed plan and writes separate scores. Keep the original scores.

```sh
python "$P/replay_interactions.py" isolate > "$RUN/isolated.json"
python "$P/replay_interactions.py" replay > "$RUN/replay.json"
python "$P/replay_interactions.py" rerun
```

### Private 24-project decision comparison

[Read the outcome and the review audit](frontier-results.md). Use the [local Qwen4 setup](#private-qwen4-transfer-comparison), the private Mac runner and an empty `RUN` directory. The fresh trial used `c9adcd1`. Keep the original output directories. Each harness gets 24 calls and 180 seconds. The controls must pass before inference.

```sh
P=benchmarks/factory/products
python "$P/frontiers.py" --controls
python "$P/frontiers.py" "$RUN/matched"
python "$P/frontiers.py" "$RUN/matched" --report
python "$P/decision_audit.py" "$RUN/matched" --frontiers
python "$P/review_assertions.py" "$RUN/matched" --frontiers
```

To compare just the planner, run the following after the matched trial finishes. Both runners need exclusive use of the local gateway. Only the earlier Kaos package is loaded into the baseline worker. The evaluator uses the existing task definitions.

```sh
mkdir "$RUN/baseline"
git archive 2cc0599 kaos | tar -xf - -C "$RUN/baseline"
python "$P/plan_comparison.py" "$RUN/prior" --source "$RUN/baseline"
python "$P/plan_comparison.py" "$RUN/prior"
```

The follow-up at `4a23985` can replay the saved plans and check the integer comparisons without a model. Run the replay only on your own trusted trial artifacts. The last two commands spend one new planning run per earlier project to check transfer back to the 18-project development set.

```sh
python "$P/replay_constraints.py" "$RUN/matched"
python "$P/decision_properties.py"
python "$P/plan_comparison.py" "$RUN/final-plans" --branches --source "$PWD"
python "$P/plan_comparison.py" "$RUN/final-plans" --branches
```
