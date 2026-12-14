[Tutorials](README.md) / Memory and evaluation

# Test whether an evaluation can fail

A benchmark that always reports success cannot detect a bad change. Try a deliberately ineffective candidate and inspect why the evaluator rejects it.

[![Test whether an evaluation can fail](../../website/assets/tutorials/probes.webp)](https://www.kaosharness.com/learn/probes)

**[Watch the narrated tutorial (0:36)](https://youtu.be/2xiTj8Rql1Q?t=203)** · [Read online](https://www.kaosharness.com/guides/probes) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/falsifiable-eval.md) · [Example files](https://github.com/canivel/kaos/blob/main/examples/falsifiable_probe.py)

## Before you start

Use a source checkout. The bundled example uses synthetic classification outcomes. The later commands require your own importable Probe class.

## 1. Define the gates

Choose the baseline, feature and failure thresholds before running the evaluation. Inspect the available probe operations.

```
kaos eval probe --help
```

## 2. Run the example

Run the sample. First check that substituting the baseline for the feature produces a rejection. Then read the actual verdict.

The sample locks the thresholds with a hash. A passing synthetic example demonstrates the procedure and says nothing about a production model.

```
python examples/falsifiable_probe.py
```

## 3. Inspect both gates

Look at the confidence interval and the second comparison. For your own probe, run the self test before the binding evaluation.

Replace pkg.module:MyProbe with the import path of your own implementation. Keep the locked manifest and output directory.

```
kaos eval probe falsify --probe pkg.module:MyProbe
kaos eval probe run --probe pkg.module:MyProbe --out-dir out
```

## 4. Verify the saved result

Recompute the verdict from the saved result and the same gate code. Investigate any discrepancy before sharing numbers.

```
kaos eval probe verify --probe pkg.module:MyProbe --results out/results.json
```

## Check your result

The synthetic control is rejected and the sample feature is accepted. A probe that cannot reject its control cannot support a comparison.

Keep the negative control in future runs. A change in the evaluator can silently remove the ability to distinguish two candidates.
