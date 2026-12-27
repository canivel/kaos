# Review private messages in Kaos

For a dedicated host serving several Slack members, follow [Run Kaos Software Factory from Slack](slack-factory.md). Use one connection per Slack app. The Desk workflow below routes requests through an operator.

In the local preview, you can ask Kaos to start a task from Slack, WhatsApp, Telegram or Discord. You review the exact message in Desk or on your paired phone before the agent sees it. You can also send a follow-up or request a stop. No account connects by default.

## Try a task without an account

[Run the phone chat test with `--messages`](../mobile/README.md#test-phone-chat). It delivers the same simulated Slack message twice to a temporary project. Kaos shows one request. The test accepts it, checks the separate file permission and verifies the contents of `greeting.txt`. It uses a scripted agent and no model subscription.

| Review in Desk | Review on iPhone |
| --- | --- |
| <img src="../mobile/screens/desk-message.png" width="330" alt="Desk showing a Slack request to summarize the project and its expiry"> | <img src="../mobile/screens/phone-message.png" width="235" alt="iPhone showing a Slack request to edit the greeting, with Accept and Decline controls"> |

You can also run `python -m pytest -q tests/test_chat_channels.py` to exercise all four providers with local events. The tests cover duplicate messages, sender checks, expiry, changes to the active task, unlinking and optional status replies.

## Link a private conversation

Use a dedicated test app. Slack and Telegram can connect directly from Desk. Discord and WhatsApp require an existing trusted HTTPS endpoint that forwards the provider webhook. These are preview connections. Live enrollment and delivery still need testing.

1. Open a disposable project in Desk. Choose an agent and **Ask**, **Plan** or **Read only**. Open **Phone & apps → Link a messaging app**. You can [pair a phone](phone-chat.md) before or after linking.
2. Choose [Slack Socket Mode](#slack-socket-mode), [Telegram long polling](#telegram-long-polling) or a [signed webhook](#test-a-webhook). For a webhook, enter the IDs and credential in the provider table. Use a unique Telegram webhook secret per bot. On Discord, configure a private `/kaos` command with one string option named `command`.
3. Leave replies off for the first test. **Send status replies to this DM** uses the same token for Telegram polling and requires a separate bot or access token for the other methods. For WhatsApp, enter the Graph API version too. Replies can incur provider charges.
4. Select **Link private messages**. For a direct link, wait for **Connected directly**. For a webhook, forward only the displayed `/webhook` route. Preserve the raw body, authentication headers and verification challenge. Set the upstream Host to the displayed loopback address. Keep Desk and the model server private. Relinking assigns a new port.
5. Wait one second. In the linked DM send `start Edit the greeting`. On Discord put that text in the command option. In Desk open **Review**, or on your phone tap **Review Slack message** for Slack. Check the project and message. **Decline message** discards it. **Accept message** starts a new chat with your configured agent and budget. Review any file permission separately.
6. When the agent is idle, send `update Read the greeting back to me` to continue the active chat. While it works, send `stop` to request cancellation. A stop leaves completed edits in place. With replies enabled, `status` and `result` return a short state message. Open Kaos for the actual answer.

Each provider can have one pending action. Review it within two minutes of sending. Changing the active task invalidates that request. Send distinct messages at least one second apart. Each session lasts up to one hour. **Unlink** removes one app. **End phone access** removes the phone. **End all access** closes all links and leaves running work on the computer.

The provider and your forwarder can read incoming text. Keep credentials out of messages. After acceptance, the prompt becomes part of the normal chat history. Status replies exclude prompts, code, filenames and tool output.

## Slack Socket Mode

1. Create a Slack app in a test workspace from the [Kaos manifest](../integrations/slack/manifest.json). Install it and open its Messages tab. The app subscribes to direct messages. Use a separate app so another Socket Mode client cannot receive events intended for Kaos.
2. Under **Basic Information**, generate an app-level token with `connections:write`. Choose **Slack → Socket Mode** in Desk. Enter the app ID, the workspace and sender as `T…:U…`, the bot DM channel ID `D…` and the `xapp-` token. Enter the optional `xoxb-` bot token only if you enable status replies.
3. Keep tokens out of chats. After linking, send `start Summarize the README` to the app. Verify the request in Kaos before accepting. Slack delivery acknowledgments are automatic and cannot approve tasks. See [Slack’s Socket Mode guide](https://docs.slack.dev/apis/events-api/using-socket-mode/).

## Telegram long polling

Use a dedicated bot created through BotFather. Start a private conversation with it. In Desk choose **Telegram → Long polling**. Enter the numeric bot ID, your numeric user ID and the bot token. Kaos verifies the bot and refuses to take over an existing webhook. Polling consumes the bot’s updates including ignored messages. Avoid using a bot that serves other people or another application. See [Telegram’s getUpdates reference](https://core.telegram.org/bots/api#getupdates).

## Test a webhook

Run `python -m pytest -q tests/test_message_listener.py`. The tests use private messages, setup challenges and simulated HTTPS endpoints for four providers. They check for duplicates, bad signatures, rejected writes, uncertain delivery and cleanup. No credentials are needed.

For the separate read-only Factory listener, choose a disposable build with `kaos factory list`, then run `kaos factory message-listen RUN_ID --provider slack`. Use the same database as Desk. Enter the test app and private conversation IDs and webhook secret when prompted. Confirm the project. Post the original JSON with its authentication headers to `http://127.0.0.1:48732/webhook`. The listener accepts only `status` and `result`. A link lasts one hour. Ctrl+C ends it early.

| Provider | Pair with | Reply transport |
| --- | --- | --- |
| Slack | App ID, TEAM:USER, direct channel and signing secret | [chat.postMessage](https://docs.slack.dev/reference/methods/chat.postMessage/) |
| WhatsApp | Phone number ID, sender number, app secret and verification token | [Cloud API messages](https://developers.facebook.com/docs/whatsapp/cloud-api/reference/messages) using the configured Graph API version |
| Discord | App ID, user ID, bot DM channel and public key in hex | [Interaction acknowledgement](https://docs.discord.com/developers/interactions/receiving-and-responding) followed by a [bot DM](https://docs.discord.com/developers/resources/message#create-message) |
| Telegram | Bot ID, private chat ID and webhook secret | [sendMessage](https://core.telegram.org/bots/api#sendmessage) |

`--send` allows real outbound HTTPS requests after a separate credential prompt and confirmation. Use only authorized test accounts. Provider fees may apply. The reply contains build state and counts. A timeout leaves delivery uncertain. The listener does not open a tunnel or register a public URL. Keep it private. Actual enrollment, live delivery and provider limits still need testing.

## Try the offline workflow

The following examples use the programmable test host. These examples operate on sample Factory builds. The Desk workflow above operates on the active chat.

### What happens when a message arrives?

Imagine you are away from the computer building a field notebook. Your last build has two assignments. The following sequence works with each of the four test adapters.

| Private message | What the host can do | What the sender can see |
| --- | --- | --- |
| `start Build a field notebook` | Present the proposal to the local owner | A pending review and expiry |
| `status` | Read the bound build | State, completed assignments and check counts |
| `update Save observations offline` | Ask the owner to add the requirement | A pending review and expiry |
| `stop` | Ask the owner to stop this exact build | A pending review and expiry |
| `result` | Read the latest local outcome | Counts and state without logs or code |

The host can omit any of the three actions that change work. It chooses the workflow for accepted requests. A message cannot grant a tool permission, choose a folder, apply a patch, publish a release or approve another message.

To try the sequence, run `python -m pytest -q tests/test_message_inbox.py`. The tests cover an expired link, a changed build, a disconnected host, a rejected group message, duplicate deliveries after restart, a modified encrypted request and a locally denied stop. They do not contact providers.

## What each adapter verifies

| Service | Tested input | Still required before enabling |
| --- | --- | --- |
| [Slack](https://docs.slack.dev/authentication/verifying-requests-from-slack/) | Signed [direct message](https://docs.slack.dev/reference/events/message.im/) with the paired workspace, app, channel and sender | Installation, webhook challenge, private response delivery and uninstall |
| [WhatsApp](https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/components/) | [Signed webhook](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/) with original text on the linked phone number | Number enrollment, webhook challenge, response rules and costs |
| [Discord](https://docs.discord.com/developers/interactions/overview) | Signed private application command with the linked application and user | Endpoint verification, response deadlines and follow-up authorization |
| [Telegram](https://core.telegram.org/bots/api#setwebhook) | Per-bot secret header over a trusted connection and an original private message | Bot setup, TLS endpoint, rotation and delivery tests |

Provider verification and delivery are separate. The service and gateway can read the incoming text. The simulated mailbox stores encrypted text plus routing digests, state and timestamps. Keys live with the paired test endpoints. The simulator removes the stored payload on delivery, unlink or expiry cleanup. It retains duplicate markers for ten minutes after the deadline. The test uses one local SQLite file. It cannot establish isolation from a hostile database administrator.

Each private conversation maps to one host and project. Messages from the pairing second or earlier are rejected. The prototype uses second-resolution timestamps. Send distinct requests at least one second apart. If the host crashes after consuming a message, check status and submit a new request when necessary. Delivery alone never means a task finished.

### Set limits for each private conversation

The local test host accepts up to 30 new requests per rolling minute per link. It holds up to 20 waiting requests while a host is away. To try different settings, pass `per_minute` and `pending_limit` to `Inbox` on every process that receives messages. Use positive integers. Accepted counts survive process restarts. Retries of the same event and rejected requests do not consume additional capacity.

The host checks the deadline again after verifying the message and obtaining the database lock. An expired reply cannot shorten the minimum time between sends. On cleanup, Kaos keeps inbound timestamps for up to 60 seconds and outbound attempt timestamps for up to 300 seconds to cover the longest supported interval. Unlinking clears those timestamps. No message text is stored in the counters.

## Before connecting real users

Validate provider enrollment, limits and costs with authorized accounts. Test secure host and device enrollment, key rotation, outbound delivery, rate limiting and reconnect after sleep. Review cross-organization isolation and data retention independently. Keep group chats disabled until membership, consent, thread scope and visibility have their own checks. [See the release plan](roadmap/releases-39-41.md#remote-access-from-messaging-apps).

## Inspect an offline link

The developer running the pilot can create an `Inbox` at `message_report.mailbox()` and pass `display_folder=root` when pairing it. This explicitly enables a read-only view for that exact folder. Omit the folder to keep a link private. The host still holds the key. Opening the view cannot renew a link or consume a message.

Open **Software Factory → Build queue → Messaging**. Each connected test adapter shows how many links are active, how many requests are waiting and when the next link expires. If the host misses a request deadline, the sender needs to submit a new request.

![Queue with four offline messaging adapters and a build awaiting review](../website/assets/factory/runner-queue.webp)

Run `kaos factory message-status --cwd .` or call `harness_factory_runs` with `{"cwd":".","messaging":true}`. Both show the same counts, with deadlines in Unix seconds. A folder without exposed links returns `{"messaging":[]}`. Neither view includes sender IDs, message text, project names or pairing keys.

To reproduce the full local handoff, run `python -m pytest -q tests/test_message_factory.py` with the offline sandbox available. Each adapter delivers a signed or authenticated sample request. The test confirms the host decision, runs a scripted editor with real verification, restarts the mailbox and delivers the same request again. The host must keep one build in review and leave the project untouched.

## Find a request awaiting a decision

Open **Factory → Build queue**. A waiting message has yet to reach the host. Once the host receives an actionable request, the provider row shows how many decisions are outstanding and when the first expires. A status query never needs approval.

Run `kaos factory message-status --cwd .` to see the same counts. The optional `review` object contains `count` and `earliest` (Unix seconds). The host keeps the request text and decision ticket in memory. A restart can leave a receipt until expiry. The old request cannot be approved from that receipt. Send a fresh request if the original host session ended.

## Test a private reply offline

Run `python -m pytest -q tests/test_message_replies.py`. Each fixture pairs one private conversation and asks for the current build status. The sender receives only the state and counts. The project name, request, notes, patch and logs stay on the host.

Outgoing replies are off by default. The test host opts in with `Conversation(..., replies=True)`. A poll of `status` or `result` stores one encrypted snapshot until its original deadline. Pass the original route and a local callback to `message_replies.deliver`. You can configure the minimum interval between attempts and the maximum number of tries within the request deadline.

| Local transport result | What happens next |
| --- | --- |
| `True` | The transport accepted the reply. This gives no evidence that a person read it. |
| `Refused(delay=5)` | The transport confirms it declined the reply. Wait at least five seconds before trying again, within the attempt and expiry limits. |
| `Refused()` | Stop trying. |
| Timeout or missing acknowledgment | Delivery is uncertain. Request a new status. |
| Host interrupted during a send | The attempt stays marked as sending until expiry. Kaos will not repeat it. |

The Factory queue, `kaos factory message-status --cwd .` and `harness_factory_runs` with `{"cwd":".","messaging":true}` show the reply counts for explicitly enabled projects. Counts expire with the request. Unlinking drops pending replies. A reply already passed to a transport cannot be recalled.
