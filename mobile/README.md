# Kaos Review on iOS and Android

These development clients support [live chat and new tasks](../docs/phone-chat.md) from Desk and single-build reviews from Factory. They use disposable credentials and require host confirmation. The desktop keeps the workspace and the authority to apply changes.

| iOS simulator | Android emulator |
| --- | --- |
| ![Factory review on iOS](screens/ios-review.webp) | ![Factory review on Android](screens/android-review.webp) |

## Try the local relay

[Open a disposable Factory review](../docs/local-relay.md). The same invitation field accepts direct codes and encrypted relay codes beginning with `k4.`. Compare the device ID on both screens before confirming. To repeat the automated trial, add `--relay --interrupt --away` to either probe below. Check the pending, review, interrupted, recovered and revoked screenshots.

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

## Revoke access while the app is in the background

Use a disposable simulator or emulator. Add `--away` to the probe for that platform. The probe opens Settings on the iOS simulator or returns to the Android home screen. It leaves the client process running.

After two seconds for pending requests to settle, the host checks for six seconds of silence. It revokes access and brings the same task back to the foreground. The client must request status once. Inspect the revoked screenshot. It should ask for another invitation and show no build, diff or notes. Restarting the app would discard its key and miss the return path.

This check covers a change in visibility on a local connection. Physical sleep, network changes and push delivery need separate testing.

## Check a lost reply

Repeat the simulator commands above with `--interrupt`. The local probe deliberately discards a reply after Factory has processed the request. The client hides the old review, requests status again and displays the current build. The probe records the interrupted and recovered screens. A status refresh cannot send a note or act on a build.

On a disposable Android emulator, combine `--interact --interrupt`. The probe opens the endorsement dialog, backgrounds the client and returns to the build. The dialog must close. The probe then confirms a fresh endorsement, sends a note and drops the note receipt. It counts one endorsement and one note at the host. If delivery is uncertain, read the discussion before sending anything again.

For larger text, increase the simulator's text size and repeat the review. The iOS view stacks assignment labels and actions at accessibility sizes. Android labels the progress indicator and uses the system text scale. You can use a keyboard with dictation to draft a note, then review it and tap **Send note**. The keyboard provider controls how keyboard dictation processes audio. The separate **Dictate** button in Kaos requests microphone permission for on-device recognition.

These trials cover a dropped response on the local transport. Physical sleep, changing networks, VoiceOver, TalkBack, live microphone input and background notifications still need device tests.

### What happens to a note if the connection drops?

The draft stays in memory for this paired session. A successful receipt clears the matching text. If you edited the draft while waiting for a receipt, the new text stays in the editor. Closing the client, losing access or disconnecting can discard an unsent draft.

If a receipt is lost, read the discussion after reconnecting. If the note already appears, choose **Review resend → Keep draft** on iOS or **Send note → Back** on Android. You can edit the draft or clear it yourself. Status checks never send your note.

![Android asking before sending an unconfirmed note twice](screens/android-resend.webp)

The Android interruption test tries the same note again, chooses **Back**, and confirms that the host received one note. For the iOS session code on a development Mac, run these tests from the repository root.

```sh
PYTHONPATH=. python mobile/receipt_probe.py
swiftc mobile/ios/KaosReview/Session.swift mobile/ios/DraftChecks.swift -o ./draft-checks
./draft-checks
```

The first test drops a real receipt on a disposable loopback host and checks the surviving draft, a different note and revocation. The second covers editing the text before the first receipt arrives. Neither test exercises the iOS confirmation dialog on a physical phone.

### Test the iOS confirmation in the simulator

![iOS offering to keep the draft after a lost receipt](screens/ios-resend.webp)

Use the disposable iPhone simulator from the first exercise with English controls. Keep the simulator in the foreground. Generate the Xcode project again if you added the UI test since your last build.

