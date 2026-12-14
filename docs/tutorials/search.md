[Tutorials](README.md) / Agent runtime

# Find files and query agent records

A filename tells you where an artifact lives. A journal entry tells you which run produced it. Use both when you need to reconstruct an unfamiliar result.

[![Find files and query agent records](../../website/assets/tutorials/search.webp)](https://www.kaosharness.com/learn/search)

**[Watch the narrated tutorial (0:28)](https://youtu.be/3_MW8PBnXk0?t=64)** · [Read online](https://www.kaosharness.com/guides/search) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/schema.md)

## Before you start

Use the agent and file from the previous lesson. The examples query your local database.

## 1. Search by content

Search for ticket across agents. Use the matching path and agent to narrow the investigation.

```
kaos search "ticket"
```

## 2. Build a file index

Use the full agent ID to generate an index. Look for the rule file and its size.

```
kaos index AGENT_ID
```

## 3. Ask a read-only question

Select the names and statuses of agents. Keep the query narrow so it is easy to inspect.

Use only SELECT queries. Treat the output as private because the database can contain project content.

```
kaos query "SELECT name, status FROM agents"
```

## 4. Verify the match

Read the file again to confirm that the text you found is the rule you meant to use.

```
kaos read gate /rule.txt
```

## Check your result

The search, index and file lookup point to the same rule. If the query is empty, check that you opened the right database.

Narrow the query to the intended agent before interpreting the results. Similar names can appear across separate runs.
