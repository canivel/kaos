[Tutorials](README.md) / Software factory

# Choose workers from past results

The model you usually select may struggle on one kind of assignment. With a stable acceptance test, you can compare its results with a second model on similar work.

[![Choose workers from past results](../../website/assets/tutorials/routing.webp)](https://www.kaosharness.com/learn/routing)

**[Watch the narrated tutorial (0:35)](https://youtu.be/MHv93mlw5cQ?t=109)** · [Read online](https://www.kaosharness.com/guides/routing) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/festival)

## Before you start

Enable learning. Choose two distinct models and one stable worker acceptance command. The example shows the initial selection.

## 1. Choose a pair

Select the first model and a different recovery model for the same assignment. Keep the task category consistent.

## 2. Enable automatic choice

Enter the acceptance command and enable selection using past acceptance results. Leave it off to keep the order fixed.

Kaos groups observations by project, exact acceptance command and category. Use a new command name if you change what the test measures.

```
python3 acceptance_test.py
```

## 3. Read the evidence

Inspect each attempt. A passing attempt needs an applied build to count as a success. A broken test command can count as a miss.

Kaos considers up to 100 recent applied or failed builds. It excludes interruptions and failures without an acceptance result.

## 4. Inspect the next choice

Review the suggested first model before the next build. Each model needs at least two trials before Kaos can switch.

The score is (passes + 1) / (trials + 2). The alternate must lead by at least 0.15. Preview the decision from the Festival folder after replacing both model names.

```
kaos factory route "Fix admissions.py" --cwd . --model local --fallback alternate --acceptance "python3 acceptance_test.py"
```

## Check your result

With too little data the first model stays selected. Count only comparable attempts when investigating a surprising decision.

Keep the acceptance command consistent. If there are too few comparable runs, Kaos keeps your initial selection.
