[Tutorials](README.md) / Agent runtime

# Move an agent to another database

Moving one agent is useful when you want to inspect an experiment in another database without touching the original run.

[![Move an agent to another database](../../website/assets/tutorials/backup.webp)](https://www.kaosharness.com/learn/backup)

**[Watch the narrated tutorial (0:32)](https://youtu.be/3_MW8PBnXk0?t=126)** · [Read online](https://www.kaosharness.com/guides/backup) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/runtime.md)

## Before you start

Use the practice agent with its checkpoints. Choose fresh destination paths. Agent exports can contain sensitive project data.

## 1. Export one agent

Export the gate agent to a new database file. Review the row counts before moving the file.

```
kaos export gate --output gate.db
```

## 2. Test the import

Import into a separate database. List the new database to confirm that the gate agent arrived.

Keep the original database and omit replace when testing. A skipped record can mean the destination already has that ID.

```
kaos import gate.db --db copy.db
kaos ls --db copy.db
```

## 3. Create a readable vault

Export the original database to a fresh vault. Open that directory in Obsidian to inspect the agent, memory and checkpoints.

Check the proposed export with kaos obsidian info. Avoid sharing a vault without reviewing its contents.

```
kaos obsidian export --vault ./vault
```

## 4. Preview disk cleanup

Run garbage collection in preview mode. Inspect what Kaos could free before deciding whether to apply cleanup.

The default invocation leaves data intact. Keep the verified backup before using --apply. Pruning history also removes older unreferenced versions.

```
kaos gc
```

## Check your result

The separate database lists gate and the vault contains Markdown files. Keep the database backup for restoration.

Check important files and identifiers in the destination before you rely on the copy. Keep the source database until that check passes.
