[Tutorials](README.md) / Integrations

# Record external sessions and team decisions

An external coding session may end with a decision the rest of the team needs. Record the decision with enough evidence to understand it later.

[![Record external sessions and team decisions](../../website/assets/tutorials/journal.webp)](https://www.kaosharness.com/learn/journal)

**[Watch the narrated tutorial (0:36)](https://youtu.be/bRwTiRc-vfs?t=76)** · [Read online](https://www.kaosharness.com/guides/journal) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/shared-log.md) · [Example files](https://github.com/canivel/kaos/blob/main/examples/shared_log_coordination.py)

## Before you start

Use a practice database and a Kaos source checkout. The external session journal and the shared coordination log serve different purposes.

## 1. Record a start event

Assign a stable session identifier to the external tool. Write a start event and keep the returned agent identifier.

```
kaos journal append --agent workshop --session demo --event session_start
```

## 2. Close the same session

Use the same agent family and session identifier for the end event. Verify that both events belong to the same agent.

Use kaos logs AGENT_ID with the actual returned ID. Avoid sending private prompts and credentials in payloads.

```
kaos journal append --agent workshop --session demo --event session_end
```

## 3. Run a coordination example

Run the shared log sample. Follow one proposed action through the peer votes and the recorded decision.

The sample runs in a temporary database. It demonstrates how a program can use the SharedLog API for coordination.

```
python examples/shared_log_coordination.py
```

## 4. Check the correct log

Inspect the statistics and tail of the current database. An empty log is expected if you only recorded external session events.

```
kaos log ls
kaos log tail -n 5
```

## Check your result

Both journal records share the same agent ID. The separate temporary example prints its votes and decision without changing the practice log.

Review entries for private data before sharing them. Keep the original evidence accessible to the people who will evaluate the decision.
