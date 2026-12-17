# Which generated checks catch a regression?

December 16, 2026 · Private Kaos 4.0 checkout · [Per-task scores](acceptance-scores.json)

The strongest result required a working revision. Recording its outputs for planner inputs caught **50.0%** of faults missed by the project tests. Adding nearby inputs raised coverage to **68.2%**. For a new feature, Kaos cannot assume that the old implementation is correct.

## What we counted

We used 24 Python and JavaScript tasks, each with a working implementation and one deliberately broken variant. Two existing project tests already detected their fault, one in chronological splits and one in quiet hours. We exclude those two tasks from every percentage below. The denominator is always **22 previously undetected faults**, including tasks that produced no usable checks.

A useful set must accept the entire reference implementation and detect the fault. One correct example that catches the bug earns no credit if another example rejects the correct code. We excluded calls outside the documented domain from scoring the reference sets. For generated predictions, an invalid or unusable call makes the whole set ineligible. The coverage column counts any valid example that distinguishes the fault even if another example is wrong.

| Method | At least one example caught the fault | Entire set accepted correct code and caught the fault |
| --- | ---: | ---: |
| Original planner proposals | 45.5% | 27.3% |
| Local input checks, the default | 45.5% | 27.3% |
| Optional second prediction by the same model | 36.4% | 31.8% |
| Record answers from a trusted working revision | 50.0% | 50.0% |
| Record original and nearby inputs from that revision | 68.2% | 68.2% |

The local filter removed visible duplicates and repaired an extra array around the arguments of a two-argument function. It left nine tasks with at least one unusable or wrong prediction. The optional second prediction reduced that count to two, but it also rejected useful checks and left four tasks without a check. Both predictions agreed on an incorrect inventory result after an intermediate stock adjustment. Model agreement cannot establish the requirement.

The recording experiment ran the same known-good implementation twice in offline copies, then replayed the saved outputs on the reference and the changed version. The reference supplied the expected answers, so agreement on replay only demonstrates repeatability. This measures regression detection. It cannot tell whether the original implementation satisfies the user's requirements.

## What changed in practice

- The visible pagination test used six items at three per page. Both correct and broken code returned two. A nearby input used seven items. The reference returned three pages and the broken implementation returned two.
- The first nearby-input generator always tried changing the first parameter first. It caught 14 of 22 faults including grid traversal and calendar overlap. Rotating the parameter for each input also caught a parcel-packing error. With weights [1, 2, 3, 4] and capacity six, the broken version started a new bin even when the next parcel fit exactly.
- The rotated inputs included three invalid grid calls. The grader excludes out-of-range coordinates and starts on blocked squares when the contract requires a walkable start. If we drop that entire task’s new calls, coverage falls from 15 of 22 to 14 of 22. Users must inspect inputs before recording. These domain checks are part of the evaluation.
- Seven faults remained undetected after recording both groups. They involved discount allocation, sensor drift, combo selection, active licenses, contact ordering, text runs and missing readings. The next priority is testing interactions between arguments, repeated operations and changes of state.

## How much transferred?

The eight [two-module tasks](paired_modules.py) and the first eight [transfer tasks](acceptance_transfer.py) informed development. We froze the latter in `3eed9c3` before their first inference. On the eight additional [holdout tasks](acceptance_holdout.py) frozen in `31c1e3d`, both the local filter and second prediction produced a completely valid fault-detecting set on **12.5%** of tasks. Recording the original inputs caught **50.0%**. Adding nearby inputs reached **75.0%**. We designed the nearby-input generator after examining these tasks, so this last result needs a fresh replication. No model saw reference code or hidden tests during planning.

One local Qwen3-Coder-30B-A3B-Instruct model used 19,702 tokens for 24 plans. The optional review added 23 calls and 7,217 tokens, or 36.6% on top of planning. These counts describe the reported runs only. They exclude exploratory prompt iterations. Capturing and replaying a working version used zero model calls. This experiment measured checks and did not rerun implementation workers, OpenCode or OpenHands. See the [separate implementation comparison](module-results.md).

## Reproduce locally

Use the [matched server prerequisites](../../matched/README.md), Node, Python and an offline sandbox. The project controls use synthetic inputs. Set `MODEL` to the absolute path of the weights. Use a new directory each time.

```sh
export RUN="$(mktemp -d)" PYTHONPATH="$PWD:$PWD/benchmarks/factory/products"
export OPENAI_API_KEY=local
P=benchmarks/factory/products
sh benchmarks/matched/server.sh &
server=$!
# Wait for the local server on port 19518 to be ready.
python "$P/acceptance_transfer.py"
python "$P/acceptance_holdout.py"
for suite in modules transfer holdout; do
  python "$P/acceptance_trial.py" "$RUN/$suite" --suite "$suite"
done
kill "$server"
python "$P/acceptance_reference_trial.py" "$RUN/modules" "$RUN/transfer" "$RUN/holdout"
python "$P/acceptance_reference_trial.py" --nearby "$RUN/modules" "$RUN/transfer" "$RUN/holdout"
python "$P/acceptance_report.py" "$RUN/modules" "$RUN/transfer" "$RUN/holdout" > "$RUN/results.json"
```

The [planner trial](acceptance_trial.py) snapshots proposals before filtering. The [report](acceptance_report.py) replays those proposals through the default local filter. The [reference trial](acceptance_reference_trial.py) strips all predicted answers before capture. The [grader](audit_examples.py) evaluates the resulting sets in disposable copies. The local default and both reference variants reuse saved inputs, which avoids regenerating different plans for each comparison.
