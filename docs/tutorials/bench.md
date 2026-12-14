[Tutorials](README.md) / Memory and evaluation

# Validate candidates before sharing

[![Validate candidates before sharing](../../website/assets/tutorials/bench.webp)](https://www.kaosharness.com/learn/bench)

**[Watch the narrated tutorial (0:34)](https://www.kaosharness.com/learn/bench)** · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/cli-reference.md)

## Before you start

Use an isolated practice database. The demonstration stays local and performs no provider calls or remote publication.

## 1. Check the destination

Read the mode, workspace and publishing scope. Confirm local operation before practicing with example data.

```
kaos bench status
```

## 2. Collect candidates

Harvest eligible records from the database. Compare the number of records seen with the number collected.

```
kaos bench harvest
```

## 3. Validate without a model

Run the no-model option to process eligible mechanism evaluations. Skills that need a model stay pending.

Inspect kaos bench rejections to investigate excluded records. Model-backed validation requires configured providers.

```
kaos bench validate --no-model
```

## 4. Test retrieval

Ask which validated records match a new ticket task. An empty list is valid when no eligible record matches.

Use kaos bench push only for a configured destination you are authorized to share with. Inspect candidate contents and team scope first.

```
kaos bench pull "Count ticket scans"
```

## Check your result

The returned items are the records eligible for that task. Harvest counts alone do not establish a validation pass.
