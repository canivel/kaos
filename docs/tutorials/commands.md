[Tutorials](README.md) / Desktop

# Plan, review and publish from chat

A plan, a code review and a publication request carry different permissions. Use chat commands to make each decision explicit.

[![Plan, review and publish from chat](../../website/assets/tutorials/commands.webp)](https://www.kaosharness.com/learn/commands)

**[Watch the narrated tutorial (0:33)](https://youtu.be/PYU2wTi6sEw?t=139)** · [Read online](https://www.kaosharness.com/guides/commands) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/harness.md)

## Before you start

Use a Git checkout with a clean working tree. Publishing requires an authenticated GitHub CLI. The recording shows a local example only.

## 1. Plan before edits

Type a slash to see available commands. Ask for a plan to count unique tickets and inspect the proposed files before starting.

Send the first line on its own. Use the second only when you agree with the plan.

```
/plan Count unique ticket IDs across gates
/go
```

## 2. Inspect the patch

Ask for the diff and check the changed files. Use undo if the last turn touched unrelated code.

If the connection failed after an edit, inspect /diff first. Send /undo separately to restore files to before the last request. This also removes any manual edits made since it started.

```
/diff
```

## 3. Verify and review

Run the project test command, then ask for a read-only review. Address any missing test cases before committing.

```
/verify python3 acceptance_test.py
/review
```

## 4. Decide what to share

Commit the reviewed change locally. Use the pull request command only when you want to publish, then finish the session.

Check the branch and destination first. The pull request command can create a branch and push changes. Skip it for a practice run.

```
/commit Count each festival ticket once
/pr Count each festival ticket once
```

## Check your result

The local commit contains only intended files. For a published change, open the returned pull request and verify its base branch and checks.

Before publishing anything, check the repository, branch and complete diff. A successful test does not tell you which remote will receive a change.
