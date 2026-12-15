# What happened when we asked Kaos to improve its own chat summaries

An agent could finish editing a project, say “All requested changes have been made” and stop. The developer still had to find the changed files and decide what to test. We asked the released version of Kaos to help fix that.

## The missing summary

Kaos 3.10 asks the coding agent to explain what changed, what it verified and what to try next. If the agent ends with a tool call or a short acknowledgment, Kaos can use the current turn’s file changes to supply a local recap.

One test exposed a gap. The phrase “All requested changes have been made” was long enough to look like a real answer. The two existing unit tests passed. A separate acceptance check for that sentence failed.

## We gave the worker an impossible assignment

We ran Factory 3.9 in a disposable copy of the Kaos repository with a local Qwen3.8 27B model. The first attempt used its 12 calls investigating Git. We narrowed the problem and asked for a regression in the existing test file. After five calls, Factory rejected the edit. It protects existing tests so a worker cannot change the criteria used to evaluate its own patch.

We asked for the regression in a new file and ran both test files together. That version reached review in six calls. The three attempts used 236,448 tokens in total. These were retries on the same problem, and we supplied the diagnosis.

The proposed expression also allowed a misspelled plural. Review narrowed the wording. We checked 18 acknowledgment variants, six meaningful replies and a turn with no file changes. A meaningful answer needed to stay intact.

![The protected test warning](../website/assets/tutorials/preflight.webp)

## Check the assignment before calling a model

In Software factory, choose Check assignments. For example, “Add a regression test in tests/test_chat_recap.py” now produces a warning when the file exists. Choose Revise assignment, give the test a new file and make sure the verification command discovers it.

We asked Kaos to implement the filename parser too. That attempt reached its ten-call limit. We kept useful tests, rewrote the parser and asked Kaos for a smaller change to support Windows separators. That patch reached review in five calls. We ran separate checks before accepting it.

The local check blocked all 96 explicit edit requests in a controlled test and allowed 96 controls. These examples use six paths, two separator styles and fixed sentence patterns. Indirect wording can still get through. Factory checks the actual patch independently.

## What we kept under review

The worker had no authority to change release criteria, merge or publish. The new check would have caught our second assignment before spending a model call. It would not have solved the first attempt’s investigation or proved the new code was correct.

Try this on a copy of your project. Give Factory an instruction to edit an existing test, check the assignment, then give the new regression its own file. Inspect the changed paths and the test command before starting the build.

[Watch the assignment check](https://youtu.be/mgcuNJKuRrk?t=50) · [Try it in Kaos](https://www.kaosharness.com/guides/preflight) · [Inspect the controlled inputs](https://github.com/canivel/kaos/blob/main/benchmarks/factory/assignment_checks.py) · [Read the specialist roadmap](https://github.com/canivel/kaos/blob/main/docs/roadmap/factory-modules.md)
