# How Kaos should decide what to keep

Research review, November 16 through December 16, 2026. The proposals below are release criteria for upcoming experiments. [Project checks](../project-checks.md) describes the current product.

Suppose an engineer fixes duplicate offline submissions. A replayed submission must create exactly one record. A second, genuinely different submission must still work. The database library, HTTP route and model may all change. Those two outcomes are worth checking after the change. A permanent instruction to use yesterday’s database API would make the migration harder.

## What the research changes

| Source | Evidence | Decision for Kaos |
| --- | --- | --- |
| [Anthropic, December 7](https://platform.claude.com/cookbook/managed-agents-cma-review-pull-requests) | Its review example separates proposing a defect, proving it with a test and repairing it. Code outside the author’s control judges the proof. | Keep the evaluator independent. Test the same behavior against the broken and repaired versions. |
| [Google, December 12](https://cloud.google.com/blog/topics/developers-practitioners/designing-better-loops-how-to-build-reliable-guardrails-for-multi-agent-coding) | In its scenarios, adding identical workers failed to find seeded faults. Isolated work and independent answer keys mattered. | Let the model choose when to delegate. Charge planning to the same budget and measure whether splitting actually helps. |
| [Google, December 14](https://developers.googleblog.com/tuning-evaluation-metrics-to-your-agents-domain/) | Google recommends executable graders for observable behavior, calibrated judgment where needed and separate counts for false alarms and missed failures. | Keep acceptance criteria fixed during each comparison. Reserve fresh cases before tuning. |
| [MemRSI, revised December 7](https://arxiv.org/abs/2611.36706) | This study evaluates a trained memory manager on conversational tasks. It tracks evidence and changes its harness as failure modes change. | Test a proposed memory change on later tasks. Conversational benchmark gains do not predict coding performance. |
| [Self-Improvement Memory, revised November 29](https://arxiv.org/abs/2611.18856) | Preserving the reasons for past changes and their measured results helped the optimizer continue across models and datasets. | Store rationale and negative results with the experiment. Keep this record outside the coding model’s prompt. |
| [Freehand, December](https://arxiv.org/abs/2612.02442) | A minimal harness performed well with the tested frontier models. Lower-tier models benefited from more structure. | Compare each model separately. Retain the controls people need to change the plan. |
| [Verified Experience, December 4](https://arxiv.org/abs/2612.07455) | Verified experience helped most when later tasks reused the same procedure. Gains were smaller on adapted benchmarks. | Score exact recurrence, changed implementation and transfer to another project separately. |
| [Do AI-Generated Tests Verify Anything?, December 14](https://arxiv.org/abs/2612.22284) | Some tests with high coverage failed to detect deliberate changes in behavior. | Require a known failing example and a valid alternative. A passing suite alone cannot establish that a check is useful. |

These are vendor experiments and preprints. None evaluates this Kaos build. Anthropic’s [agent memory article](https://www.anthropic.com/research/components-of-agent-memory), published November 6, is additional background outside the review window.

The [prioritized experiments](harness-factory-priorities.md) apply these findings to chat and Software Factory.

## Proposed evaluation loop

1. **Capture the decision.** Record the project scope, correction, test identity, affected files and version. Keep prose in the audit record. Exclude secrets and raw transcripts.
2. **Prove the check.** Replay a known failure, the repair, a different valid implementation and a related change outside the rule’s scope. Reject a candidate that can pass everything or reject everything. Keep flaky, skipped, unavailable and inconclusive outcomes separate.
3. **Select on evidence.** Run relevant checks locally against the actual change. A passing check adds no instructions to the model. A failure should report the smallest useful difference between observed and expected behavior. Preserve user decisions about review and automatic learning.
4. **Measure the repair.** Repeat the before and after snapshots under the same independent verifier. Record the model, elapsed time, token counts, number of calls and outcome. A worker cannot change its own acceptance criteria.
5. **Revalidate over time.** Distinguish a changed requirement from a broken implementation. Recheck stale assumptions when their dependencies change. Suspend contradictory rules for review, keep a reversible history and never retire a rare check solely for lack of recent hits.
6. **Test the harness change.** Freeze the candidate and test it on fresh projects, different models and delayed recurrences. Keep a change only if the improvement persists and the false alarm rate, cost and latency remain acceptable.

## How to compare harnesses

Run Kaos with learning off, checks only, written memory only and both. Compare with OpenCode and the OpenHands SDK using the same model, tasks, time and call budgets. Use a clean project and history for each independent trial. In a separate retention test, preserve only the memory explicitly carried between sessions. Include failed attempts in cost per successful task.

Report first-attempt success, recurrence prevented, correct edits blocked, regressions missed, time and total tokens per accepted result. Report paired wins and losses, the number of distinct projects and uncertainty. A result on a small local model cannot establish an advantage across model families. [The recall audit](../../benchmarks/recall/README.md) measures prompt selection only.
