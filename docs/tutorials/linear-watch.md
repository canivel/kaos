[Tutorials](README.md) / Software factory

# Watch a Linear issue and control the queue

A customer reports a duplicate upload after a retry. You already have a test that reproduces the bug. Here is how to check for an active issue, queue your plan once and inspect it before work starts.

[![Watch a Linear issue and control the queue](../../website/assets/tutorials/linear-watch.webp)](https://www.kaosharness.com/learn/linear-watch)

**[Watch the narrated tutorial (0:48)](https://youtu.be/HjKNCakANk8?t=0)** · [Read online](https://www.kaosharness.com/guides/linear-watch) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-39.md)

## Before you start

Use Kaos 3.14.5 or later, a clean checkout with a GitHub origin and the built-in Linear connector. Sign in with an account that can read your test issue. Stop the CLI dispatcher for this profile before the exercise.

## 1. Prepare the plan

A customer says retrying an upload creates a second file. I have a local test for that. The worker gets my plan. It never needs the customer’s report.

Create upload.json with your project folder, goal, model, assignment, verification and a separate acceptance command. Omit the issue field. Use local test data that contains no customer information.

## 2. Approve a single poll

I stopped the runner so I can review the queue first. This command checks one unassigned issue and approves up to twelve model calls.

Run kaos factory watch upload.json --linear APP-17 --budget "12 calls" --once --approve with your own active, unassigned key. A successful match prints the issue key and job ID.

## 3. Check for duplicates

I checked the same revision twice. In the build queue, I can search by issue key. There’s just one job waiting.

Run the same command again without editing the issue. In Software factory, open Build queue in the same Kaos profile. Filter by the key and look for one waiting CLI job.

## 4. Control the schedule

I can pause the job here. Resuming makes it available to the command line runner again. Kaos checks that the issue and checkout still match.

Choose Pause. If the runner is stopped, try Resume and confirm the job returns to waiting. If the issue changes after approval, the runner blocks that revision.

## 5. Leave the queue clean

This was a test, so I’ll cancel it. The customer’s issue stays open in Linear. No worker ran and no files changed.

Choose Cancel schedule and confirm. Check the status and verify there are no runs. For continued polling, use --limit 2 in place of --once. This budgets each new job separately.

## Check your result

The queue should show one cancelled schedule and no worker runs. The issue stays open in Linear. The recording uses a simulated issue and the real Kaos CLI and Desktop.

A running CLI dispatcher can start an approved job immediately. Pause or cancel waiting jobs individually. Stopping a watcher does not undo existing approvals.
