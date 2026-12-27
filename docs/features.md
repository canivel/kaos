# Kaos features

[Download](https://www.kaosharness.com/download) · [All tutorials](tutorials/README.md) · [CLI](cli-reference.md) · [MCP](mcp-integration.md)

| Goal | Desktop and automation | Try it |
| --- | --- | --- |
| Work with a coding agent | Use local or hosted models, parallel assignments, Simple or Advanced views, voice, file attachments and editable or forked messages. After an edit, a missing final summary gets a local recap. | [Desktop](app.md) |
| Plan and verify a change | Assign up to six workers, set dependencies, use a fallback, run separate acceptance commands and inspect the combined patch. Check explicit requests to edit existing tests locally before running. | [Check assignments](tutorials/preflight.md) |
| Plan a build from a request | Your model chooses one to six workers. Follow their dependencies or edit the plan before starting. | [Try two requests](factory-planning.md) |
| Review a build together | Confirm the device, inspect one diff, discuss changes and revoke access. | [Factory review preview](factory-remote-review.md) |
| Schedule a reviewed plan | Queue work, track a GitHub label, link a Linear issue, cancel or reassign a worker and recheck a patch. | [Scheduling](factory-39.md) |
| Learn a deterministic check | Review repeated API changes, inspect both builds and see the next matching failure. Accepted checks run locally across model changes in the same scope. | [Photo imports](tutorials/photo-import.md) |
| Evaluate what Kaos learned | See the event, comparison outcome, false alarms, runtime and recurring activity. Suspend, retire or restore a rule. | [Evidence](learning-310.md) |
| Verify UI behavior | Compare a real browser run with the original, save an approved scenario and stage a static site locally. | [Browser workflow](factory-38.md) |
| Share a rule | Review the rule and sync it through a private team. | [Project checks](project-checks.md) |
| Extend the harness | Use the CLI, connect an MCP server or inspect Factory runs and evidence from an editor. | [MCP integration](mcp-integration.md) |

[See how Factory chooses workers](factory-planning.md) and [keep reusable checks](factory-cases.md) across builds.

## Kaos 4.1.0

| Goal | Where to start |
| --- | --- |
| Describe work and decide what needs approval | [Project conversations and business review](private-workspace.md) |
| Stop a fixed bug from returning when you change models | [Reuse an existing acceptance assertion](factory-examples.md#reuse-a-project-assertion) |
| Inspect new inputs without trusting a guessed answer | [Review outputs](factory-examples.md#review-outputs-without-guessing-the-answer) |
| Check a rejected transaction or the order of events | [Verify changes in state](factory-examples.md#verify-changes-in-state) |
| Check a release against the deployed app | [GitHub setup and live checks](private-deployments.md) |
| Check isolation across dependent workers | [Test shared state](factory-examples.md#check-isolation-across-dependent-workers) |

## Kaos 4.0.0

- [Verify linked functions](factory-examples.md#check-a-chain-of-functions) using project assertions. Follow state through up to four steps, check shared inputs and keep conflicting predictions separate.
- [Trace a failed check](factory-recovery.md) to the responsible worker. Enable one retry within the original budget. Unresolved examples still require review.
- [Compare completion, time and independent file grades](benchmarks-4.md) on 132 matched projects.

## Kaos 3.14.7

- If the connection drops after a file edit, [inspect the changes](project-checks.md#when-a-connection-drops-after-an-edit) with `/diff`. Use `/undo` before the next request to restore working files to their previous state. Kaos clears the old score and skips automatic reflection on the interrupted edit.
- A test run that skips every test cannot approve a Factory change or earn credit for a learned check. When a new requirement contradicts a saved test, Kaos keeps the change available for review.
- [Team check history](project-checks.md#when-a-team-changes-a-requirement) respects reviewed removals across older branches. Incomplete history holds the decision for review.
- The CLI and MCP expose interrupted sessions. Agent handoff keeps recent requests and leaves generated repair advice in the local history.

## Kaos 3.14.6

Factory now [plans assignments for each request](factory-planning.md). The model can adapt a project pattern. Older specialist builds remain readable. Specialist creation, selection, scoring and promotion controls have been retired.

- [Find the worker responsible for a missing export](factory-recovery.md#when-the-final-test-cannot-import-a-name). Read the reason in Desktop, the CLI summary or MCP. Recovery stays optional.

## Kaos 3.14.5

- [Watch a Linear issue](factory-39.md#watch-specific-linear-issues) or a GitHub label from the CLI. Workers use your own reproduction plan. Kaos rechecks the revision before dispatch.
- Search the Desktop build queue for an issue key, pause a job or cancel it. The read-only MCP queue names the tracker and omits the key.

## Kaos 3.14.4

- [Paste a full project brief](factory-patterns.md#run-from-one-prompt) and switch between Simple and Advanced without losing the end of your draft. Kaos reserves 4,000 characters for your goal.
- Before a single worker starts, check test paths named in both the goal and the assignment. Desktop, `kaos factory preflight` and `harness_factory_preflight` show the same conflicts.

## Kaos 3.14.3

- [Conversation actions](app.md) stay visible when a narrow window opens a chat. The panel is available on demand.
- [Archived evaluation reports from 3.14.3](factory-levels.md#when-kaos-leaves-a-specialist-unscored) explain inconclusive results.
- [Preview planning](factory-results.md) recognizes common saved plan filenames and accepts explicit target selection over MCP.

## Kaos 3.14.2

Kaos looks up the checks that apply to each changed file in the current project. The [scan profiles](../benchmarks/factory/scan-profile.md) include the previous implementation and verify that both return the same results in the same order. Terminal chat closes the model session even if you exit without choosing Finish.

## Kaos 3.14.1

[Review edge cases](factory-cases.md) before building. Inspect suggestions locally and customize criteria.

## Kaos 3.14.0

[Archived specialist controls](factory-levels.md) were available through 3.14.5.

## Kaos 3.13.1

[Retry once](factory-recovery.md) after a failed acceptance test. Keep unrelated work, rebuild dependencies and review the combined result.

## Kaos 3.13.0

[Compose a workflow](factory-modules.md) from your own steps and parts of SaaS, Mobile, Game development, Data Science or AI research. Pin a reviewed version per folder or skip it for one build.

## Kaos 3.12.3

[Check local tools before planning](factory-results.md). Try a subscription change against a local server, edit a forecast input, or open a small native app on a disposable simulator. Advanced lets you choose a different target.

[Play a local browser build](factory-results.md), follow live assignments and review skipped checks. Kaos verifies the saved project before reporting **Applied**.

## Kaos 3.12.1

**Simple** plans and builds from one prompt in a trusted project. **Advanced** gives you control over assignments, checks, budgets and timing.

[Save a Factory pattern](factory-patterns.md) from a generated plan or create one by hand. Match future goals and assignments locally, review the suggestion and approve each build separately.

## Kaos 3.12

[Propose and edit verification in chat](factory-verification.md) and [forecast demand locally](factory-demand.md). Kaos can block serving when evening accuracy drops.

[Historical Data Science teams](factory-specialists.md) have been replaced by editable patterns and model-planned assignments.

## Planned before 4.0

[Project workflows](roadmap/factory-modules.md) cover Data Science, SaaS, mobile, game development and AI research.

## Kaos 4.0 development previews

The following optional previews require separate configuration. Hosted access, live provider validation and mobile store distribution remain on the [roadmap](roadmap/releases-39-41.md#one-40-release).

- [Team runners](team-runners.md) reserve a shared call budget, require a separate reviewer and protect a specific check revision. The local host can expose aggregate counts in the desktop queue, CLI and MCP.
- [Phone chat](phone-chat.md) lets a paired simulator start tasks in the selected project, follow agent activity, answer individual permission requests and stop work. It shares the desktop agent and model budget.
- [Encrypted review](local-relay.md) connects a simulator to one build. Try two temporary workspaces on a separate local relay and revoke access independently.
- [Private messages](messaging-pilot.md#test-a-webhook) support authenticated status and result requests on loopback. Sending a reply requires explicit opt-in. Provider account tests are pending.
- [Native iOS and Android review clients](../mobile/README.md) show one Factory build through a local connection. Test device approval, change review and revocation in simulators. Public mobile distribution remains pending.
- [Dictate a review note](../mobile/README.md#dictate-a-review-note) using local recognition. Check the transcript before sending. Permission denial keeps the typed draft.
