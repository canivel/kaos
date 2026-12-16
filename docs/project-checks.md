[Documentation](README.md)　/　[Desktop](app.md)　/　**Project checks**

# Turn corrections into repeatable checks

[Illustrated tutorial](tutorials/behavior.md) · [Watch with captions](https://www.kaosharness.com/learn/behavior) · [All tutorials](tutorials/README.md)

[![Two checks learned with GPT run after local Qwen edits Arena](images/arena.jpg)](https://www.kaosharness.com/#how)

**[Run the scoreboard example →](../examples/arena/README.md)**　·　[Watch the desktop session](https://www.kaosharness.com/#how)　·　[Compare test coverage](../benchmarks/regression_checks/README.md)

## How Kaos selects checks when you change models

The project determines which checks are available. The current model can be remote or local. You can open a new conversation without naming the checks again.

For example, a developer corrects duplicate scoring with GPT. In a later chat a local model imports a batch scorer that counts every play. After the edit, Kaos looks up active regression checks for that project, compares their saved test fingerprints and command, then runs the project suite. A changed test or command needs review. The model sees the failure if Kaos requests a repair.

Written memory works separately. Kaos can choose relevant notes for a prompt. The checks below run against the edit itself and do not require a model to judge the result.

| What you correct | How Kaos checks it | Where it applies |
| --- | --- | --- |
| A function returns the wrong people | [Regression test](#behavior-tests) using your existing test command | The project suite, including code, data and configuration in any language the runner supports |
| A required flag or number | [Settings](#settings) in JSON, TOML or YAML | The corrected field in that file |
| A deprecated endpoint appears in a file | [Exact text](#exact-text) | Matching extensions in the original directory and its subdirectories |
| A Python call is missing a keyword | [Syntax check](#python-syntax) | Changed Python files in that directory and its subdirectories |

[Watch the earlier release notes example](https://youtu.be/Ybt6CL5sMM4?t=0) or [run its three behavior tests](../examples/changelog/README.md).

### Windows regression checks

Open a project with automatic sandbox selection. Use a test runner installed where an AppContainer can read it, such as Program Files. A user-only install under your profile may be inaccessible. The Windows test job uses system-accessible Node and Python executables. Kaos sets Node’s preserve-symlinks options inside the copy because the runner cannot inspect the drive root. Check projects that depend on symlink resolution separately.

On Windows CI, the default `node --test` runner timed out in the AppContainer on two small projects. If this happens, configure a single-process test command for the project before making a correction. For example, use `node suite.cjs` with a file that loads all your CommonJS tests. The [Windows replay test](../tests/test_regression_checks.py) shows a runner for top-level `.test.js` files. Keep the same command for later sessions.

Each invocation gets its own snapshot, temporary profile and process tree. A refused launch, missing runner or timeout cannot count as a successful validation. Kaos never retries that check outside the container. This applies to automatic test validation and replay. Ordinary shell commands and manual test runs still use your normal Windows account.

## How Kaos evaluates checks

When a single check triggers a repair, Kaos can compare the actual edit immediately before the repair with the result. It uses the same approved project test command on both versions. Each version runs twice in fresh, offline copies. For a learned regression test, Kaos excludes the entire file containing that test from the four copies so the check cannot validate itself. The original file stays in the repository.

| Before repair | After repair | Decision |
| --- | --- | --- |
| Assertion fails | Pass | Count one improvement. |
| Pass | Pass | Record a neutral result and end any streak of regressions. |
| Pass | Assertion fails | Flag the turn for review and count one regression. Inspect or undo the edit. Kaos leaves it in the workspace. |
| Fail | Fail | Skip the comparison. |

A test runner can exit successfully when every test was skipped. Kaos treats recognized all-skipped summaries from pytest, unittest, Node and Jest as inconclusive. Kaos leaves these runs out of new regression proofs and credit comparisons. If a saved test suite runs no tests, check test discovery and skip conditions. Kaos reports that it could not verify the change and sends no repair request for that result. A successful isolated replay can still verify an older branch with no local tests if the files and command are unchanged and the live runner exits successfully.

An empty run also stops a proposed correction before Kaos writes the files. A team run marks the combined change incomplete and leaves the applied files available for review. Check discovery before rerunning verification. With learning off, the same verification rule applies. In JSON output, an unverified result has `outcome: "fail"` and `outcome_source: "empty_suite"`. Kaos excludes these results from lesson use counts, skill scores and pass rates.

When one test runs and another is skipped, the passing test can still count. A partial result cannot establish which specific assertions ran. A custom command without a recognizable summary still relies on its exit status.

Kaos records at most one result per check per conversation. It skips ambiguous triggers, recognized test or runner changes, missing permissions, unavailable isolation, timeouts, inconsistent runs and unrecognized failures. A skipped comparison has no effect on the decision. The comparison measures the repair, so a poor repair can count against a useful rule.

The comparison needs a known project test command and uses one slot in the rolling 24-hour replay budget shared with lesson evaluations. It makes no additional model calls. Set `harness.auto.credit_per_day` to `0` to turn off automatic comparisons while keeping checks active.

**Automatic** learning retires the local check after three consecutive measured regressions in separate conversations. **Ask me first** shows **Keep** and **Retire** in Learning. **Off** skips checks and evaluation. **Keep** or **Restore** starts a fresh evaluation period. Earlier results stay in the operation history. Run `kaos lessons show <id>` to inspect them.

Retirement stops Kaos from selecting this check locally. It leaves teammates’ decisions alone. Test runners can still discover a retired check’s test file. Change the test through normal code review if the expected behavior has changed.

## Extend a factory check

Suppose a gateway starts returning HTTP 425 and your client needs to retry it. You already have a proven test for the other retry codes. Assign “Fix retryable.py. The new gateway can retry HTTP 425. Preserve the existing behavior for other codes.”

A focused factory repair can infer a new test path when a recognized sibling such as `test_retryable.py` is an unchanged active regression for the project command. In this example Kaos proposes `test_retryable_regression.py`. Existing files and ambiguous instructions can prevent this shortcut. Broader tasks still use the regular agent tools.

A coverage revision requires evidence from a local proof for the same implementation and command. Kaos replays the original failure twice and the original correction twice. The current suite without the new test must pass twice. The new labeled assertion must fail twice before the fix and pass twice afterward. This verifies an additional example. It cannot establish that the underlying requirement is correct.

Inspect the proposed link in the factory review. Applying follows your learning setting. Each check keeps its own evidence, status and retirement history. If the original proof is unavailable, a valid independent test can qualify on its own. If the new requirement contradicts an existing check, review that requirement and update the test deliberately before proceeding.

## Sharing a regression test with a teammate

In the [whiteboard example](../examples/team-board/README.md#replay-automatic-sync), Mia corrects Undo. Leo asks for a different history adapter. Kaos imports Mia’s check and detects the regression without adding her conversation to Leo’s prompt.

### Set up automatic sync

1. Open the same project on both machines. In **Team**, create or join a private team and link the project. For a team that reviews memory in the code repository, run `kaos team init` there and merge `.kaos/team/`.
2. Choose **Automatic** learning and automatic team sharing. At the end of the conversation Kaos shares newly active checks from that conversation. Earlier private checks stay local until you share them in **Team**.
3. Commit generated tests with the fix. A private team space pushes check definitions separately. For a repository team, include the new files in `.kaos/team/memory/` in the pull request too. Review the rules and any literal values before merging.
4. Pull the project changes. Start a new Kaos conversation. Kaos refreshes a linked private team space and imports matching default-branch files. If offline, it uses the cached copy. **Team** lists shared checks. **Learning** shows who shared a check, whether it is enabled and which later edits triggered it.

Kaos selects active checks after edits. Exact text, settings and Python syntax checks use the original file or directory scope. Regression checks run with the recipient’s configured test command, permissions and sandbox. The test file and command must match the saved hashes. A missing test, different line endings or a different command can prevent replay. Inspect the warning and check your local setup. A successful repair requires the same check to pass.

### When a team changes a requirement

**Developer preview.** Suppose a map viewer used to require a maximum zoom of 14. The team now supports zoom 18. A separate check still requires a cache lifetime of 120 seconds.

1. Run `kaos team status` and find the old zoom check. Use **Forget** in Team or `kaos team forget <id> --reason "Zoom 18 is now supported"`. Leave the cache check active.
2. For a repository team, commit the removal file and merge it through review. A private team space publishes its own changes. If the rule came from a test file, update the test with the code. Forgetting the definition leaves that file intact.
3. On the other machine, run `kaos team status` or `/sync`. Once the reviewed removal is available locally, Kaos stops applying the old zoom check even on a branch that predates the removal. The cache check still runs. A teammate can keep working on that branch.
4. To require exactly 18, share a new check. For a repository team, bring the reviewed definition into the checkout before expecting it to run. In **Ask me first**, approve the new check in Learning.

If two people independently share the same rule, Kaos runs one check. Withdrawing one copy preserves the local approval, measured outcomes and history for the remaining copy. To retire it across the team, remove all reviewed copies. A rule with a different value, project folder or test fingerprint is a separate decision.

The Team view labels proposed removals **Removal pending review**. A proposed removal on an unmerged branch cannot disable another developer’s check. Offline, Kaos can only use the last reviewed data available locally.

### When Git cannot read the full review

A partial clone can have the original rule on disk while the file that withdrew it is missing. Kaos keeps the last local decision and shows **Team review data is incomplete**. New checks wait. An existing check can still run until Kaos reads the complete review.

1. Reconnect and fetch the missing team files from the default branch. If a sync timed out, retry it. For a partial clone, make sure the actual file contents are available locally.
2. Run `kaos team status` or `/sync`. The next complete sync applies the reviewed changes without switching branches.
3. Inspect `review_incomplete` in the JSON status or the read-only `harness_team` MCP response. When it is true, the listed files alone cannot tell you which rules are active. The per-check `removal_pending` field separately identifies a proposed removal.

Reading the cached review does not fetch missing Git objects. The CLI sync commands can contact your configured remote. The MCP tool reads the local checkout and cached Git data only.

### What gets shared

A check definition includes the author, project-relative paths and rule data. Exact text checks can include the text you removed and its replacement. A regression definition includes a label and fingerprints of the test and command. Git carries the actual test with the code. The definition excludes the executable command, chat transcript and local permission choices. The secret filter catches common credential formats and can miss sensitive values. Use manual sharing for sensitive projects.

**Ask me first** leaves incoming checks pending. **Off** skips importing and running new checks. Disabling a check in **Learning** affects your copy and survives later syncs. **Forget** in **Team** removes it for teammates after the removal syncs. Removing a check leaves the test file in your repository.

[Watch the original manual workflow](https://www.kaosharness.com/#team) · [Read Mia’s test](../examples/team-board/board.test.js) · [Team settings](harness.md#your-team-shared-memory-no-collisions)

## What to say

> Fix the weekly digest. It still sends to people who unsubscribed. Keep active subscribers in order.

Give the agent an observable result to check. In this example the test should include someone who opted out and two people who still want the email. Checking that the code calls a filter would miss a filter that keeps everybody.

## Small bug fixes

Start a native session with learning enabled and a project test command configured. Name the file, describe the behavior and give a concrete example.

> Fix billing.py so the total rounds once after subtracting the discount. A 50% discount on 101 cents should leave 50 cents with ties rounded to even.

If the file is small and has a matching test such as `test_billing.py`, Kaos can propose a patch and a new regression test together. For supported Python and JavaScript functions, Kaos can ask the same model in a separate context to calculate expected outputs. Both answers can share a mistake. Include your own boundary examples and review the assertions.

Kaos checks the proposed changes in temporary copies using the project runner. A verified regression check must repeatedly fail on the original and pass on the fix. The saved check can run in a later session without another model call. Temporary copies keep draft edits out of your working tree. Running tests still executes project code with the runner’s permissions.

For tasks that require exploration or lack a matching test, Kaos can use the normal tool loop. [See which fixes left a useful test](../benchmarks/matched/paired-results/README.md).

## Behavior tests

1. **Set the runner.** Kaos needs the project’s test command before the edit. Check **Changes** or use `/verify` with the command. Examples include `npm test`, `make test` and `python3 -m unittest discover`. Your test tools must be installed.
2. **Describe the bug.** For recognized English corrections such as “fix” or “should,” Kaos asks the agent to create a focused test in a new file if the task permits. The request includes a short assertion label such as `KAOS_EXPECT:active_subscribers_in_order`. The runner must print it on failure. Requests that restrict edits can prevent generation.
3. **Check the evidence.** Kaos copies the new test into a fresh snapshot of the original project. The labeled assertion must fail there twice. In two separate copies of the corrected project the suite must pass without the failure label. An unrelated failure or timeout does not qualify.
4. **Review the file.** The test is an ordinary project file. You can commit it and run it in CI. Kaos records the path, label, test and command fingerprints and proof in local memory. It never reads a runnable command from the learned rule.
5. **Check later work.** When the agent edits files, Kaos can rerun the suite in a clean copy. A matching failure can trigger one repair and another run. A changed test or command requires review. Disable the old check before intentionally replacing the test.

### What the next task sees

Suppose an edit counts voided refunds in a total. A saved test fails and Kaos asks the native agent to fix the calculation. The agent can see that diagnostic throughout the repair. Ask about the project structure next and Kaos leaves the repair instruction out of the request. Resuming the chat works the same way.

Kaos keeps the test, the check result and the conversation, including tool output. It records a short marker where it requested the repair. The model can still see your own messages and earlier answers, even when they quote an error. This applies to new native turns. It does not rewrite existing history or control how external agents store conversations.

When a connected agent cannot reopen its session, Kaos sends a short conversation summary through the Agent Client Protocol (ACP). It keeps the most recent turns that fit. For new turns, Kaos records where the agent’s reply ends. It keeps generated check diagnostics and suggested next steps in your transcript and omits them from this summary. A failed check retains a short `check_failed` marker. Older messages without that boundary retain their original wording.

### When an edit gets stuck

For an eligible correction, Kaos asks the agent to write and run the test before implementing the fix. For a numeric limit, it asks for examples below, at and above the limit. For example, if a booking ends at minute 10, a second booking starting at minute 19 leaves a nine-minute gap. A start at minute 20 leaves a ten-minute gap.

A failing import can mean that a new test targets the wrong function. Kaos asks the agent to use the import and call signature from the original tests. If the same labeled assertion fails twice, it asks the agent to check the arithmetic in its own example. It keeps the original tests out of scope unless you explicitly request a change. After these warnings, a successful run of the configured test command prompts the agent to finish if the request is complete. This reminder does not decide the outcome or the grade. Before accepting a completed edit after either warning, Kaos requests an isolated run of the configured verifier. If the verifier fails, the turn reports a failed check even when the agent says it finished.

If the native agent repeats an identical sequence of tool calls and results four times, Kaos can run the project tests in an isolated copy. A failure allows one repair attempt. The model receives the original instructions and a short diagnostic without the repeated tool exchanges. The original tool exchanges remain in the session. The retry instruction expires when that attempt ends. The repair can use at most ten remaining model calls and still has to respect the permissions and spending limit.

Kaos verifies that the repair changed only previously edited implementation files and reruns the tests in a clean copy. If it cannot verify the repair, it reports the failure. A passing project test alone cannot establish that every input works.

### When a connection drops after an edit

Run `/diff` to inspect the files. Finish the change, run a verification command or use `/undo` before sending another request. See [how Undo affects manual edits](app.md#a-conversation).

An earlier pass no longer describes the changed files. `kaos sessions` marks the edit as `interrupted`. Kaos skips automatic verification and reflection on this unfinished work. An explicit test result still counts.

### When the branch predates the test

You fix a retry bug on main. A week later you refactor an older branch. Its tests check the first retry, so a 64-second delay passes even though the limit is 60 seconds.

Kaos can recover the missing test from the corrected snapshot in this workspace. It checks the active rule, the original proof, and the exact test and command fingerprints. It runs the test in a temporary copy with networking disabled. The older branch keeps its original files. Commit the test separately if you want CI or another developer to run it.

If the assertion fails, the repair model can receive the failure label, a numeric comparison and a short excerpt from the verified test. Kaos skips excerpts when its credential filter detects a possible secret. Keep test data synthetic. A repair can include up to three excerpts of 900 characters each. The initial task gets none of them.

One saved file can contain multiple assertions. For example, the original fiscal year bug failed on March 31. A later branch passed March 31 but failed on April 1. When a different assertion fails, chat and Factory’s combined verification can identify it even if several saved tests are missing. Each reported label must appear exactly once across the recovered tests and all must belong to one file. With permission, Kaos runs up to two additional local checks. Removing only that file must make the suite pass. Restoring it must reproduce the same failure labels. All other recovered files stay in place. Kaos sends one diagnostic for the first failing assertion in source order. Unknown, repeated or inconsistent labels require review. The saved rule stays unchanged. [Inspect the fiscal year example](../benchmarks/branch_retention/README.md).

Kaos cannot recover a test from a team definition alone. If the local snapshot is gone, the agent deletes the test during this edit, or a different file occupies its path, review the check. A missing file alone cannot tell Kaos whether someone intentionally removed a test in an earlier commit. Disable or retire obsolete checks in **Learning**.

![The generated test rejects a filter that includes unsubscribed contacts](images/digest-failed.png)

**Requirements.** Automatic validation requires offline execution in a clean copy. Kaos uses sandbox-exec on macOS, bubblewrap on Linux or a fresh Windows AppContainer with no network capabilities. Dependencies and configuration must be available in the snapshot or on the command path. The copy excludes ignored files such as `node_modules` and `.venv`. Runs use a temporary home and a limited environment, with 30 seconds per invocation. The test file must be new, at most 128,000 bytes and part of a change of at most 100 files. Assertion labels after `KAOS_EXPECT:` can contain 3 to 127 lowercase ASCII letters, digits, underscores or hyphens and must start with a letter. Kaos validates one new test file and the first assertion label that fails on both original runs and stays silent on both corrected runs. Slow or network-dependent suites may need a focused local command.

**Cost and control.** Writing the test uses your model. In automatic learning and permission modes, Kaos can make one follow-up request for a missing test after a small correction to existing files. It skips this when an active regression test already exists, the budget is exhausted or the request restricts the work. Running a learned check uses local tools. An agent repair uses your model. The test covers the inputs it exercises, and future runs rely on your runner continuing to discover it.

**Review and disable.** Review mode delays automatic enforcement until you select **Enable**. Disabling a check stops Kaos from enforcing that entry. The generated file remains in your project, so the ordinary suite can still run it. Learning off prevents new check requests and automatic enforcement in new conversations.

[Implementation](../kaos/harness/regression.py)　·　[JavaScript example](../examples/digest/README.md)　·　[SQL and JSON trials](../benchmarks/regression_checks/results.json)

## Settings

> Fix options.json. The weekly report must have seven days of history and exclude drafts. Keep its current title.

In the packaged desktop app, we started with this file.

```json
{"days": 30, "drafts": true, "title": "Weekly"}
```

The agent changed `days` to 7 and `drafts` to false. Kaos saved two checks. The title stayed untouched.

[![Kaos Desktop 3.2 learns independent checks for days and drafts in options.json](images/settings.png)](https://www.kaosharness.com/#settings)

To reproduce a regression, change `drafts` back to true in the same conversation and select **Check session changes**. Only the drafts check should fail.

Kaos compares the value and type of each field. The file can change formatting or key order. The check fails if a required field disappears, changes value or changes type. The number zero cannot stand in for a boolean false.

Kaos looks for the key name in a sentence with “must,” “always,” “never” or “required.” It takes the expected value from the corrected file, so review the values in Learning. It does not translate “seven” into 7. The same feature works for numeric and boolean fields in YAML and TOML. It follows mapping keys up to eight levels deep, considers up to 4,096 keys and saves up to eight checks per file. It skips strings, arrays and newly added keys. Checks use the file path and the full field path. They run without a model, test command or sandbox.

[See the JSON regression and the replay](../benchmarks/regression_checks/README.md#follow-up-on-the-json-miss)

## Exact text

In the [two-app example](../examples/two-apps/README.md), we grouped a reading list and an invoice tracker under one Kaos project. Removing two Google Fonts domains in the first app taught Kaos two checks. The second app inherited those checks because both folders shared the project and the new file matched `**/*.html`. A separate project did not inherit them. The browser network test in the video was an independent verification.

Use backticks around each exact phrase. The following are separate messages.

```text
Use `/v2/users` instead of `/v1/users` in the API guide.
Replace `FROM customers_v1` with `FROM customers_v2` in the report.
Never include `debug: true` in deployment files.
```

Kaos learns only if the original file contained the prohibited text and the edit removed it. For a replacement the new text must also occur more often after the edit. On later edits it looks for the old spelling, including in comments and examples. Matching is case sensitive. Use public strings, since the phrases are kept in local project memory and a failed check can send them to the agent.

The scope follows the corrected file’s directory and extension. Extensionless files match other extensionless files. Files must be UTF-8 text up to 512,000 bytes. A check scans the entire changed file. No command, sandbox or model is required for the scan.

## What happens when an AI gateway retries a private prompt?

Our sample gateway tried a local model first. When it timed out, the gateway sent every prompt to a cloud provider. We asked the agent to allow cloud fallback only for public prompts.

Kaos validated a test that checks both the returned timeout and which prompts reached a mock cloud provider. When a later edit added a second local attempt, it also brought back the unwanted cloud call. Kaos ran the active check automatically, sent the failure to the agent and verified the repair.

[![Kaos catches the private timeout regression in the new retry adapter](images/gateway-failure.jpg)](https://www.kaosharness.com/#lean)

[Compare private and public prompts](https://www.kaosharness.com/#lean) · [Run all four versions](../examples/gateway/README.md) · [Read the test](../examples/gateway/route.test.js)

## Python syntax

Name the API and the change you want. Use a file where the old behavior already exists. Kaos needs evidence from both versions.

| Correction | Evidence needed from the edit | What fails later |
| --- | --- | --- |
| “Never import sqlite3 in web handlers.” | The agent removes the import. | A direct import, including `import sqlite3 as db` or `from sqlite3 import connect` |
| “Don’t call datetime.utcnow.” | The original call disappears. | A matching call |
| “Use accounts.active_names instead of db.execute.” | The old call disappears and the corrected file calls the named alternative. | A call to `db.execute`. The diagnostic includes the preferred function. |
| “Always pass timeout to requests.get.” | The call remains and includes an explicit `timeout=` argument. | A matching call without that keyword |

Kaos recognizes a small set of explicit English phrases. It does not infer arbitrary business logic. For example, a timeout check requires the keyword but cannot tell whether the duration is sensible. A replacement check can reject the old call without proving that the new one returned the right rows.

## Inspect a check

Open **Learning → Project checks**. Each card shows where Kaos saw the correction, the directory it covers, the original failure and the passing edit.

![The active timeout regression test in the Learning panel](images/gateway-learning.png)

| Mode | When a check starts running |
| --- | --- |
| Automatic | As soon as Kaos verifies the correction against both versions |
| Review | After you choose **Enable** on a pending check |
| Off | New conversations skip learning and enforcement |

Choose **Disable** to stop using an active check. A rejected check stays disabled until you enable it again. **Check session changes** scans edited files and can run the project’s test command for active regression tests. It does not call the model or attempt a repair.

A Python syntax rule covers Python files under the corrected file’s directory, including subdirectories. If you correct a file at the project root, the check covers that project tree. Kaos scans the entire touched file, so it can also find an older issue in a different part of that file.

## Python syntax limits and cost

- Checks use static Python syntax. Dynamic imports, runtime dispatch, shadowed names and aliases can produce misses or false positives. Files over 512,000 bytes and unreadable or invalid Python sources cannot be checked. Kaos reports an error for affected files under an active rule.
- The syntax check is local to Kaos. It does not add a test file to your repository, install a Git hook or enforce policy in CI. Keep your regression tests.
- The automatic repair can use your subscription. A passing check only confirms that the forbidden pattern is gone. In the [four-task development comparison](../benchmarks/project_checks/README.md), one repair changed the call but still returned the wrong people.
- A conversation that learns a check or triggers a matching violation skips the usual end-of-session reflection. Other conversations can still add written lessons and facts. The project check itself stays out of the memory preface.

[Run the gateway example →](../examples/gateway/README.md)　·　[Learning reference](harness.md#learning-you-can-see)　·　[Results and limitations](../benchmarks/project_checks/README.md)

## Resolve conflicting checks

[Watch the review](https://www.kaosharness.com/learn/rule-review) · [Browser scenarios](factory-38.md)

If one check requires retaining original photos and another requires deleting them, applying both to the same setting would make every edit fail. Kaos holds the new check for review. Open **Learning** and compare the file, key and values. Reject the proposal or disable the earlier check first, then enable the replacement.

In native chat, suppose you ask Kaos to replace `/v1/` with `/v2/`. Later you explicitly ask to switch back. If the edit demonstrates the reverse change and the active check fails on that file, Kaos keeps the edit, pauses automatic repair for the turn and reports `check_failed`. Other failures stay visible. An unrelated proposal or a request without a matching edit does not pause a repair.

An older branch might lack a test that Kaos learned locally. For example, a report used to show only visible rows. The new requirement includes all rows. In chat, a new test fails twice on the previous version and passes twice after your change. Kaos runs the missing test in an isolated copy. If that test fails, Kaos keeps the new code, leaves the earlier check active and holds the new test for review. This can happen even when the two test files have different names. A separate regression could also explain the failure, so inspect both results before choosing.

Suppose you update the README before deciding which behavior to keep. If the same saved assertion fails again and the proposed test is still present and unchanged, Kaos pauses automatic repair again. The README task cannot silently switch the report back. A different test, an absent proposal file or a rejected proposal removes that protection.

Only the original project snapshot and matching test command qualify for an unscored review. A failure after another edit counts toward the results even when automatic repair is paused. A request alone cannot establish that an older regression test is obsolete.

Select **Compare checks** in chat to open **Learning**. To keep the old requirement, reject the proposal or leave the alternative disabled and correct the edit. To change the requirement, disable the conflicting check and enable the replacement. A previously disabled check stays disabled until you restore it. Select **Check session changes** and rerun your project tests before accepting the result.

Suppose the file now contains exactly what it contained when the conversation began. The session diff can be empty while the active check still fails. Kaos rechecks files that triggered checks in this session, including after you reopen it. The review record contains paths and check IDs. It adds no text to the model prompt.

When a decision is the only reason verification failed, `kaos sessions` shows **review**. Kaos excludes that result from lesson scores, skill scores and the rolling pass rate. An independent test failure or another violation still counts as a failure. After a clean recheck, a later regression counts normally.

Use `kaos factory evidence --cwd .` or `harness_factory_evidence` to inspect the decision. A pending check with an active conflict has `review_required: true`. The `conflicts` field lists active check IDs for pending and disabled alternatives. Neither command changes the active checks.

Kaos compares typed settings, competing literal or call replacements in overlapping directory scopes, and regression tests with different content or commands at the same path. It normalizes equivalent JSON rule definitions. It cannot infer arbitrary logical contradictions in code. Equivalent rejected entries stay rejected. The timeline separates reported team evidence from local evaluations.

Use **Copy to project** for an active source or settings rule. The destination gets a pending copy with its original relative scope. Confirm that the paths and conventions match before enabling it. Code, browser inputs, evidence and regression tests stay in the original project. To share a regression with teammates, commit its test and the team record together.

~~~sh
kaos factory evidence --cwd /first/project
kaos factory reuse ENTRY_ID --source /first/project --cwd /second/project
~~~

Project search recognizes a limited vocabulary of related terms such as login and authentication. The memory store tries a literal full-text query first. Explicit operators, phrases and prefix queries keep their usual meaning. Check definitions stay out of prompt recall.
