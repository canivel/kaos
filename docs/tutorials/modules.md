[Tutorials](README.md) / Software factory

# Create a workflow for your project

Build a workflow for recording wildlife sightings. Define the survey form yourself, reuse the restart step from Mobile and keep that combination for this project.

[![Create a workflow for your project](../../website/assets/tutorials/modules.webp)](https://www.kaosharness.com/learn/modules)

**[Watch the narrated tutorial (0:59)](https://youtu.be/wC7Viu3uAiQ?t=0)** · [Read online](https://www.kaosharness.com/guides/modules) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-modules.md)

## Before you start

In Software Factory, choose Advanced and select a trusted folder. Enter “Build a field survey app that records wildlife observations offline. Restore the last observation after a restart.” You can review and save the pattern without running a model.

## 1. Start with your own project

I need a field survey app. A wildlife researcher should be able to record a sighting without a signal. In Advanced, open Patterns and choose Create pattern.

Use Create pattern for an empty draft. To adapt an existing workflow, choose Make a copy. Use Save current plan to capture a plan you already have.

## 2. Define the first step

I named mine Offline field surveys. My first worker designs the form. Under What to verify, I wrote down the behavior I care about. I still need a test to prove it works.

Use “field survey” as the match phrase. Name step one Survey design and ask the worker to define the observation fields. Set its expected result to “A usable observation form”.

## 3. Reuse a step from Mobile

The Mobile pattern already covers what happens when the app restarts. I imported its Application state step and selected After one. That worker will get the form first.

Under the first step choose Mobile · Application state and Import step. Select After 1 on the new step. Imported steps start with no dependencies. You can edit the wording and review criteria.

## 4. Review and pin this version

Save the pattern and check the order. Use pattern lets you edit this build. Pin to this project tells Kaos which version to suggest next time you open this folder.

Select Save pattern. Inspect both steps before pinning. If you edit the saved version later, review it and pin the new revision. You can remove a project pin from Patterns.

## 5. Check what Simple will use

Back in Simple, I can see both steps and what to verify. Kaos adapts them to the request. To change the workflow, edit it in Patterns and pin the new version.

Open Simple and expand What to verify. Choose Skip patterns for this build to skip the pin once. For automatic verification, configure a real acceptance test in Advanced that saves an observation, restarts the app and verifies that the observation appears exactly once.

## Check your result

You can remove the project pin at any time.

A review criterion describes what to inspect. An acceptance test runs a command. Review both before approving a build.
