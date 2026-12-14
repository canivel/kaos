[Tutorials](README.md) / Memory and evaluation

# Define success before a task

[![Define success before a task](../../website/assets/tutorials/criteria.webp)](https://www.kaosharness.com/learn/criteria)

**[Watch the narrated tutorial (0:31)](https://www.kaosharness.com/learn/criteria)** · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/concepts.md)

## Before you start

Use the practice agent and its restored rule.txt. Replace the example artifact and criterion numbers with the values in your database.

## 1. Write one testable criterion

Create a goal owned by the full agent ID. State what must be true about the saved ticket rule.

Repeat the criterion option to track additional independent requirements.

```
kaos ideal-state create "Admission" --agent AGENT_ID -c "Rule states each ticket counts once"
```

## 2. Read the pending item

Inspect the artifact and locate the individual criterion identifier. The two identifiers can differ.

```
kaos ideal-state show 1
```

## 3. Check the evidence

Read the actual rule. Compare its wording to the criterion and preserve the result for review.

```
kaos read gate /rule.txt
```

## 4. Record the decision

Mark the criterion passed only if the evidence supports it. Include a short reason and inspect the artifact again.

```
kaos ideal-state mark 1 --passed --reason "Verified in rule.txt"
kaos ideal-state show 1
```

## Check your result

The item moves from pending to passed. Use --failed or --skipped for an unmet or unevaluated criterion.
