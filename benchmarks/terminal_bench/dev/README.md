# Development runs for the benchmark agent

[Sonnet speed and local Qwen experiments](speed-2026-12-12.md) · [Verified trial data](speed-2026-12-12.results.json) · [Scoring script](score_profiles.py)

[Loop detection and learned checks](loops-2026-12-12.md) · [Plan](loops-2026-12-12.json) · [Results](loops-2026-12-12.results.json)

[Desktop 3.3.0 smoke test](desktop-3.3.0-mini.md) · [Plan](desktop-3.3.0-mini.json) · [Results](desktop-3.3.0-mini.results.json)

Nothing here is a benchmark claim. These are the runs used to find faults in
`kaos/harness/harbor_agent.py` and to decide what stays in it, on the
development set (Terminal-Bench 2) only.

Three habits, taken from the papers the second pass read on 2026-12-10
(Self-Improvement Memory, arXiv 2611.18856; MemRSI, arXiv 2611.36706):

1. **Evolve and held-out tasks are kept apart** ([`split.json`](split.json)).
   Trajectories of evolve tasks may be read to diagnose. Held-out tasks give a
   score and nothing else, so a change chosen on evolve tasks can be checked
   on tasks nobody tuned for.
2. **Every change is recorded with what it was meant to fix**
   ([`improvement_record.json`](improvement_record.json)): the problem, the
   change, the prediction written before the run, what it fixed and missed,
   the model and tasks. Failed and replaced attempts stay.
3. **A comparison is registered before it runs.** Its file (for example
   `ablation-2026-12-10.json`) holds the arms, the tasks and how they were
   chosen, what is measured, the decision rule and the predictions, and is
   committed before the first trial. The commit is the registration; the file
   is not edited afterwards, results go in a file beside it. It names both
   switches for every arm (the defaults have changed once already) and says
   what a trial counts as when the model provider fails part-way through.

| File | What it is |
| --- | --- |
| `split.json` | evolve and held-out tasks, tasks already seen, tasks this machine cannot pass |
| `improvement_record.json` | problems and attempts, with predictions and outcomes |
| `run_arms.sh` | runs the arms of a registered comparison, interleaved, cleaning up only what it created |
| `tally.py` | re-derives a comparison's table from the trial folders |
| `ablation-2026-12-10.json` | the registered comparison of the completion check and the reviewer (four arms, 96 trials) |
| `ablation-2026-12-10.results.json` | its results: neither changed how many trials passed, both cost more, both are off by default |
| `profiles-2026-12-10.json` | the registered comparison of the agent as it was against `profile=free` (a description for a prompt, the shell only, the model's own timeouts), with Sonnet and Opus |
| `profiles-2026-12-10.addendum.json` | written during that run, before any result was read: passes are read first, then tokens per solved task; it can only make a change of default harder |
| `profiles-2026-12-10.results.json` | its results: cheaper on Sonnet by the rule with no sign of harm; on Opus a much lower total that missed the rule by one pair; no difference in passes the run can show; the default did not change |
| `harnesses-2026-12-11.json` | the registered comparison of KAOS's agent (both profiles) against Claude Code, same tasks, Opus 5.5 |
| `harnesses-2026-12-11.results.json` | its results: no difference in passes the run can show (KAOS 2 and 1 trials more, 4 needed); KAOS used a quarter to a third of the tokens per solved task and cost more at list price, because almost none of its input was read from cache |

One trial is a direction, not an effect: every table says how many samples
it rests on, and a registered decision rule says in advance what size of
difference changes a default.
