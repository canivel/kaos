# Run Kaos Software Factory from Slack

**Private preview for one trusted host and one Slack workspace.** Use the development checkout for this guide. The desktop messaging link is a separate [operator workflow](messaging-pilot.md).

Mia and Leo are working on a whiteboard. Mia clicks Undo. Leo’s card disappears. Their original test counted two remaining cards, so the bug passed. Their new test checks which cards remain.

Mia asks Kaos about the bug in her personal DM. She switches to the board project and sends a short build brief. Leo reads that brief in his own DM and approves a build. Kaos runs both tests in an isolated copy. An operator reviews the patch on the host before writing anything to the project.

## What each person can see

| Data | Personal | Project |
| --- | --- | --- |
| Chat context | One Slack member | Each member has a separate conversation, even in the same project |
| Build brief | The requester reviews it | The requester and designated reviewers can read it |
| Connector results | Approved personal resources | The same approved resources are available to each project member. Each reply goes to the requesting DM |
| Checks | One personal checkout and database | A separate project database with optional import of reviewed team checks |
| Patch, logs and evidence | Trusted host operator | Trusted host operator |

**Private means separated from other members within Kaos.** Slack retains DMs according to workspace policy. The host administrator controls the machine, key and databases. The configured model receives chat prompts or the work required for a build. Use a separate account and machine for work the operator must never see.

## 1. Reproduce the bug locally

From the private Kaos checkout, use the project’s Python environment with the router, connectors and test dependencies installed. You need Git, Node.js with its test runner and a supported offline sandbox. The replay uses recorded edits and synthetic Slack identities. No Slack account or model calls are needed.

```sh
export PYTHONPATH="$PWD"
python examples/slack-factory/replay.py
python examples/team-board/sync.py
```

The first command runs two submissions through the Slack inbox, a second reviewer and Factory. Look for `failed` followed by `review`. The second command reproduces the same bug in two local Git checkouts and exercises a shared regression check.

## 2. Give Slack access to a test workspace

