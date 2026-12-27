# Project conversations and business review

Open **Software factory → Project overview** and choose the project folder. Type what you want to change. The button tells you what Kaos will do before you send. If you're already describing a new build, **Project conversation** brings that draft with you. When you return to the same folder, Kaos shows its conversation.

## Fix a small bug

A hotel blocks the night a guest checks out. The next guest should be able to arrive that day. The business rule is simple. Two guests can never book the same night.

1. Open **Goals & review**. Save the goal of allowing check-in on checkout day and the target of zero double bookings. Add `stays.py` to the list of files that require approval.
2. In the project conversation, type **Fix stays.py. A guest can arrive on checkout day. Keep overlapping stays blocked.** Choose **Start work**.
3. Open **Follow work**. In this example the project already has two distinct checks for the same function. Kaos can assign the change to one worker and spend one planning call on additional test cases. You don't have to select a planning mode.
4. Choose **Review changes**. Check the actual dates against the business rule. The first review warned about a double booking. After Kaos included the project’s boundary tests in the review, the reviewer confirmed that a stay ending on April 16 and one starting on April 16 share no nights. April 15 still overlaps.
5. **Apply 1 file** updates the local project if you approve. The private rehearsal below works without that step.

| Original booking page | After the approved release |
| --- | --- |
| ![April 16 is unavailable](private-workspace/booking-before.png) | ![April 16 is available](private-workspace/booking-after.png) |

### Follow the release in Git

For this local Git rehearsal, the host attaches three local sites and a disposable Git repository to the project before the request. Choose **Review changes** to watch the branches move. The rehearsal starts automatically. You can leave the original project untouched.

![Development passed, staging is being checked and production still runs the original commit](private-workspace/git-staging.png)

1. Kaos compares the change with the project’s business goals and the boundary cases in the owner’s tests. A disagreement stops this rehearsal.
2. Kaos creates a candidate commit on `kaos/candidate`. The original booking rule failed 70 of 441 date pairs. The candidate passed all 441. Kaos also replayed a regression that failed before the change and passed afterward.
3. **Development** gets the tested file. Kaos verifies the returned contents and tries early, same-day and later arrivals at phone and desktop widths.
4. **Staging** receives the same commit after development passes. The old production replica still blocks April 16. A branch that moved unexpectedly stops promotion.
5. **Production** advances after staging passes. Kaos repeats the browser checks and restores the prior branch if they fail. All three branches ended at `061d8dcc` in the recording.

These sites are local replicas. The owner’s project, its Git remotes and customer data stay unchanged. Approval to apply the patch in the protected folder remains a separate decision. The private host adapter has to be configured by the host developer. Existing Kaos installations do not automatically acquire deployment access.

### When Kaos uses a shorter plan

The request must name one existing source file. Two distinct project checks must exercise the same simple Python or JavaScript function with different inputs. Kaos looks at the saved project snapshot and uses the normal planner when it finds dependencies, an ambiguous target, a saved workflow or insufficient evidence. If the model needs broader scope or returns unusable cases, Kaos can expand the plan. That attempt still counts toward usage.

## Run two changes at once

Suppose your design team needs to clean up both preview labels and project titles.

1. Send **Trim extra spaces in preview labels**. Choose **Start work**.
2. While it runs, send **Clean up the project title** in the same box. Each request gets a separate copy of the project. Choose **Follow work** to see an individual build or **Stop** to cancel just that request.
3. Ask **What needs my approval?** for a local status snapshot. Check the live count above the message box for current activity. Status uses no model tokens.
4. Ask **What changed since yesterday?** for a short answer from recent results. Choose **Ask only** if you want to be explicit. The model gets up to five recent receipts or one linked result. It can't run tools or read the source. It may have incomplete history.
5. To start a change that depends on a result, use **Follow up** on that card. For example, after trimming preview labels, ask to apply the same treatment to the title. A linked build waits until the previous change has been applied. An independent request can continue while you decide.

## Decide what needs your attention

**Needs you** shows changes that require approval or investigation. Open **Review changes** to inspect the actual diff and test results. When both builds started from the same version, applying the first can make the other patch out of date. Use **Recheck on current files** to verify the saved patch in a fresh copy. A recheck needs a new decision. If the patch conflicts, review the updated files and edit the request.

**Auto** uses wording and punctuation to choose between a question and a build. Change it to **Ask only** or **Build** before sending. **Options** controls AI review for that request. **Goals & review** controls what may apply automatically in this folder.

