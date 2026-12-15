# Do specialist instructions improve Data Science builds?

General Factory and the role-only configuration each verified **88.9%** of 36 assignments. Adding the full specialist procedures reduced completion to **75.0%** in this trial. General remains the default. The explicit team draft uses the role and file contract. The longer `science/1` procedure remains available in JSON plans for testing.

[Protocol and reproduction](protocol.md) · [108 measured attempts](rows.jsonl) · [Recomputed summary](summary.json) · [Run the teaching project](../../../docs/factory-specialists.md)

## What we changed

Each configuration used the same local Qwen3.8 27B model, project, objective, worker dependencies, tool access, time and token limits, syntax check and independent acceptance test. The role-only workers also received role names and enforced file assignments. The full procedure added instructions about the work expected of each role. The [fixtures](cases.py) define 12 task families with three API and input variants each. Each column for a type of work covers 12 attempts.

| Configuration | Repairs | Integrations | New components | Overall | Families passing all variants | Median time | Recorded tokens per verified build |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| General | 91.7% | 100% | 75.0% | 88.9% | 83.3% | 85.33 s | 15,470 |
| Role and file contract | 91.7% | 100% | 75.0% | 88.9% | 83.3% | 92.59 s | 16,477 |
| Full specialist procedure | 58.3% | 91.7% | 75.0% | 75.0% | 66.7% | 109.54 s | 23,083 |

General alone passed five of the 36 paired cases. The full procedure alone passed zero. Both passed 27 and both failed four. The difference was −13.9 percentage points with a paired family bootstrap 95% interval of −33.3 to 0.0 points. Against the role-only version, the full procedure alone passed one, role-only alone passed six, and the difference was −13.9 points with an interval of −36.1 to +2.8. Neither comparison met the threshold for promoting the full procedure.

## Where the differences came from

- **Input validation** accounted for three of the five extra misses against General. The task asked workers to retain only finite, nonnegative numbers, preserving order and excluding booleans. The full procedure ended in two timeouts and a tool loop while running checks. Without this family the gap was two builds out of 33. The other losses were a tool loop in the availability repair and a model-call error in the paired-error integration.
- **Meter resets** failed in every configuration and every variant. The grader expected the first reading to establish a starting point, then counted the differences between readings. An implementation that also counted the initial value was rejected. The brief should specify that initial condition explicitly before the task is reused. We kept the original grading and all nine misses.
- **Failure accounting** includes all attempts. General and role-only each had three acceptance failures and one tool loop. The full procedure had three acceptance failures, three 240-second timeouts, two tool loops and one model-call error. The runner records a stopped timeout as “Stopped by user.” The timeout field identifies these automatic stops. Unreported work from interrupted calls is unknown.

## Limits

The first run used a development checkout on one Mac with four builds in flight. Local contention contributes to wall time. The single model, correlated variants and small components limit generalization. Tests were kept outside the worker prompt. The fixtures are now public regression cases. Use fresh tasks before another promotion decision. We did not estimate dollar cost or measure user acceptance.

The handoff digest checks were finalized while the matrix ran. We replayed all 91 passing patches under the integrated Factory code, with the same project inputs and owner tests. All 91 matched the recorded patch and passed again. This is a verification replay with no model calls. It does not add trials to the comparison.

## Separate desktop demonstration

After the comparison we tested the four-agent [starter](../../../examples/demand-team) in Chrome through Desk with the same local model. We stopped one setup attempt because the browser driver mistook preparation for completion. After fixing the driver, the first end-to-end build stopped in a tool loop. The model worker used 19 calls. Serving correctly stayed blocked. That build used 31 calls and 102,106 recorded tokens.

We kept the 42-call and 125,000-token budget and the same final acceptance test. We changed the draft to the role-only procedure, moved component tests into the starter and asked each agent to finish after a successful verification. The next run reached review in 93.9 seconds using 28 calls and 72,426 tokens. The model and evaluation workers ran concurrently. The assembled code passed [1,000 additional synthetic cases](check_delivery.py) in a disposable offline copy. The candidate was selected 336 times and the baseline 664 times.

This is one development retest involving multiple changes. It does not establish which change helped and does not change any benchmark score. The video shows the successful run. The patch remained in review.
