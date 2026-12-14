[Tutorials](README.md) / Agent runtime

# Run a local model and parallel jobs

A local model can serve multiple jobs, but requests can spend time waiting for each other. Start with one job before you increase concurrency.

[![Run a local model and parallel jobs](../../website/assets/tutorials/local.webp)](https://www.kaosharness.com/learn/local)

**[Watch the narrated tutorial (0:32)](https://youtu.be/3_MW8PBnXk0?t=230)** · [Read online](https://www.kaosharness.com/guides/local) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/tutorial-local-agents.md)

## Before you start

Use a running OpenAI-compatible local endpoint and install the router dependencies. This recording uses a scripted loopback server to verify scheduling. Its port and replies are examples.

## 1. Configure your endpoint

Run setup, choose a local preset and enter your server address and exact model identifier. Check the generated configuration.

Use the base URL ending in /v1. Replace practice below with a model your server actually offers. The second command sends a small real model request.

```
kaos setup
kaos doctor proposer --wall-timeout 30 --idle-timeout 10
```

## 2. Try one bounded task

Give the agent a name and a small call budget. Confirm that three scans yield two unique IDs.

The practice model name is local to this demonstration. Add --ask to review intake questions for a larger task.

```
kaos run "Count unique ticket IDs in A17 B42 A17" --name count --model practice --budget "3 calls"
```

## 3. Run independent jobs

Pass two named tasks to parallel. Check both results. Each worker has its own files and history.

Parallel jobs share the configured inference server. Reduce concurrency if the model server runs out of memory.

```
kaos parallel --task gate1 "Count unique IDs in A17 B42 A17" --task gate2 "List unique IDs in A17 B42 A17"
```

## 4. Inspect or stop a run

List agents and inspect each status. Use kill only for an active job you intend to stop.

Replace AGENT_ID with the exact ID of the unwanted run. Omit the last command when both jobs have finished.

```
kaos ls
kaos status AGENT_ID
kaos kill AGENT_ID
```

## Check your result

Both named agents finish with two distinct ticket IDs. If the server rejects a request, verify the model identifier and endpoint before retrying.

Record queue time and completion time separately when you can. A timeout under load can come from contention rather than the task.
