# Review a specialist’s next change

> **Archived through 3.14.5.** These controls have been retired. For current builds, [let your model plan the workers](factory-planning.md).

A wildlife app records “ Barn Owl ” and “barn owl” as different species. Three parts of the app use a display name as a database key. The team wants a consistent key and wants to keep the original name on screen.

[![Kaos shows the proposed change from names.display to names.canonical](../website/assets/tutorials/levels.webp)](https://youtu.be/_Ss6cjJxmqs)

[Watch the one-minute example](https://youtu.be/_Ss6cjJxmqs) · [Read the captions](../media/levels.vtt) · [Set up the first assignment](factory-specialists.md#evaluate-each-change)

The video uses scripted workers and real local tests. You can name your own roles and choose your own tests. Kaos changes how it prepares future drafts in this project. Model weights, permissions and the files you already applied stay unchanged.

## 1. Decide how much Kaos can change

Open **Software Factory → Specialist evolution → Controls**. Check the folder. Choose a mode and save. The saved setting limits what a build may request. Choose a less permissive mode for any individual build.

| Mode | What happens |
| --- | --- |
| Off | Default. Use ordinary builds and verification. Explicitly saving Off also blocks new evolution requests for this project. |
| Evaluate | Repeat the owner test and record which change mattered. |
| Review | Inspect the proposed correction. Choose **Promote version** before this specialist can reuse it. |
| Automatic | Allow promotion after stricter checks. Automatic project learning and the corresponding build mode must also be enabled. |

The daily limit starts at eight worker evaluations. Set it from 1 to 100. Kaos reserves the whole group before it runs. The counter resets at midnight UTC. It counts evaluations, not model calls. Your build limits still apply. Changing settings invalidates existing evolution plans. Select specialists again. A newly selected standard draft can still run when you reach the limit.

## 2. Give the specialist an independent test

Use a trusted checkout. Factory repeats your commands in temporary copies, so keep them reproducible and avoid external side effects.

1. In **Advanced**, assign one file per worker. Specify the model, dependencies, task and your own success criteria. For the wildlife app, the species lookup worker owns `species.py`.
2. Give the project a quick check, such as `python3 -B smoke.py`, and a separate final acceptance command, such as `python3 -B acceptance.py`. Create those scripts before starting. For example, the owner test for this app could be

   ```python
   from species import lookup
   assert lookup("Barn Owl ") == "barn owl"
   ```

3. Choose **Agent evolution → Review learned checks** and **Select specialists**. Inspect the files and tests before running. Kaos tests the combined change twice. It also removes each worker’s contribution in turn and repeats the test. Two passes with the change and two failures with exit code 1 without it support attribution. Check the reason for failure. An import error can also exit with code 1.
4. Inspect the patch and apply only the work you want. A successful preview alone earns no credit. Duplicated inputs and rechecks cannot accumulate credit.

### When Kaos leaves a specialist unscored

[Why a passing build can leave a specialist unscored](tutorials/scoring.md) · [Watch the walkthrough](https://youtu.be/exuGPF8OeRM)

Imagine a deduplication fix. With the fix, the test passes twice. Without it, the first run fails on a duplicate sighting and the second cannot import a module. Both commands exited with code 1. Their failure categories differ, so the result is inconclusive. The patch can still pass review. This assignment cannot earn a level or supply automatic promotion evidence.

If the runner reports a recognizable resource error such as a full disk, check storage, memory and file limits. A failed acceptance check still blocks delivery. The runner failure alone cannot demote a specialist. Rerun after fixing the environment.

Open **Build details → Independent evaluation** or inspect `kaos factory show RUN_ID --summary`. In an MCP client, call `harness_factory_show` with the project folder and run ID. Kaos returns a short reason for these two cases. Classification uses the last 2,000 characters of diagnostics and can miss unfamiliar errors. Two failures in the same category do not establish that a test covers every requirement.

## 3. Inspect a proposed correction

In the example, photo import and field notes previously switched from `names.display(value)` to `names.canonical(value)` in different files and separate applied builds. A matching project check must already be active. Review any pending [project check](learning-310.md) separately.

Before editing species lookup, Kaos records a prediction for the new input. The later output must match exactly and pass the independent test. An eligible proposal appears under **Specialists → Species lookup**. Inspect the evidence, then choose **Promote version**. The next matching draft can correct a single unambiguous call. Normal edit approvals and verification still apply.

Automatic promotion needs at least two fresh confirmations for the specialist, level 1 or higher, and no failed or rejected results in its evidence. It also requires an applied build and a current check. A high score alone cannot promote a revision.

**Scope of this release.** You can run other tests and use other workflows. To confirm a repair, Kaos must identify a single project test script with one supported direct assertion and literal arguments. Dynamic inputs and ambiguous expressions do not qualify. The first repair type covers exact, single-site API substitutions in supported source files. Kaos does not generate arbitrary code or run a background model to earn levels.

## 4. Read levels and give feedback

Select **Observation history** in the example. Six distinct results support level 1. Expand **How Kaos evaluates this specialist**. The score combines completion (40%), repeatability (20%), evidence from removing the change (20%), efficiency (10%) and feedback (10%). An efficient delivery uses at most two measured calls and 60 seconds. Missing usage earns no efficiency credit.

Kaos considers up to 50 distinct recent results from the last 90 days, drawn from up to 200 local builds. It recomputes levels from the evidence. A level needs two consecutive qualifying windows. Two scores more than three points below the current threshold can reduce it. Old evidence expires. A small sample can still be misleading.

| Level | Verified deliveries required | Minimum score |
| --- | ---: | ---: |
| 1 | 5 | 65 |
| 2 | 12 | 75 |
| 3 | 25 | 85 |
| 4 | 40 | 92 |
| 5 | 50 | 96 |

Choose **Yes** or **No** on a verified delivery. You can replace or withdraw that vote. Feedback cannot turn a failed test into a pass. Select **Hide levels** to keep the evidence without the level display.

The recent window shows its own sample count and verification rate. For six deliveries, changing a single outcome moves that rate by 16.7 percentage points. This describes sensitivity to one observation. It cannot predict future performance. The desktop, CLI and MCP also report the next level’s requirements.

## 5. Stop or restore

- **Freeze** uses a standard draft for new selections. Unfreeze to reconsider the specialist.
- **Retire** removes the active revision from use. **Restore baseline** starts again with the original procedure. A new confirmation is required for another promotion.
- A failed evaluation or rejection of an active revision can roll it back. Inspect **Activity** and the individual result before restoring. Applied files stay in place. Use version control for code changes.
- Save **Off** to stop evolution. [Project checks](learning-310.md) have separate controls. A shared team pattern contains structure only. Your local specialist history and votes stay in this project.

[CLI](cli-reference.md) · [Read-only MCP report](mcp-integration.md) · [Reproduce the evaluation](../benchmarks/factory/evolution)
