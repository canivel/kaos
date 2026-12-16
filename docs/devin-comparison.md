# Devin and Kaos Software Factory

Reviewed December 14, 2026. Updated the Devin Knowledge entry on December 16. This compares Cognition’s documentation with the [Kaos 3.8 release](https://github.com/canivel/kaos/releases/tag/desktop-v3.8.0). We did not run a paid Devin session or measure its speed, cost or success rate. The links describe supported workflows. They do not establish which product is more accurate.

| Developer task | Devin documentation | Kaos 3.8 | Next test for Kaos |
| --- | --- | --- | --- |
| Assign a ticket | [Linear](https://docs.devin.ai/integrations/linear) can start work on assignment or a matching change in team, label or status. | Import an open GitHub issue. An operator supplies the plan and reproduction command. | Repeated polls should produce one job. Close the ticket before dispatch and verify no work starts. |
| Run work overnight | [Automations](https://docs.devin.ai/product-guides/automations) support schedule and event triggers. | A local build can pause and resume. Desktop has no persistent scheduler. | Restart the coordinator during a run. Preserve the result and prevent duplicate work. |
| Coordinate workers | [A coordinating Devin](https://cognition.com/blog/devin-can-now-manage-devins) can delegate and follow up with other sessions. | A plan names up to four workers, prerequisites, models and fallback assignments. | Lose a worker and recover only the unfinished assignment. |
| Inspect a running app | [Browser previews](https://docs.devin.ai/work-with-devin/browser-previews) expose a running app through a private link. | Chrome replays a static site with simulated requests and local screenshots. | Drop a response from a running test service and verify one stored upload. |
| Review a change | [Devin Review](https://docs.devin.ai/work-with-devin/devin-review) reviews pull requests and tracks revisions. | An operator checks the combined change and approves a draft PR. | Change the base branch after review. Require fresh checks and approval before publishing. |
| Reuse a correction | Cognition now [recommends Skills in Plugins](https://docs.devin.ai/product-guides/knowledge) for shared instructions. It is migrating existing Knowledge entries. | Eligible corrections produce executable checks. Kaos can replay shared checks after a Git sync. | Record separately whether a retrieved note, an automatic check or a person caught the recurrence. |

The first priority is reliable unattended execution. A schedule is useful only if interrupted runs stay visible, a changed checkout blocks execution and approvals cannot be reused for a different change. Next, expand browser checks to running applications and measure how often a second developer benefits from a verified correction.

## A reproducible future comparison

Use the [photo retry project](../examples/photo-retry) at the same revision. Fix a duplicate upload after a lost reply. Ask another developer in a fresh clone to change the upload interface without mentioning retries. Restore the fault independently and test that two intentional uploads still produce two records. Repeat with another model where available. Record each intervention, actual runner configuration, evidence shown and decision to open a PR. A missing observation stays untested.

For a broader comparison, use [the independent evaluation protocol](roadmap/software-factory.md#evaluation-before-release). Report first attempts, failures, total billed cost per accepted task, elapsed time and human review time. Keep product comparisons separate from experiments that hold the underlying model fixed.
