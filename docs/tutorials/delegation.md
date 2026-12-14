[Tutorials](README.md) / Agent runtime

# Choose swarm, teamwork or boost

Splitting a feature, reviewing one implementation and comparing several alternatives call for different kinds of coordination. Match the workflow to the files and decisions involved.

[![Choose swarm, teamwork or boost](../../website/assets/tutorials/delegation.webp)](https://www.kaosharness.com/learn/delegation)

**[Watch the narrated tutorial (0:34)](https://youtu.be/3_MW8PBnXk0?t=301)** · [Read online](https://www.kaosharness.com/guides/delegation) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/harness.md)

## Before you start

Set a trusted verification command in a disposable project. Choose one of the three modes for your task. The clip shows the local integration tests for each mode.

## 1. Define the stopping condition

Set the project test command before choosing a mode. Decide whether the work splits by file or needs sequential review.

```
/verify python3 -m unittest discover
```

## 2. Split independent files

Use swarm when different agents can edit separate modules. Review any patch that did not apply cleanly.

A task that cannot be split can run as a single unit. Kaos can make one repair round if the combined check fails.

```
/swarm 3 Implement ticket counting, capacity and formatting in separate files
```

## 3. Review milestones in order

Use teamwork when a later step depends on an earlier one. Each milestone gets a review and must pass before the next starts.

```
/teamwork Build the ticket parser first, then the report
```

## 4. Challenge one solution

Use boost for a focused implementation. Limit the number of rounds and inspect the issues the author chose to fix.

Workers and reviewers in these modes have no connectors or hooks. Verify the combined patch yourself before committing.

```
/boost 2 Check repeated scans and empty input
```

## Check your result

Inspect the transcript and final test run. A blocked milestone should remain unresolved until its prerequisite passes.

Use independent workspaces for competing solutions. Decide how you will choose among them before the workers start.
