# Review a shared Factory queue

**Development preview for a single trusted host.** The host test uses separate local identities and disposable projects. There is no public endpoint, cloud account or paid service. Keep using Git sharing for deployed teams.

![Build queue showing 32 available calls and a request to confirm interrupted work](../website/assets/factory/runner-queue.webp)

## Why did the available budget change?

Suppose you give a project 120 model calls. Six builds each reserve 16. One finishes after eight calls. Another runner disconnects after starting. Four jobs still have reservations.

| What happened | Calls |
| --- | ---: |
| One completed build | 8 |
| One interrupted build, held until an administrator confirms usage | 16 |
| Four reservations | 64 |
| Available for new jobs | 32 |

The desktop, CLI and MCP show **8 used**, **16 held**, **64 reserved** and **32 available**. The four counts add up to 120. An interrupted job may still be running. Kaos keeps its full allowance and prevents a second start. If a different administrator verifies that the runner attempted only five calls, reconciling its final receipt releases eleven. The job remains interrupted. A budget counts requests to the model router. A provider can retry a network request internally, so the count cannot predict a bill.

## Inspect the queue

For a folder the host explicitly linked, open **Software Factory → Build queue**. Look for the version of the active checks and the number of jobs awaiting approval. A queued job has reserved its budget. An approved job is waiting for a runner with the same project snapshot. An interrupted job needs a usage review.

Run `kaos factory team-status --cwd .` from that project. The MCP equivalent is `harness_factory_runs` with `{"cwd":"/path/to/project","team":true}`. Both return aggregate counts. An unlinked folder returns `{"team":null}`. Neither interface accepts an identity, a host database or an approval.

To reproduce the screen in a development checkout, install the project's development dependencies and make Chrome and Playwright Core available to Node. Run the following from the repository root.

```sh
PYTHONPATH=. python scripts/factory_runner_smoke.py
PYTHONPATH=. python benchmarks/factory/runners/race.py --workers 6 --jobs 60
python -m pytest -q tests/test_runner_store.py tests/test_runner_factory.py tests/test_runner_sync.py tests/test_runner_archive.py
```

The first command opens a temporary desktop server and checks the screen in headless Chrome. Set `KAOS_SHOTS` to an existing directory to keep screenshots. The second starts six processes competing for the same queue. The third exercises the real Factory with scripted model responses, including a change that passes its smoke test and fails independent acceptance. Each command uses temporary data.

## Change the checks while a worker is offline

1. Select the active checks to share. The host computes a digest of canonical rule data. Inspect the selection before sharing. A rule may contain a private identifier or literal.
2. A submitter proposes the new digest against the current revision and attaches an evidence digest. A different reviewer checks the actual change and evidence locally. The coordinator stores only the digests and decision.
3. Approval advances the revision. Competing proposals become stale. Unstarted work under the old version is cancelled. Running work becomes uncertain and cannot return a successful receipt.
4. A connected runner with sync enabled can install the reviewed selection in a single local transaction. An offline worker can skip intermediate revisions. If its private checks differ or someone retired a rule locally, resolve the difference before reconnecting. A failed import leaves the previous checks intact.

### Catch up before the next approval

A developer works offline while a reviewer retires a check, approves a replacement and then restores an earlier set. On reconnect, only the current reviewed set matters. Run the following local exercise from the repository root.

```sh
PYTHONPATH=. python benchmarks/factory/runners/reconnect.py
```

Four disposable copies close and reopen their local databases on different schedules. The test applies seven revisions, including three rollbacks. It checks the exact lines flagged in each copy and repeats each refresh with the same pin. The 19 repeated checks require no additional transfers. All four copies finish with 32 matching lines and no model calls.

A trusted host can bind `runner_sync.for_review(worker, scope, enabled=True, fetch=resolver, local_cases=examples_for_rule)` to the linked local workspace and pass that callback to `runner_factory.prepare` as `sync_checks`. The resolver receives the bound organization, project, revision and digest. It returns only a list of canonical check strings. Keep the resolver local to each authorized host. A plan cannot provide one.

For each incoming check that is new to this workspace, the trusted host supplies a callback returning a local project path, one broken source example and at least two different valid alternatives. For instance a Python call check for `obsolete` can use `dict(path="api.py", broken="obsolete()", valid=["current()", "other()"])`. Kaos evaluates these as data. A missing control, mismatched scope, missed fault or false alarm prevents installation of the entire change. Local samples stay on the receiving machine. Executable tests require separate local proof. This applies to the managed runner review adapter. The lower-level install API and Git sharing have separate trust policies.

Kaos verifies the runner’s permission before fetching and again before installing. A changed revision or a local disagreement stops preparation. Review the local change before retrying. Approve the resulting plan on the intended runner. Execution checks the approved snapshot again without refreshing it. Every local path needs its own approval.
5. To restore an earlier selection, submit its digest for review again. Approval creates a new revision. Previous leases stay invalid.

## Host integration

The host must authenticate the principal before it calls `Coordinator.bind`. Only trusted host code may provision projects, attach observers or recover a database. The local database owner can modify these records. A process with access to this file is inside the trust boundary.

- Use [runner_store](../kaos/harness/runner_store.py) to grant roles, reserve calls and record review decisions. Submitter, reviewer and worker must be distinct. Register an observer separately.
- Use [runner_sync](../kaos/harness/runner_sync.py) for explicit exports and opt-in imports. The adapter accepts only the existing deterministic check formats. No command or source file travels with a rule.
- Use [runner_factory](../kaos/harness/runner_factory.py) to prepare the local plan and verify it again at execution. The runner reserves a slot before each router call. It leaves a successful change in Factory review. Only a separate local action can apply it.
- Use [runner_report](../kaos/harness/runner_report.py) to expose counts for an exact local folder. Disable the binding to remove that view.

