[Tutorials](README.md) / Memory and evaluation

# Separate a fact from a project lesson

A fact describes something true about a project. A lesson records an approach that helped on an earlier task. Choosing the right form affects where it appears later.

[![Separate a fact from a project lesson](../../website/assets/tutorials/memory.webp)](https://www.kaosharness.com/learn/memory)

**[Watch the narrated tutorial (0:30)](https://youtu.be/2xiTj8Rql1Q?t=0)** · [Read online](https://www.kaosharness.com/guides/memory) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/memory.md)

## Before you start

Use the gate agent in your practice folder. Keep private credentials and personal information out of shared memory.

## 1. Record an observation

Store an insight about duplicate tickets under the gate agent. Save the returned memory identifier.

```
kaos memory write gate "Count a ticket once across gates" --type insight
```

## 2. Find it by keyword

Search for ticket and read the matching entries. Check their sources before relying on them.

```
kaos memory search "ticket"
```

## 3. Add a project lesson

Store the test reminder in the current project. Use a note for advice that does not have a deterministic pass condition.

```
kaos lessons add "Run the gate test before publishing"
```

## 4. Check its scope

List the project lessons. Inspect the entry and confirm which project will receive it.

Use kaos lessons show ENTRY_ID to inspect provenance. For enforceable requirements, use the regression tutorial and verify a real failure.

```
kaos lessons
```

## Check your result

The insight is searchable and the reminder appears in the project lesson list. Neither action alone creates an executable check.

If the requirement can be tested directly, consider a deterministic check. A written reminder alone cannot establish whether the edit passed.
