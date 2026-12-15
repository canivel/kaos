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

The fingerprint includes the source tree, plan fields, learning mode and call limit. The local path can differ. Review the provider configuration, project policy, hooks, test commands and check library separately on each runner. They remain local. Use a dedicated checkout and a trusted model.

## Submit, approve and claim

1. The submitter runs `kaos factory pool client submit --spec /tmp/plan.json --calls 12` and records the job ID.
2. The reviewer examines the local files and plan, then runs `kaos factory pool client approve --job JOB_ID --spec /tmp/plan.json --calls 12 --approve`. A plan mismatch blocks approval.
3. The runner runs `kaos factory pool client run --spec /tmp/plan.json --calls 12 --approve`. For a bounded polling session add `--wait --max-jobs 3`. Multiple workers can compete for a job. Only one receives the lease.
4. Use `kaos factory pool client status` and `kaos factory pool client audit` to inspect activity. Use `kaos factory show RUN_ID` on the runner for the private patch and independent test results. A runner reports its own verdict. A reviewer must check the evidence before delivery.

The project reserves the entire per-job call allowance at dispatch, including for failed and interrupted jobs. The 120-call project above can dispatch ten 12-call jobs. This is a limit on reservations. Actual model charges depend on the provider. A run can use fewer calls than its reservation.

## Stop a job or revoke access

A reviewer can run `kaos factory pool client stop --job JOB_ID --approve`. An owner can run `kaos factory pool revoke studio mac-mini` on the coordinator. Revocation invalidates open jobs tied to that identity. A running client checks in every 15 seconds. A lease expires after 90 seconds without a successful renewal. An expired or revoked runner cannot submit its result. Local cancellation is cooperative. Inspect that runner before resubmitting work. No patch is applied or published by the pool.

[Team check sharing](project-checks.md#sharing-a-regression-test-with-a-teammate) remains a separate Git workflow. The pool does not copy a runner’s learning database to another computer.

## What we measured

[The loopback benchmark](../benchmarks/factory/pool_load.py) sent 800 competing claims for 100 jobs on one Mac. Each job had eight contenders and one winner. We saw no duplicate assignments. The median time for all eight requests was 33.00 ms and the 95th percentile was 51.12 ms. The clients reported simulated completions. These are local coordination times, with no model or network transit. Reproduce from the repository root with `PYTHONPATH=. python benchmarks/factory/pool_load.py`.
