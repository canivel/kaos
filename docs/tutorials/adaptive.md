[Tutorials](README.md) / Software factory

# How your model divides a Factory build

A rounding fix can stay with one worker. An offline survey may need an importer, a map and a way to synchronize them. Compare the plans, change a dependency and save a pattern for your next survey.

[![How your model divides a Factory build](../../website/assets/tutorials/adaptive.webp)](https://www.kaosharness.com/learn/adaptive)

**[Watch the narrated tutorial (1:04)](https://youtu.be/TIF-EUXx7I8?t=0)** · [Read online](https://www.kaosharness.com/guides/adaptive) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-planning.md)

## Before you start

Open Software Factory in Kaos 3.14.6 or later with a connected model and a trusted project folder. The video uses scripted planner replies to make the examples repeatable. Your model may choose different workers.

## 1. Write the outcome

I need to round each refund before adding up the total. In Simple, I can just describe that change and choose Plan and build. Here I’ll open Advanced so we can see how the planner decides.

Ask to round each refund to the nearest cent before adding it to the total. Choose Advanced and check that the project and request are correct.

## 2. Review a small change

I’m using a scripted planner to show two different decisions. For this change it chose one worker. The rounding happens in a single calculation, so there’s no reason to split it up.

Choose Suggest plan. Check whether the change fits in one assignment. Test fractional amounts that give different answers if you round the total instead.

## 3. Try two independent changes

Here’s a different project. I need offline surveys on a map. Import and Map can start together, in separate copies. Sync waits for both, so it can connect the results.

Ask to import offline survey observations, show them on a map and sync the two. Choose Suggest plan. In this example, Import and Map start together. Sync needs their changes.

## 4. Change the dependencies

Click a name to jump to its assignment. Say the last worker only needs the importer. I’ll clear After two and name that job Publish observations. Check the order again before you start.

Click Sync to jump to its assignment. Suppose publishing only needs the imported observations. Clear After 2 and rename it Publish observations. Confirm the assignment text and final check match your new requirement.

## 5. Save what you want to repeat

With Save as pattern, I can keep these steps for another survey. I’ll remove project details before saving. In Simple, the model can combine steps, skip them, or split them up for the next request.

Choose Save as pattern. Remove project details. Save the steps and review criteria. In Simple the model can adapt the steps. Use Advanced to load and edit them directly.

## Check your result

Check that each assignment covers distinct files. A worker should wait only for changes it needs. If you run the survey project, save an observation offline, restart the app and reconnect twice. Look for exactly one pin.

Simple plans and starts automatically when you choose Plan and build. Choose Advanced to inspect a draft before starting. A planning request uses model calls. You can edit the plan or start over.
