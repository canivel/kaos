# Use Kaos away from the Mac

There are two iPhone trials. The [Wi-Fi trial](../mobile/README.md#test-on-a-physical-iphone-over-wi-fi) needs a local network throughout. The [private cellular trial](../relay/README.md) uses the developer connection for setup, then sends encrypted messages over cellular through a hibernating WebSocket relay. Both require a development build.

## What the live relay test covered

A scripted client connected to the deployed Worker and a disposable Desk project. The test rejected invalid and expired grants, resumed a pending permission after reconnecting, applied one approved file edit, rejected a repeated approval and verified revocation. A separate pair of sockets exchanged data in both directions after 70 seconds without traffic. These checks cover transport and authorization. Verifying the iPhone radio path requires a physical device. Confirm the billed duration in Cloudflare analytics.

## Design for ongoing access

- **Mac.** Keep the agent, workspace, credentials, permissions and history on the Mac. It needs to stay awake, connected to the internet and running Kaos. Have it initiate an outbound WebSocket to the relay. Never expose Desk, the model API, the local broker or a filesystem endpoint.
- **Phone.** Pair in person and verify the device ID on the Mac. Store the device signing key in the iOS Keychain with device-only protection. Use short-lived connection credentials separate from the pairing secret. Reconnect over Wi-Fi or cellular. If iOS suspended the app, fetch status before offering another action.
- **Cloudflare.** Use a [Worker on workers.dev](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/) for the trial. This leaves the existing Vercel nameservers alone. Authenticate the two endpoints before routing to one SQLite-backed Durable Object per paired session. Use [WebSocket Hibernation](https://developers.cloudflare.com/durable-objects/best-practices/websockets/) and forward encrypted messages only. Limit connections, frame sizes and rates. Keep payloads and secrets out of logs. Cloudflare can still see connection metadata such as IP addresses, timing and message size.

The current session expires after one hour or 15 minutes without contact. For recurring remote use, separate device enrollment from the live connection. Rotate short-lived credentials on reconnect and check revocation on every new connection. Require a fresh authorization for each action. Keep the device signature, sequence checks and association with the current project, turn and exact request. A reconnect must never resubmit a command or approve a stale request. When a device loses its pairing, require desktop confirmation again.

## Capacity required for one personal trial

The table models the additional load of one event-driven relay. Other workloads share these allowances. Check the account plan, billing period and usage before quoting a cost. Model calls and the Mac are separate.

| Usage | Free allowance | One hour of continuous activity |
| --- | ---: | ---: |
| Worker requests | 100,000/day | 2 WebSocket upgrades plus authentication and reconnects |
| Durable Object request units | 100,000/day | About 362 for two connections and 7,200 incoming frames |
| Durable Object duration | 13,000 GB-s/day | About 461 GB-s for one continuously active object |

The example assumes one incoming frame per second from each endpoint. Cloudflare counts 20 incoming WebSocket frames per Durable Object request unit. One object uses 128 MB for duration billing. Hibernation reduces idle time. These are estimates, not measured usage. Additional CPU, storage and account limits apply.

On Workers Free, compare the trial with the busiest recent day across all existing projects. Reaching a daily limit can interrupt service. Do not automatically upgrade.

On Workers Paid, check the billing cycle, forecast the existing workloads through the end of that cycle and calculate the difference between the bill with the trial and the bill without it. The $5 monthly plan minimum applies once per account. Include Worker CPU time and Durable Object duration as well as requests. If any relevant meter is unavailable, identify it and report a range. Check [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/) and [Durable Objects pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/) before deployment.

## Acceptance checks before using a real project

1. Test pairing and revocation locally. Verify that a second phone cannot read or act on the session.
2. With a disposable project, start a task on Wi-Fi. Switch the iPhone to cellular during a reply. Confirm one task, uninterrupted history and exactly one permission decision.
3. Deny a request, lock and reopen the phone, then stop a different turn. Check that the first decision stays final.
4. Put the Mac to sleep and wake it. Confirm that the phone shows the offline state, recovers the session and never replays a write.
5. Revoke the device during an active connection. Try the expired credentials again. Verify isolation, inspect logs for sensitive data, check usage and remove the trial endpoint when finished.
