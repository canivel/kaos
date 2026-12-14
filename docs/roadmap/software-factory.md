[Kaos docs](../README.md) / Product proposal · December 14, 2026

# A software factory inside Kaos

**Status — proposal for engineering review.** Kaos already runs agents in parallel and verifies regression checks. The queue, scheduler, factory workspace and delivery controls below are proposed features.

A team should be able to give Kaos a product change, review the acceptance criteria once and return to a tested pull request. When a developer corrects a recurring mistake, the next run should catch it automatically, even if a different model writes the code. The developer should be able to see which check intervened, which revision it changed and whether the repair helped.

Start with one repository, one local coordinator and one pull request per change. Require a human decision before publishing anything. Add unattended work only after restart, cancellation and spending limits are reliable.

## What the developer sees

A product engineer asks for **resumable uploads for large files**. The web app, API and background processor live in one repository. A retry can currently create two assets when the server commits a chunk but the browser misses the acknowledgement.

1. **Intake.** Kaos links the issue, identifies the upload client and processor, then asks who owns a partially completed upload when a user switches workspaces. The engineer chooses to keep the upload with its original workspace. Kaos records that decision with an owner and acceptance example.
2. **Plan.** Kaos proposes an API contract, a client change and a worker change. It shows the missing test for a lost acknowledgement, the files likely to overlap, each model, a maximum spend and the approval required for delivery. The engineer can edit any assignment before starting.
3. **Build.** One worker implements the upload ledger. Once both consumers can run the contract test, a second worker handles browser recovery and a third updates the processor. Developers can open any worker, intervene or cancel it without discarding the others.
4. **Evaluate.** A separate runner drops the response after committing a chunk. The browser retries, the UI reports success, and two asset records appear. Kaos shows the trace and the duplicate rows. Only the worker responsible for finalization retries.
5. **Learn.** The engineer adds “Replacing the connection must never create a second asset.” Kaos proposes a deterministic replay. The replay must fail twice against the broken implementation and pass twice on the fix. A separate scenario checks that two intentionally different uploads still work.
6. **Deliver.** The review shows the combined diff, browser recording, failing and passing replay, evidence for each requirement, cost and remaining uncertainty. The developer approves opening a draft PR. Merge and deployment are separate decisions.
7. **Next week.** Another engineer asks a local model to add uploads from a mobile client. Kaos matches the same finalization contract, runs the verified check and returns the failing trace to the mobile worker. The team sees whether the previous check prevented a recurrence and whether other upload behavior still passes.

### Proposed run view

| Work | Assigned model | Evidence | State | Next action |
| --- | --- | --- | --- | --- |
| Upload contract | GPT | Request key and response schema agreed | Passed | Inspect contract |
| Web recovery | Claude | Browser resumed after reconnect | Passed | Watch recording |
| Finalization | Local Qwen | Retry created a duplicate row | Repairing | View failing replay |
| Combined build | Independent runner | Waiting for revised worker patch | Blocked | Inspect dependency |
| Draft PR | Project owner | Requires a passing combined build | Waiting | Review when ready |

Model names illustrate assignments. No model ran this example. The user can assign the same model to multiple workers.

**Simple mode** shows the request, current result, agents and decisions requiring input. **Advanced mode** adds a dependency graph, per-worker events, diff, cost, scenario timeline and check history. Both show a stop control, remaining budget and approval scope. Reuse the current conversation and agent tabs. Add a Factory view for the queue, with filters for owner, repository and runs waiting on a person.

## What to take from other systems

This is a review of published product descriptions and research. We have no head-to-head factory performance data.

