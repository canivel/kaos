# Kaos Review on iOS and Android

These development clients connect to the existing single-build Factory review host through a local connection. They use disposable credentials and require host confirmation. The desktop keeps the workspace and the authority to apply changes.

| iOS simulator | Android emulator |
| --- | --- |
| ![Factory review on iOS](screens/ios-review.webp) | ![Factory review on Android](screens/android-review.webp) |

## Try a build

1. Start a disposable Factory build. Choose **Pair a device** and **Review** on the computer running Kaos. Keep the invitation private. It expires in two minutes.
2. Make the host's local port available on the simulator's loopback address. The iOS simulator shares the Mac's local connection. For an Android emulator, run `adb -s emulator-5554 reverse tcp:48731 tcp:HOST_PORT`. Replace the emulator serial and host port with your test values.
3. Enter the local port and invitation in Kaos Review. The host displays a pending request. Check that the device is yours before confirming.
4. Check the verification status. Expand **Changes** on iOS or **Review changes** on Android to inspect the verified diff. Send a short note. Endorsing a change records support for that revision. The owner still needs to apply it.
5. Revoke access from the desktop. The next status request clears the review. On Android, remove the test mapping with `adb -s emulator-5554 reverse --remove tcp:48731`.

**Limitations** · The host listens on loopback. Use a trusted local connection. Do not publish the listening port. There is no public relay, mobile account, push service or background task. The apps hold keys in memory. Reopening after an app restart requires another invitation. A failed state-changing request requires a fresh status check and manual review. Physical devices, signed upgrades, assistive technology, voice input and sleep recovery require separate testing.

## Reproduce the simulator trial

Use dedicated test devices. The probe runs a disposable Factory job with a scripted edit and real verification. The probe creates its own local host, invites the QA app, confirms the device, waits for signed status updates and revokes it. Its temporary invitation never belongs to a personal project.

Run these commands from the checkout with Kaos development dependencies installed. Choose an empty screenshots folder and substitute your own disposable simulator IDs. The probe uses a debug-only fixture stored in the simulator's private app folder.

### iOS

Install Xcode and XcodeGen. Boot your simulator. The project is configured for an unsigned debug build in the simulator.

```sh
mkdir -p /tmp/kaos-review-shots
(cd mobile/ios && xcodegen generate)
xcodebuild -project mobile/ios/KaosReview.xcodeproj -scheme KaosReview \
  -configuration Debug -sdk iphonesimulator -destination "id=$SIMULATOR_ID" \
  -derivedDataPath /tmp/KaosReview-build build
xcrun simctl install "$SIMULATOR_ID" /tmp/KaosReview-build/Build/Products/Debug-iphonesimulator/KaosReview.app
PYTHONPATH=. python mobile/probe.py ios "$SIMULATOR_ID" /tmp/kaos-review-shots
```

### Android

Use JDK 17, Gradle 9.4.1 and Android SDK 36. Boot a dedicated emulator. Set `ANDROID_HOME` to your SDK and add its platform tools to your path.

```sh
mkdir -p /tmp/kaos-review-shots
(cd mobile/android && gradle :app:assembleDebug)
adb -s "$EMULATOR" install -r mobile/android/app/build/outputs/apk/debug/app-debug.apk
PYTHONPATH=. python mobile/probe.py android "$EMULATOR" /tmp/kaos-review-shots
```

Compare both screenshots per platform. The review should show one finished assignment and a note from the host. After revocation there should be no diff, review controls or discussion. See the [single-build protocol and access roles](../docs/factory-remote-review.md).

On a fresh Android emulator with standard display settings, add `--interact` to the probe command to exercise the endorsement confirmation and a signed note. The probe targets only controls in the QA app and checks both actions on the disposable host. It never applies the patch.

## Check a lost reply

Repeat the simulator commands above with `--interrupt`. The local probe deliberately discards a reply after Factory has processed the request. The client hides the old review, requests status again and displays the current build. The probe records the interrupted and recovered screens. A status refresh cannot send a note or act on a build.

On a disposable Android emulator, combine `--interact --interrupt`. The probe opens the endorsement dialog, backgrounds the client and returns to the build. The dialog must close. The probe then confirms a fresh endorsement, sends a note and drops the note receipt. It counts one endorsement and one note at the host. If delivery is uncertain, read the discussion before sending anything again.

For larger text, increase the simulator's text size and repeat the review. The iOS view stacks assignment labels and actions at accessibility sizes. Android labels the progress indicator and uses the system text scale. You can use a keyboard with dictation to draft a note, then review it and tap **Send note**. The app does not request microphone access. Keyboard providers control whether voice input is available and how audio is processed.

These trials cover a dropped response on the local transport. Physical sleep, changing networks, VoiceOver, TalkBack, dictation with permissions denied and background notifications still need device tests.

### What happens to a note if the connection drops?

The draft stays in memory for this paired session. A successful receipt clears the matching text. If you edited the draft while waiting for a receipt, the new text stays in the editor. Closing the client, losing access or disconnecting can discard an unsent draft.

If a receipt is lost, read the discussion after reconnecting. On iOS, tap **Review resend** to check whether to send the unchanged note again. On Android, tapping **Send note** again opens a confirmation. Tap **Back** if the note already appears. Status checks never send your note.

![Android asking before sending an unconfirmed note twice](screens/android-resend.webp)

The Android interruption test tries the same note again, chooses **Back**, and confirms that the host received one note. For the iOS session code on a development Mac, run these tests from the repository root.

```sh
PYTHONPATH=. python mobile/receipt_probe.py
swiftc mobile/ios/KaosReview/Session.swift mobile/ios/DraftChecks.swift -o ./draft-checks
./draft-checks
```

The first test drops a real receipt on a disposable loopback host and checks the surviving draft, a different note and revocation. The second covers editing the text before the first receipt arrives. Neither test exercises the iOS confirmation dialog on a physical phone.
