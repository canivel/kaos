[Tutorials](README.md) / Deterministic learning

# Require a timeout in Python calls

[![Require a timeout in Python calls](../../website/assets/tutorials/syntax.webp)](https://www.kaosharness.com/learn/syntax)

**[Watch the narrated tutorial (0:33)](https://www.kaosharness.com/learn/syntax)** · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md)

## Before you start

Create client.py with the snippet below. This demonstration uses a scripted edit. Kaos learns the rule from the actual before and after files.

## 1. Name the call

Open the project with learning on. Ask Kaos to always pass timeout to requests dot get and to use five seconds.

Start with this code, then send “Fix client.py. Always pass timeout to requests.get. Use five seconds.”

```
import requests
def feed(url):
    return requests.get(url)
```

## 2. Verify the edit

Open Changes and confirm the call now includes an explicit timeout argument. Leave the call in place.

## 3. Inspect the detector

Open Project checks in Learning. Confirm the active rule names the function and the required keyword.

The syntax check requires the keyword. To enforce a particular value or observed behavior, add a separate regression test.

## 4. Check another edit

Remove the keyword in a practice edit and run Check session changes. Restore the keyword and verify the check passes.

The check applies to changed Python files within its directory scope. If it is missing, verify the original call lacked the keyword.

## Check your result

The active check catches a missing timeout. A different explicit timeout value still satisfies this syntax rule.
