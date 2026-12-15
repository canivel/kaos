[Tutorials](README.md) / Integrations

# Use Kaos from Python

A Python script can create an agent and inspect its state without a desktop session. Use a temporary database to see exactly which operations persist.

[![Use Kaos from Python](../../website/assets/tutorials/python.webp)](https://www.kaosharness.com/learn/python)

**[Watch the narrated tutorial (0:34)](https://youtu.be/bRwTiRc-vfs?t=114)** · [Read online](https://www.kaosharness.com/guides/python) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/runtime.md) · [Example files](https://github.com/canivel/kaos/blob/main/examples/library_basics.py)

## Before you start

Install the package in your Python environment. Run the library example from a disposable source checkout. Execute the following snippets in one interpreter.

## 1. Try the library example

Run the example to compare two agents with separate file spaces. Notice that the same path holds different data for each agent.

```
python examples/library_basics.py
```

## 2. Open your own database

Create a new database and store the identifier returned by spawn. The terminal view shows the equivalent operation.

```
from kaos import Kaos
db = Kaos("practice.db")
gate = db.spawn("gate")
```

## 3. Write bytes

Write the ticket rule under the agent identifier. The first argument identifies the owner of the file.

```
db.write(gate, "/rule.txt", b"count each ticket once")
```

## 4. Assert and close

Read the file, check its bytes and close the database. Reopen the same path when you want to continue.

```
assert db.read(gate, "/rule.txt") == b"count each ticket once"
db.close()
```

## Check your result

The assertion succeeds. A missing file usually means the agent identifier, database or virtual path differs from the original write.

Close the database when the script finishes. Reopen the same path to verify which records survived.
