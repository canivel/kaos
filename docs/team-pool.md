# Run one reviewed plan on a team runner

Development preview for trusted computers. The coordinator stores project IDs, plan fingerprints, member roles, job states, call reservations and an audit log. Your repositories and model credentials stay on the runners. The coordinator accepts no source code, shell commands or prompts. Use separate accounts for work that needs separate access. The owner of the host computer controls the service and its data.

## Configure a project

Use a dedicated Kaos home outside your projects. Run these commands on the coordinator in a private terminal. Each registration shows one member token. Give it to the intended member through an approved secret manager. Avoid putting tokens in shell commands, tickets or plans.

```sh
kaos factory pool create studio --calls 120
kaos factory pool register studio release-manager submitter
kaos factory pool register studio maintainer reviewer
kaos factory pool register studio mac-mini runner
kaos factory pool register studio qa observer
kaos factory pool serve
```

The server listens on the coordinator’s loopback interface at port 48733. Keep this port private. On another trusted computer with an existing OpenSSH account and verified host key, run `kaos factory pool connect dev@work.example` with your own SSH destination. Keep the forward open. This preview has no hosted control plane, SSO or managed secrets.

## Prepare the task

The submitter, reviewer and runner each need a copy of the same source, plan, learning mode and per-job call allowance. Start with the [photo library example](../examples/photo-library). Put the plan outside the checkout. Adjust the local folder on each computer and select an available model under the same name.

```json
{
  "cwd": "/path/to/photo-library",
  "goal": "Prevent duplicate camera imports",
  "assignments": [{"model": "local", "task": "Fix camera.cjs using the idempotent method already in the library."}],
  "verify": "node --test smoke.test.cjs",
  "acceptance": "node acceptance.cjs camera"
}
```

The fingerprint includes the source tree, plan fields, learning mode, active checks, saved browser scenarios and call limit. The local path can differ. Review the provider configuration, project policy, hooks and test commands separately on each runner. They remain local. Use a dedicated checkout and a trusted model.

## Submit, approve and claim

1. The submitter runs `kaos factory pool client submit --spec /tmp/plan.json --calls 12` and records the job ID.
2. The reviewer examines the local files and plan, then runs `kaos factory pool client approve --job JOB_ID --spec /tmp/plan.json --calls 12 --approve`. A plan mismatch blocks approval.
3. The runner runs `kaos factory pool client run --spec /tmp/plan.json --calls 12 --approve`. For a bounded polling session add `--wait --max-jobs 3`. Multiple workers can compete for a job. Only one receives the lease.
4. Use `kaos factory pool client status` and `kaos factory pool client audit` to inspect activity. Use `kaos factory show RUN_ID` on the runner for the private patch and independent test results. A runner reports its own verdict. A reviewer must check the evidence before delivery.

The project reserves the entire per-job call allowance at dispatch, including for failed and interrupted jobs. The 120-call project above can dispatch ten 12-call jobs. This is a limit on reservations. Actual model charges depend on the provider. A run can use fewer calls than its reservation.

## Require the same checks across runners

For example, a maintainer accepts a new check for duplicate camera imports. A runner that missed the Git update should wait. First, share the test and its check through the [project repository](project-checks.md#sharing-a-regression-test-with-a-teammate). Verify the test and its command locally. Each participant can compare the `checks` fingerprint without sending any file names or test contents to the coordinator.

```sh
kaos factory pool inspect /tmp/plan.json --calls 12
kaos factory pool client policies
```

To require this exact set across the project, a reviewer copies the `checks` value into the following command. Use version 0 only when no policy exists. A change invalidates all pending approvals, waiting jobs and active leases for the project. Coordinate with other runners first.

```sh
kaos factory pool client pin --version 0 --digest CHECKS_HASH --spec /tmp/plan.json --calls 12 --approve
```

The coordinator returns version 1. Add `--version 1` to each submit, approve and run command above. When a rule retires, review the new list locally and pin the new fingerprint with the current version. Even if you restore an earlier set, the version increases. An offline runner must reconcile its own active checks, version and plan before it can take new work.

These fingerprints detect mismatches among trusted clients. They cannot prove an untrusted computer ran the tests. Definitions still travel through Git. A stale test file, a different verifier or conflicting rules block local preparation. Private active rules also affect the fingerprint. Use a dedicated shared runner profile when personal projects have different rules.

## Stop a job or revoke access

A reviewer can run `kaos factory pool client stop --job JOB_ID --approve`. An owner can run `kaos factory pool revoke studio mac-mini` on the coordinator. Revocation invalidates open jobs tied to that identity. A running client checks in every 15 seconds. A lease expires after 90 seconds without a successful renewal. An expired or revoked runner cannot submit its result. Local cancellation is cooperative. Inspect that runner before resubmitting work. No patch is applied or published by the pool.

[Team check sharing](project-checks.md#sharing-a-regression-test-with-a-teammate) remains a separate Git workflow. The pool does not copy a runner’s learning database to another computer.

## What we measured

[The loopback benchmark](../benchmarks/factory/pool_load.py) sent 800 competing claims for 100 jobs on one Mac. Each job had eight contenders and one winner. We saw no duplicate assignments. The median time for all eight requests was 33.00 ms and the 95th percentile was 51.12 ms. The clients reported simulated completions. These are local coordination times, with no model or network transit. Reproduce from the repository root with `PYTHONPATH=. python benchmarks/factory/pool_load.py`.

### Time to check for conflicting rules

When a team reviews many changes at once, Kaos now reads the active rules once per batch. It groups potential conflicts by test path, setting key or overlapping source terms. It still checks scope, direction and file type before reporting a conflict. Enabling or retiring a rule takes effect on the next review.

| Active rules | Lookups | Conflicts | Separate reads | One index per review |
| ---: | ---: | ---: | ---: | ---: |
| 32 | 40 | 8 | 13.45 ms | 0.31 ms |
| 128 | 160 | 32 | 282.49 ms | 1.55 ms |
| 256 | 320 | 64 | 1,530.96 ms | 4.62 ms |

Each figure is the median of five local batches on a shared Mac. Every batch returned the same ordered list of conflicts in both implementations. These synthetic TypeScript rules have distinct names. Many rules sharing one name can require more comparisons. The timings cover conflict lookup and exclude model work, verification, Git and network transfer.

[Inspect the five samples](../benchmarks/factory/check-set-results.json) or run `PYTHONPATH=. python benchmarks/factory/check_set_speed.py` from the repository root.
