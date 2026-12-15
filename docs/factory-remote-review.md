# Review a single Factory build from a second window

**3.11 development preview.** This workflow runs from the development checkout. It is absent from the 3.10 installer. The recording uses a scripted worker, a real test command and two browser windows on the same computer.

[Watch the local preview](../media/remote-review.mp4) · [Read the captions](../media/remote-review.vtt)

![Verified example showing the change and test](../media/covers/remote-review-cover.jpg)

The example fixes a counter that doubles when a client acknowledges the same message twice. The host wants a second person to check the fix before applying it. The reviewer can see the verified patch and ask what happens when a client reconnects.

## Run the local preview

1. Open the development build of Kaos. In **Software factory**, open an existing build. Use a disposable project for the first trial.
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

The review lasts at most one hour and ends if the build generation or project changes. Reloading the viewer loses the in-memory credential. The host can revoke a lost device or restart Kaos. The viewer requests current status every two seconds. During an interruption it hides evidence and retries for roughly 30 seconds. It does not replay control requests.

## Validation

To repeat the two-window test, use a development environment with Chrome, Node.js and Kaos development dependencies. From the repository root run the following commands on macOS or Linux.

```sh
npm install --prefix build/review-tools --no-package-lock --ignore-scripts playwright-core
NODE_PATH="$PWD/build/review-tools/node_modules" PYTHONPATH=. python scripts/review_smoke.py
```

This creates a temporary Desk database and project. The test confirms that a pending reviewer cannot see the diff, checks both IDs, reads the patch, simulates an offline viewer, restores the latest snapshot, sends a note and confirms revocation removes the diff.

Run `python -m pytest tests/test_companion.py` and `PYTHONPATH=. python benchmarks/factory/remote_review.py` with development dependencies. The benchmark uses an isolated database, a synthetic four-worker Factory record and a live HTTP listener. Each role makes 10 warmup requests followed by 200 measured requests. The timer covers response transfer on one computer with a reused connection.

| Local request | Response size | Median | 95th percentile |
| --- | ---: | ---: | ---: |
| Observe | 672 bytes | 0.581 ms | 0.714 ms |
| Review with a synthetic diff | 82,646 bytes | 0.737 ms | 0.877 ms |

These measurements exclude browser rendering, polling intervals, SSH and network latency. Before publication, validate two physical computers, protected transport, session expiry through sleep, network loss, replay, account changes and lost-device recovery. The viewer currently reloads the latest snapshot after a connection interruption. Ordered replay of missed events remains open.
