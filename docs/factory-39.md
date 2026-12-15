# Schedule a fix and review the result

This walkthrough uses the development branch. The 3.8 installer does not include the queue.

[Watch the narrated example](../media/queue.mp4) · [Captions](../media/queue.vtt) · [Compare Factory workflows with Devin](devin-comparison.md)

A transfer resumes after a lost acknowledgement. Your client has already stored chunk 3. The server acknowledges chunk 3 again. The counter should stay at 3. You can give a worker the bug description and keep a separate acceptance test that verifies the counter.

## Reproduce the bug

Use a clean, trusted copy of your project. In **Software factory → New build**, open **GitHub issues and Linear**. Sign in with GitHub CLI for GitHub issues. For Linear, configure a read-only personal API key in the environment of the Kaos process and enter the team key, for example `ENG`. Both flows use a checkout with a GitHub origin. Kaos reads up to 50 recent issues. While you're planning, you can refresh the list every minute. Selecting a ticket does not run it.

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

Apply the verified patch locally or separately approve a GitHub draft. Linear-linked builds support local review and apply. Kaos does not publish a GitHub draft for a Linear issue or change its status.

If two applied builds with independent acceptance tests change the same qualified call in different files, look in **Learning**. For example, both files might replace `client.save(` with `client.saveOnce(`. The builds must use the same project, folder, file extension and verification command. Kaos proposes a call check for review. Inspect both builds and enable it only if the rule applies throughout that folder. A successful migration in two places does not prove that every call needs to change.

## Watch for a known regression

Suppose the team adds the label `reproduce-upload` after triage. Prepare one trusted plan for that exact regression, including an independent acceptance command. Keep the plan outside the clean checkout and leave out the issue field.

```sh
kaos factory watch /tmp/upload.json --label reproduce-upload --budget "12 calls" --limit 2 --approve
```