| Evidence | What matters for Kaos | Decision |
| --- | --- | --- |
| [Devin managing Devins](https://cognition.com/blog/devin-can-now-manage-devins) and [Devin Desktop](https://cognition.com/blog/introducing-devin-desktop) | A coordinator delegates to inspectable sessions with separate environments. Developers can intervene in individual runs and group relevant context. | Keep one task owner, a stable ID per worker and a shared decision log. A worktree separates files. Untrusted automation needs an isolated runner with separate credentials. |
| [Cognition’s Fusion](https://cognition.com/blog/local-fusion) | Planning and review can use a different model from execution. Provider claims about cost depend on the workload. | Begin with explicit role assignments. Compare one model with mixed routing under the same budget before enabling learned routing. Always show the selected model and why. |
| [Cognition’s FrontierCode 2.0](https://cognition.com/blog/frontier-code-2.0) | Maintainers assess whether they would merge a solution, including completeness and design. | Ask a blinded maintainer whether the patch can merge without changes. Record rework separately from test failures. |
| [OpenAI Symphony](https://github.com/openai/symphony/blob/main/SPEC.md) | Tracker reconciliation, workspace isolation, retry policy and a single scheduler make issue execution repeatable. | Persist ownership and attempts. Reconcile issue state, branch and PR before resuming or repeating external operations. |
| [StrongDM’s factory](https://factory.strongdm.ai/) and [service replicas](https://factory.strongdm.ai/techniques/dtu) | Independent scenarios and controlled replicas can exercise third-party failures repeatedly. | Keep private scenarios outside worker workspaces. Start with a fake object store, clock, webhook sink and browser. Validate replicas against recorded, sanitized contracts. |
| [Anthropic’s long-running harness](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) | Long jobs need a reproducible initial environment and useful handoffs between sessions. | Start from a known build. Save the exact revision, checks and remaining work at each accepted milestone. |

### Research that changes the implementation

- [FeatureBench](https://arxiv.org/abs/2602.10975) derives executable feature tasks spanning multiple commits and PRs. Use feature completion to evaluate the factory. The 49 small fixes measure a different workload.
- [AsynCodeBench](https://arxiv.org/abs/2609.32662) measures whether inter-agent dependencies hold and when they become valid. Check the producer and consumer together as soon as both artifacts exist, and again on the integrated revision.
- [CodeSpec](https://arxiv.org/abs/2607.26777) pairs structural and behavioral specifications. For uploads, check that all clients call the shared finalization service and that a repeated request creates exactly one asset. The implementation could satisfy either condition alone and still be wrong.
- [SWE-CoWork](https://arxiv.org/abs/2611.20218) studies requirements distributed across simulated colleagues. The authors report that the two leading models passed about 63% of the new tests while completing fewer than 8% of assignments. Keep unresolved product decisions visible. Report complete assignments and partial test success separately. These are the authors’ results on their benchmark.

## Execution model

```mermaid
flowchart LR
  I[Brief or issue] --> P[Requirements and cost]
  P --> A{Approve scope}
  A -->|Revise| P
  A -->|Start| C[Contract]
  C --> W[Web worker]
  C --> B[API worker]
  W --> G[Combined revision]
  B --> G
  G --> V{Private scenarios}
  V -->|Bounded retry| R[Responsible worker]
  R --> G
  V -->|Pass| H[Human review]
  H --> D[Draft PR]
  V -. Evidence .-> L[Check evaluation]
  L -. Verified checks .-> P
```

### Coordinator and recovery

The local service owns the queue. The desktop is a client. In the first release the service runs while Kaos is open and resumes interrupted runs on reopening. An optional background service and team runners come later. Use a single writer for local SQLite. Never share a live SQLite file over a network drive.

- Accept chat, voice transcripts and local briefs first. Follow with GitHub and Linear intake, schedules and signed webhooks. Deduplicate by repository, external ID and brief revision. A closed or reassigned issue pauses the run.
- Store each approved spec, source revision, policy hash and test environment digest immutably. Each requirement has an owner, acceptance method, dependencies and status. Open questions about behavior block dependent work. Reapproval is mandatory when scope, destination, permissions or spend increases.
- Validate the graph before dispatch. Reject cycles, unknown dependencies, duplicate IDs, unbounded retries and conflicting file ownership. Serialize overlapping changes. Split broad tasks only when independent checks justify the coordination cost.
- Use transactional leases with expiry and monotonically increasing attempt numbers. A worker with an expired lease cannot publish a result. A lost heartbeat first triggers reconciliation. Resume from the most recent accepted artifact, never from a partially written workspace.
- Store a durable intent before each external operation. Use a stable operation ID in the branch or PR metadata, then reconcile remote state before retrying. If the result remains ambiguous, stop for human review. Persist events before streaming them to the UI.
- Start with two concurrent workers, one repair per failing task and one integration repair per run. A repeated identical failure goes to review. Reserve spending and wall time before every dispatch, including review and retries. Unknown-price models require a token or time ceiling. Cancel stops new dispatch, cancels children, revokes leases and keeps diagnostics.
- If the base branch moves, create a fresh integration revision. Reuse only artifacts whose input hashes still match. Rerun affected dependencies and all release checks. Invalidate earlier approval of a changed diff.

### Roles and access

| Role | Inputs and output | Allowed operations |
| --- | --- | --- |
| Planner | Approved brief → typed tasks, estimates and questions | Read project context, propose scope |
| Builder | Task, public examples and contract → patch and evidence | Write in a dedicated workspace, run approved tools |
| Evaluator | Frozen scenarios and candidate digest → pass, fail or inconclusive | Execute in a clean environment with no publishing credentials |
| Reviewer | Sanitized evidence and integrated diff → comments and disposition | Read-only inspection, request changes |
| Publisher | Approved revision and destination → external receipt | One scoped action, then release credentials |

Project files, issues, tests and agent output are untrusted input. Workers cannot change the grader, policy, hidden fixtures or approval records. Use per-run credentials, network access off by default and explicit destination lists. Never give workers the desktop signing key. Keep evaluation resources outside the agent’s file and process boundary. Use disposable virtual machines for untrusted repositories and remote tenants. If required isolation is unavailable, pause the run.

### Data and code boundaries

Extend the current repository through small interfaces. The proposed files and tables below do not exist yet.

| Existing Kaos component | Proposed extension |
| --- | --- |
| [Team](../../kaos/harness/team.py), [Consensus](../../kaos/harness/consensus.py) | Extract a task executor from worker creation and measurement. Return an immutable patch instead of applying directly to a user checkout. Keep the existing swarm command working. |
| [Sessions](../../kaos/harness/session.py), [budgets](../../kaos/harness/budget.py), [claims](../../kaos/harness/inflight.py) | Wrap each attempt in a session with a scoped budget. Team claims are advisory. The scheduler owns exclusive leases. |
| [Schema](../../kaos/schema.py), [checkpoints](../../kaos/checkpoints.py) | Add versioned migrations for runs, requirements, tasks, dependency edges, attempts, events, evidence, approvals and external operations. Store Git commit IDs alongside Kaos checkpoints. |
| [Regression checks](../../kaos/harness/regression.py), [check credit](../../kaos/harness/check_credit.py), [team sharing](../../kaos/harness/shared.py) | Record check provenance and revision, isolate evaluation, preserve local review preferences and share only approved check definitions and evidence summaries. |
| [Desk API](../../kaos/ui/desk.py), [parallel agents](../../kaos/ui/static/routes.js) | Implement a separate authenticated factory router and a replayable event stream. Retain the current agent detail view. |

Proposed tables use `run_id` and project scope throughout. Enforce unique `(run_id, task_id, attempt)`, `(run_id, event_seq)` and external operation IDs. Store immutable artifacts by digest with configurable expiry. Redact secrets before persistence and export. Record model, runner, token usage, cache use, wall time and cost source per attempt.

`POST /api/desk/factory/runs` creates a draft. Read the plan and event stream at `GET /runs/{id}` and `GET /runs/{id}/events` under the same prefix. Resume with the last event ID. Require a revision and idempotency key for every decision. Start, pause, retry, cancel, approve and publish each have distinct operations. A stale decision returns a conflict with the current revision. The CLI and desktop call the same coordinator.

## How checks improve across runs

1. **Propose.** A human correction or recurring failure produces a scoped candidate with a failing revision, a passing revision, a runner and an owner. Subjective goals remain review questions until someone supplies an observable outcome.
2. **Verify.** Freeze the runner and run both versions twice in separate copies. Reject flaky checks, timeouts, zero collected tests and assertions that merely compare implementation text. For the upload case, include both a duplicate retry and a legitimate second upload.
3. **Select.** Filter by project, changed code, contract and runner compatibility. Rank eligible checks using recent relevant detections, independent benefit, runtime and false alarms. Keep mandatory project tests separate from ranking. Record why each optional check ran or was skipped.
4. **Evaluate.** When a single check causes a repair, compare the pre-repair and repaired revisions twice with the triggering test held out. Count only stable outcomes. Record ambiguous attribution as unknown. No worker receives private answer data.
5. **Improve or retire.** A revision of a check must reproduce its original failure and pass preserved controls. Keep its predecessor and provenance. Use existing Kaos local retirement behavior for repeated measured harm. A team-wide change requires owner approval. Allow restoration. Never promote hidden evaluation cases into training data.

Example evidence for the reviewer would read “The retry test failed on revision A and passed on B. The independent two-upload scenario passed on both. No unrelated changes were needed.” A correct result on both sides is neutral evidence of independent benefit.

## Implementation order and acceptance tests

| Milestone | Scope | Required demonstration |
| --- | --- | --- |
| 1. Local queue | Single repo, editable plan, runner selection, one worker, cost cap, pause and resume | Stop the app mid-run. Reopen it and finish without duplicate work or a changed user checkout. |
| 2. Parallel builds | Dependency graph, file ownership, isolated workers, live model rows, integration branch | Deliver the upload example using two different models. Force overlapping edits, a stale lease, cancellation and a moving base. Verify that none can silently overwrite work. |
| 3. Independent validation | Browser replay, service replicas, contract checks, evidence review, manual draft PR | Drop the acknowledgement, observe the duplicate, repair it, verify both clients and open exactly one approved draft PR after a simulated timeout. |
| 4. Learning | Check lifecycle, team review, credit, rollback and evaluation history | On a fresh branch and model, catch the recurrence without repeating the correction. Reject a false alarm and restore a retired check. |
| 5. Team operations | Tracker adapters, schedules, shared runners, audit, deployment approvals, canary and rollback | Pause on issue closure, recover a lost runner, enforce team budgets and reverse a bad staging deployment. Production stays opt-in with separate approval. |

### Evaluation before release

Freeze a held-out set before tuning. Start with 12 engineering exercises for development, then 40 unseen feature requests across at least eight repositories. Include ambiguous requirements, duplicated work, multi-component migrations, unreliable third-party services and regressions on older branches. Repeat with three seeds and retain every failed or interrupted attempt.

Compare the current single agent, current swarm, factory without learned checks and factory with checks under identical model, environment, starting revision and total budget. Separately test a mixed-model configuration. Compare against Devin only with authorized access, matching tasks and transparent differences in environments and billing.

The primary score is the percentage of assignments passing **every** required scenario and baseline test with no unauthorized changes. Also report blinded maintainer acceptance, dependency pass rate, elapsed time and total cost per accepted feature including failures, reviewer minutes, repeated bugs caught, false alarms and escaped defects after merge. Use paired intervals clustered by repository. Keep first runs separate from retests.

Before an unattended pilot, require zero duplicate publications, authorization violations or lost user edits in the failure-injection suite. Require fewer repeated defects than the no-memory control without reducing complete feature delivery. Publish failures and uncertainty alongside any improvement. If the results are inconclusive, keep approval mandatory and expand the independent sample.
