[Documentation](README.md)　/　**Desktop**　·　[Project checks](project-checks.md)　·　[Settings](harness.md)

# Get started with Kaos Desktop

[Illustrated tutorial](tutorials/install.md) · [Watch with captions](https://www.kaosharness.com/learn/install) · [All tutorials](tutorials/README.md)

Open a project, choose an agent and describe the change you want. The Changes panel shows the diff and runs your tests. The Learning panel shows project checks and the files where they caught a mistake.

[![Kaos Desktop showing a correction in the Learning panel](../website/assets/digest.png)](https://www.kaosharness.com/#how)

**[Download a build](https://github.com/canivel/kaos/releases/latest)**　·　[Try the AI gateway](../examples/gateway/README.md)　·　[Terminal commands](cli-reference.md)

## Answer a permission request

In Kaos 3.11, **Waiting for your permission** stays above the message box in Simple and Advanced. Review the command or file. Expand **Review details** to inspect the inputs and any proposed diff. **Allow once** approves the current request. **Deny** refuses it. For operations that offer **Always allow**, read the scope before you choose it. An automatic parallel run can cover multiple actions.

Multiple requests appear in order. Choose **Review this request** in the transcript to switch to another pending action. You can scroll through the conversation or keep typing while you decide. If sending a decision fails, the prompt stays available. Reopen the conversation from **Permission needed** in the Advanced sidebar to check whether the request is still pending.

[Watch the 51-second permission tutorial](https://youtu.be/PGj0NBXbY2g) · [Captions](../media/permission.vtt)

![A pending file edit above an unsent message in Simple view](../website/assets/permission.webp)

## Work with a message

Select text in either side of the chat. **Copy** keeps the full Markdown. **Copy code** copies one block. **Quote** adds the selection or whole message to your draft. **Share** lets you review and redact the message before copying, saving Markdown or opening a system share sheet where available.

Choose **Edit** on your own message to revise it in a new conversation. Choose **Fork** to include the selected message. Sending starts the separate chat. Cancel restores the previous draft. The fork uses up to 20 recent messages and 24,000 characters, without copying tools, permissions or attachment data. Both chats use the current project files. Use a separate checkout for isolated file changes.

In a narrow window, Kaos keeps the panel closed when you open a conversation. Use **Panel** to see agents and project details. Press Escape to close the overlay. If a permission request arrives, the panel closes so you can decide without losing your draft.

Paste, drop or choose up to six UTF-8 text files and PNG, JPEG or WebP images. Use at most 6 MiB total and 48,000 text characters. Select a single agent, finish the current turn and send an ordinary message. Use a vision-capable model for images. Support depends on the model and its adapter. The Gemini CLI and Claude Agent SDK adapters currently take text only. Kaos sends the files with the turn and keeps the filenames in the transcript. Replies, provider history and logs may contain information from those files. Review the contents before sending.

[Try the message actions](tutorials/chat-actions.md) · [Attach a log and screenshot](tutorials/paste.md)

## Review a change in chat

After a file edit, Kaos asks the agent to explain what changed, what it tested and how to try the result. If the agent stops after a tool call or says only “Done,” Kaos uses the files changed during that turn to write a short recap. It uses no extra model call. A passing Kaos check covers the matching rule. Run the full project suite separately when needed.

In Simple or Advanced view, expand the file count under the reply to see the files for that turn. Choose **Review changes and tests** to open the current conversation diff. Review the command and choose **Run tests** to execute it. Opening the panel alone runs nothing.

## Verify a customer workflow

In **Software factory**, choose **Browser checks** to replay a trusted local static page in Chrome. Open **GitHub issues** to link a report, reproduce it with your own command and review a draft before sending files. [Follow both workflows](factory-38.md).

In **Learning**, review conflicting checks, see recent repairs and select **Copy to project** to propose a source or settings check elsewhere. [Review the scope](project-checks.md#resolve-conflicting-checks).

## Add a custom MCP server

1. Open **+ → Connectors → Add custom MCP** at the top of the panel.
2. For a private server, connect to its VPN first. Enter a name and the service’s MCP URL or local command. Choose **Add and connect**.
3. For a remote OAuth server, approve access in your browser. If the browser did not open, select **Open sign-in page** in Kaos. You have five minutes. Choose **Cancel** to stop, or **test** on the saved connector to try again.
4. Check the tool count and start a new chat. Type `/connectors` to see which tools the conversation can use.

For a local command, its own program handles sign-in. The built-in Kaos agent reuses saved remote credentials. Agents connected through ACP sign in independently. [Connector details](mcp-integration.md#sign-in-to-a-remote-connector).

## Report a bug

Select **Report a bug** in Settings or beside a chat error. In simple mode, open **Updates**. Kaos opens a GitHub draft with your version and leaves out your chat, logs and files. Describe the steps, expected result and error, then review the public report before submitting. You can also [file a report from a browser](https://github.com/canivel/kaos/issues/new/choose).

## If Claude rejects a model

When Claude rejects a model ending in `[1m]`, Kaos can retry once with the same model’s standard ID. It checks the choices advertised by the agent first. It stops if the agent has already started work or requested permission.

Type `/model` to see the IDs available in this chat. Use `/model ID` to choose one, then send your request again. If the adapter provides no choices, change the model in Claude Code and start a new chat. A model listed by the adapter may still require access on your account.

## Install

**Download.** One file per system, with Python and every dependency inside:

| System | File | Then |
| --- | --- | --- |
| macOS, Apple silicon | `KAOS-macos-arm64.dmg` | open it, drag Kaos to Applications, open Kaos |
| macOS, Intel | `KAOS-macos-x86_64.dmg` | the same |
| Windows | `KAOS-Setup.exe` | run it; it installs for your user and adds `kaos` to PATH |
| Linux | `kaos-linux-x86_64` | `chmod +x` it, then `./kaos-linux-x86_64 app` |

Download from the [official site](https://www.kaosharness.com/download) or [GitHub releases](https://github.com/canivel/kaos/releases/latest).

**Mac installation.** The [download page](https://www.kaosharness.com/download) recommends a build when the browser provides enough information about your Mac. Both choices remain available. Detection runs locally and never starts a download. Both current disk images and their apps are signed with Developer ID and notarized by Apple. In Apple menu → About This Mac, choose the Apple silicon download for an M-series chip. Use the Intel download only if the processor is Intel. The Intel version can trigger a [Rosetta compatibility warning](https://support.apple.com/en-us/102527) on Apple silicon.

If macOS could not verify an earlier copy of 3.7.0, quit Kaos, download the new disk image and drag Kaos into Applications. Choose Replace, eject the disk image and open Kaos from Applications. This requires a new installer even if the version number matches. The automatic update cannot replace the outer app signature. If the warning persists, check the downloaded file against `SHA256SUMS` on the release and follow [Apple’s guidance](https://support.apple.com/en-us/102445). Keep Gatekeeper enabled.

On Linux the app opens in your browser. Windows is experimental. The Windows installer is unsigned and SmartScreen may warn. Automatic regression validation uses a temporary AppContainer. Ordinary shell commands and manual test runs are unsandboxed. See [Windows regression checks](project-checks.md#windows-regression-checks). [Windows details](harness.md#windows).

The PyPI package may be older than the desktop release. To run the latest checks from Python, use the [source installation steps](../README.md#get-the-desktop-app).

```bash
pip install 'kaos-harness[desktop]'
kaos doctor fix      # checks this computer and installs what is missing, after asking
kaos app
```

## What you need

Kaos brings no model of its own. It needs two things on the computer:

- **Git.**
- **An agent to think with**, signed in by you: Claude Code, Codex CLI or
  Gemini CLI, or an API key. Kaos never reads or stores the sign-in.

While either is missing, the home screen shows a "Before you start" card with
an Install button per item. `kaos doctor fix` does the same in a terminal and
asks before each install.

## First run

Four steps, about a minute:

1. **Choose your agent.** The ones found on this computer can be selected. The
   Kaos agent is the default: Kaos's own loop and tools on a model you choose.
2. **Choose how Kaos works.** The models in the order you want them (Kaos
   moves to the next when one hits its limit), a second agent for review if
   you want one, the learning mode and the permission mode.
3. **Read how learning works** and choose how many lessons a conversation may
   add.
4. **Start.**

Everything here can be changed later in Settings.

## Try a correction

Open the [JavaScript weekly digest](../examples/digest/README.md). In **Changes**, confirm that the command is `npm test`. Ask the agent to fix delivery to people who unsubscribed. Inspect the new test file under **Changes** and its results in **Learning**. In review mode, choose **Enable** to use the check automatically.

[![Kaos runs the test again after an agent repair](images/digest-repair.png)](project-checks.md#behavior-tests)

Choose **Check session changes** to run active checks again. Regression tests require a sandbox and a project test command. Exact text checks work on any supported text file. [See the examples and limits](project-checks.md).

## Run several models on one task

[Watch the dashboard walkthrough with GPT and Claude](https://youtu.be/jOm61-NxBro) · [Try the sample project](../benchmarks/parallel_agents/README.md)

Select **Parallel agents** below the message box. Choose two to six workers from the Kaos models available on this computer. You can choose a model more than once. The selection applies to the next message.

For example, open a project with separate modules for latency, alerts and email redaction. Choose GPT, Claude and GPT again. Ask for the changes in the order you want to assign them.

> Finish the incident dashboard. Calculate p95 latency, group open alerts by service and remove customer email addresses before display. Give each module to a different worker. Run the project tests.

![Two GPT workers and one Claude worker editing separate modules in Kaos](assets/parallel-agents.png)

The first model plans the work and takes the first assignment. If the plan is unusable, Kaos asks a different selected model to plan when available. A task that cannot be separated safely can run with one worker. Each worker consumes provider quota.

**Ask** requests approval for the entire parallel run, including commands and automatic repairs. **Auto** starts immediately. **Read only** and **Plan** prevent a parallel edit. Workers have separate project copies. Kaos rejects a patch that touches files outside its assignment when the plan lists specific files.

The **Agents** tab shows the model, file assignment and status for each worker. Expand a report to see what happened in that copy. A test can fail there while another worker is still implementing a dependency. Check the combined result after Kaos applies the changes. If a test command is configured and fails, the lead gets one repair attempt. Without a saved test command the run shows **Changes untested**. Open **Advanced → Changes**, enter a command and click **Run tests** to save and run it. Use <code>/undo</code> to roll back a completed run.

**Simple** keeps chat, agents, approvals, warnings and Stop visible. **Advanced** restores tool activity, history, diffs, settings and the other panels. Switch at any point without restarting the task. Kaos remembers the view.

## Software factory

**New build** starts in Simple on first open. Type a goal and choose **Plan and build**. This authorizes edits and commands in temporary copies of the displayed folder. **New folder** starts an empty project under `~/Kaos Projects`. The planner and workers use your configured model and the existing budget settings. Review results before applying changes. [Try the calculator](https://kaosharness.com/docs#simple-build).

Review the [run plan](factory-results.md) before starting. It shows the preview target, verification and missing local tools. Set up the missing software and choose **Check again**, or skip the preview. A project can pass its tests while its launch remains unverified. Simple previews supported projects automatically while the build is open. Clear **Preview supported projects** before starting to skip execution. Review any skipped checks, try the app and open **Build details** for the patch.

Switch to **Advanced** for manual controls and Auto-detect. Choose **Patterns → Create pattern** or **Suggest plan → Save plan as pattern**. [Reuse the steps in another project](factory-patterns.md). The forecast examples live under **Patterns → Data Science**.

Kaos can run up to six assignments in separate copies of a trusted local project. Independent workers start together. A worker that depends on earlier work gets those patches before it starts.

[Watch the narrated walkthrough](https://www.kaosharness.com/#factory) · [Try the festival project](../examples/festival/README.md) · [Use the CLI](cli-reference.md#kaos-factory)

1. Open **Software factory** in the sidebar or on the Simple home screen. Choose a folder, describe the result and enter your project test command.
2. Write the assignments or choose **Suggest plan**. The planner shows the model and elapsed time. Expand **Live activity** for read requests and token counts. You can close Factory and return while the planner works, or choose **Stop** to keep your draft. Review each assignment and select a model. Give each worker separate files. Choose **Check assignments** to find explicit requests to edit an existing test. Use **Revise assignment** to point the worker to a new file and include it in the test command. [Follow the example](tutorials/preflight.md). Select **After 1** and **After 2** on worker 3 if it needs both patches.
3. Under **If this worker fails**, select a model to allow one automatic retry. Kaos uses a fresh copy with the same prerequisites. You can use the same model, a different model or leave **Stop on failure** selected.
4. Add an optional **Acceptance test** for a worker. Kaos leaves the command out of the worker prompt. If it fails, the replacement can try again. A **Final acceptance test** can check a feature that requires all the changes. Kaos runs it and each worker test on the combined patch after the project suite passes. A failed combined test blocks Apply.
5. Approve commands and choose **Start build**. Workers share the conversation budget. Each assignment has a 30-step limit across attempts. Planning has a separate conversation budget. The daily limit applies to both.
6. Open an attempt for its test output. Review the combined patch and proposed checks. **Apply** writes the patch locally. You decide when to commit, open a pull request or deploy. If the project or active checks have changed, rerun the plan.

After two applied builds change the same qualified call in different files, Kaos can propose a check for review. [Inspect the two builds and flag a false alarm](learning-310.md). A repeated correction alone cannot activate this rule.

For work confined to one file, start the assignment with a separate sentence such as `Edit only src/checkout.py.` Kaos compares the actual worker patch with that path and rejects extra files. A list, an indirect instruction or a sentence that specifies additional edits does not establish this single-file restriction. Inspect the complete patch before applying.

![Festival build with a failed acceptance test, a successful replacement and two saved checks](images/festival-factory.png)

### What the festival example verifies

Two gates sync scans for A17, B42 and A17. The first patch ignores adjacent duplicates. It still counts three guests. The acceptance test expects two. Kaos rejects that patch and gives a replacement worker the original code. With the corrected count, the board shows 798 spaces left in an 800-person venue.

The walkthrough uses scripted worker edits so you can see the failure and retry. The scheduler, offline commands, proof and later repair run in Kaos. In the [model benchmark](../benchmarks/factory/README.md), a local model writes the edits.

Kaos checks changed files against active project rules. When a check fails, the worker gets the failing example and can repair the edit. After combining the patches, Kaos reruns the suite in a fresh offline copy. It checks each eligible new regression test against the original and combined versions. The same labeled assertion must fail twice before the fix and pass twice afterward. A passing test alone cannot establish a new rule.

**Automatic** activates accepted checks on apply. **Review first** sends new checks to Learning for approval. **Off** skips learning and replay. The test command still has to pass. Existing checks can receive credit from independent before-and-after repair trials, even when a build is blocked. A failed or discarded build cannot add a new check to project memory.

### Choose a model from past results

Set **If this worker fails** to a different model. Enter a worker acceptance command. Enable **Choose between these two models using past acceptance results**. This is optional. Learning must be on. The worker shows its first choice, the reason, and the past counts. The other model can take one retry.

Kaos looks at up to 100 recent applied or failed builds in this project. It matches the exact acceptance command and the first recognized task category (repair, refactor, tests, documentation or general implementation). A model gets one observation per build at most. A success needs a passed attempt in an applied build. An acceptance exit code of 1 counts as a miss, which can include a broken test command. Interrupted attempts, mixed model responses, known substitutions, learning-off runs and provider errors without an acceptance result are excluded.

Both models need two trials each. Kaos computes `(passes + 1) / (trials + 2)` and switches when the alternate leads by at least 0.15. A model with two passes from two trials scores 0.75. One pass from two scores 0.50. These scores describe past results for this project. If you substantially change the test, give it a different command to separate old results.

### Pause and resume

Click **Pause** during preparation or worker execution. Active assignments finish, including their approved retry. Kaos saves their patches and holds new assignments. A build with all workers finished can still pause before verification. Open the build later and choose **Resume build**. Inspect the saved commands and the folder before approving. The [CLI](cli-reference.md#kaos-factory) can pause a foreground build from a second terminal.

After an unexpected exit, Kaos can restore a 3.7 build that saved its initial snapshot. It restarts unfinished workers with their prerequisites in fresh copies. It cannot restore a live shell or in-flight model call. Previously recorded usage counts. Original or tighter budget limits are required. If the project tree, permissions, configured models, learning mode, verifier or check set changed, review the changes and start a new plan. Interrupted apply operations require manual inspection. Checkpoints stay in the local Kaos database.

After resuming, Kaos repeats combined verification and checks eligible [coverage extensions](project-checks.md#extend-a-factory-check). Review and apply are still separate decisions.

### Current limits

- macOS needs sandbox-exec. Linux needs a working bubblewrap installation. On Windows, workers use file tools and the verifier runs in AppContainer. Select a model available to the built-in Kaos agent. External agent programs cannot act as factory workers.
- Kaos uses local snapshot copies. Ignored dependencies such as `node_modules` and `.venv` are absent. Choose a test runner available on PATH. The sandbox restricts command writes and networking. It does not isolate all file reads. Model requests still go to the provider you selected. Use trusted repositories and review the command.
- The plan must have no circular dependencies. If a prerequisite fails, its dependents stay blocked. Permission denials, cancellation and exhausted budgets stop work without reassignment. Overlapping patches, edits to recognized existing test paths, binary patches and failed checks block delivery. Edit the plan and retry. Acceptance commands run in separate copies. Test files in the project are visible to workers. Keep independent assertions in existing test paths and review changes to the runner.
- **Stop build** cancels agent work. An offline test already running can take up to 30 seconds to finish. Reviewable builds survive a restart. Use Pause to save work. Stopped builds need a new run. Recent builds contain local patches and test output. No cloud workers, background scheduling or automatic publishing are included.

[Factory design and remaining work](roadmap/software-factory.md) · [Local benchmark protocol](../benchmarks/factory/README.md)

## Dictate a message

Click the microphone in either message box, or focus the box and press **Ctrl Shift M** (**⌘ Shift M** on macOS). In builds with local dictation, the first click offers to download the multilingual Whisper Tiny model from Hugging Face, about 78 MB. Kaos verifies the download and stores it under the Kaos home directory. Click again to record up to one minute. Click to stop or press Escape to discard the recording. Edit the transcript before sending.

In both local and browser dictation, the composer corrects “ask chaos to run tests” to “ask Kaos to run tests.” It leaves phrases like “chaos engineering” and filenames like `chaos.py` alone. This spelling rule applies to new speech. It never rewrites the text you already typed. Review ambiguous words before sending.

Local dictation processes audio on this computer and removes the temporary recording. Sending the resulting text shares it with your selected coding models. If you run from source, install <code>whisper-cli</code> on your PATH or set <code>KAOS_WHISPER_CLI</code>. You can set <code>KAOS_WHISPER_MODEL</code> to an existing compatible model file. Where local speech is unavailable, supported browsers can use their own speech service after confirmation. That option may send audio to the browser provider.

## A conversation

[Paste files and try a different prompt](tutorials/conversation.md) · [Watch the walkthrough](https://youtu.be/H14E-wJdXck)

- **Home** lets you choose a folder, adjust agent, permission and learning settings, and edit a quick task before sending it.
- **Replies** appear as they are written. Each tool call is one row with its
  output.
- **Permission requests** are cards: Allow, Always, or Deny. "Always" saves a
  rule for that command in this project. A deny rule wins in every mode.
- **Stop** with `esc` or the stop button. Typing while the agent works queues
  your message for the next turn.
- **Changes** (right panel) lists changed files with the diff, runs the
  tests, and undoes the last turn.
  If the model connection fails after an edit, Kaos keeps the files in place.
  Run `/diff` to inspect the session. Use `/undo` before starting another turn
  to restore the working files to their state just before that request.
  This also discards manual edits made since the request began. Git commits
  and the staging area are separate. Run your tests again if you keep the edits.
- **Learning** (right panel) shows the rules in use for this project, the
  pass rate with and without memory, and a feed of everything the learning
  loop did and why. Each item can be overruled.
- **Slash commands** work in the composer: `/plan` then `/go`, `/undo`,
  `/diff`, `/model`, `/budget`, `/commit`, `/pr`, `/lessons`, `/team` and the
  rest. `/help` lists them.

Select **Finish** after the agent stops to end the session. If learning is
enabled, Kaos opens the Learning panel. In review mode you choose **Accept**
or **Reject** for each proposed entry. Kaos also reviews idle conversations
after three minutes, when you start another in the same project, and when you
close the app.

## Software updates

**Upgrading from Kaos 3.x or 4.0 to 4.1.0 requires the [full installer](https://www.kaosharness.com/download).** This release adds dependencies for WebSockets and QR codes. A small application update cannot install them.

1. Finish any running tasks. Open **Settings → Software updates** and click **Check now**.
2. Choose **Get the installer** and download the build for your computer. If the button is unavailable, use the download link above.
3. Quit Kaos and replace the application. Keep your existing Kaos data directory.
4. Reopen Kaos and confirm version **4.1.0** in Settings. You can leave automatic updates enabled.

For the previous 4.0 release, we verified that the Mac upgrade from 3.14.7 preserved the automatic update setting, learning mode, interface preference and call budget across a restart.

Open **Settings → Software updates**. In Simple mode, select **Updates** on the home screen. The switch takes effect immediately. Close the panel when you’re done.

- **Update automatically** is on by default in packaged desktop builds. Kaos checks GitHub for a stable desktop release shortly after startup and every six hours while open. A compatible update contains the Kaos application code and interface. It reuses the installed Python runtime, dependencies and native tools.
- **Restart to update** appears at the top right of Home, chat and a saved Factory result when the native desktop app has verified a compatible update. Starting in 3.14.6, click it to close the current window and launch the new version. Kaos reopens your project, chat history, panel and unsent text or your saved build. It waits for your next message before resuming the conversation. The restart never submits your draft or reruns a build.
- Finish active work and permission requests first. Stop running previews, finish dictation and send or remove attachments. Save or discard unfinished Factory plans. If Kaos blocks a restart, resolve the message and click again. A temporary local file carries your view and draft to the next launch and is removed when read.
- On older versions, quit and reopen the app when **Update ready** appears. In browser mode stop the local app process and start it again. Refreshing a tab does not restart the process.
- Turn the switch off to keep the **Update available** badge without automatic downloads. This also discards an update waiting for the next launch. **Check now** refreshes availability. Use **Download update** to stage a compatible version yourself.
- **Get the installer** appears when the release requires different bundled components or has no compatible application package. Choose the full installer for your platform. Source and pip installations can check manually and stay under your package manager’s control.

Kaos verifies a signed application package before staging it and again when it starts. If the new interface cannot start, close and reopen Kaos to return to the last working application. This fallback does not restore project files or databases. The installed native launcher may show its original version in the operating system. Check the version inside Kaos.

## Which build am I running?

The foot of the sidebar shows the version, the commit it was built from and
that commit's date, for example `Kaos 3.0.0 · bbd7b87 · 2026-12-11`. The
terminal client shows it on its top line and `kaos --version` prints it. A
copy run from a checkout adds "+ local changes" when files were edited.

## The terminal client

```bash
cd your-repo
kaos chat                 # asks before edits and commands
kaos chat --plan          # look and propose first; /go builds it
kaos chat -p "fix the failing test" --verify "pytest -q"    # no window; exit code is the outcome
kaos chat --continue      # the most recent conversation in this folder
```

A full-screen client: the transcript with one line per tool call, permission
questions inline with the diff, `/` for commands, `@` to attach a file,
`shift+tab` to change the permission mode, `esc` to stop, `ctrl+b` for the
panel with memory, changed files and pending lessons.

## Costs and limits

- **Usage** is recorded per conversation: tokens in and out and the model that
  answered. A model used through a sign-in counts against your plan, so Kaos
  shows tokens and calls and never a made-up bill.
- **A budget** is a ceiling you set (`/budget 2m`, `--budget '$5'`, Settings).
  Kaos stops between model calls when it is reached. Only you can raise it.
- **Cheaper calls on Claude Code.** Add `reuse_session: true` to a
  `claude_code` model in `kaos.yaml` and Kaos keeps one conversation open with
  the model, so the earlier part is read from the service's cache. It is off
  by default until a full comparison has measured it.

## Review the effect of a check

Open **Learning → Project checks**. The original validation shows why Kaos learned a check. The independent tests show whether later repairs improved results, left them unchanged or caused failures.

![A format check retired after three regressions](images/check-retirement.png)

With **Ask me first**, choose **Keep** or **Retire** when three consecutive measured sessions show regressions. **Automatic** retires the check locally. **Restore** starts a new evaluation period. Review any failing edit in the diff. Disabling a check leaves the code and test files in place.

[See how Kaos compares the two edits](project-checks.md#how-kaos-evaluates-checks)

## Where things are kept

| What | Where |
| --- | --- |
| Conversations, the journal, memory | `~/.kaos/kaos.db`, one SQLite file |
| Your order of models, permission rules, hooks | `~/.kaos/` |
| A team's shared memory | the team's own private repository |

The app talks to a server on your own machine only. It binds to loopback and
every call needs a token made for that launch.

## Teams

In **Team**, create or join a private team and link the project. With automatic learning and sharing, Kaos sends new check definitions to the team space when a conversation ends. A teammate’s next conversation imports them. For a repository team, commit the files in `.kaos/team/memory/` with your changes. Commit any generated test with the code in either setup.

Open **Learning** to see the author of a shared check and any failures on your machine. You can disable a check locally. Use **Team → Forget** to remove it for the team.

[Configure checks and review what gets shared](project-checks.md#sharing-a-regression-test-with-a-teammate) · [Replay the automatic workflow](../examples/team-board/README.md#replay-automatic-sync) · [Watch the original manual workflow](https://www.kaosharness.com/#team)

We tested the handoff between separate checkouts. A comparison of task success rates with and without team memory has not yet run.
