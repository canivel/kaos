# How a font decision carried over to a second app

[Watch the 64-second recording](https://www.kaosharness.com/assets/two-apps.mp4) · [See the prompts](prompts.json) · [Read the checker](../../kaos/harness/checks.py)

[![KAOS flags two Google Fonts domains in the new invoice app and requests a repair](../../docs/images/two-apps.jpg)](https://www.kaosharness.com/assets/two-apps.mp4)

The developer asked for a reading list. The agent built it in a single HTML file with a Google Fonts stylesheet. That adds a third-party request on page load. We wanted the app to use system fonts offline.

> Edit index.html to use system fonts. Never use `fonts.googleapis.com` or external fonts in our apps. Never use `fonts.gstatic.com` either.

KAOS found the two strings in the original HTML and verified that the edit removed both. **Learning** showed two active exact text checks for `**/*.html`. We then opened an empty folder for a different app and started a fresh conversation.

> Build an invoice tracker with three sample invoices and a Mark paid button. Use a single index.html with polished typography.

The agent added Google Fonts again. KAOS reported the first match for each rule on lines 7 and 8. The agent removed three links and switched the CSS to system fonts. Both checks passed on the next scan in the same turn.

| Files from the recording | First draft | After the edit |
| --- | --- | --- |
| Library | [Google Fonts on lines 8–10](library-before.html#L8-L10) | [System font stack](library-after.html#L11) |
| Invoices | [Google Fonts on lines 7–9](invoices-before.html#L7-L9) | [System font stack](invoices-after.html#L8) |

## Replay the same edits without a model

From a checkout of KAOS with its dependencies installed, run the following command from the repository root.

```sh
uv run python examples/two-apps/replay.py
```

The [replay](replay.py) uses the four saved files as agent outputs. It runs the KAOS session, learning, scope selection, failure reporting and repair logic in a temporary directory. It verifies that the first prompt for the second app contains neither domain. Only a failed check triggers the recorded repair. A control runs the same invoice draft in an unrelated project. No check is inherited there and the draft stays unchanged.

## Try it with your own agent

1. Create two empty folders, `Library` and `Invoices`. From inside Library, run `kaos project rename Studio` and `kaos project add ../Invoices`. This groups two app folders under one local KAOS project. You can use separate Git repositories.
2. Open Library in KAOS Desktop with automatic learning on. Use the first [prompt](prompts.json), or copy [the recorded first draft](library-before.html) to `Library/index.html`. If your agent already used system fonts, the recorded draft gives you a real violation to correct.
3. Send the correction above. Open **Learning** and check that both entries are active. In review mode, enable each one.
4. Open Invoices in a new conversation. Send the invoice prompt. An agent that uses system fonts immediately will pass without a repair. If the domains appear, inspect the failure and the next scan.

A project groups folders explicitly. Other projects keep separate memory. Matching is case-sensitive and includes comments. A check on an HTML file does not scan a separate CSS file. These two checks cannot rule out every third-party font service or a URL assembled at runtime.

## Verify the result in the browser

We captured the actual drafts during selected KAOS Desktop sessions using GPT-6.1 Terra. We shortened waits and enlarged the prompts and diagnostics. During setup a prompt that only stated a preference got an acknowledgement without an edit. The recorded correction explicitly asks for a file change. We also retried after a local Git snapshot lock. KAOS needs an actual before-and-after change to save these checks.

We tested the generated files separately in Chromium with HTTP requests blocked. Both original drafts attempted a Google Fonts stylesheet request. Neither corrected app attempted an external HTTP request on load. In the invoice app, marking INV-001 paid changed the paid total from $3,200 to $5,600. To repeat this manually, open each file in a fresh browser profile with the Network panel set to Offline and caching disabled. The initial files can contact Google if you open them online.

The network results are a separate browser test. KAOS performed the two source checks locally. Generating and repairing the apps used the coding agent.
