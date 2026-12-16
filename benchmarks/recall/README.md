# Which written notes reached the next chat?

Run this offline from the repository root with `PYTHONPATH=. python benchmarks/recall/audit.py`. The script creates a disposable project with six session lessons and three current facts, including a superseded fact and an active lesson with negative evidence. It checks 24 synthetic first messages against 20 labeled useful notes and 196 unrelated note opportunities. Each row identifies what was included and what was missed.

For comparison, set `PYTHONPATH` to a clean checkout of the 3.14.6 tag and run the same script from this revision. It uses the selected chat preface in both versions. Record the exact source revision and compare every row. The script never calls a model.

A note is useful here when its label matches the fixture. This is a development set. Labels involve judgment, and multiple prompts share the same project. Fewer characters do not establish lower billed cost or higher coding success. Use fresh project histories and independent acceptance tests before changing the release default. See the [evaluation plan](../../docs/roadmap/durable-checks.md).
