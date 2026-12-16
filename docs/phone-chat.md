# Start a Kaos task from your phone

In the Kaos 4.0 local preview, your computer runs the agent and keeps the files. The iPhone simulator or Android emulator shows the same conversation, live activity and permission requests. Sending a task uses your configured model and budget. Checking progress makes no model calls.

## Pair a project

1. [Install Kaos Review](../mobile/README.md#reproduce-the-simulator-trial) on a dedicated simulator or emulator. Keep the client in the foreground.
2. Run `kaos app` from the development checkout. Choose a test folder and an agent. For this exercise, use **Ask** mode. You can also pair in **Plan** or **Read only**. Existing restrictions still apply.
3. In the desktop chat select **Phone → Create phone invitation**. From the home screen, **Phone** starts with a blank conversation in the selected project. Pairing an existing conversation shares recent messages, which can include private data.
4. On iOS enter the port shown by Kaos. For Android, run `adb -s emulator-5554 reverse tcp:48731 tcp:HOST_PORT` using your emulator ID and the desktop port. Enter 48731 in the app.
5. Enter the entire private `k4.` invitation. It expires in two minutes. Avoid synced clipboards. Compare the full device ID on both screens. If it matches, select **Confirm matching ID → Open active chat** on the computer. Reject any other device.

## Make a change and check it

Create a file called `greeting.txt` containing `Hello world` in the test folder. On the phone select **New task**, type the following and tap the up arrow on iOS or **Start task** on Android.

> In greeting.txt, replace Hello world with Hello from Kaos. Read the file back and tell me what changed.

Follow the agent activity on both screens. When Kaos asks for permission, tap **Review request**. Check the file name and proposed change. Choose **Allow once** for this edit or **Deny**. If you already answered on the computer, the phone cannot change that decision. Large requests and parallel runs need desktop approval.

| Check the edit | Ask a follow-up |
| --- | --- |
| <img src="../mobile/screens/phone-approval.png" width="265" alt="iPhone showing the greeting diff, Allow once and Deny"> | <img src="../mobile/screens/phone-chat.png" width="265" alt="The local agent confirms the edit and answers a follow-up in the same chat"> |

When you see **Ready**, ask “What changed? One sentence, no tools.” Use **Tasks** on iOS or **Open** on Android to return to an earlier conversation in this pairing. New tasks have separate chats and share the same files, agent and permission mode. Messages go to the assigned agent. You can follow worker activity in the thread.

## Stop work or disconnect

**Stop** cancels the running turn. It does not undo completed edits. **Phone → End phone access** on the computer revokes the device and leaves work running. On Android, remove the test mapping with `adb -s emulator-5554 reverse --remove tcp:48731`.

One pairing covers one device, one project and up to 20 conversations including the first. The app refreshes recent activity every one to two seconds in the foreground. Access ends after 15 minutes without contact or one hour from pairing. Reconnect with a fresh invitation after expiry or an app restart. Use the desktop for full history, slash commands, persistent grants and messages over 3,200 UTF-8 bytes.

This trial uses a local encrypted relay. For a [physical development iPhone on the same Wi-Fi](../mobile/README.md#test-on-a-physical-iphone-over-wi-fi), use the separate test build. For [the private cellular trial](../relay/README.md#test-a-private-deployment), use the dedicated relay and the same development app. Background notifications remain planned. Keep Desk and the model ports local.
