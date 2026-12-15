[Tutorials](README.md) / Agent runtime

# Control usage and inspect agent history

A cheap first response can be followed by many tool calls. Set a limit for the work and inspect where the agent spent it.

[![Control usage and inspect agent history](../../website/assets/tutorials/budget.webp)](https://www.kaosharness.com/learn/budget)

**[Watch the narrated tutorial (0:31)](https://youtu.be/3_MW8PBnXk0?t=161)** · [Read online](https://www.kaosharness.com/guides/budget) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/harness.md)

## Before you start

Use the practice agent. The empty example deliberately shows zero usage. Conversations and runtime agents can use different databases.

## 1. Set a call limit

Set a ceiling of ten model calls on the practice agent. The ceiling includes work started by that agent.

Use kaos budget gate to inspect the ceiling. For a conversation use /budget or start kaos chat with a budget.

```
kaos budget gate "10 calls"
```

## 2. Inspect recent events

Pass the full agent ID to logs. Compare model turns with the events the agent has recorded.

```
kaos logs AGENT_ID --tail 10
```

## 3. Locate conversations

List previous chat sessions across projects. Check the project before resuming a conversation.

In the matching project run kaos chat --continue to reopen the latest conversation or kaos chat --resume SESSION_ID for a specific one.

```
kaos sessions --all
```

## 4. Review totals

Review the last seven days by model and project. A missing dollar amount means the provider supplied no price.

A token or call ceiling works when a provider does not supply dollar costs. A usage warning appears before the next call at 80 percent of the budget.

```
kaos usage --days 7
```

## Check your result

The budget is present even before any model call. Investigate the database and provider reporting if you expected a nonzero total.

Some providers do not report prices. A missing cost is unknown and should never be interpreted as zero.
