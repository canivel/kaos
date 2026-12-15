[Tutorials](README.md) / Agent runtime

# Create a local agent without a model

You can inspect how Kaos records agents without calling a model. A small local agent gives you a stable ID for files, checkpoints and later queries.

[![Create a local agent without a model](../../website/assets/tutorials/runtime.webp)](https://www.kaosharness.com/learn/runtime)

**[Watch the narrated tutorial (0:33)](https://youtu.be/3_MW8PBnXk0?t=0)** · [Read online](https://www.kaosharness.com/guides/runtime) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/runtime.md)

## Before you start

Install the Kaos CLI and open an empty practice directory. Keep this directory for the next lessons. The clips use the structured output Kaos produces when piped.

## 1. Initialize a database

Create the local database in this folder. Keep the database separate from project files you intend to publish.

```
kaos init
```

## 2. Name the agent

Create an empty agent named gate. Copy the full agent identifier from the response. This step makes no model calls.

```
kaos spawn gate
```

## 3. Find it again

List agents in this folder. Locate the gate row and check its status before doing any work.

```
kaos ls
```

## 4. Inspect one record

Pass the identifier to status. Check the name and creation time. An empty agent starts with no model usage.

Replace AGENT_ID with your own full identifier in every lesson. If the list is empty, check the directory and database.

```
kaos status AGENT_ID
```

## Check your result

The database contains one initialized agent called gate. A repeated name can be ambiguous, so save its ID.

Keep the database path and agent ID together. An ID from one database will not identify an agent in another.
