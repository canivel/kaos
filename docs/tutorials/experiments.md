[Tutorials](README.md) / Memory and evaluation

# Compare two recorded experiments

A new setup may appear faster simply because it handled an easier task. Compare recorded runs with matching inputs and an unchanged evaluator.

[![Compare two recorded experiments](../../website/assets/tutorials/experiments.webp)](https://www.kaosharness.com/learn/experiments)

**[Watch the narrated tutorial (0:31)](https://youtu.be/2xiTj8Rql1Q?t=133)** · [Read online](https://www.kaosharness.com/guides/experiments) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/falsifiable-eval.md)

## Before you start

Use a fresh practice database. These sample runs have no measurements and deliberately use a VOID verdict.

## 1. Register a baseline

Log the first experiment under a clear name. Save its identifier and mark missing evidence explicitly.

```
kaos experiment log --name gate-baseline --family benchmark --verdict VOID
```

## 2. Register a repeat

Log a second run under the same family. Keep the baseline unchanged so the comparison is traceable.

```
kaos experiment log --name gate-repeat --family benchmark --verdict VOID
```

## 3. Find both rows

List experiments and confirm the names and identifiers. Inspect individual records before comparing.

```
kaos experiment list
```

## 4. Read the differences

Compare the two identifiers. Separate differences in metadata from differences in measured results.

For a measured run, include the actual gate outcomes and arm aggregates when logging. Use kaos experiment log --help for accepted file options.

```
kaos experiment compare 1 2
```

## Check your result

Both entries are visible and neither establishes a performance improvement. Use the probe tutorial for a measured example.

Review failures alongside timing. A run that exits early can appear fast while leaving the task incomplete.
