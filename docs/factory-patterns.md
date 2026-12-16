# Reuse a Software Factory plan

[Watch the 63-second walkthrough](https://youtu.be/sJ1xIsUcIjI) · [Captions](../media/patterns.vtt)

After planning, [follow the live assignments and try the result](factory-results.md).

A payment provider may send the same event twice. Your customer should receive one credit. Another project has the same problem with subscription renewals. Both need a way to record event IDs before the handler decides whether to apply the change.

## Turn the first plan into a pattern

1. Open **Software Factory → New build → Advanced**. Choose the payments project. **Auto-detect** starts with General when nothing matches.
2. Enter “Handle duplicate payment webhooks. First add an event store in events.py. Then use it in webhook.py to credit each payment once.” Choose **Suggest plan**. This step calls your configured planning model. In the video we used local Qwen.
3. Choose **Save plan as pattern**. Review the proposed text and dependency order. You can also write assignments yourself and choose **Save as pattern**, or start from **Patterns → Create pattern**.
4. Name it **Idempotent webhooks**. Add the match phrases `webhooks, webhook retries`. Leave this field empty for manual selection.
5. For step one enter “Store event IDs with a unique constraint in events.py. Handle concurrent inserts.” For step two enter “Update webhook.py for {{goal}}. Apply the change and record the event in one transaction.” Check **After 1** on step two and choose **Save pattern**.

![Two assignments with the handler waiting for the event store](../website/assets/factory/patterns.webp)

## Try a second project

Open a new build in Advanced in your membership service. Enter “Process subscription renewal webhooks without extending a membership twice.” Choose **Review suggestion → Use pattern**. Check that step two contains the new request and still waits for step one. If you change the goal later, reapply the pattern or edit the assignments.

Review filenames, models and verification. Add a test that delivers the same renewal twice and checks the expiry date. Include concurrent deliveries and retry after a failed transaction. Approve this build separately. The walkthrough ends before execution.

## Run from one prompt

[Check a long project request before starting a build](tutorials/requests.md) · [Watch the walkthrough](https://youtu.be/ZOBpQMfUqx8)

In **Simple**, enter a request and choose **Plan and build**. Kaos gives the configured planner the matching pattern instructions to adapt to the current project. This means adding phrases allows Simple to send saved step text to your configured model. Use no phrases for a manual-only pattern. The planner can change files and dependencies. Choose **Advanced** to reuse the exact saved structure.

You can use all 4,000 characters for the request. Paste a longer brief and the editor keeps the full text while you shorten it. Kaos adds workflow and preview instructions separately. Each worker sees the full request alongside its assignment. In Advanced, if replacing `{{goal}}` would take an assignment over 3,000 characters, the editable step says “the goal” and the full text stays in the goal field.

When the project has no detected test, Kaos asks a worker to add a smoke test and runs it with Python or Node. This check comes from the same build. For independent evidence, provide an existing acceptance test. If checks are disabled or the test runner is missing, Kaos stops and explains what to change. [Watch Simple mode](https://youtu.be/X90bRnZjMTo).

### A case both builds missed

We tried the same tip calculator request in a folder with tests and in an empty folder. Both versions passed 1,000 additional cases where the tip was a whole number of cents. Both rejected zero diners. Then we tried a bill of 105 cents, a 15% tip and two diners. One version returned `[60, 60]`. The other returned `[61, 60]`. The request did not specify how to round a 15.75 cent tip.

If you want to round the tip to the nearest cent before splitting, add that requirement to your request and put this check in `acceptance.py` alongside `smoke.py` before you build.

```python
from tips import split

assert split(105, 15, 2) == [61, 60]
```

[Combine steps, pin a local version or bypass the suggestion for one build](factory-modules.md)

## What Kaos saves

A pattern lives in your local Kaos database. It holds a name, optional phrases, one to four assignment texts, role labels, expected results, review criteria, prerequisites and any supported specialist roles and outputs. Remove secrets, project-specific paths and instructions from the text before saving. Kaos substitutes the exact goal with `{{goal}}` when capturing a plan in the app. Paraphrases and filenames remain literal.

Kaos leaves out the project folder, issue link, model choices, commands configured as tests, retry settings, schedules, evolution preferences and approvals. Specialist patterns use standard verified drafts. Enable evolution separately for the new project. Use the [local agent pool](factory-specialists.md#reuse-the-agents-on-another-project) to share a verified team structure without its assignment text.

Kaos looks for complete phrases in the goal first, then the assignment text. It compares the number of matched phrases and then the longest match. A tie leaves the choice to you. A qualifying electricity forecast can also match from the project folder. Local matching costs no model calls. Choose **Patterns** to override a suggestion, edit a saved pattern or delete it. Built-in patterns can be copied.

Choose **Data Science** for a model project. **Use pattern** prepares data, model, evaluation and serving assignments for your own goal. **Forecast assignments** opens the [electricity service example](factory-specialists.md). **Try UCI example** opens the [offline forecast](factory-demand.md). The earlier 3.12 videos show the original shortcuts.

## CLI and MCP

Preview exactly which portable fields a plan contains, then save after review. Use the ID returned by the save command in place of PATTERN_ID.

```sh
kaos factory templates --plan plan.json
kaos factory templates --plan plan.json --save "Idempotent webhooks" --match webhooks --approve
kaos factory templates --goal "Process renewal webhooks"
kaos factory templates --use PATTERN_ID --goal "Process renewal webhooks"
kaos factory templates --delete PATTERN_ID --approve
```

The CLI keeps assignment text as supplied. Write `{{goal}}` in the JSON when you want substitution. The preview is a draft. Supply project checks and models before executing. MCP clients can request a read-only suggestion with `harness_factory_workflow` and `{"patterns":true,"goal":"Process renewal webhooks"}`.
