# Private GitHub deployments

[Watch Kaos set up three environments in a private repo](https://youtu.be/IoqdSCkdmoc) · [Captions](../media/github-actions.vtt)

In Kaos 4.1, open **Software factory → Project conversation → Deployments**. Use this when a release branch already contains the reviewed changes. The branch can hold application code, a service or a built site. The desktop does not upload local work, generate deployment credentials or create infrastructure.

## Release a version

1. Select **Scan GitHub**. Kaos suggests the GitHub origin when you open the checkout root. You can also enter the private repository directly. Kaos chooses `release` when present and otherwise uses `main`. Expand **Branch and workflow overrides** to change the source or select an existing compatible workflow.
2. Read the proposed setup. Kaos lists workflows, matching project checks and each missing environment or branch. Inspect the generated YAML. **Create missing resources** is separate from releasing code. On protected main, **Open setup pull request** prepares the workflow for review. Rescan after merge. Existing workflows, environment rules and branch heads are preserved.
3. Review the second scan, then select **Review release**. Open the exact diff and pinned workflow. Confirm that your team approved the source revision. GitHub may run other workflows when setup creates branches or updates main.
4. To verify a hosted app, choose **Add live checks**. Review each branch URL and the optional metric. Without these settings the receipt confirms Git changes only.
5. Select **Deploy through production**. Approval is single-use and expires after ten minutes. Kaos checks the revision again. Keep the desktop running while it waits for GitHub. Reopen this panel for the result and run link.

## What setup verifies

The desktop uses the signed-in GitHub CLI. The account needs access to the private repository, branch writes and Actions dispatch. Creating environments requires repository administration access. Installing the companion also requires permission to update workflows. GitHub may bill runner time.

This version supports repositories with an initial commit on `main`. New environments restrict deployment jobs to main. Missing branches start from the existing production baseline, another existing environment or the scanned main commit, in that order. If environment trees disagree, setup stops. Setup never replaces another workflow that happens to use the preferred filename. For a project with no application change yet, setup can finish before a release is available.

The managed workflow checks Git identities and digests without executing project scripts. Kaos checks matching active push workflows for the source branch and waits for passing GitHub results on the exact revision. A manual run of the same workflow on that branch and commit also counts. Complex path filters, reusable workflows and pull-request-only CI need owner review. If no matching checks exist, Kaos labels this as Git verification only. It does not invent app tests or provision hosting.


Your workflow owns application testing and any hosting integration. A host that deploys on branch updates must also deploy rollback commits. Check the actual running version in the confirmation step if your release involves a hosted service. A passing Git check by itself only establishes the Git state.

## Check the running app

Suppose you release a booking change. The checkout still loads, but the fraction of failed bookings rises. To stop the release above 1%, set **Field** to `error_rate`, **Rule** to **At most** and **Limit** to `0.01`. The app must return that metric as a fraction. Kaos does not infer the unit or the measurement window.

1. Confirm that your host deploys pushes to `dev`, `staging` and `prod`, including rollback commits. Kaos looks for common root files such as `vercel.json`, `wrangler.toml` and `amplify.yml`. These files are hints. Check your branch settings in [Vercel](https://vercel.com/docs/git), [Cloudflare Pages](https://developers.cloudflare.com/pages/configuration/branch-build-controls/) or [AWS Amplify](https://docs.aws.amazon.com/amplify/latest/userguide/multi-environments.html). Kaos does not provision cloud resources or sign in to the hosting provider.
2. Enter a separate public HTTPS health URL for each environment. The endpoint should check a real app dependency and report the full Git commit built into the running version. Use a safe GET response with caching disabled. Do not expose secrets or customer data. A response might look like this.

```json
{"ok": true, "revision": "0123456789abcdef0123456789abcdef01234567", "error_rate": 0.003}
```

3. Select **Check settings** to validate the configuration. The first network check happens only after release approval. Kaos checks the current commit and metric in all three environments before updating any branch. A failed baseline stops the release.
4. Each environment may take up to 24 polling intervals of five seconds to serve the new commit. After the first match, dev and staging each need another successful sample two seconds later. Production needs three consecutive samples 15 seconds apart. A stale revision after a match, a health failure or a missing or out-of-range metric stops promotion.
5. Review the receipt. A failed release attempts to restore affected branches in reverse order. A rollback creates a new commit with the old contents. The running app must serve that rollback commit before Kaos confirms recovery. If it cannot verify recovery, inspect your host before trying again.

The desktop records the configured URLs, threshold, commit IDs and sampled metric in its local release history. Use endpoints without credentials, query strings or redirects. The check ends after the observation window. Keep your normal monitoring and alerts enabled.

## Workflow contract for maintainers

Use the [tested workflow](../scripts/private_booking_demo/actions/kaos.yml) as a reference. Its [booking checks](../scripts/private_booking_demo/actions/check.py) are specific to the fixture. Replace those checks with your own CI and deployment health tests. Do not execute candidate scripts with deployment credentials.

- Use a dispatch-only workflow on main with the run name `Kaos delivery ${{ inputs.ticket }}` and four string inputs, `ticket`, `candidate`, `base` and `digest`. Use workflow-level `contents: read` and serialize releases. The ticket identifies one attempt. The workflow revision on GitHub is the pinned main commit. The release commit is the separate candidate input.
- Define four jobs in order, `ci`, `dev`, `staging` and `prod`. Each deployment job needs the preceding job and its matching GitHub environment. Do not override permissions, skip checks or ignore failures. Include a step named **Verify candidate** in every job. Each environment ends with **Confirm Kaos promotion**.
- Verify that the candidate ref matches the ticket, the candidate tree matches the reviewed release and all applicable tests pass. For a root index.html file the digest is SHA-256 of the page bytes. Otherwise it is SHA-256 of the ASCII Git tree ID. For multi-file applications verify the Git tree, not just the page. The base is the previous production commit. Following a partial rollback, some branches can have different commits with identical trees. In that case the release has each distinct baseline as a parent.
- The confirmation step waits for Kaos to advance the current branch. Fail on unexpected content. Bound waits and fail closed when the desktop disconnects. This version expects checks to finish within 165 seconds per wait, including runner queue time. Longer workflows need a different timeout policy.

## Recovery

Kaos records each intended Git write before sending it. If a check fails or a response is lost, it rereads affected branches in reverse order. It restores the previous tree with a new commit only on branches that still point to this candidate. It never force-pushes.

If the desktop quits mid-release, the next launch checks the local release record and attempts recovery. If GitHub is unreachable, access changes or another contributor has updated a branch, inspect that branch on GitHub. **Retry safe rollback** checks ownership again. It cannot replace someone else's work. Recovery may require a maintainer if the branch has diverged.

Restoring Git content cannot reverse database writes, payments or other external side effects. Use separately tested recovery procedures for those changes.
