# Which fixes left a test that caught the next bug?

[Study plan](registration.md) · [Live runner](run.py) · [All 12 edits](results.json) · [Follow-up](follow-up.json) · [Local replay](replay.json)

We asked three setups to correct four small projects with GPT-6.1 Terra. Each project had an existing test that missed the bug. We then replaced the corrected file with a faulty alternative and a valid alternative. A detection required the project suite to pass on the agent’s edit, fail on the faulty alternative and pass on the valid one.

| Fault injected after the correction | KAOS with learning | KAOS without learning | Codex CLI |
| --- | :---: | :---: | :---: |
| Python marks every recipient as enabled | Caught | Caught | Caught |
| JavaScript caps backoff at 64 seconds instead of 60 | Caught | Caught | Caught |
| SQL includes discontinued items with no price | Caught | Caught | Missed |
| JSON includes drafts in the weekly report | Missed | Missed | Missed |
| **Tests caught** | **3/4** | **3/4** | **2/4** |

KAOS with learning validated three new test files against the original and corrected code. Plain KAOS added equivalent coverage to existing files. The two KAOS setups tied. Codex fixed the SQL query but left its test unchanged. All three corrected the JSON settings without adding a test for them.

The Python case reproduces a [previously observed failure](../project_checks/README.md). The faulty version calls the preferred helper but passes every recipient as enabled. The new test checks the actual recipients. The earlier experiment measured the agent’s final repair. This one measures the coverage left in the project after a correction.

## Follow-up on the JSON miss

We changed the [test request and follow-up behavior](https://github.com/canivel/kaos/commit/622d243) and repeated the four KAOS tasks. [That run](follow-up.json) still missed the JSON regression. An agent can skip a request to add a test.

We then added [direct assertions on required settings](../../kaos/harness/settings_checks.py). The user’s correction mentioned both `days` and `drafts`. KAOS learned the corrected values of those fields. The later change to `drafts` violated the check. Reordering the keys did not.

We [replayed the original KAOS edits](replay.py) with the final checker and no model. It flagged all four faulty files and accepted all four valid alternatives. This is a development check on known cases used to improve the implementation. It cannot establish an advantage over the other agents. The JSON result is a local KAOS check. It adds no test to the ordinary project suite.

## Limits and reproduction

Each live setup ran once per task with the same user request. KAOS with learning also asked the model for a test. Tool availability and startup instructions differed. The [plan and runner](https://github.com/canivel/kaos/commit/6a8b90b) were written before launch and committed while the first trials were starting. Treat this as an exploratory comparison. The sample is small and measures detection, not subsequent automatic repairs, cost savings or general model quality.

For the original comparison use revision `6a8b90b`. On a Mac or Linux machine with a working KAOS sandbox, install the router dependencies, Node.js and the Codex CLI. Sign in to Codex. The live comparison uses your quota for 12 trials. Use a new output directory.

```sh
PYTHONPATH=. python3 benchmarks/regression_checks/run.py /tmp/kaos-coverage
```

To check the saved edits with the current version, review [the stored files](results.json) first. The replay runs their tests in temporary projects.

```sh
PYTHONPATH=. python3 benchmarks/regression_checks/replay.py
```
