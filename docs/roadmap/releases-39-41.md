# Kaos 3.9 through 4.1

These are the release targets and the evidence required for each. Kaos 3.9 covers local Factory work and GitHub intake. Linear remains in development. Each release needs a tested installer, a verified update from the previous release, a matching Python package, working help and MCP responses, and published documentation and video links for its supported features.

| Target | Scope | Required before release |
| --- | --- | --- |
| 3.9 · Software Factory | [Compare workflows](../devin-comparison.md), [schedule a build](../factory-39.md), reproduce a labeled issue, combine independent edits and [test a local rollout](../factory-39.md#try-a-local-canary-and-rollback) | Run live tracker and staging trials in authorized test projects. Measure complete feature delivery, time, usage and repeated defects with fresh tasks. Confirm no changes or publications occur after cancellation. |
| 3.10 · Learning | Suggest rules from repeated fixes, evaluate false alarms and show recurring work | Test migration, retirement and restoration on independent projects and multiple models. |
| 3.11 · Remote review | Pair with one run, inspect evidence, hand over control and revoke access | Validate protected transport and storage, sleep, network loss and recovery on separate devices. |
| 4.0 · Team runners | Shared approval, budget, check versions and audit records | Verify isolation, deletion, export, recovery and managed sync across organizations and runner machines. |
| 4.1 · Mobile | Review from native iOS and Android clients | Validate secure reconnect, notifications, voice, accessibility and signed upgrades on physical devices. |

## Scope of the current evidence

- The [240-run comparison](../../benchmarks/factory/preview.md) reused small Python features. Swarm passed 78.3% of variants. Factory passed 71.7%, below the earlier 73.3%. Team checks identified the original fault in 62.5% of all Factory attempts. We still need unseen tasks and a simultaneous baseline.
- The [scheduler cancellation test](../../tests/test_factory39.py) interrupts an active build. It checks that the worker exits before the queue releases the job, the original files stay intact and the incomplete patch cannot be applied.
- The [Devin review](../devin-comparison.md) compares documentation. It contains no paid sessions, performance ranking or estimates of Devin quality.
- The live GitHub check found no matching tickets and rejected a closed issue. Local fixtures cover positive matches, duplicate revisions, pagination and closing an issue before dispatch. The [photo retry](../../examples/photo-retry) runs in Chrome with a disposable SQLite service. The desktop preview serves selected static file types on loopback. No production service was changed.

See the [evaluation protocol](software-factory.md#evaluation-before-release) for how to score a run. Separate development retests, independent tasks and component timing. Keep failures in the denominator and record unknown usage separately.
