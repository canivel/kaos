[Tutorials](README.md) / Deterministic learning

# Share a design decision across apps

Your first app uses the right label. A second app introduces the spelling you had already ruled out. A scoped text check lets you catch that change directly.

[![Share a design decision across apps](../../website/assets/tutorials/text.webp)](https://www.kaosharness.com/learn/text)

**[Watch the narrated tutorial (0:35)](https://youtu.be/AMWPqHhV3Hw?t=111)** · [Read online](https://www.kaosharness.com/guides/text) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/two-apps)

## Before you start

Create sibling folders Library and Invoices. Start inside Library with the example reading list in index.html. Use public literals only.

## 1. Group the folders

Rename the project Studio and add the invoice folder. The two apps now share project memory.

```
kaos project rename Studio
kaos project add ../Invoices
```

## 2. Remove external fonts

Ask the agent to edit the reading list and replace both external font domains with system fonts. Put each exact domain in backticks.

Send this correction while the original HTML contains both domains.

```
Edit index.html to use system fonts. Never use `fonts.googleapis.com`. Never use `fonts.gstatic.com` either.
```

## 3. Inspect the scope

Check Learning for two active rules. Matching is case sensitive and follows the directory and file extension.

These rules check exact strings in HTML, including comments. They cannot detect every external font service or URLs assembled at runtime.

## 4. Build another app

Start a fresh conversation in Invoices and request a single page invoice tracker. If the draft adds either domain, inspect the repair.

For the saved example, run this replay from the Kaos repository root. It includes an unrelated project as a control.

```
uv run python examples/two-apps/replay.py
```

## Check your result

The repaired HTML contains neither domain. Verify network behavior separately with browser developer tools in offline mode.

Inspect the directory and file extension. A literal rule can also match examples, comments or fixtures inside that scope.
