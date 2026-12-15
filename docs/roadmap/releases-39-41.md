# Kaos 3.9 through 4.1

The work below is in development. The numbered versions describe release targets. The released baseline is Kaos 3.8.0. Each release needs a tested installer, a verified update from the previous release, a matching Python package, working help and MCP responses, and published documentation and video links for its supported features.

| Target | Try it on this branch | Required before release |
| --- | --- | --- |
| 3.9 · Software Factory | [Compare workflows](../devin-comparison.md), [schedule a build](../factory-39.md), reproduce a labeled issue, combine independent edits and [test a local rollout](../factory-39.md#try-a-local-canary-and-rollback) | Run live tracker and staging trials in authorized test projects. Measure complete feature delivery, time, usage and repeated defects with fresh tasks. Confirm no changes or publications occur after cancellation. |
| 3.10 · Learning | [Apply two independent fixes](../../examples/photo-library), review a suggested call replacement, flag false alarms, inspect [repeated work](../factory-39.md#find-repeated-work) and compare [check lookup times](../team-pool.md#time-to-check-for-conflicting-rules) | Evaluate broader migrations, false alarms, revised rules, restoration and transfer on independent projects and different models. Compare relevant memory with the full bank and learning off. |
| 3.11 · Remote review | [Pair with a single build](../../mobile/README.md), inspect a verified change, discuss it, hand off control, disconnect and revoke | Test separate computers through sleep and network changes. Provide a reviewed transport, protected device storage, lost-device recovery and action-specific consent before enabling any remote writes. |
| 4.0 · Team runners | [Set a project budget](../team-pool.md), register individual roles, require the same reviewed check set, expire a lease and verify the audit trail | Test a hosted pilot with separate organizations and runner machines. Verify identity, isolation, deletion, export, recovery, owner approvals and managed check synchronization. Measure cost per accepted change before setting prices. |
| 4.1 · Mobile | [Compare browser screenshots and inspect the patch](../../mobile/README.md) in SwiftUI and Android development builds | Validate on physical devices and internal distribution tracks. Test accessible navigation, voice input, secure reconnect, notifications with opaque IDs and loss of access. Verify the signed application upgrade path. |

## Scope of the current evidence

- The [240-run comparison](../../benchmarks/factory/preview.md) reused small Python features. Swarm passed 78.3% of variants. Factory passed 71.7%, below the earlier 73.3%. Team checks identified the original fault in 62.5% of all Factory attempts. We still need unseen tasks and a simultaneous baseline.
- The [scheduler cancellation test](../../tests/test_factory39.py) interrupts an active build. It checks that the worker exits before the queue releases the job, the original files stay intact and the incomplete patch cannot be applied.
- The [Devin review](../devin-comparison.md) compares documentation. It contains no paid sessions, performance ranking or estimates of Devin quality.
- The issue tests use simulated GitHub and Linear responses. The [photo retry](../../examples/photo-retry) runs in Chrome with a disposable SQLite service. The desktop preview serves selected static file types on loopback. No production service was changed.
- The [repeated correction](../../media/repeat.mp4) is a scripted example. A second successful build proposes a rule. A person decides whether it applies throughout that folder. The next matching edit is checked automatically.
- The [team contention test](../../benchmarks/factory/pool_load.py) exercises competing clients on a single Mac. The self-hosted coordinator stores fingerprints. Team definitions still move through Git.
- The [SSH exercise](../../benchmarks/factory/companion_link.py) uses a local test host. An endorsement records a review for one build. It cannot apply a patch, merge a pull request or publish a release.
- The [mobile video](../../media/companion.mp4) uses the iPhone simulator. The Android emulator test reads the app's accessible labels and confirms the diff disappears after revocation. No phone store submission has been made.

See the [evaluation protocol](software-factory.md#evaluation-before-release) for how to score a run. Separate development retests, independent tasks and component timing. Keep failures in the denominator and record unknown usage separately.
