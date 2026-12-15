# Kaos companion development builds

The iPhone simulator and Android emulator clients connect to one running Kaos Factory build. They use the same local API. This preview requires a trusted development computer. It has no public endpoint, hosted relay, push service or store release.

[Watch a simulated iPhone review](../media/companion.mp4) · [Captions](../media/companion.vtt)

![Two browser results from the same photo retry before and after the fix](../website/assets/factory/companion.webp)

The recording uses a scripted Factory worker, a real Chrome replay against a temporary SQLite database and a simulator test that enters the invitation. The first retry saves two copies. The corrected code reuses one idempotency key and saves one photo. Compare the two screenshots under **Browser evidence**. Open **Build details** to read the diff and record a review. The host then revokes the device. The next refresh clears the screenshots.

## Run the host

Use the same database and Kaos home as the original build. Select an ID with `kaos factory list`, then run `kaos factory companion RUN_ID` in an interactive terminal. The host listens on 127.0.0.1 port 48731. Keep it on loopback. The development transport is plaintext. Do not expose it on your network or forward it to an untrusted device.

Run one of these commands at the host prompt.

| Host command | Access after confirmation |
| --- | --- |
| `invite observe` | Worker states, attempt counts, test verdicts and usage totals |
| `invite review` | Also includes the verified patch, filenames and the ability to record a review |
| `invite evidence` | Review access plus the last before and after screenshots from the first browser scenario on a verified patch |
| `invite control` | Status only until the host hands over control. One device at a time can request a pause or cancellation. |

Before granting review access, check the patch for sensitive data. Inspect both screenshots on the host before granting evidence access. The phone receives at most two JPEG frames. Frames larger than 120 KB are omitted. Use sample data. Paste the single-use invitation into the simulator app within two minutes. Choose **Request access**, type `list` on the host, compare the device ID and type `confirm DEVICE_ID`. For a controller, also type `handoff DEVICE_ID`. A handoff invalidates the previous controller's pending requests.

A new status response replaces the previous action ticket. A ticket is valid for 30 seconds and for the displayed build revision. **Record review** saves an endorsement. Applying changes, opening a PR and merging remain separate actions on the computer. Control operations take effect at worker checkpoints.

Use `revoke DEVICE_ID` to remove access immediately or `quit` to disconnect everyone. Access expires after one hour. Keys live in memory. Closing the app loses the key. A client disconnect clears local access. Revoke on the host to invalidate the device credential. Inspect device events with `kaos factory audit RUN_ID`.

## Build and test

The following commands run from the repository root. Use disposable simulators and a project with sample data.

### iOS

On an Apple silicon Mac with Xcode, start an iPhone simulator with iOS 17 or later. Replace SIMULATOR_ID with its identifier from `xcrun simctl list devices available`.

```sh
out="$(mktemp -d)"
bash mobile/ios/simulator.sh "$out"
xcrun simctl install SIMULATOR_ID "$out/Kaos.app"
xcrun simctl launch SIMULATOR_ID com.kaosharness.companion.dev
```

### Android

Set JAVA_HOME to JDK 17 and ANDROID_HOME to an Android SDK with platform 36 and build tools 36.0.0. Start an isolated emulator. The build script uses a temporary debug certificate, so uninstall the previous preview in the disposable emulator before reinstalling.

```sh
out="$(mktemp -d)"
bash mobile/android/emulator.sh "$out"
adb -s EMULATOR_ID reverse tcp:48731 tcp:48731
adb -s EMULATOR_ID install "$out/Kaos.apk"
adb -s EMULATOR_ID shell am start -n com.kaosharness.companion.dev/.Main
```

The Android preview blocks screenshots. At the end of the test remove the port mapping with `adb -s EMULATOR_ID reverse --remove tcp:48731`.

## What to verify

Try an observer first. The patch should be absent even when the build is ready for review. Revoke the device and check that the next refresh clears the build. Pair a reviewer and inspect the patch. Record a review and verify the checkout is unchanged. Use two controllers to test handoff on a disposable build. Run the repeatable host checks with `python -m pytest tests/test_companion.py -q`.

## Discuss a build

The controller and reviewers can type or use keyboard dictation to send a note. Use `say TEXT` and `notes` in the host terminal. The host retains up to 40 notes in memory for that run. Anyone confirmed as a reviewer or controller during that host session can see the discussion. Observers receive no notes. Workers never receive the discussion as instructions. Only the event type, time and device ID enter the audit log.

## Use an existing private connection

On another trusted computer with an established SSH account and an already verified host key, run `kaos factory connect dev@work.example`, substituting your SSH destination. The command uses [OpenSSH local forwarding](https://man.openbsd.org/ssh.1) for the companion port. It requires the standard SSH port and a working default identity or agent. It ignores local SSH configuration and refuses to accept an unfamiliar host key. Keep both terminals running and follow the same pairing steps on the client computer. Stop the forward with Ctrl+C. Reconnect to the same host if the connection drops.

This is an optional transport for development. Both endpoint computers must be trusted. The host still listens only on its loopback interface. The automated checks cover argument validation, revocation and per-build access. Cross-network testing and a public relay remain open.


## Test a reconnect

[The OpenSSH exercise](../benchmarks/factory/companion_link.py) runs a temporary SSH server on loopback with disposable keys. From a development environment with OpenSSH, Kaos, HTTPX and AsyncSSH installed, run `PYTHONPATH=. python benchmarks/factory/companion_link.py`. The exercise pairs a reviewer, interrupts the forward, changes the build and reconnects. A stale review, a replayed ticket and a request after revocation must all fail. The test uses a single computer. It does not cover a real phone switching networks or a public relay.
