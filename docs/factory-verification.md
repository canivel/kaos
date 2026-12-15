# Change the Factory verification plan in chat

**Development preview.** [Watch the example](../media/verification.mp4) · [Captions](../media/verification.vtt) · [Cart project](../examples/cart-checks)

A customer adds a green shirt to a guest cart. After sign-in, the saved blue shirt returns and the green one disappears. The existing unit test passes because it covers an empty guest cart. The integration test catches the lost item.

Run `PYTHONPATH=. python scripts/forecast_preview.py --checks` from this checkout with the desktop dependencies installed. It opens a copy of the example under `~/.kaos-checks-preview/Cart`.

1. Choose **Software Factory → New build**. You can also use **+ → Factory checks** or type `/factory checks` in the main chat.
2. Describe the fix. For example, “Keep saved cart items and append guest items in order when I sign in. Preserve the original lists.”
3. Inspect **Verification plan**. Kaos recognizes the project’s test scripts and proposes `npm test` on the combined change followed by `npm run test:integration`. Active browser scenarios run after acceptance. A linked issue also requires reproducing the failure before work starts.
4. Ask for one change at a time in the plan chat. From the main chat use `/factory checks run in 30 minutes`. This opens the current draft for that folder. Recheck the summary. The delay starts when you approve.
5. Review the assignments, budget, project scripts and permissions before selecting **Start build** or **Schedule build**. Changes clear approval. Scheduled runs require Desk to stay open. Repeats require a per-build budget. All patches still require review.

![Automatically proposed test and integration commands](../website/assets/factory/suggested.webp)

| Request | Draft change |
| --- | --- |
| Run now | One build after approval |
| Every 2 hours for 3 runs | First run two hours after approval, two more at two-hour intervals |
| Use integration as final | Use a detected integration target after the main suite |
| Show browser checks | Open the saved scenarios for review |
| On index.html click #save then expect #status to say "Saved" | Draft a browser check for a trusted static site |
| Reset | Restore the detected commands and default timing |

These are local, bounded chat edits. Unsupported requests leave the draft unchanged. Only recognized test targets are selectable in chat. **Advanced** contains the underlying commands, browser scenario and timing settings. If Kaos finds no suitable suite, it asks for one. Existing project verification rules still apply. Test scripts can run code from the checkout, so review untrusted projects before approval.

## Inspect a draft from the terminal

```sh
kaos factory checks --cwd examples/cart-checks --change "run in 30 minutes"
```

The CLI prints a draft. For MCP, use `harness_factory_workflow` with the project folder, a goal and an optional `change`. The MCP suggestion uses project files only. The Desktop and CLI also check saved commands. Neither preview schedules work.

## Reproduce the checks

The cart trial uses two scripted edits and the real project commands inside Factory. Both edits pass the unit test. The separate sign-in test rejects the edit that loses guest items and accepts the edit that appends them. Run `python -m pytest tests/test_verification_plan.py` with Node, npm and the offline sandbox available.

Run `PYTHONPATH=. python benchmarks/factory/check_drafts.py` to check 16 project fixtures, including malformed metadata and repositories without a test target. The timing covers local target discovery and one relative schedule edit, excluding the UI, project setup and test execution.

For the browser trial, install Chrome and put the directory containing `playwright-core` on `NODE_PATH`. Run `PYTHONPATH=. python scripts/factory_preview_smoke.py`. It opens a disposable project, revises the draft, verifies that approval cleared, then tests both forecast outcomes.