```sh
(cd mobile/ios && xcodegen generate)
BUILD=$(mktemp -d)
SHOTS=$(mktemp -d)
xcodebuild -project mobile/ios/KaosReview.xcodeproj -scheme KaosReceiptProbe \
  -configuration Debug -sdk iphonesimulator -destination "id=$SIMULATOR_ID" \
  -derivedDataPath "$BUILD" build-for-testing
xcrun simctl install "$SIMULATOR_ID" "$BUILD/Build/Products/Debug-iphonesimulator/KaosReview.app"
PYTHONPATH=. python mobile/probe.py ios "$SIMULATOR_ID" "$SHOTS" \
  --interact --interrupt --ios-ui-build "$BUILD"
```

Factory accepts the note and the probe discards the reply. The test waits for the note to appear in the discussion, chooses **Keep draft** and checks that the text is still editable. The host counts one note and one endorsement. Compare `ios-declined.png` and `ios-revoked.png` in the screenshots folder. Revocation should clear the note and review.

#### Check the review at both text sizes

Run the exercise again with `xcrun simctl ui "$SIMULATOR_ID" content_size accessibility-extra-large`. Return the disposable simulator to its default size with `xcrun simctl ui "$SIMULATOR_ID" content_size large`. After typing, **Done** dismisses the keyboard and leaves the text in place. Only **Send note** sends it.

The test audits the initial review and returns to the same viewport after declining a resend to audit the changed review. It also measures the rendered note while scrolled into view. A separate test checks the pixel measurement against high and low contrast controls. This measurement assumes light text on a flat, dark background.

**Open accessibility check** · During a separate audit after scrolling to the bottom, Xcode flagged static text contrast and possible missing accessibility labels. The captured report showed a different scroll position from the visible screen. The note itself measured 15.5 to 1. Repeat the scrolled audit on a device, navigate through each message with VoiceOver and confirm the resend options are announced before distribution.

## Dictate a review note

1. Pair with Review access and scroll to **Discussion**. Start a note by typing a few words.
2. Choose **Dictate** if the phone offers local speech recognition. After granting microphone and speech permissions, tap **Dictate** again to begin. If access is denied or recognition is unavailable, keep typing.
3. Choose **Finish dictation** to finish speaking or **Cancel dictation** to discard the recording. Some recognizers finish automatically after silence. Moving the app to the background cancels dictation.
4. Check the appended text. You can edit it or delete it. Only **Send note** submits the text. If the response was lost, review the discussion before resending.

