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

An interrupted job may still be running. Kaos keeps its full allowance and prevents a second start. If a different administrator verifies that the runner attempted only five calls, reconciling its final receipt releases eleven. The job remains interrupted. A budget counts requests to the model router. A provider can retry a network request internally, so the count cannot predict a bill.

## Inspect the queue

For a folder the host explicitly linked, open **Software Factory → Build queue**. Look for the version of the active checks and the number of jobs awaiting approval. A queued job has reserved its budget. An approved job is waiting for a runner with the same project snapshot. An interrupted job needs a usage review.

Run `kaos factory team-status --cwd .` from that project. The MCP equivalent is `harness_factory_runs` with `{"cwd":"/path/to/project","team":true}`. Both return aggregate counts. An unlinked folder returns `{"team":null}`. Neither interface accepts an identity, a host database or an approval.

To reproduce the screen in a development checkout, install the project's development dependencies and make Chrome and Playwright Core available to Node. Run the following from the repository root.

```sh
PYTHONPATH=. python scripts/factory_runner_smoke.py
PYTHONPATH=. python benchmarks/factory/runners/race.py --workers 6 --jobs 60
python -m pytest -q tests/test_runner_store.py tests/test_runner_factory.py tests/test_runner_sync.py
```

The first command opens a temporary desktop server and checks the screen in headless Chrome. Set `KAOS_SHOTS` to an existing directory to keep screenshots. The second starts six processes competing for the same queue. The third exercises the real Factory with scripted model responses, including a change that passes its smoke test and fails independent acceptance. Each command uses temporary data.

## Change the checks while a worker is offline

1. Select the active checks to share. The host computes a digest of canonical rule data. Inspect the selection before sharing. A rule may contain a private identifier or literal.
2. A submitter proposes the new digest against the current revision and attaches an evidence digest. A different reviewer checks the actual change and evidence locally. The coordinator stores only the digests and decision.
3. Approval advances the revision. Competing proposals become stale. Unstarted work under the old version is cancelled. Running work becomes uncertain and cannot return a successful receipt.
4. A connected runner with sync enabled can install the reviewed selection in a single local transaction. An offline worker can skip intermediate revisions. If its private checks differ or someone retired a rule locally, resolve the difference before reconnecting. A failed import leaves the previous checks intact.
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

## Release criteria

The local tests do not establish hosted isolation. Before a public rollout, verify identity and revocation on separate machines, encrypted transport, durable audit export, disaster recovery without stale grants, deletion of backups, service costs and an independent security review. [Track the rollout](roadmap/releases-39-41.md).
