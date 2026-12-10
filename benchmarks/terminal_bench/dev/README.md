# Development runs for the benchmark agent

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
   is not edited afterwards, results go in a file beside it.

| File | What it is |
| --- | --- |
| `split.json` | evolve and held-out tasks, tasks already seen, tasks this machine cannot pass |
| `improvement_record.json` | problems and attempts, with predictions and outcomes |
| `run_arms.sh` | runs the arms of a registered comparison, interleaved, cleaning up only what it created |
| `tally.py` | re-derives a comparison's table from the trial folders |

One trial is a direction, not an effect: every table says how many samples
it rests on, and a registered decision rule says in advance what size of
difference changes a default.
