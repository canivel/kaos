[Tutorials](README.md) / Software factory

# Retry a failed acceptance check

One worker normalizes bird names. Another records sightings. A missing import breaks the journal when you save a bird. Keep the first patch and retry the second assignment.

[![Retry a failed acceptance check](../../website/assets/tutorials/recovery.webp)](https://www.kaosharness.com/learn/recovery)

**[Watch the narrated tutorial (1:00)](https://youtu.be/EszPOHLsgbg?t=0)** · [Read online](https://www.kaosharness.com/guides/recovery) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-recovery.md)

## Before you start

Choose Advanced in Software Factory.

## 1. One sighting per species

Two workers are building an offline bird journal. The first cleans up names. The second saves each species once. These workers are scripted so we can reproduce a missing import.

In Advanced, select the project and give each worker a file. Check After 1 for the second worker so it receives the first change.

## 2. Test what the user will do

The first check only loads the files. The acceptance test saves the same bird twice, then adds a different bird. We should end up with exactly two species.

Open Advanced under Verification plan. Specify a project test and a different command that exercises the combined behavior.

## 3. Allow one retry

I turn on Retry once. If a separate acceptance test fails and Kaos can identify a worker, it can try again within the original budget. I still review the result.

Under Run limits, select Retry once. Review the model, limits and project commands before starting. The option resets for each new build.

## 4. Keep the work that passed

The first build failed. The journal called a function it forgot to import. Kaos kept worker one’s change and sent worker two a short description of the problem.

The retry summary shows which assignments ran again and which checkpoints Kaos kept. Workers receive a category such as a missing dependency. Kaos keeps the acceptance log out of its retry message.

## 5. Check the combined result

Both checks passed on the new build. I can inspect the patch and decide whether to apply it. When Kaos can’t identify a worker, it stops and shows me the failure.

Open Build details to inspect the combined patch and final checks. If a retry also fails, inspect the project and revise the plan before starting again. If the final test imports a missing name directly from a Python or JavaScript module, look for the worker who changed that file. Check its public names against the assignment.

## Check your result

Confirm the second build passes both checks and the original project stays unchanged until Apply.

The walkthrough uses scripted workers in an isolated Python project. The project tests really run. A fresh model may solve the problem on its first attempt.
