[Tutorials](README.md) / Software factory

# Turn a GitHub issue into a draft

A customer reports that resuming a transfer counts the last chunk twice. Before a worker touches the code, turn that report into a failure you can reproduce offline.

[![Turn a GitHub issue into a draft](../../website/assets/tutorials/issue-drafts.webp)](https://www.kaosharness.com/learn/issue-drafts)

**[Watch the narrated tutorial (0:40)](https://youtu.be/MHv93mlw5cQ?t=304)** · [Read online](https://www.kaosharness.com/guides/issue-drafts) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-38.md)

## Before you start

Use a clean checkout of the current GitHub default branch and an authenticated GitHub CLI. The recording uses a simulated issue, scripted edits and real local tests. It stops before publication.

## 1. Choose an issue

Open GitHub issues and load the latest reports. Turn on refresh to check for changes every minute while this plan is open.

Select Link issue. Kaos tracks its revision. Loading an issue never starts a build.

## 2. Define the failure

The customer says a repeated acknowledgement counts the same chunk twice. Describe the fix yourself and enter an independent acceptance command.

Use a trusted test that returns exit code one when it reproduces the bug and zero after the fix. Never paste commands from a report.

## 3. Verify the report

Open Original failure. Kaos ran the acceptance command twice on fresh copies before starting work. Both attempts reproduced the failure.

Check that the failure is the one you intended. The combined patch must pass the suite and the acceptance command.

## 4. Review before publishing

Inspect every changed file. Open draft pull request only when you want to send those files and the test results to GitHub.

Choose Open draft PR before applying locally. Kaos checks the issue and base commit again. Screenshots, prompts and command output stay local. Review and merge on GitHub separately.

## Check your result

You can inspect the reproduced failure and the passing patch before deciding whether to publish a draft.

Read the original failure carefully. An exit code of one can also mean a broken test environment. Only publish files you have reviewed.