1. Create a dedicated app at [Slack API](https://api.slack.com/apps) from the [Kaos manifest](../integrations/slack/manifest.json). Install it in the intended workspace. Check the bot permissions [im.history](https://docs.slack.dev/reference/scopes/im.history/) and [chat.write](https://docs.slack.dev/reference/scopes/chat.write/). The app subscribes to direct messages sent to it.
2. Under **Basic Information**, copy the app ID. Create an app-level token with `connections:write`. Under **Install App**, find the bot token. Keep both credentials on the host. Never put them in Slack messages, Git or a command line.
3. Copy the workspace ID from the Slack web URL after `/client/`. Use **Copy member ID** in each authorized person’s profile. For a single locked DM, record its channel ID beginning with D.
4. Stop any Desk link or competing socket listener for this app. [Socket Mode](https://docs.slack.dev/apis/events-api/using-socket-mode/) opens an outbound connection. No inbound webhook or hosted relay is required.

## 3. Configure a personal folder and a team folder

Run the host under a dedicated OS account on a trusted machine. Use a fresh path for the example. This command creates two independent copies of the whiteboard, a [policy](../examples/slack-factory/policy.json) and a [model config](../examples/slack-factory/host.yaml).

```sh
python examples/slack-factory/setup.py "$HOME/kaos-slack-pilot"
cd "$HOME/kaos-slack-pilot"
export KAOS_HOME="$PWD/home"
```

Edit `host.yaml` to point at your own running local model and its model ID. Leave `harness.learning` set to `review`. Keep the host free of unrelated skills, hooks, secrets and connector credentials. The example does not install a model.

Edit `policy.json`. Replace ADEMO, TDEMO, UMIA and ULEO throughout the file. Use the generated absolute paths. Every folder must exist, use its resolved path and stay outside the state directory and all other checkouts.

- For a **personal pilot**, keep only your ID under `members`. Put your checkout under `personal` with your ID as the key. Set `projects` to `{}`. Optionally set `channels` to `{"UYOURID":"DYOURDM"}` to restrict delivery to your exact DM. You review your own builds.
- For a **team pilot**, keep both members. Leo is the designated reviewer for Mia. Add another authorized reviewer if Leo also needs to submit work. A member with no personal checkout can still chat privately.
- For **existing projects**, give each scope its own clean checkout. Choose two different commands that test a basic result and an independent requirement. Only administrators configure paths, commands, the model and build limits. A project with no root can offer chat and resources only.

Validate the policy, then start the service. Validation checks settings and paths. The actual build preflight also checks the sandbox and pins the project, rules and plan.

```sh
kaos factory --db operator.db --config host.yaml slack-host --policy policy.json --state state
kaos factory --db operator.db --config host.yaml slack-host --policy policy.json --state state --serve
```

Enter the app token and bot token at the hidden prompts. Leave the process running. Send `projects` to the app’s **Messages** tab. No response? Check the Slack installation, app and team IDs, member list, DM binding and other socket clients. Group messages, threads, file uploads and edits are ignored.

## 4. Try it from two DMs

Send each line as a separate message. Replace ID with the full request ID Kaos returns.

| Who | Message | Result |
| --- | --- | --- |
| Mia | `private` | Selects her personal scope |
| Mia | `ask How can I test Undo with two authors?` | Uses her recent personal chat. No tools run |
| Mia | `projects` | Lists only her available projects |
| Mia | `project board` | Opens a separate board conversation |
| Mia | `build Edit only board.js. Undo the requesting author's last card. Preserve other authors' cards and the original array.` | Creates a request for 15 minutes. Only the explicit brief goes into the plan |
| Leo | `project board` then `requests` | Finds pending submissions |
| Leo | `review ID` | Reads the brief, requester and call ceiling |
| Leo | `approve ID` or `decline ID` | Starts one verified run or discards the request |
| Mia | `status ID` | Reads the result and host run ID |
| Either | `checks` | Lists active checks for the current checkout |
| Either | `new` | Clears the current Kaos chat context. Slack history, checks and builds stay intact |

For a solo test, stay in `private`, send the build brief and run the review and approval commands yourself. Use `help` to see commands. Changing the checkout or active checks requires a new request. After a host restart, review the brief again before approving. A failed test leaves the original files unchanged.

## 5. Let people read an approved connector resource

Register a trusted read-only MCP connector in the host account. Confirm the connector supports resources. For the development [example server](../tests/fixtures/echo_mcp_server.py), the account needs an enabled connector named `echo` and the following entry inside the desired project or personal definition.

```json
{"resources": {"note": {"connector": "echo", "uri": "notes://today"}}}
```

Restart the service. Send `resources`, then `read note`. The example returns “ship the connectors”. Check the same alias from a different scope. Access should fail unless the administrator enabled it there too.

The DM selects a fixed alias. It cannot supply a URL, tool name, command or credentials. The response goes directly to Slack and is excluded from the model chat. Use a minimally privileged service identity. A resource available to a project can be read by every member of that project.

## 6. Inspect the patch and decide what Kaos learns

A result of `review` means verification passed. On the host, use the **Factory run ID**, which is different from the Slack request ID. Set RUN_ID to that value. Use `state/personal-UMIA.db` with the real member ID and the personal folder for the solo example.

```sh
DB=state/project-board.db
kaos factory --db "$DB" --config host.yaml show "$RUN_ID"
```

Inspect the diff, commands, results and any proposed checks. Only if the patch is correct, run the following locally.

```sh
kaos factory --db "$DB" --config host.yaml apply "$RUN_ID" --approve
kaos lessons --db "$DB" --cwd "$PWD/board" ls
```

If a check was learned, inspect its evidence with `kaos lessons --db "$DB" --cwd "$PWD/board" show "$CHECK_ID"`. Accept or reject that specific ID with the same command and `accept` or `reject` in place of `show`. A build may produce no reusable check. Ordinary chat does not silently become a policy.

For [team checks](../examples/team-board/README.md), review the test and definition in Git. Set `sync` to true only on the project that should import reviewed definitions. Update the host checkout from the reviewed branch. Kaos imports eligible checks when listing checks and preparing a build. Imports exclude prose lessons, personal transcripts and permissions. Turning off import stops future sync. Review existing active entries separately. Company-wide promotion is planned.

## Operations and limits

- The example reserves four model calls per approved build against the requester's daily allowance. One question reserves one call. Reservations reset at midnight UTC and unused reservations are not refunded. This is a request budget, not a provider billing guarantee.
- Messages wait up to two minutes for processing. Each sender has at most twelve waiting events and four pending briefs. A long build can delay that sender. Work is serialized per build scope. Delivery failures can leave an uncertain receipt. Check status before submitting again.
- The host stores the last three chat exchanges per member and scope. Inbox text, context and pending briefs use authenticated encryption with a local key. Routing metadata, Factory databases, patches and logs require host and disk protection. Event records expire after a day. Job metadata expires about 30 days after the review deadline. The Factory databases have separate retention.
- A local [routing test](../examples/slack-factory/load.py) checked 5,000 simulated members across ten projects and rejected 5,000 duplicate deliveries. The test used no live Slack requests or model calls. Production capacity, distributed failover and enterprise identity management remain [roadmap work](roadmap/teams.md#slack-and-software-factory).

## Revoke a Slack member on the host

Run these commands from the same directory as the pilot, with the same state folder. The first shows the revoked members and the last 50 audit events. The second permanently blocks a member in this host state. Replace MEMBER_ID with the Slack ID you verified.

```sh
kaos factory --db operator.db slack-access --state state
kaos factory --db operator.db slack-access --state state --revoke MEMBER_ID --approve
```

The host discards that member’s pending requests, waiting messages, review records and conversation history. It checks active model calls, connector reads and builds for revocation every half second. Inspect interrupted runs locally. A message already sent or work already performed elsewhere cannot be recalled. Remove the member from the policy and DM bindings as well. Restarting with the old policy cannot restore their access.

Set `history_days` in the policy to an integer from 1 to 90. The default is seven days. The local audit retains action names, timestamps, Slack member IDs and request IDs for up to 90 days with the host running. It excludes message text. Protect the state folder and Factory databases separately. Revoke the Slack tokens when retiring the integration.

## What we tested

One operator used two real Slack accounts on one host. The requester submitted the whiteboard bug. Kaos refused self-approval. The reviewer could not open the request from their private session. In the board project, approval failed until they opened the brief. After approval, local Qwen4 generated a patch in one model call with 180 input and 121 output tokens. The size check and independent board tests passed. Both accounts could see the result in Slack. We compared the original file with the fixture and confirmed it was unchanged.

The reviewer could not submit a second build with themselves as the only reviewer. Each account had its own private history. After revocation, the reviewer’s local chat context was gone and the requester’s remained. The host ignored further commands from the revoked DM, including after restart. The pilot ended with only the original DM enabled.

This exercise measured one small bug. We still need independent human reviewers, real concurrent teams, identity-provider changes and recovery from a host outage.
