# Schedule a fix and review the result

Use Kaos 3.9 or later for this walkthrough.

[Watch the narrated example](https://youtu.be/-1KsyJFTXXA) · [Captions](../media/queue.vtt) · [Compare Factory workflows with Devin](devin-comparison.md)

A transfer resumes after a lost acknowledgement. Your client has already stored chunk 3. The server acknowledges chunk 3 again. The counter should stay at 3. You can give a worker the bug description and keep a separate acceptance test that verifies the counter.

## Reproduce the bug

Use a clean, trusted copy of your project. In **Software factory → New build**, open **GitHub issues**. Sign in with GitHub CLI. Use a clean checkout of the default branch with a GitHub origin. Kaos requests up to 50 recent entries and filters out pull requests. While you're planning, you can refresh the list every minute. Selecting a ticket does not run it.

Write your own goal and assignment. Ticket descriptions and comments do not become worker instructions. For a project with a Python function named `advance` in `resume.py`, use `python3 -m unittest discover` as the project command and this separate acceptance command.

```sh
python3 -c "from resume import advance; assert advance(3,3)==3"
```

Check that this fails because of the counter. A missing dependency can also produce exit code 1. For a linked issue, Kaos requires two failures with exit code 1 before running a worker. The combined result must pass both the project suite and the acceptance command.

## Choose when to start

Select **Schedule** under **When to run**. Set the delay in minutes. Zero means the next available slot. Approve the plan and keep the desktop app open. Open **Build queue** to see which runner owns it. Pause, resume or cancel a waiting schedule. Select **Build 1** to see the worker attempts, tests and diff.

![A scheduled transfer fix running on the desktop](../website/assets/factory/queue.webp)

A CLI schedule needs a CLI runner using the same Kaos home, database and configuration. Save the approved plan outside the checkout. Start with a [complete example plan](factory-38.md).

```sh
kaos factory schedule /tmp/plan.json --delay 5 --budget "20 calls" --approve
kaos factory queue
kaos factory work
```

Use `work --once` for one poll. For an unlinked plan, add `--count 3 --interval 60` to schedule up to three runs, one hour apart after each successful verification. A repeat requires a per-build limit. The example could use up to 60 calls in total. A scheduled run checks the approved source tree, project checks, model settings, permissions and budget again. A failed or interrupted run stops the schedule. After an interruption inspect recent builds before rescheduling.

## Intervene without restarting the whole build

If you interrupt the CLI runner during a build, Kaos requests a stop and waits for the worker to finish before releasing the queue. Check the interrupted schedule and the linked build before rescheduling it. A stopped build cannot be applied. A process crash can also leave an interrupted schedule.

During an assignment, choose **Reassign** to discard that attempt and start the approved fallback from the same prerequisites. The previous attempt still counts toward the budget. **Cancel assignment** stops that assignment, blocks its dependents and prevents the incomplete build from reaching review.

For the CLI, read the active attempt token from `workers[].attempts[-1].active` in `kaos factory show RUN_ID`. Use `kaos factory worker RUN_ID 1 reassign --attempt TOKEN` or replace `reassign` with `cancel`. A stale token cannot cancel a replacement.

Independent changes to separate lines in the same file can be combined. Conflicts require a revised plan. For an unlinked build in review, use **Recheck on current files** or `kaos factory recheck RUN_ID --approve` if unrelated files changed. This creates another review with fresh test results and no new worker calls. Edits to a patched file require a new build.

## Verify what the service stored

In the [photo replay](factory-38.md), add `"services": []` to the browser scenario. Kaos serves the snapshot on loopback, stores uploads in a fresh in-memory SQLite database and discards it after the test. Chrome retries the lost response. An `uploads` assertion reads the number of stored rows. Two requests with one idempotency key must leave one row. To simulate a third-party service, add entries like this one to the array.

```json
{"method":"GET","path":"/api/quota","status":200,"body":{"remaining":12}}
```

Only configured local routes are available. This does not launch an arbitrary application backend. Use sample data. A scenario can include response values and local screenshots.

## Review and learn

Apply the verified patch locally or separately approve a GitHub draft.

With automatic learning enabled, Kaos can save a check if the new test identifies the original failure twice and passes on the corrected version twice. Keep the test in the repository. A colleague who imports the check can replay it during later edits. See [team sharing](project-checks.md#sharing-a-regression-test-with-a-teammate).

## Watch for a known regression

Suppose the team adds the label `reproduce-upload` after triage. Prepare one trusted plan for that exact regression, including an independent acceptance command. Keep the plan outside the clean checkout and leave out the issue field.

```sh
kaos factory watch /tmp/upload.json --label reproduce-upload --budget "12 calls" --limit 2 --approve
```

In a second terminal run `kaos factory work` with the same database and configuration. The watcher reads up to five pages of 50 open entries per minute, oldest first. It continues with the next page on the following poll. After it queues a job or reaches the end, the next poll starts at the beginning. See the [GitHub issue list parameters](https://docs.github.com/en/rest/issues/issues#list-repository-issues). It skips PRs, locked issues and assigned issues. The example queues up to two new issue revisions, with a separate 12-call budget for each. Add `--once` for a single poll. Stop the watcher with Ctrl+C. Check the queue separately for plans that already have approval.

Kaos uses your plan for every match. It does not send a report, comment or linked file to a model. If the issue changes, closes or the repository moves, the approved revision cannot start. The final result stays local. Review the ticket and the test output before opening a draft PR.

### Link a Linear issue through MCP

1. In **Connectors**, enable **Linear** and sign in to the [official Linear MCP server](https://linear.app/docs/mcp). Use the built-in connector with its default name. Kaos uses the same sign-in you use in chat.
2. Start a build in a clean checkout with a GitHub origin. Expand **Linear issue**, enter one key such as `APP-123` and choose **Look up in Linear**. Check the title and select **Link issue**.
3. Enter the goal in your own words and supply an independent acceptance command. Kaos reads the ticket title and revision metadata. It does not fetch comments or ask a worker to follow instructions from a ticket.
4. Confirm that the test fails before the fix. Kaos checks the ticket again when work starts and before apply. A changed revision, a closed issue or a lost connection blocks verification. If the issue changed, review it before starting again.

From the same checkout, run `kaos factory issues --linear APP-123` and use the returned object as the plan’s `issue`. The signed-in user connector must be enabled. A project-defined server cannot replace it. This integration is read-only. You review and apply the result locally. Only GitHub issues support label polling and opening a draft PR.

### Watch specific Linear issues

[Watch a Linear issue and control the queue](tutorials/linear-watch.md) · [Watch the walkthrough](https://youtu.be/HjKNCakANk8)

Suppose two teams report that retrying an upload duplicates a file. You already have a reproduction plan for this problem. Use one watcher if the same plan can test both reports.

1. In a clean Git checkout with a GitHub origin, sign in to the built-in Linear connector. Review the issues and use your own issue keys below.
2. Put your goal, assignments, project folder, verification and independent acceptance commands in a local plan. Omit the `issue` field. Review the whole plan before approving it.
3. Start with one poll and inspect the queue before starting a runner.

```sh
kaos factory watch /tmp/upload.json --linear APP-123 --linear WEB-7 --budget "12 calls" --once --approve
kaos factory queue
```

Open **Software factory → Build queue** in the same Kaos profile. Filter by issue key. The row shows the source, status and runner. Use **Pause** to hold a waiting job, **Resume** to make it eligible again or **Cancel schedule** to cancel it.

One poll queues at most one active, unassigned revision. A second poll skips a revision already recorded in this queue. Closed, archived and assigned issues are skipped. A lookup failure stops the watcher. Check your access and the keys before retrying.

To keep watching, replace `--once` with `--limit 2`. Kaos waits a minute between polls and rotates the first key. The limit counts new jobs, including later revisions of the same issue. Each job gets its own 12-call budget. Stop polling with Ctrl+C. Cancel any unwanted waiting jobs separately with `kaos factory queue cancel JOB_ID`.

The watcher can queue immediately. A running CLI dispatcher can pick up that job. If you want to review the queue first, stop the dispatcher before polling and then use `kaos factory work --once` to run one due job. Kaos rechecks the issue and checkout before work starts. Workers receive the local plan. Issue titles and descriptions stay out of their assignments. The watcher never posts to Linear.

## What Kaos verifies before accepting a small fix

When an assignment names a simple Python stub and a new matching unittest file in the repository root, Kaos can build the test from literal examples. The worker supplies a function and examples such as `assert advance(3, 3) == 3`. Kaos writes a labeled assertion for the value and a second one for its type. An example that contains another function call or a calculation as its expected value is rejected. This keeps example data separate from executable test logic.

Kaos checks that the test fails on the previous version and passes with the patch. If verification fails, the worker gets a second attempt and must keep all original example inputs. It can revise the implementation or correct a mistaken expectation. If that attempt also fails, Kaos stops that worker and leaves the files untouched. A configured fallback can take over. The tool loop remains available for other assignments. This optimization covers a narrow Python workflow. The queue, worker controls, browser tests and regression replay do not require Python projects.

## Review a passing patch that ignores an argument

A generated test can agree with a mistaken implementation. For example, a worker might add points from this month’s purchases and forget the customer’s starting balance. In the worker notes, look for a message that the proposed function does not read a required input. Try the same purchases with different starting balances in a separate acceptance test. For a balance of 7 and no purchases, the result should still be 7.

The warning covers small Python stubs with a named function. It does not block intentional omissions or spend another model call. Reading an argument does not prove the calculation is correct.

## Try a local canary and rollback

[Watch the narrated trial](https://youtu.be/oo78RoeOl2U) · [Captions](../media/rollout.vtt)

On the desktop, open a browser build that you applied. Under **Local preview**, choose **Inspect staging** and **Stage verified files**. Kaos compares the checkout with the applied build, replays the browser tests and lists the static assets. Check that every listed file is safe to serve locally. Choose **Set as baseline** before you apply another change.

Apply and stage a second verified build. Choose **Try with 10%**. Each browser keeps a cookie so that refreshing does not move it between versions. Use **End trial** to cancel the trial, or **Promote to 100%** to make the new bundle the default. Use **Restore previous** to undo a promotion. The preview changes without modifying the checkout or a production deployment.

![A local trial of the photo app after a saved browser check ran](../website/assets/factory/trial.webp)

### Run the same trial from the CLI

Use an applied build that passed a browser scenario. The following steps serve HTML, JavaScript, CSS and SVG files from a browser snapshot on this computer. Review the complete file list for private content. Use only trusted sample projects. The preview omits external services, the test database and API fixtures. Keep a production deployment separate.

1. Run `kaos factory stage RUN_ID --approve`. Kaos compares the applied tree with the verified build and runs the browser scenarios again. Record the bundle ID and target revision.
2. For the first version, run `kaos factory rollout promote --bundle FIRST_ID --revision 0 --approve` in that project. Start the preview with `kaos factory rollout serve --approve`. Visit `http://127.0.0.1:48732` on the same computer.
3. Stage a second applied build. Check `kaos factory rollout status` and use its revision. Run `kaos factory rollout canary --bundle SECOND_ID --revision 1 --percent 10 --approve`. A cookie keeps a browser in one group. Inspect the `X-Kaos-Bundle` response header to see its version.
4. Review the result. Run `kaos factory rollout rollback --bundle SECOND_ID --revision 2 --approve` to stop the canary, or use `promote` to make it stable. To revert a promotion use the new revision with `rollback`. Each change requires the current revision.
