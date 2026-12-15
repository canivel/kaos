[Tutorials](README.md) / Software factory

# Run several models on one task

When several agents work on the same request, you need to see which one owns each part. Follow their assignments and compare the results before choosing what to keep.

[![Run several models on one task](../../website/assets/tutorials/parallel.webp)](https://www.kaosharness.com/learn/parallel)

**[Watch the narrated tutorial (0:33)](https://youtu.be/MHv93mlw5cQ?t=0)** · [Read online](https://www.kaosharness.com/guides/parallel) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md)

## Before you start

Configure at least one Kaos model. Use a project with independent modules. Each worker consumes provider quota.

## 1. Choose Parallel agents

Open Parallel agents below the composer. Pick a lead model that can plan the work and take the first assignment.

Choose two to six workers. You may select the same model more than once. Start with two to limit cost.

## 2. Give each worker a clear job

Add a worker for each independent change. Here we want latency calculations, grouped alerts and email redaction.

Try “Finish the incident dashboard. Calculate p95 latency, group open alerts by service and redact customer email addresses before export.”

## 3. Use the selection

Choose Use agents, send the task and inspect the approval. The selection applies to this message only.

In Ask mode the approval covers the whole parallel run, including commands and automatic repairs. Decline if the scope is wrong.

## 4. Inspect separate reports

Open Agents to track the model, assignment and status of each worker. Expand a report to investigate a failure.

Review the combined diff in Advanced and run the project tests. For dependencies or separate acceptance tests, use Software factory.

## Check your result

Each worker has a separate status. If the lead cannot split the task, narrow it to files that can change independently.

Separate tasks by file when possible. Decide who owns any shared interface before workers start editing it.