In a second terminal run `kaos factory work` with the same database and configuration. The watcher reads up to five pages of 50 open entries per minute, oldest first. It continues with the next page on the following poll. After it queues a job or reaches the end, the next poll starts at the beginning. See the [GitHub issue list parameters](https://docs.github.com/en/rest/issues/issues#list-repository-issues). It skips PRs, locked issues and assigned issues. The example queues up to two new issue revisions, with a separate 12-call budget for each. Add `--once` for a single poll. Stop the watcher with Ctrl+C. Check the queue separately for plans that already have approval.

Kaos uses your plan for every match. It does not send a report, comment or linked file to a model. If the issue changes, closes or the repository moves, the approved revision cannot start. The final result stays local. Review the ticket and the test output before opening a draft PR.

### See a third importer trigger the check

[Run the JavaScript photo library](../examples/photo-library) · [Watch the narrated walkthrough](../media/repeat.mp4) · [Read the captions](../media/repeat.vtt)

![An edit to drop.cjs fails the learned check and passes after repair](../website/assets/factory/recurrence.webp)

The two source builds used scripted workers and real project tests. After review, a third worker received only a request for a drag-and-drop importer. Kaos detected the old API call, supplied the failing line and checked the next edit.

For Python files, Kaos checks the syntax of each call. It ignores text in comments and string examples. After you accept a change from `client.unsafeSave(photo)` to `client.saveOnce(photo)`, calling `save(photo)` after `from client import unsafeSave as save` also triggers the check. It does not resolve dynamic method names or follow objects across modules.

For JavaScript, TypeScript, Kotlin, Java, Swift, Go, Ruby, Rust, C#, Dart and C++ files, Kaos uses the file extension to identify code, comments and quoted text. It matches the qualified name, including calls split after a dot. It can miss an alias, a computed name or a call with different syntax. It cannot tell whether two objects with the same name have the same type. Existing exact text checks keep their original behavior. Use a client that understands qualified calls on each teammate’s computer before sharing a new check.

[Compare the two matchers on short code examples](../benchmarks/factory/preview.md#call-matching).

## Review a passing patch that ignores an argument

A generated test can agree with a mistaken implementation. For example, a worker might add points from this month’s purchases and forget the customer’s starting balance. In the worker notes, look for a message that the proposed function does not read a required input. Try the same purchases with different starting balances in a separate acceptance test. For a balance of 7 and no purchases, the result should still be 7.

The warning covers small Python stubs with a named function. It does not block intentional omissions or spend another model call. Reading an argument does not prove the calculation is correct.

## Report an incorrect check

A rule that worked in two files can still be wrong elsewhere. Open **Learning**, inspect the recurrence, then choose **Flag false alarm**. The check moves to pending review. A flag records your decision separately from the results of independent tests. The CLI shows the entry and event IDs in `kaos factory evidence`. Use `kaos factory false-alarm ENTRY_ID EVENT_ID --approve` to flag the latest occurrence. Enable the check again after review or reject it. The paired test log stays available when you start a fresh evaluation window.

## Try a local canary and rollback

[Watch the narrated trial](../media/rollout.mp4) · [Captions](../media/rollout.vtt)

On the desktop, open a browser build that you applied. Under **Local preview**, choose **Inspect staging** and **Stage verified files**. Kaos compares the checkout with the applied build, replays the browser tests and lists the static assets. Check that every listed file is safe to serve locally. Choose **Set as baseline** before you apply another change.

Apply and stage a second verified build. Choose **Try with 10%**. Each browser keeps a cookie so that refreshing does not move it between versions. Use **End trial** to cancel the trial, or **Promote to 100%** to make the new bundle the default. Use **Restore previous** to undo a promotion. The preview changes without modifying the checkout or a production deployment.

![A local trial of the photo app after a saved browser check ran](../website/assets/factory/trial.webp)

### Run the same trial from the CLI

Use an applied build that passed a browser scenario. The following steps serve HTML, JavaScript, CSS and SVG files from a browser snapshot on this computer. Review the complete file list for private content. Use only trusted sample projects. The preview omits external services, the test database and API fixtures. Keep a production deployment separate.

1. Run `kaos factory stage RUN_ID --approve`. Kaos compares the applied tree with the verified build and runs the browser scenarios again. Record the bundle ID and target revision.
2. For the first version, run `kaos factory rollout promote --bundle FIRST_ID --revision 0 --approve` in that project. Start the preview with `kaos factory rollout serve --approve`. Visit `http://127.0.0.1:48732` on the same computer.
3. Stage a second applied build. Check `kaos factory rollout status` and use its revision. Run `kaos factory rollout canary --bundle SECOND_ID --revision 1 --percent 10 --approve`. A cookie keeps a browser in one group. Inspect the `X-Kaos-Bundle` response header to see its version.
4. Review the result. Run `kaos factory rollout rollback --bundle SECOND_ID --revision 2 --approve` to stop the canary, or use `promote` to make it stable. To revert a promotion use the new revision with `rollback`. Each change requires the current revision.

## Review from a simulator

[Build the iOS and Android clients](../mobile/README.md) to inspect a single run through the local companion host. Roles separate observers, controllers and reviewers. This development transport is for local testing only.

## Find repeated work

In **Learning**, look for **Repeated work**. A row such as `read → edit → execute` describes the tool order in a set of conversations. Consecutive reads count as one step. If three of five conversations passed their checks, the row shows 60%. A pair of skill IDs means both skills were shown in those conversations.

Kaos looks at the latest 200 completed conversations with learning enabled and a project check or verifier result. It shows patterns seen in at least three conversations. It skips tool sequences with unfamiliar tools, more than 64 calls or more than eight distinct steps after adjacent repetitions are combined. Skill pairs are counted separately. A passing conversation does not prove a specific tool or skill caused the result. Kaos does not replay those commands or add this history to model prompts.

Run `kaos factory patterns --cwd .` to inspect the counts. The report contains tool categories, skill IDs and totals. It excludes arguments, outputs and file contents.
