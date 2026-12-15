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

If two applied builds with independent acceptance tests change the same qualified call in different files, look in **Learning**. For example, both files might replace `client.save(` with `client.saveOnce(`. The builds must use the same project, folder, file extension and verification command. Kaos proposes a literal check for review. Inspect both builds and enable it only if the rule applies throughout that folder. This comparison checks text and can also match comments or strings. It does not prove that every call needs to change.