Kaos runs up to two project requests at a time across the desktop app. Additional requests queue. Each build can plan several workers. The desktop serializes writes and checks that the project still matches. Closing the panel leaves work running. Quitting the app interrupts unfinished requests. Reopening a project never sends an interrupted request again automatically.

Conversations are saved locally for the exact folder and project scope. A build can use short project goals and KPIs when AI review is enabled, plus filenames from up to three recently verified applications. An explicit follow-up includes the linked request and can include its answer. Kaos keeps prior transcripts, test logs and proposed patches out of that handoff. A configured model may be remote. Keep secrets out of the conversation.

## Let Kaos review a change

A design tool needs to sort color names alphabetically. A dispatch desk wants to sort requests alphabetically. Both patches pass a sorting test. The dispatch team also needs to preserve the order of urgent requests. Its key metric is time to dispatch. The new order could delay those requests.

Open **Software factory → Project overview → Goals & review**. You can also open it from a new build with a selected folder.

1. Describe what must stay true for customers. Add any key metrics or targets you track. You can leave either field blank. The reviewer estimates the likely goal or metric from your request and the patch. Choose **Use suggestions** after a build to edit and save useful suggestions. A suggestion is never a measured business result.
2. List files that always need your approval, one project-relative path or pattern per line. A folder such as `orders/` protects all of its files. A pattern such as `src/prices.*` protects matching files.
3. Leave automatic application off to approve every change. To allow routine fixes in a trusted local folder, enable **Apply verified low-risk fixes automatically in this folder** and save. The app's edit permissions still apply. In **Ask before edits**, Kaos always waits for approval. Where automatic changes are allowed, select **Require my approval on this build** for an exception.

![Goal, KPI and review settings for the dispatch project](private-workspace/review-settings.png)

**AI review** is on by default for new local Simple and Advanced builds. It can send the request, patch and business context to the first worker's model for one separate review without tools. Keep confidential information out. Turn it off for checks and manual approval only. The settings stay in the local Kaos database and are specific to the selected folder. Updating the settings during a run invalidates permission to apply automatically.

### When Kaos proceeds

For a small change to existing source files, Kaos requires passing project checks, a low-risk assessment with no expected material impact, and a separate acceptance test. That test must fail twice on the original code with an assertion failure and pass twice on the updated code. The normal project, permissions and check comparisons still run before writing. Kaos updates local files only.

### When Kaos asks

If a change may affect a KPI, the reviewer spots a possible defect, or the evidence is weak, Kaos explains why it stopped. Open **Review changes** for the patch and test results. Edit the plan to fix the issue, invite a colleague or approve the patch after checking it yourself. Failed verification blocks application.

Protected paths, detected sensitive changes, unavailable reviews, exceeded budgets, new or removed files and worker-generated smoke tests require a person. Automated application is limited to fresh local desktop builds. Scheduled, issue-linked, resumed, remote and rechecked builds do not inherit this permission. It never authorizes a commit, merge, deployment or release.

## Review a change yourself

![A two-file fix ready for review, with usage and optional connections below it](private-workspace/overview.png)

Suppose a sensor reports the same hour twice. You ask Kaos to prevent duplicate alerts. The resulting build changes how readings are combined and how consecutive hours are counted.

1. Check the folder name and goal. Use **Change folder** to switch projects.
2. Choose **Review changes** to see the tests and file changes. The original files are still untouched.
3. Choose **Apply** only when you are satisfied. You can also leave the build for later or start another build.

![Project checks, acceptance status and the two changed files](private-workspace/changes.png)

If two workers edited the same file and the build failed, **Edit assignments** opens the plan. Give one worker responsibility for that file and review the plan before starting another run. Opening the plan does not retry the build.

## Get a second opinion

Choose **Invite reviewer** on a build awaiting review. The reviewer can inspect the verified changes, comment and endorse. You keep the decision to apply. For progress updates only, choose **Observe**. Use **Evidence** only when you intend to include browser screenshots.

| Where is the reviewer? | What to choose |
|---|---|
| Sitting at this computer | Select **Another browser on this computer**. Create the invitation and open it here. The local link cannot reach another computer. |
| Elsewhere with a browser | Choose **Remote browser** if your administrator has configured a private relay and issuer. Send the link privately. The receiver can open it directly. |
| On a computer with an existing SSH login to this host | Choose **Another computer via SSH**. Send the review port and one-time code privately. The receiver opens **Project overview → Join a review**, supplies the destination and port, connects and enters the code. |

