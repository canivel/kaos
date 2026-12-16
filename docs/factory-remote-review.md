# Review a single Factory build from a second window

**3.11 remote review preview.** Remote access starts only when you invite someone. Use a disposable project for this trial. The recording uses a scripted worker, a real test command and two browser windows on the same computer.

[Watch the local preview on YouTube](https://youtu.be/JhCBqen_GG4) · [Read the captions](../media/remote-review.vtt)

![Verified example showing the change and test](../media/covers/remote-review-cover.jpg)

The example fixes a counter that doubles when a client acknowledges the same message twice. The host wants a second person to check the fix before applying it. The reviewer can see the verified patch and ask what happens when a client reconnects.

For the 4.0 mobile clients, follow the [local encrypted relay trial](local-relay.md). The browser steps below use **Direct**.

## Run the local preview

1. Open Kaos 3.11 or later. In **Software factory**, open an existing build. Use a disposable project for the first trial.
2. Choose **Pair a device**. Select **Review** to share a verified diff, or leave **Observe** selected to share only status. Choose **Create invitation**.
3. Open a private browser window. Use the local address shown in the panel. The review server chooses a separate loopback port. Leave the main desktop address private.
4. Enter a device name and the one-time code, then select **Request access**. A code lasts two minutes. Creating another code invalidates any unused one. A pending request also expires after two minutes.
5. On the host compare the entire device ID on both screens and check the role. Choose **Confirm ID** only when both match. Reject unfamiliar requests. For a remote trial, compare IDs over a separate trusted channel.
6. Open **Review changes** in the second window. Read the diff, then ask a question in the discussion. The host can reply. **Endorse diff** records the revision and device locally. Only the host can apply a patch or publish it.
7. Choose **Revoke** on the host. Check that the next refresh clears the view. **End review** disconnects all devices. Closing the pairing panel leaves the review active. Reopen it from the Factory header.

## Decide what to share

| Role | What the recipient can do |
| --- | --- |
| Observe | Read build state, worker progress, usage and test verdicts. Commands, prompts, project paths, patches and discussion stay private. |
| Review | Also inspect verified file changes, discuss the build and endorse the current diff. |
| Evidence | Also view the final available JPEG from each side of the first browser replay. |
| Control | See progress and discussion. The host must separately choose **Give control** before this device can request pause or cancellation. Only one device can hold control at a time. |

Use a trusted project and trusted participants. Diffs, images and notes can contain sensitive material. All reviewers and controllers see the same discussion, including earlier notes. Revocation stops future requests. It cannot erase copies a recipient already saved.

## Try a trusted SSH connection

Cross-device validation is pending. The preview assumes an existing trusted SSH login and a verified host key. A login can already grant access to the host independent of Kaos. Never grant a shell account simply to share a review.

On the reviewing computer, use the host name and the review port shown in Kaos. For example, if the host displayed port 51321, run the following command.

```sh
kaos factory connect user@host --port 51321
```

Once SSH connects, open `http://127.0.0.1:48731/` in a private window. Stop if the command exits or the local port is busy. Only the review listener should be forwarded. Keep Desk on its own loopback port. Stop the forward with Ctrl+C after revoking access. The command uses OpenSSH with strict host-key checking, no interactive password prompts and no SSH config files.

## Check what happened

```sh
kaos factory audit RUN_ID
```

The [MCP read tool](mcp-integration.md) accepts the same project and run with `remote_audit` set to true. It returns up to 100 recent action names and timestamps. The tool cannot pair a device, hand over control or receive a secret.

## Recover after a disconnection

The viewer refreshes every two seconds. If a request fails, it hides the evidence and retries for roughly 30 seconds. Reopen the SSH forward during that interval to continue. The original tab must stay open. A request that could change the build, including a pause or cancellation, requires a fresh confirmation after a failure.

Open **Recent activity** to see changes since the host confirmed your device. The host keeps the latest 128 changes to build and worker state, test outcomes and pause status in memory. If older activity expired, the viewer reports the gap. A build running in this Desk reports changes on each save. For work running in another process, the host polls saved state once a second. Changes between those polls can be missed.

If access expires or the viewer reloads, request a new invitation. A host may revoke a lost device at any time or choose **End review** to revoke every device. After pairing a new controller, choose **Give control** again.

### What stays on each device

- The viewer creates a non-exportable P-256 private key with Web Crypto. It keeps the key in the current tab. The host receives the public key. The browser signs the exact body of each subsequent request, including the device ID and a strictly increasing sequence number. Replaying an earlier request fails. The private key is never written to Kaos storage.
- The host checks a single-use invitation, the device signature, the role and the build generation. A control request also needs a one-use ticket bound to the reviewed state. Tickets expire after 30 seconds. Endorsements record the verified patch, tree and expiry. They never authorize application or deployment.
- A review lasts at most an hour. A confirmed device expires after 90 seconds without an authenticated request. Hiding the viewer hides evidence and suspends polling. If you return after a long pause, pair again.
- The host checks the running Desk identity, database, Kaos profile and operating system user where available. On macOS it also checks that the current console account owns the running process. Changing the active Kaos session, profile, project or build generation ends access. This preview does not provide organization membership or a cloud account system.
- The host retains its local audit trail. Device keys, invitation codes and notes stay out of the audit. Browser extensions, screenshots and any copies saved by a reviewer are outside Kaos control.

## Validation

To repeat the two-window test, use a development environment with Chrome, Node.js and Kaos development dependencies. From the repository root run the following commands on macOS or Linux.

```sh
npm install --prefix build/review-tools --no-package-lock --ignore-scripts playwright-core
NODE_PATH="$PWD/build/review-tools/node_modules" PYTHONPATH=. python scripts/review_smoke.py
```

This creates a temporary Desk database and project. The test confirms that a pending reviewer cannot see the diff, checks both IDs, verifies that the browser key is non-exportable, and checks that local storage, session storage and IndexedDB are empty. It reads the patch, simulates an offline viewer, reconnects, endorses the diff, sends a note and confirms revocation removes the diff.

### SSH trial on one computer

Install the test server in a temporary dependency directory. This script uses the real OpenSSH client on the machine, a loopback-only SSH server, generated keys and a synthetic test identity. It does not use a personal SSH account.

```sh
uv pip install --target build/ssh-sandbox asyncssh==2.24.2
PYTHONPATH="$PWD:$PWD/build/ssh-sandbox" python scripts/review_ssh.py
```

In [five trials on one Apple silicon Mac](../benchmarks/factory/remote-review-ssh.json), each trial alternated 200 signed requests over loopback with 200 through SSH. Both paths read the same synthetic one-worker build. We excluded the first 10 warmups per path. All five trials rejected a changed host key. Each trial then disconnected both ends of the tunnel, recorded three status changes and restored them in order through a new trusted tunnel. A revoked device lost access in every trial.

| Path | Measured requests | Median of trial medians | Range of trial 95th percentiles |
| --- | ---: | ---: | ---: |
| Direct loopback | 1,000 | 0.970 ms | 1.381–1.851 ms |
| OpenSSH forward | 1,000 | 1.256 ms | 1.779–2.470 ms |

### Response sizes and local timing by role

Run `python -m pytest tests/test_companion.py` and `PYTHONPATH=. python benchmarks/factory/remote_review.py` with development dependencies. The benchmark uses an isolated database, a synthetic four-worker Factory record and a live HTTP listener. Each role makes 10 warmup requests followed by 200 measured requests. The [timer](../benchmarks/factory/remote-review-roles.json) covers request signing and response transfer on one computer with a reused connection. This separate trial used the development environment and a different workload.

| Local request | Response size | Median | 95th percentile |
| --- | ---: | ---: | ---: |
| Observe | 720 bytes | 2.009 ms | 2.742 ms |
| Review with a synthetic diff | 82,694 bytes | 2.909 ms | 3.932 ms |

These measurements exclude browser rendering, the two-second refresh interval and real network distance. Local timing varies with system load.

### Test the preview on two computers

Use two authorized physical computers with a disposable project. Repeat the pairing and SSH trial through a real network interruption. Put each device to sleep separately. Check reconnection before idle expiry and re-pairing after expiry. Switch desktop accounts, lock and unlock the reviewer, revoke a lost device while offline and verify that it cannot recover evidence. Confirm a second project never appears in the viewer or its replay. Record both operating systems, Kaos versions, the step that failed and the elapsed time. Omit the code, host name, project paths and screenshots of private changes.

## Native review preview

The [iOS and Android development clients](../mobile/README.md) use this single-build host. On the simulator trial, Kaos signed each status request, displayed the verified change and cleared the review when the host revoked access. The Android trial also checked a signed note and endorsement. Both trials used a disposable host on the same Mac. Physical devices, notifications, accessibility and recovery across networks remain open.
