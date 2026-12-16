# Kaos private cellular trial

The Mac runs Desk and the model. The Worker accepts an outbound WebSocket from each device. One Durable Object joins those two sockets for a temporary session. The iPhone trial requires a cellular path even when the phone and Mac share Wi-Fi for installation. This is a development build.

## Access and expiry

- The Mac keeps the P-256 issuer key outside the checkout. The Worker receives the public verification key in `VERIFY_KEY`. Each upgrade requires a signed room, role and expiry. The Worker checks the grant before allocating a Durable Object.
- Only the two endpoints receive the AES key and single-use Desk invitation. The developer connection transfers them directly to the iPhone. Pairing still requires comparing the device ID and confirming in Desk.
- The relay forwards encrypted frames and a one-byte refresh signal. A refresh signal can only request another authenticated snapshot. The Mac checks each device signature, sequence, current task and permission request. The client refreshes status after a disconnect and never automatically repeats a write.
- The relay does not persist prompts or replies. It retains socket metadata and sets one expiry alarm. Cloudflare can observe connection metadata and traffic patterns. Session access ends after 15 minutes without contact or one hour from launch. Restarting the app requires a new invitation.
- Use **End phone access** to revoke the pairing. End an active task separately. An offline Mac cannot execute work. Push notifications and permanent device enrollment are outside this trial.

## Test locally

Use Python development dependencies with websockets 15 or later, and Wrangler 4. From the checkout root, use a temporary key for local tests.

```sh
TRIAL=$(mktemp -d)
export TRIAL
PUBLIC=$(python -c 'from mobile.cloud_trial import create_key; import os, pathlib; print(create_key(pathlib.Path(os.environ["TRIAL"]) / "owner.pem"))')
wrangler dev --local --config relay/wrangler.jsonc --ip 127.0.0.1 --port 37921 --var "VERIFY_KEY:$PUBLIC"
```

In a second terminal, set `TRIAL` to the same private folder and run `PYTHONPATH=. python mobile/cloud_probe.py ws://127.0.0.1:37921/v1/link "$TRIAL/owner.pem"`. The test uses its own temporary project and a scripted agent. It checks invalid grants, reconnects across a pending decision, verifies an actual file edit and rejects a stale approval. The idle pause tests continuity. It cannot prove how Cloudflare billed the idle interval.

## Test a private deployment

The trial uses a dedicated Worker with a SQLite-backed `Pair` namespace, a single public key binding, disabled logs and no custom DNS. The local Wrangler configuration deliberately has no account credentials or production endpoint. After deploying, run the same probe with the approved `wss://` address and the corresponding Mac key. Confirm the existing scripts and namespaces remain intact.

Install the [iPhone development build](../mobile/README.md#test-on-a-physical-iphone-over-wi-fi). Use `mobile.cloud_trial.connect(desk, conversation, url, key_path, device_id)` in the disposable test harness. The iPhone accepts the generated Kaos trial hostname pattern and checks the cellular interface before accepting each reply.

1. Keep the phone unlocked and connected to Xcode until the app opens. Confirm the matching IDs in Desk.
2. Check the **Cellular only** label and wait for **Ready**. Leave Wi-Fi range or switch Wi-Fi off. The Mac must remain online.
3. Start a task to change the line in `greeting.txt` from `Hello world` to `Hello from Kaos`. Review the change and tap **Allow once**. Check the file on the Mac.
4. Lock and reopen the phone, then ask what changed. Check that the conversation resumes without a duplicate edit. End access on the Mac.

## Cost controls

The Worker uses [WebSocket Hibernation](https://developers.cloudflare.com/durable-objects/best-practices/websockets/). It stores the role and expiry in socket attachments. No intervals run in the object. The Mac sends change hints and the foreground phone checks access at least every two minutes. The single-hour trial bounds usage per pairing. A continuously busy relay can still incur overages on a shared account. Compare account-wide requests, CPU time and Durable Object duration against the [published allowances](https://developers.cloudflare.com/durable-objects/platform/pricing/) before expanding the trial.
