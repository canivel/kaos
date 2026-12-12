# Development comparison, 12 December 2026

Can a correction made in one Python file prevent a mistake in another file?
This is a small transfer test on constructed projects. The earlier Terminal-Bench
comparison used a different agent, with memory off and no preceding correction.
Its results cannot answer this question.

Before the first trial we freeze the four fixtures, prompts, checks and order
in run.py. Each trial starts in a new folder. We replay the same corrected
example in every arm. The evaluation asks the model to port a legacy helper.
The grader runs afterwards, outside the agent's conversation. It checks actual
return values and effects with new inputs and checks the old file for changes.

* KAOS checks learns from the paired example using the production compiler.
* KAOS text gets the correction as an accepted written lesson.
* KAOS plain has no memory of the correction beyond the example file.
* Codex uses the same rule in AGENTS.md. Both harnesses use GPT-6.1 Terra
  through Codex CLI. KAOS runs its native tools and can send a failed check
  back once. Codex has its own tools and loop. Harness defaults, instructions
  and token overhead differ. No Claude trial because the prior login expired.

One round, four tasks, rotating arm order. Two trials may run concurrently.
Primary outcome is independent test passes. Secondary outcome is total
reported input plus output tokens including failures per pass. We record
whether a repair was triggered and whether the first edit would pass.
Infrastructure errors are reported separately, never counted as passes.
Prediction: checks prevent more regressions than plain KAOS and may cost
more than reminders. Four examples cannot establish superiority. A failed
mandatory check after repair must never be reported as successful. The
clean control should not trigger a repair. Do not tune on these outcomes.
