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
