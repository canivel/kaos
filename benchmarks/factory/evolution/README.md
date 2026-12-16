# Check specialist evolution offline

Run from a checkout with the developer dependencies installed. The commands below do not contact a model or update anyone's saved specialists.

```sh
python -m benchmarks.factory.evolution.replay
python -m benchmarks.factory.evolution.matrix
python -m pytest -q tests/test_factory_evolution_matrix.py tests/test_evolution_workflows.py
```

## What the tests measure

**Call substitutions.** The replay obtains a rule from one example correction. It tries the real repair function on another file in the same directory, then checks cases where the function should leave the file alone. Each of the 16 supported file extensions gets three positive and eleven negative probes. The probes include strings, comments, a different directory, two candidate sites and unbalanced parentheses. These are fragments of source code. Passing does not establish that an entire application compiles, runs or behaves correctly.

**Independent acceptance.** Six scripted editors supply known edits to Software Factory in temporary folders. Five cases use a stage from a built-in pattern. The sixth creates a roof survey pattern with its own vocabulary and review criteria. Each verifies one Python function. The production evaluator runs the owner's acceptance command with the change present and with the worker's contribution removed. The tests require two passes with the change and two failures without it. They also verify that credit appears only after applying the build and stays separate when criteria or project folders change. An unavailable sandbox means the trial is skipped. These trials test attribution, not a model’s ability to complete a project.

**Level simulation.** The matrix constructs 540 synthetic entries across five workflows, twelve family labels, three seeds and three procedures. It rotates which procedure receives the artificial successes to check that the production level calculation treats them alike. Other tests supply a custom workflow, rename an exposed fixture, drop or duplicate entries and introduce invalid controls. No entry represents a real inference result, and none enters a project’s history.

## What still needs independent evidence

For a real comparison, follow the [evaluation protocol](../../../docs/roadmap/factory-modules.md#automated-benchmark-protocol). Keep an external record of previously used families, including demos, tuning tasks and earlier confirmation attempts. A family name or exact content fingerprint can reject known overlap. Neither catches all equivalent tasks. Review similarity before revealing a new task.

Use the same starting project, tool permissions, model version, budgets and seeds across the three procedures. Preserve failures and report unavailable resources separately. The level simulation cannot demonstrate an improvement in completion, cost or reliability, or authorize a promotion.

## Measure a revision on six follow-up tasks

Use a disposable development machine with a supported sandbox. Run the scripted
check from the repository root with an unused output directory.

```sh
PYTHONPATH=$PWD python benchmarks/factory/evolution/live.py /tmp/kaos-evolution-check
```

For model trials, start a dedicated local Qwen3-Coder server as in the
[matched product trials](../products/README.md). Use a single slot on port
19518. Leave port 19519 free for the local gateway. Set `RUN` to the directory
containing the server's `server.log`.

```sh
PYTHONPATH=$PWD python benchmarks/factory/evolution/live.py /tmp/kaos-evolution-model --live
```

The setup uses seven scripted, accepted API migrations across two files. It
checks that the production evaluator promoted a revision. Each measured attempt
starts with a fresh copy of that database and a fresh project at the same
path. The three procedures rotate order across six tasks.

- **General** uses a regular Factory assignment.
- **Restored** (`frozen` in results) uses the specialist after restoring its
  original procedure. Project checks can still request a corrected draft.
- **Promoted** uses the same specialist with the approved substitution enabled.

Each attempt gets up to 24 model requests and 300 seconds. Four initial files
still call the old API. Two already use the new API. Each task adds a different
pricing requirement. The judge checks file scope, syntax, owner acceptance and
hidden boundary cases. The judge also changes the carrier's rate and checks
that prices still come from the module. Before any trial starts, it checks
a correct implementation, a stale API and a hardcoded price for every task.
Each submission runs in a sandbox. The hidden cases are outside the generated
project and visible to anyone who reads this development benchmark. The
scripted cases helped identify a missed nested call during development. Treat
these as known regression fixtures when interpreting model results.

Read `summary.json` and `results.json`. The detailed rows distinguish a revision
being available from a substitution actually happening. Incomplete token counts
are left empty. The scripted run forces stale drafts and clean controls to check
the harness. Only the six tasks per arm in a `--live` run involve the model.
This is a small same-project comparison. It does not measure independent discovery
by the model or transfer to new projects.

### Compare with OpenCode and OpenHands SDK

Use a separate empty output directory. Install the same local adapters and set
`PATH`, `OH_PYTHON` and `RUN` as described in the [product trials](../products).
The peer run uses the macOS sandbox and a local model endpoint. It requires a
disposable development host.

```sh
PYTHONPATH=$PWD python benchmarks/factory/evolution/live.py /tmp/kaos-evolution-peers --live --peers
```

This adds OpenCode and OpenHands SDK and explicitly tells **all five** procedures
to use `carrier.rate(n)` in place of `carrier.quote(n)`. The three Kaos procedures
start with the same previously calibrated project check. Only one has the
promoted specialist revision. No private Kaos database is passed to either peer.
The peer adapters receive the task directly and choose their own steps.

The six follow-ups are development regression cases. The explicit-policy run
answers whether each procedure delivers a change when given the same instruction.
It does not test the ability to learn that policy from earlier edits. Keep the
three-procedure trial and the five-procedure comparison separate.
