# Does automatic selection help on four-file Python projects?

We compared three ways to complete the same six small data pipelines. In each project four workers had to repair cleaning, prediction, scoring and serving. The same local Qwen3.8 27B model ran all 18 attempts. Each column below includes failures.

| Factory configuration | Projects passed | Model calls | Tokens | Sum of run times |
| --- | ---: | ---: | ---: | ---: |
| General | 66.7% | 101 | 180,172 | 999.86 s |
| Fixed specialists, science/2 | 100% | 24 | 13,707 | 316.38 s |
| Automatic selection, science/3 | 100% | 24 | 13,227 | 349.02 s |

General stopped in a tool loop on electricity demand and customer retention. All three configurations passed fraud estimation, tail latency, paired uplift and inventory planning. Both specialist configurations drafted each file in one model call. Automatic selection used 3.5% fewer tokens than fixed specialists and took 10.3% longer in summed run time. Repeating tests adds local work. Three runs shared the same server at a time, so these timings cannot isolate the cost of evaluation.

**What this measures.** Each attempt started with four incorrect Python stubs, a specification, the same dependency order, a syntax check and one withheld acceptance command. A passing result needed all four files, the owner test and a separate offline comparison against trusted implementations on ten inputs, with four assertions per input. The seeds order the runs. Each pipeline has one fixed set of examples. We checked that each broken starter failed and the reference implementation passed before running any workers. The budget was 42 calls, 125,000 tokens and 600 seconds per build. We kept the first result for every arm.

In the automatic arm all 24 changes passed the combined owner test twice and caused two failures when removed separately. A missing dependency can itself cause failure. This establishes a dependency on the file. The test may still miss a defect in the implementation. The separate examples assess behavior. These six projects are small and each ran once. All automatic selections started with empty history. This comparison cannot show that a specialist improves with reuse. [Separate tests](../../../tests/test_evolving_specialists.py) exercise reuse, freezing, rule activation and a third proposal that repeats the mistake.

## Repeat the run

Use an isolated development environment on a host with offline command isolation. Run the OpenAI-compatible MLX server on loopback with the lmstudio-community Qwen3.8-27B-MLX-4bit checkpoint at revision 6067b15cf581666a4aecf6af3afaba4bb5efc20c, temperature zero, thinking disabled and 1,800 maximum completion tokens. Only use a local endpoint. Run from the repository root.

```sh
PYTHONPATH=. python benchmarks/factory/science/run.py /tmp/new-pipeline-run --port 19975 --matrix pipelines --parallel 3 --model Qwen3.8-27B-MLX-4bit@6067b15
python benchmarks/factory/science/pipeline_report.py /tmp/new-pipeline-run/rows.jsonl
```

[Recorded rows](pipelines.jsonl) · [Cases and holdout checks](pipelines.py) · [Runner](run.py)
