# Kaos 3.9 through 4.0

These are the release targets and the evidence required for each. Kaos 3.9 covers local Factory work and GitHub intake. [Link one Linear issue](../factory-39.md#link-a-linear-issue-through-mcp) through the existing MCP sign-in. The CLI can [watch selected Linear keys](../factory-39.md#watch-specific-linear-issues) with a separately approved plan and a per-job budget. Each release needs a tested installer, a verified update from the previous release, a matching Python package, working help and MCP responses, and published documentation and video links for its supported features.

The [harness and Software Factory priorities](harness-factory-priorities.md) explain which improvements to test first and how to measure them.

**Current priorities** include [durable checks and cross-model evaluation](durable-checks.md), [model-directed planning](../factory-planning.md), verification, recovery and team operations. The specialist experiment ended with 3.14.5.

| Target | Scope | Required before release |
| --- | --- | --- |
| 3.9 · Software Factory | [Compare workflows](../devin-comparison.md), [schedule a build](../factory-39.md), reproduce a labeled issue, combine independent edits and [test a local rollout](../factory-39.md#try-a-local-canary-and-rollback) | Run live tracker and staging trials in authorized test projects. Measure complete feature delivery, time, usage and repeated defects with fresh tasks. Confirm no changes or publications occur after cancellation. |
| 3.10 · Learning | Suggest rules from repeated fixes, evaluate false alarms and show recurring work | Test migration, retirement and restoration on independent projects and multiple models. |
| 3.11 · Remote review | Pair with one run, inspect evidence, hand over control and revoke access | Loopback pairing, forwarding and recovery tested. Physical-device trials remain open for this opt-in preview. |
| 3.12 · Project modules | [Reusable patterns](../factory-patterns.md) and [Data Science](factory-modules.md#data-science-from-research-to-operation) | Check the baseline, data leakage, serving and rollback. |
| 3.13 · Project patterns | [SaaS, mobile, Three.js games and AI research](factory-modules.md#four-more-modules) | Verify each workflow and compare it with General Factory on unseen tasks. |
| 3.14 · Adaptive planning | [Model-selected workers](../factory-planning.md), case suggestions and scoped retries | Compare with fixed assignments on matched tasks. Test old builds, manual overrides and independent checks. |
| 4.0 · Team runners | [Shared approvals, budgets, check versions and audit records](../team-runners.md) | Complete 3.14 first. Verify isolation, deletion, export, recovery and managed sync across organizations and runner machines. |
| 4.0 · Messaging | [Use Kaos from Slack, WhatsApp, Discord and Telegram](#remote-access-from-messaging-apps) | After the managed relay, before mobile validation. Verify each channel independently, including delivery retries and revocation. |
| 4.0 · Mobile | [Native iOS and Android review trials](../../mobile/README.md) | Validate secure reconnect, notifications, voice, accessibility and signed upgrades on physical devices. |

## One 4.0 release

Kaos 4.0.0 ships [Factory verification](../factory-examples.md) on desktop and Python. The team, messaging and mobile work below remains opt-in preview functionality. Production service rollout and app store builds require separate validation.

The [local 4.0 trial](../local-relay.md) connects both native clients to a temporary relay. The [messaging listener](../messaging-pilot.md#test-a-webhook) accepts status requests on loopback. Production hosting, live provider coverage and physical device validation remain open.

The team queue, paid remote access, four messaging integrations and both native clients share a release target. The order below describes testing. These features remain development previews until they work together.

1. Verify the [team queue](../team-runners.md) with separate organizations, shared checks and a bounded budget. Disconnect a runner, rotate a check and prove the old approval cannot spend again.
2. Verify the paid relay, access expiry, recovery, account deletion and export. Measure the cost per active project before setting a price.
3. Exercise the same project through [Slack, WhatsApp, Discord and Telegram](../messaging-pilot.md). Confirm retries never create duplicate jobs or approvals.
4. Continue the same session on [iOS and Android](../../mobile/README.md). Confirm the user can revoke access and recover a pending decision after reconnecting. Require signed upgrades and independent review before public availability.

### What we verified locally

| Test | Observed result | Still needed |
| --- | --- | --- |
| Team queue at 390, 720 and 1300 pixels | Project budget, pending checks and private message decisions stayed visible. | Separate runner machines, tenant isolation and hosted recovery. |
| Four simulated providers | A pending request required local confirmation. An expired or revoked decision could not act, and an older decision could not target a newer build. | Live enrollment, delivery receipts and rate limits for each provider. |
| iOS Simulator and Android Emulator | Each client reviewed a disposable build. We revoked access while the app was in the background. Each made zero requests while inactive and checked once on return. | Signed upgrades on phones, accessibility, dictation, notifications and reconnection over the managed relay. |

Reproduce the [mobile checks](../../mobile/README.md#reproduce-the-simulator-trial) and [message checks](../messaging-pilot.md#find-a-request-awaiting-a-decision) with a disposable project. Keep hosted access disabled until independent review and device testing are complete.

## Paid cloud and mobile remote control

For 4.0, plan an opt-in outbound relay for paid customers. Work stays on the original computer. Keep command data, prompts, code and credentials out of relay logs. Test device binding, expiry, encryption, tenant isolation, lost devices, cost limits and revocation. Require an independent security review before launch.

[Reproduce the local status relay](../team-runners.md#test-an-offline-status-relay). The separate process trial covers two simulated projects and existing confirmed observers. Hosted enrollment, remote control and internet delivery remain open.

For 4.0, let the owner open a short-lived link or scan a QR code to continue an active conversation on another computer or a native iOS or Android client. Show messages, active tasks and one-time permission requests. Test reconnect after sleep, airplane mode, session changes and host restarts. A stale action must never repeat a command. The 3.11 Factory viewer only shares one build.

## Remote access from messaging apps

The [offline messaging pilot](../messaging-pilot.md) tests one shared protocol for Slack, WhatsApp, Discord and Telegram. Enable live messaging in 4.0 after the managed relay and before native iOS and Android clients. Additional providers can reuse the same operations.

1. In Kaos, pair a verified messaging identity with one workspace and project. Use private conversations by default. Enable group threads separately and show who can see replies.
2. From the messaging app, start a task, ask for progress, send follow-up requirements, cancel a build or request a concise result. Work runs on the linked computer or an authorized team runner. If the host is asleep, show the pending state and expiry.
3. Limit replies to permitted summaries. Open sensitive diffs and high-risk decisions in an authenticated Kaos session. Bind any permitted one-time approval to the exact person, project, action and deadline. Forwarded messages, edits, retries and reactions cannot grant access.
4. Verify account unlinking, lost devices, organization isolation, out-of-order events, duplicate delivery and reconnect after sleep. Test that a retried message cannot execute a second command. Require an independent security review before enabling remote control.
5. Publish provider-specific setup, data handling, limitations, costs and tested capabilities. Include CLI and MCP connection status and a recorded walkthrough for each supported service.

For example, a developer starts a Factory run from Slack and asks for the failed acceptance check in the same thread. Kaos returns a summary and a short-lived review link. A second delivery of that Slack message leaves the original build running exactly once.

## Scope of the current evidence

- [Remote review preview](../factory-remote-review.md) covers local pairing, device confirmation, role-specific evidence, discussion, handoff and revocation. Five loopback SSH trials recovered all three ordered status changes after reconnecting. Physical-device trials, sleep and operating system account changes remain open.
- [Fresh paired evaluation](../../benchmarks/factory/december-results.md) · Factory 3.9 passed 80.0% of the cases, up from 73.3% in 3.8. It used 63.1% fewer tokens per successful change, including tokens spent on failures. Team replay coverage was 79.2% across all attempts.
- The [scheduler cancellation test](../../tests/test_factory39.py) interrupts an active build. It checks that the worker exits before the queue releases the job, the original files stay intact and the incomplete patch cannot be applied.
- The [Devin review](../devin-comparison.md) compares documentation. It contains no paid sessions, performance ranking or estimates of Devin quality.
- Two polls of [GitHub issue #82](https://github.com/canivel/kaos/issues/82) produced one scheduled job. We closed the issue and ran the dispatcher. It blocked the job with zero worker runs. The checkout stayed clean. Local fixtures also cover pagination. The [photo retry](../../examples/photo-retry) runs in Chrome with a disposable SQLite service. The desktop preview serves selected static file types on loopback. No production service was changed.

See the [evaluation protocol](software-factory.md#evaluation-before-release) for how to score a run. Separate development retests, independent tasks and component timing. Keep failures in the denominator and record unknown usage separately.

## Linear through MCP

A live test through the existing [Linear connector](https://linear.app/docs/mcp) linked an active issue and rejected it after completion. The desktop lookup and CLI both rejected a completed issue. A second API key would give users another credential to configure and revoke. A chat connection alone does not authorize unattended work. Two read-only polls of an active Linear issue queued one job in a disposable checkout. The queue inspection showed the tracker without the issue key. We cancelled the job before dispatch.

Before enabling automatic intake, test the following with a consenting workspace.

1. Ask the owner to approve a team, a label, a fixed plan and a per-issue limit. Restrict the watcher to issue reads.
2. Queue one job for one revision. Poll again and restart Kaos. Confirm the queue still contains one job.
3. Change the assignment, label, status or issue text. Check that an old approval cannot start work. Recheck before submitting any result.
4. Remove the connector grant, disconnect the account or change workspaces. Confirm polling stops and no existing job can run under the new identity. Require a new approval before resuming.
