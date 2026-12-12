[Documentation](README.md)　/　[Desktop](app.md)　/　**Project checks**

# How a correction becomes a Python check

KAOS can learn a rule from a correction in one conversation and catch the same code pattern in another file. The rule stays in local project memory. KAOS evaluates it with Python’s syntax parser. A successful check costs no model call.

[![A correction, a later regression and an independent check of the exported rows](images/workflow.png)](https://www.kaosharness.com/#how)

**[Open the sample project](../examples/customer_directory/README.md)**　·　[Watch the desktop session](https://www.kaosharness.com/#how)　·　[Inspect the implementation](../kaos/harness/checks.py)

## What to say

Name the API and the change you want. Use a file where the old behavior already exists. KAOS needs evidence from both versions.

| Correction | Evidence needed from the edit | What fails later |
| --- | --- | --- |
| “Never import sqlite3 in web handlers.” | The agent removes the import. | A direct import, including `import sqlite3 as db` or `from sqlite3 import connect` |
| “Don’t call datetime.utcnow.” | The original call disappears. | A matching call |
| “Use accounts.active_names instead of db.execute.” | The old call disappears and the corrected file calls the named alternative. | A call to `db.execute`. The diagnostic includes the preferred function. |
| “Always pass timeout to requests.get.” | The call remains and includes an explicit `timeout=` argument. | A matching call without that keyword |

KAOS recognizes a small set of explicit English phrases. It does not infer arbitrary business logic. For example, a timeout check requires the keyword but cannot tell whether the duration is sensible. A replacement check can reject the old call without proving that the new one returned the right rows.

## Inspect a check

Open **Learning → Project checks**. Each card shows where KAOS saw the correction, the directory it covers, the original failure and the passing edit.

![A new check recorded from web/listing.py in the Learning panel](../website/assets/desk.png)

| Mode | When a check starts running |
| --- | --- |
| Automatic | As soon as KAOS verifies the correction against both versions |
| Review | After you choose **Enable** on a pending check |
| Off | New conversations skip learning and enforcement |

Choose **Disable** to stop using an active check. A rejected check stays disabled until you enable it again. **Check session changes** reruns the active checks on the files changed since this conversation started. It does not run a shell command, call the model or attempt a repair.

The rule covers Python files under the corrected file’s directory, including subdirectories. If you correct a file at the project root, the check covers that project tree. KAOS scans the entire touched file, so it can also find an older issue in a different part of that file.

## The recorded session

### 00:00　Correct the customer list

An archived customer appears because a web handler selects every row. The correction names the project’s existing function for active accounts. KAOS tests the rule on the pre-edit snapshot and the new file. The first fails and the second passes. At **00:09**, the Learning panel shows the new rule.

### 00:16　Reproduce the bug in a different file

In a later conversation we deliberately ask the agent to copy a legacy export and fix any violations. The prompt contains no API names. The normal tests cover active accounts in the export, so the copy passes them. At **00:26**, the local check catches the direct query.

![The regular tests passed but the check found db.execute on line four of the export](images/recurrence.png)

### 00:31　Inspect the repair

KAOS sends the file, line and rule to the agent for one repair. Normal permissions and model budgets still apply. The agent can make several tool calls within that attempt. KAOS checks the resulting edit again. A remaining violation fails verification even when the test command exits successfully.

![KAOS shows where it learned the check and where the agent repaired a recurrence](images/repair.png)

### 00:40　Verify the exported rows

We add a separate comparison after the edit. Both exports run on the same three sample accounts. The corrected CSV excludes Leo and keeps Iris and Maya in order.

![The app shows the original and corrected CSV contents in the test output](images/export.png)

We recorded selected conversations in a development build with GPT-6.1 Terra. An earlier port used the active list on its first try. The deliberate copy makes the failure reproducible. The video shortens waits and enlarges the relevant parts of the screen.

## Limits and cost

- Checks use static Python syntax. Dynamic imports, runtime dispatch, shadowed names and aliases can produce misses or false positives. Files over 512,000 bytes and unreadable or invalid Python sources cannot be checked. KAOS reports an error for affected files under an active rule.
- The check is local to KAOS. It does not add a test file to your repository, install a Git hook or enforce policy in CI. Keep your regression tests.
- The automatic repair can use your subscription. A passing check only confirms that the forbidden pattern is gone. In the [four-task development comparison](../benchmarks/project_checks/README.md), one repair changed the call but still returned the wrong people.
- A conversation that learns a check or triggers a matching violation skips the usual end-of-session reflection. Other conversations can still add written lessons and facts. The project check itself stays out of the memory preface.

[Run the example →](../examples/customer_directory/README.md)　·　[Learning reference](harness.md#learning-you-can-see)　·　[Results and limitations](../benchmarks/project_checks/README.md)