## Recovery and retention

The host keeps job metadata, principal identifiers and audit records until an administrator retires the project. A backup contains these records. Store it privately, and keep the expected digest separately. A digest confirms a match to a trusted checkpoint. It cannot establish who created an untrusted backup.

Restore only after taking the previous host offline. The replacement starts with one administrator. Reauthorize people and bind folders again. Unstarted jobs are cancelled. Started jobs need reconciliation. Retirement removes live metadata for that project and leaves a scope digest to reject reuse on the same host. Separate backups, local Factory history, Git check files and local memory have their own retention settings.

### Rehearse checkpoint recovery

Run `python -m pytest -q tests/test_runner_archive.py` in the pilot checkout. It creates disposable files and keys, interrupts a runner, restores its budget, and terminates a child process before a deletion commits. No live team is involved.

For a portable rehearsal, run `PYTHONPATH=. python scripts/factory_restore_smoke.py create FIRST` with an empty private directory named FIRST. Copy only `checkpoint.db` and `qa-fixture.json` into a new private directory on the second test system. Run the script with `restore SECOND` there. Return both updated files to a third empty test directory and run `return THIRD`. The test fixture contains disposable secrets. Delete the three directories after the trial. Never use the fixture format for real data.

A macOS to Linux container round trip on one Mac held 12 of 25 calls after interruption. The restored host denied the old lease. Reconciling one call left 24 available on return. This did not exercise a network connection or a second physical machine.

For the host integration, [Checkpoints](../kaos/harness/runner_archive.py) keeps one encrypted recovery copy per project. Supply a distinct random 32-byte key and store it outside both databases. Keep the returned checkpoint digest in a separate trusted record. Do not accept a digest supplied by the backup. An operator with the key and digest can read the event history. This host API is unavailable through chat, CLI or MCP.

1. Call `save(project, key, previous=None)` as the administrator. Use the current digest as `previous` on each refresh. Concurrent refreshes cannot overwrite a newer revision. Diverging audit histories require manual review.
2. Test `audit(org, project, key, expected=digest)` against the approved record. The database contains encrypted project data, a scope hash and the checkpoint digest. Store both files privately.
3. Take the old host offline. Reconcile any activity after the checkpoint before assigning work. Call `restore` on an empty host with a new administrator and the pinned digest. Check interrupted jobs, role assignments and available calls before authorizing a runner. A snapshot cannot detect work on another machine.
4. For a project with a managed copy, finish outstanding work, refresh the checkpoint and use `Checkpoints.retire(project, key, expected=digest)`. Both local databases must use rollback journals. A failed write leaves both copies available. The host-only `Project.retire` removes the live record alone. The coordinated operation removes both active records and keeps identifiers hashed to reject reuse. It cannot remove outside copies or guarantee physical media erasure.

### Change the recovery key

Use the host API with a current administrator. Keep the new random 32-byte key in a separate, protected location before the change. Record the current digest outside both databases. Pause the live host while you check that the last checkpoint matches it.

1. Call `next_digest = vault.rotate(project, key, replacement, expected=digest)`. The host adds a `checkpoint_rotated` event and encrypts the updated snapshot under the new key in the same transaction. The receipt includes the previous digest and the administrator identifier. Neither key appears in the audit history.
2. Verify `vault.audit(org, name, replacement, expected=next_digest) == project.audit()` before resuming work. Store the new digest alongside your trusted record. If the call failed, verify the original key and digest before retrying. If the response was lost, obtain the current digest from the trusted live administrator using `project.backup()`. Keep the returned snapshot private.
3. Retire the previous key according to your recovery policy. Separate backups and copies remain outside this transaction. Track and retire them separately.

A changed project, missing administrator rights, stale digest or failed write leaves the previous checkpoint intact. Both databases must support the same rollback journal requirements as coordinated retirement. Test this with the disposable recovery exercise above before changing a real deployment.

## Release criteria

The local tests do not establish hosted isolation. Before a public rollout, verify identity and revocation on separate machines, encrypted transport, durable audit export, disaster recovery without stale grants, deletion of backups, service costs and an independent security review. [Track the rollout](roadmap/releases-39-41.md).

## Test an offline status relay

The local prototype answers one question. Can a paired observer check build progress through a separate forwarding process without sending the project contents to that process?

From a source checkout, run the experiment and its negative controls.

```sh
PYTHONPATH=. python benchmarks/factory/runners/relay_trial.py
python -m pytest -q tests/test_relay_trial.py
```

A temporary Kaos database holds two simulated builds. The fixture confirms one observer per build through the existing device protocol. It provisions temporary keys in memory. The forwarding process starts separately and handles only opaque route identifiers and encrypted packets. On the computer running the build, Kaos checks the observer, signed sequence, build generation and current account before returning the state and four counts. There are no remote write operations.

The supplied trial makes 100 local round trips and deliberately routes each request to the wrong second project before delivering it correctly. Look for 100 successful replies and 100 rejected misroutes. Each frame has 820 bytes including the route. The test also checks delayed replies, modified packets, revocation and attempted commands. A reply already issued can remain readable for the rest of its 15-second window. A sender cannot recall information the recipient has already seen.

The fixture uses [AES-GCM with authenticated metadata](https://cryptography.io/en/latest/hazmat/primitives/aead/) and separate request and response keys. Timing, traffic volume and the opaque route remain visible. The fixture skips enrollment and key distribution. Keep it offline. Real deployments still need authenticated enrollment, independent security review, real network and sleep tests, privacy controls and a service cost evaluation.