Kaos requests [on-device recognition on iOS](https://developer.apple.com/documentation/speech/sfspeechrecognitionrequest/requiresondevicerecognition) and uses the [Android on-device recognizer](https://developer.android.com/reference/android/speech/SpeechRecognizer#createOnDeviceSpeechRecognizer(android.content.Context)) on supported devices running Android 12 or later. It provides no cloud speech fallback. The discussion protocol has no audio attachment. The transcript must fit in a single note of up to 480 characters. The tests use synthetic transcript text and denied permissions. They do not measure microphone quality.

### Repeat the permission checks

Use disposable simulators only. Run the ordinary build and pairing tests above first. Set IOS_ID and ANDROID_ID to the dedicated simulator identifiers. The commands revoke microphone access for the test client. They never grant it.

```sh
python mobile/transcript_checks.py
xcrun simctl privacy "$IOS_ID" revoke microphone com.canivel.kaos.localreview
xcodebuild -project mobile/ios/KaosReview.xcodeproj -scheme KaosReview \
  -destination "id=$IOS_ID" -parallel-testing-enabled NO test
adb -s "$ANDROID_ID" shell pm revoke com.canivel.kaos.localreview android.permission.RECORD_AUDIO
adb -s "$ANDROID_ID" shell pm set-permission-flags com.canivel.kaos.localreview android.permission.RECORD_AUDIO user-fixed
python mobile/probe.py android "$ANDROID_ID" /tmp/kaos-review-shots --interact --interrupt --denied
adb -s "$ANDROID_ID" shell pm clear-permission-flags com.canivel.kaos.localreview android.permission.RECORD_AUDIO user-fixed
```

Check that the iOS denial test passed without skipping. The Android test requires an emulator with an on-device recognition service and the English controls. It enters a draft, requests dictation with permission denied, verifies no note was sent, then sends the typed text. It simulates a lost receipt and declines a duplicate.

## Test phone chat

[Pair a live Desk chat](../docs/phone-chat.md) for an interactive session. The following automated tests use disposable projects, a scripted agent and real file operations. Run from the checkout with the test dependencies installed. Use separate devices so the probe leaves your own pairing intact.

For iOS, boot a disposable simulator and set `SIMULATOR_ID`. This test starts a task, approves an edit, denies the next edit and stops a follow-up.

```sh
(cd mobile/ios && xcodegen generate)
xcodebuild -project mobile/ios/KaosReview.xcodeproj -scheme KaosChatProbe \
  -destination "id=$SIMULATOR_ID" -derivedDataPath /tmp/KaosChatBuild \
  -parallel-testing-enabled NO build-for-testing
xcrun simctl install "$SIMULATOR_ID" /tmp/KaosChatBuild/Build/Products/Debug-iphonesimulator/KaosReview.app
PYTHONPATH=. python mobile/chat_probe.py "$SIMULATOR_ID" /tmp/KaosChatBuild
```

On Android, install the debug app as above. Run `PYTHONPATH=. python mobile/chat_probe.py "$EMULATOR"` to start a task and approve its edit. Both tests check the file on disk.

## Test on a physical iPhone over Wi-Fi

Use a development iPhone paired with Xcode, a private Wi-Fi network and a disposable Desk project. The physical trial uses a separate bundle identifier. The default build keeps its simulator transport. The [internet relay plan](../docs/phone-relay-plan.md) describes what remains before you can leave the local network.

1. Boot and unlock the iPhone. Use a development team with an existing profile that covers the phone and the test app. Set `DEVICE_ID` and `TEAM_ID` locally.
2. Build and install the development app from the repository root.

```sh
(cd mobile/ios && xcodegen generate)
xcodebuild -project mobile/ios/KaosReview.xcodeproj -scheme KaosReview \
  -configuration Debug -destination "id=$DEVICE_ID" -derivedDataPath /tmp/KaosPhone \
  -sdk iphoneos CODE_SIGNING_ALLOWED=YES CODE_SIGN_STYLE=Automatic \
  CODE_SIGN_IDENTITY="Apple Development" DEVELOPMENT_TEAM="$TEAM_ID" \
  PRODUCT_BUNDLE_IDENTIFIER=com.canivel.kaos.phonepreview \
  INFOPLIST_KEY_CFBundleDisplayName="Kaos Remote" \
  INFOPLIST_KEY_NSLocalNetworkUsageDescription="Connect to the encrypted Kaos trial on your Mac over Wi-Fi." \
  SWIFT_ACTIVE_COMPILATION_CONDITIONS='DEBUG KAOS_PHONE_TRIAL' build
xcrun devicectl device install app --device "$DEVICE_ID" /tmp/KaosPhone/Build/Products/Debug-iphoneos/KaosReview.app
```

3. From a local development harness with a running Desk, call the following helper. Use a real private IPv4 address assigned to the Mac's Wi-Fi interface. The context owns the temporary listener. Bound it to one hour and exit on disconnect.

```python
import asyncio
from mobile.phone_trial import connect

async def test_iphone(desk, conversation, wifi_address, device_id):
    async with asyncio.timeout(3600):
        async with connect(desk, conversation, wifi_address, device_id) as host:
            while desk.phone.host is host and host.connected:
                await asyncio.sleep(1)
```

4. The helper transfers a single-use invitation and a temporary TLS certificate through the paired developer connection, then opens Kaos Remote. Allow Local Network access. In Desk click **Check ID** and confirm only when the IDs match. The client pins the certificate for this trial. No device-wide trust changes are needed.
5. Follow the [greeting edit](../docs/phone-chat.md#make-a-change-and-check-it). End phone access in Desk when finished. Closing the app discards the device key, so start a fresh trial to connect again.

Only encrypted requests for one client at `/v1/relay/send` reach the local broker. The test helper binds the selected private address. Keep Desk and the model on loopback. Never forward the test port to the internet.