Confirm the full device ID with the reviewer before granting access. Each invitation expires after two minutes. Issuing another replaces the previous code. A review lasts up to an hour. Choose **Revoke** to remove a device or **End review** to disconnect everyone. Closing the panel leaves the review running. Revocation cannot recall information already seen or copied.

## Use your phone

**Phone & messaging** is for starting tasks and responding to permission requests from your own devices. Check the project shown in the pairing panel, especially if another session is already linked. You do not need remote build setup for phone access or a one-build review.

## Run work on a different computer

Only use **Remote builds** when you want another computer to run the work. For example, your project and local model might be on a desktop while you are on a laptop.

1. On the desktop, open **Project overview → Remote builds → Set up this computer**. Choose a trusted folder. Review the proposed model and limits. **Edit build settings** lets you change the project name, model, call limit and two different checks. Make sure the independent test covers the result you need.
2. Choose **Enable project** and confirm the folder, model and tests. Kaos uses your existing SSH login. A packaged Mac or Linux app may add a local launcher in the default profile. Enabling a project does not start a network service.
3. On the laptop, open **Remote builds → Connect a computer**. Enter a display name, your trusted SSH destination and the enabled project name. Choose **Verify and register**. This checks reachability without starting work.
4. Describe the change, choose **Build for review** and confirm the destination. Kaos runs the task in a temporary copy on the desktop. Review the patch there.

If disconnected, check the host before retrying. Kaos never retries a remote build automatically. **Disable project** stops new requests. **Forget** removes a registration on the requesting computer. Re-enabling a project requires registering it again.

Use an SSH account you control. This requires a verified host key, noninteractive SSH access and matching Kaos installations. Kaos does not configure SSH keys or network routes. Custom SSH profiles and separate profiles for desktop and SSH accounts are outside the tested setup.

After staging a browser build and setting a baseline, choose **Start local preview** and **Open preview**. The preview stays on loopback for up to an hour. **Stop local rollout preview** or quitting Kaos closes it.

## Slack teams

The following are messages in your private conversation with the Kaos bot. They require an administrator-configured workspace and project. The project roster controls which projects each user can access.

| Message | What happens |
| --- | --- |
| `project board` | Switch to a project. Use `private` to return to your personal scope. |
| `apps` then `app fix Reproduce the duplicated invoice` | Expand a project template into a reviewable build request. |
| `usage` | Show your reservation and applicable project and workspace allowances. |
| `watch JOB` | Receive a personal link to the current build when browser review is enabled. |
| `confirm JOB DEVICE_ID` | Confirm your browser from the same Slack identity. |
| `leave JOB` | Revoke that browser grant. |

The requester can observe their own build. A different authorized reviewer can inspect the diff. Review of the request before execution and endorsement of the resulting patch are separate decisions.

**Administrator settings.** Assign viewer, builder or reviewer in the `roles` map keyed by Slack member ID. A project role takes precedence, followed by its explicit reviewer list and then the workspace default. Roles never add members. The optional `pool` setting caps shared daily model calls. Each build reserves its full allowance. Reservations reset at midnight UTC. An `apps` entry contains a template with exactly one `{{request}}` placeholder. Enable `browser_review` per project. These are host policy settings. Individual users cannot grant themselves access.

## Promote a deterministic check

With sharing enabled in both scopes, use **rules** in your private DM. Review the check for sensitive project details. Send **offer DIGEST board** to share that check with the project. Chats and examples stay in the source scope.

Another reviewer selects **catalog**, then **inspect-check ID**. **adopt ID** runs a destination proof before installation. The host needs a local proof keyed by the check digest with a relative path, a broken example and two distinct valid examples. Missing proof, conflicting rules and previously retired copies block installation.

A project reviewer can offer an active project check to **organization**. A different reviewer on that project must also be an organization curator to publish it. Each opted-in destination project verifies it locally. Withdrawing an offer prevents future use of that offer. Installed copies continue under the destination project's evaluation and retirement policy.

## Read the results

Expand **Usage and checks** to see project totals. They cover the most recent 100 run records in the selected scope, excluding active and paused runs. Independent acceptance measures passing builds among those configured for final acceptance. Usage per acceptance includes the cost in calls and tokens of unsuccessful runs and runs without acceptance. Subscription calls stay separate from reported API charges. Missing cost or cache data means unknown.

## Release a reviewed branch

Open **Deployments** in the project conversation. [Private GitHub deployments](private-deployments.md) explains the approval, environment checks, rollback and hosting requirements.
