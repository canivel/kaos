# Factory on 40 new Python requests

Factory 3.9 passed 80.0% of the cases, up from 73.3% in 3.8. It used 63.1% fewer tokens per successful change, including tokens spent on failures.

We ran each request from three starting points, giving each version 120 attempts with the same local Qwen3.8 27B model and automatic learning. A pass requires the project tests, separate examples the worker never saw and changes to exactly the requested files.

| Factory | Passed | Tokens per pass ↓ | Team replay | Median attempt |
| --- | ---: | ---: | ---: | ---: |
| 3.8 | 73.3% | 4,907 | 71.7% | 44.5 s |
| 3.9 | 80.0% | 1,812 | 79.2% | 25.8 s |

Team replay counts cases where a shared check flagged the original bug in a fresh clone and stayed quiet on the working code. The percentage includes all attempts, even those that failed or produced no check.

These are generated single-function tasks from eight projects. The three variants share a requirement. This measures small Python edits. It does not measure full application delivery.

## What changed

In the earlier development run, 21 unsuccessful workers exhausted all eight calls. Those attempts consumed 310,313 of 463,905 tokens. One observed failure was an incorrect expected value. The worker repeatedly changed a correct implementation and kept the same incorrect example.

For eligible stubs, Kaos now builds the unittest from 2–4 literal examples. It checks the return type and value, identifies the failing example and preserves the input arguments through one repair. If the worker still cannot verify the change, Kaos stops that attempt. A worker can decline the shortcut for a task that needs general tools. See [the contract](../../kaos/harness/contract_examples.py) and [tests](../../tests/test_factory_contract.py).

In the new comparison, 21 baseline attempts reached eight calls and consumed 317,317 tokens. Four candidate attempts reached eight calls and consumed 73,717 tokens. One eight-call attempt succeeded in each version. Most of the savings came from fewer retries.

Five candidate attempts passed locally but missed an independent check. For example, the attendance requirement counted every three late arrivals across the term. Two locally verified fixes counted only consecutive late arrivals. For `LALPL`, the three late arrivals plus one absence should count as two. The worker and its examples shared the same incorrect assumption. A separate acceptance test still matters.

## Matched results

- Factory 3.8 passed 88 of 120 variants. It spent 431,836 tokens across all attempts. 12 locally verified changes failed the independent examples or file scope. Team replay caught 86 returning bugs with a passing clean control. There were 0 clean alerts.
- Factory 3.9 passed 96 of 120 variants. It spent 173,968 tokens across all attempts. 5 locally verified changes failed the independent examples or file scope. Team replay caught 95 returning bugs with a passing clean control. There were 0 clean alerts.

Both versions passed 74 cases and both missed 10. The candidate newly passed 22 and regressed on 14. The observed difference was +6.67 percentage points. The project-level paired bootstrap interval (95%, 10,000 draws) ran from −6.67 to +20.0 percentage points. It includes zero, so this sample does not establish a general improvement in the pass rate. There are only eight project clusters. This statistic does not capture variation across authors, languages or models.

## Reproduce the score

The [protocol](december-protocol.md) and [task definitions](december.py) were frozen in `182b876` before changing the candidate. The application code came from `e39a0d5` and the candidate snapshot `4c38bb8`. The candidate contains the Factory changes under evaluation. It predates the final connector, documentation and packaging changes. The same author designed these tasks and the implementation. The comparison is an internal development evaluation.

The worker limit was eight calls and 480 seconds. Pairs alternated starting order, with up to four attempts sharing local inference. Times include failures. Concurrent work and model scheduling affect wall time. Token counts are input plus output, without any price assumptions. Never drop a failed attempt or mix in a repair run.

```sh
python benchmarks/factory/december_report.py
```

[3.8 attempts](december-base38.jsonl) · [3.9 attempts](december-candidate39.jsonl) · [3.8 replay](december-base38-transfer.jsonl) · [3.9 replay](december-candidate39-transfer.jsonl) · [Computed summary](december-summary.json) · [Earlier development series](preview.md)
