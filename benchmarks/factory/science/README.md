# How many model calls does a verified build need?

On **12 new Python assignments**, verified file drafts used **63.5% fewer model calls** and **82.0% fewer recorded tokens** than General. Both used the same local Qwen3.8 27B model, assignments, dependencies and independent acceptance tests. One additional pass on 12 tasks is too little evidence to change the default. Verified drafts remain opt-in.

| Configuration | Passed | Model calls | Median calls per task | Total tokens | Tokens per verified build |
| --- | ---: | ---: | ---: | ---: | ---: |
| General | 91.7% | 85 | 8 | 138,175 | 12,561 |
| Verified drafts (`science/2`) | 100% | 31 | 2 | 24,855 | 2,071 |

The specialist used fewer calls on 11 tasks. On the run-length encoding task it fell back to ordinary tools and used five calls to General’s four. General stopped in a tool loop on the time split with a gap. Even excluding that pair, verified drafts used 30 calls against 72. Kaos verified 15 of 18 files directly. The other three used tools. These are small components and the sample covers only one model. Model calls include failed attempts. A call is one response from the model. A worker can make several calls in a single user turn.

[New contracts](fresh.py) · [24 paired attempts](fresh.jsonl) · [Original tasks rerun](regression.jsonl) · [Diagnostic traces](diagnosis.jsonl) · [Summary](turns.json) · [Reproduction](protocol.md#verified-file-drafts)

## Original 36 tasks rerun

| Configuration | Passed | Model calls | Median calls per task | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| General, archived | 88.9% | 294 | 9 | 495,051 |
| Role and file contract, archived | 88.9% | 301 | 8 | 527,256 |
| Longer specialist procedure, archived | 75.0% | 327 | 9 | 623,232 |
| Verified drafts, rerun | 91.7% | 118 | 2 | 113,443 |

The revised procedure passed 33 tasks. It used fewer calls than General on 34 tasks and completed all three finite-number tasks in one call each. All three remaining misses were meter-reset variants. The first reading was treated as consumption instead of an initial reference. The original task and grading are unchanged. The rerun uses the archived contracts and does not count as fresh evidence.

We replayed every successful patch from the new paired comparison and the regression rerun. All 56 passed again without calling a model. Replays do not increase the sample size.

## Why the earlier workers got stuck

The longer role descriptions coincided with more calls. The failure mechanism was visible after the edit. In a diagnostic replay of the finite-number task at seed 67, the full procedure repeated the same failing shell check four times after a successful command. The role-only worker also repeated a failing check four times. General repeated a successful one. All three stopped in tool loops. Removing the role text alone did not prevent it.

In a separate instrumented replay, the worker investigated complex numbers, hit an ordering error and tried different interpretations of a zero imaginary part. After the automatic timeout we ran the owner’s checks on the last disposable file. It passed those checks. The contract did not define the complex case. That timeout still counts as a failure. We cannot attribute every prior timeout or provider error to the same cause.

For a small, explicitly owned file, Kaos can assemble the inputs, ask for one file and test it in isolation. The model can repair a failed proposal once or request tools. The independent final gate remains mandatory. The comparison changes context, tool use and verification together. It measures the combined procedure.

## Four agents in the desktop app

The previous successful role-only forecast build took 28 calls and 72,426 tokens. A first attempt with the new procedure exhausted its budget after 38 calls and 129,436 reported tokens. The generated task asked the worker to read a guide Kaos had already supplied. In a separate probe the model announced it would explore the project. Removing the read instruction alone did not fix it. Stating the file’s current status and repeating the output format after the supplied guide produced a complete implementation.

The revised run reached review with **four calls and 5,145 tokens**. The patch passed all [1,000 additional cases](check_delivery.py), selecting the candidate 336 times and the fallback 664 times. This development example used behavioral checks at each stage. The small paired comparisons used syntax verification and independent behavioral acceptance. Neither their tasks nor their prompts requested the guide. Local workloads differed, so we draw no conclusion about elapsed time.

[Watch the one-minute walkthrough](../../../media/project-agents.mp4) · [Follow the steps](../../../docs/factory-specialists.md)

## Original comparison

General Factory and the role-only configuration each verified **88.9%** of 36 assignments. Adding the full specialist procedures reduced completion to **75.0%** in this trial. General remains the default. The explicit team draft uses the role and file contract. The longer `science/1` procedure remains available in JSON plans for testing.

[Protocol and reproduction](protocol.md) · [108 measured attempts](rows.jsonl) · [Recomputed summary](summary.json) · [Run the teaching project](../../../docs/factory-specialists.md)

## What we changed in the first comparison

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

[Compare three procedures on six four-file pipelines](pipelines.md)
