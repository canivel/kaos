# Kaos features

[Download](https://www.kaosharness.com/download) · [All tutorials](tutorials/README.md) · [CLI](cli-reference.md) · [MCP](mcp-integration.md)

| Goal | Desktop and automation | Try it |
| --- | --- | --- |
| Work with a coding agent | Use local or hosted models, parallel assignments, Simple or Advanced views, voice, file attachments and editable or forked messages. After an edit, a missing final summary gets a local recap. | [Desktop](app.md) |
| Plan and verify a change | Assign up to four workers, set dependencies, use a fallback, run separate acceptance commands and inspect the combined patch. Check explicit requests to edit existing tests locally before running. | [Check assignments](tutorials/preflight.md) |
| Select specialists | Create file assignments, verify contributions and reuse a successful specialist or freeze it. | [Agent evolution](factory-specialists.md#evaluate-each-change) |
| Review a build together | Confirm the device, inspect one diff, discuss changes and revoke access. | [Factory review preview](factory-remote-review.md) |
| Schedule a reviewed plan | Queue work, track a GitHub label, link a Linear issue, cancel or reassign a worker and recheck a patch. | [Scheduling](factory-39.md) |
| Learn a deterministic check | Review repeated API changes, inspect both builds and see the next matching failure. Accepted checks run locally across model changes in the same scope. | [Photo imports](tutorials/photo-import.md) |
| Evaluate what Kaos learned | See the event, comparison outcome, false alarms, runtime and recurring activity. Suspend, retire or restore a rule. | [Evidence](learning-310.md) |
| Verify UI behavior | Compare a real browser run with the original, save an approved scenario and stage a static site locally. | [Browser workflow](factory-38.md) |
| Share a rule | Review the rule and sync it through a private team. | [Project checks](project-checks.md) |
| Extend the harness | Use the CLI, connect an MCP server or inspect Factory runs and evidence from an editor. | [MCP integration](mcp-integration.md) |

[Check an inconclusive evaluation](factory-levels.md#when-kaos-leaves-a-specialist-unscored) when a runner runs out of resources or repeated controls disagree.

## Kaos 3.14.5

- [Watch a Linear issue](factory-39.md#watch-specific-linear-issues) or a GitHub label from the CLI. Workers use your own reproduction plan. Kaos rechecks the revision before dispatch.
- Search the Desktop build queue for an issue key, pause a job or cancel it. The read-only MCP queue names the tracker and omits the key.

## Kaos 3.14.4

- [Paste a full project brief](factory-patterns.md#run-from-one-prompt) and switch between Simple and Advanced without losing the end of your draft. Kaos reserves 4,000 characters for your goal.
- Before a single worker starts, check test paths named in both the goal and the assignment. Desktop, `kaos factory preflight` and `harness_factory_preflight` show the same conflicts.

## Kaos 3.14.3

- [Conversation actions](app.md) stay visible when a narrow window opens a chat. The panel is available on demand.
- [Independent evaluation](factory-levels.md#when-kaos-leaves-a-specialist-unscored) explains inconclusive results in Desktop, CLI and MCP.
- [Preview planning](factory-results.md) recognizes common saved plan filenames and accepts explicit target selection over MCP.

## Kaos 3.14.2

Kaos looks up the checks that apply to each changed file in the current project. The [scan profiles](../benchmarks/factory/scan-profile.md) include the previous implementation and verify that both return the same results in the same order. Terminal chat closes the model session even if you exit without choosing Finish.

## Kaos 3.14.1

[Review edge cases](factory-cases.md) before building. Inspect suggestions locally, customize criteria, and retain failure context if a specialist needs tools.

## Kaos 3.14.0

[Review specialist evolution](factory-levels.md). Set project limits, inspect individual contributions, give feedback, review or automatically promote eligible call corrections, and restore the baseline. Levels are optional. Evolution starts off.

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

[Create agents from file assignments](factory-specialists.md#reuse-the-agents-on-another-project), verify drafts in isolated copies and reuse a team locally without sharing project prompts or approvals.

[Assign a Data Science team](factory-specialists.md) to a code project. Review file ownership, prerequisites, models and independent acceptance before approving work.

## Planned before 4.0

[Project modules and specialist agents](roadmap/factory-modules.md) include an evolution roadmap for automated comparisons, feedback and reversible levels in 3.14.

## Development previews

- [Team runners](team-runners.md) reserve a shared call budget, require a separate reviewer and protect a specific check revision. The local host can expose aggregate counts in the desktop queue, CLI and MCP.
- [Private messages](messaging-pilot.md) use offline samples for four providers. The host chooses which actions are available. No live bot is enabled.
- [Native iOS and Android review clients](../mobile/README.md) show one Factory build through a local connection. Test device approval, change review and revocation in simulators. Public mobile distribution remains pending.
- [Dictate a review note](../mobile/README.md#dictate-a-review-note) using local recognition. Check the transcript before sending. Permission denial keeps the typed draft.
