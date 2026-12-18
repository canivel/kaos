# Try Kaos 4.0 on one computer

Use this guide with the development checkout and its Python dependencies. The local relay is an optional preview in Kaos 4.0. The examples run locally without a paid model, a provider account or a cloud deployment.

For an interactive agent, [start a task from your phone](phone-chat.md). The agent uses your normal model budget. The scripted Factory review below runs without a model.

## See a real review

The sample project has a bug. A repeated acknowledgement increments the same counter twice. A scripted worker changes the code, then Factory runs the tests. The phone can inspect the verified change. Applying it stays on your computer.

1. [Build Kaos Review](../mobile/README.md#reproduce-the-simulator-trial) on a disposable simulator or emulator.
2. From the repository root run `PYTHONPATH=. python scripts/review_smoke.py --manual`. The browser opens the build in a temporary Desk. Keep the terminal open.
3. Choose **Pair a device → Review → Encrypted relay → Create invitation**. Leave **Observe** selected instead if you want to share only progress and results.
4. In the iOS simulator enter the port displayed by Factory. On Android, use `adb -s emulator-5554 reverse tcp:48731 tcp:HOST_PORT` and enter 48731. Substitute the actual emulator ID and host port.
5. Paste the whole invitation into Kaos Review. It starts with `k4.` and expires in two minutes. Keep it private. Anyone with the code can request pairing. Avoid synced clipboards.
6. Compare the full device ID and role before selecting **Confirm ID** on the computer. Check the diff, send a note, then choose **Revoke**. At its next refresh the phone should clear the review.
7. Choose **End review**. Press Ctrl+C in the terminal to stop the disposable Desk. It also ends after an hour. Remove the Android mapping with `adb -s emulator-5554 reverse --remove tcp:48731`.

## Test the relay separately

Run `kaos factory relay-check`. Look for `exchange` and `revocation` both reporting `passed`. This sends a random encrypted payload, checks the reply, closes the channel and verifies a new request fails. It does not test a service on the internet.

By default Desk starts a local relay when you request an encrypted invitation. To test a shared service on macOS or Linux, run `kaos factory relay-serve --workspaces 2` in a separate terminal. It prints one assignment per workspace. Copy one assignment before the trial command in a second terminal.

```sh
KAOS_RELAY_GRANT=/path/from/first/terminal/workspace-1.json PYTHONPATH=. python scripts/review_smoke.py --manual
```

Repeat with the other grant in a third terminal. Each workspace has eight channels. Each channel accepts one pending request and waits up to five seconds for a reply. Closing one review should leave the other workspace active. Stopping the service invalidates both grants. Restarting requires new invitations. These grants are temporary files readable by the local account. Two processes running as that user can read each other's grants. Use disposable projects.

## What crosses the connection

The mobile client encrypts the authorization and exact signed request bytes with AES-256-GCM. The matching host connects outward to retrieve requests. It forwards only the existing single-build review operation. The response is bound to the request nonce. Each invitation uses a fresh key. The broker receives opaque credentials, ciphertext, lengths and timing. It can delay or discard traffic. A local process with access to host memory is outside this test.

The host checks pairing expiry, device signatures, sequence numbers and permissions. It rejects requests with a clock difference over 30 seconds. A lost status reply allows a refresh. Review the current build before repeating any other action. [Provider messages](messaging-pilot.md#test-a-webhook) follow a separate path and are readable by the provider.

Public hosting still needs account authentication, subscriptions, network isolation, key rotation, reliable reconnects across networks, abuse controls, capacity tests, a data retention policy and independent security review. Keep the service bound to loopback.
