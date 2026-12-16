# Reproducing evaluation controls

The control tests check whether the evaluator rejects an ineffective change. They do not measure a coding model or rank products.

```sh
python -m pytest -q tests/test_eval_harness.py tests/test_action_realization_probe.py
```

The positive control uses 140 correct answers out of 200 and a baseline of 80 out of 200. A separate control compares 129 with 113 and must fail the ten percentage point threshold. The equal baseline must also fail. Each control fixes its counts before shuffling. Restarting Python used to change the samples because the seed depended on the interpreter's randomized hash.

The [action realization demo](demo_action_realization_bench/VERDICT.md) now seeds its samples directly with the incident and arm, or the arm and trial number. The recorded run still has too few observations to support a result.

## Historical synthesis experiment

The [archived report](demo_synthesis_consolidation_bench/VERDICT.md) records a different SHA-256 digest for its v2 lock than the file in this checkout. The registered digest starts with `09310794` and the file here starts with `c2134790`. The evaluator correctly refuses to run. Keep that result out of current comparisons. A reproduction needs the exact registered file or a new preregistered experiment with fresh data.
