# Build a workflow around your project

[Watch the 59-second walkthrough](https://youtu.be/wC7Viu3uAiQ) · [Captions](../media/modules.vtt)

The field researcher needs to record a wildlife sighting without a signal. If she closes the app in the middle of the survey, she needs her last observation back. The Mobile pattern covers restarting an app. It cannot tell you what a valid observation looks like. You can define that part yourself.

## Define the work

1. Open **Software Factory → Advanced** and select your project folder. Enter “Build a field survey app that records wildlife observations offline. Restore the last observation after a restart.”
2. Open **Patterns → Create pattern**. Name it **Offline field surveys**. Enter `field survey` as a match phrase. Leave the phrases empty if you only want to select the pattern yourself.
3. Name the first step **Survey design**. Ask the worker to define the observation fields. Enter **A usable observation form** as the expected result and **Record a sighting with no signal** under **What to verify**.

![The survey pattern with its own role, output and review criteria](../website/assets/factory/workflow-edit.webp)

You can also choose **Make a copy** on a bundled pattern, or **Save current plan** after asking Kaos to suggest assignments. Remove any names, secrets and file paths you do not want reused. Use `{{goal}}` in the assignment text for the new request.

## Reuse one part of another workflow

Choose **Mobile · Application state** and **Import step**. Review the copied assignment and select **After 1**. The second worker now receives the first worker’s changes. Leave the box clear for independent work. Kaos rejects circular dependencies.

![The imported Application state step depends on Survey design](../website/assets/factory/workflow-compose.webp)

You can change the role, assignment, expected result, review criteria and dependencies. Importing a step copies its wording. It leaves the original dependency numbers, project settings and execution privileges behind. If an older specialist pattern specifies exact file outputs, **Use flexible assignments** removes those bindings before adding other steps. Review any filenames still written in the assignment itself.

A build supports one to four assignments. For a larger project, split the work into builds with a verifiable result for each.

## Decide when to reuse it

Choose **Save pattern**. Review the steps and their order.

- **Use pattern** opens editable assignments for the current build. Choose models, tests and a budget before approval.
- **Pin to this project** gives this exact pattern priority in the selected folder. Editing the saved pattern creates a new identity. Review and pin the updated version. Until then Simple uses General in that folder.
- **Remove project pin** restores automatic suggestions. **Use General for this build** skips the pattern and automatic file specialists once, leaving the pin in place.

![Simple shows the project pin, stage order and checks for an offline survey](../website/assets/factory/workflow-adapted.webp)

## Check the result

In Simple, Kaos adapts the suggestion to the request and current files. The planner can omit irrelevant steps, combine work or change file ownership. When each assignment identifies a distinct supported source file and the project has separate verification and acceptance commands, Kaos can use file specialists. Other plans use regular workers.

**What to verify** describes expected behavior. To test it automatically, supply a real project test under **Final acceptance test** in Advanced. For the survey, disable connectivity, save an observation, restart, and verify that the same record appears exactly once. Then add a different observation and check that both survive. Run this on a supported simulator or the project's own device setup. Record anything you could not test. A file hash only identifies the content Kaos received.

## Choose another starting point

| Pattern | What to adapt |
| --- | --- |
| SaaS | Account boundaries, operations, recovery and the customer journey |
| Mobile | Screen states, persistence and the target device |
| Game development | Controls, simulation, world interactions and playtesting in the chosen engine |
| AI research | Sources, baseline, experiments, ablations and reproducibility |
| Data Science | Data availability, training, held-out evaluation and delivery |

If several built-ins match, use Advanced to combine the relevant steps. If nothing fits, use General or create a local pattern. A pattern does not install dependencies or choose a programming language. Check **Run plan** to see which preview Kaos supports on your computer.

## Inspect from a terminal or MCP client

```sh
kaos factory modules --cwd .
kaos factory modules mobile --cwd .
kaos factory templates --use mobile
```

Review the returned ID and digest. To change a folder preference, substitute the actual values for the variables below.

```sh
kaos factory modules "$ID" --cwd . --pin "$DIGEST" --approve
kaos factory modules --cwd . --unpin --approve
```

Use `kaos factory simple "Update the survey form" --general --approve` in a trusted project to run a build without matching patterns. This spends model calls and allows changes in temporary copies. Review the result before applying it.

For a read-only preview call `harness_factory_workflow` with `{"goal":"Inspect","module":"mobile"}`. To list suggestions use `{"goal":"Build a field survey app","patterns":true,"cwd":"/path/to/project"}`. Local summaries omit assignment text, criteria and expected results. MCP cannot approve a pin or start a build through this tool.

[Save a generated plan](factory-patterns.md) · [Check preview requirements](factory-results.md) · [Evaluate specialist contributions](factory-specialists.md)
