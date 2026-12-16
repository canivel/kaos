# Build a demand forecasting service with four agents

> **Archived through 3.14.5.** These controls have been retired. For current builds, [let your model plan the workers](factory-planning.md).

**Kaos 3.12.** Use this guide when you want Factory to write Python code. If you want to evaluate a model on real electricity readings without using a coding agent, [run the local forecast](factory-demand.md).

[Watch the 68-second run](https://youtu.be/hEJc-gmUbQI) · [Captions](../media/specialists.vtt)

## Define the delivery rule

At midnight we predict the next 24 hours of electricity demand. The current service repeats last week’s reading for each hour. We want to replace it with the median of the past seven readings for that hour. Two conditions have to hold. The average absolute error must fall and the evening error must stay the same or fall. A reading delivered after the forecast deadline must never affect a prediction.

Copy [the starter](../examples/demand-team) to an empty project folder. It contains an interface description, a component test and a separate acceptance test. Run the acceptance test before you start. It fails because the four Python modules are missing.

## Review the assignments

For the example in the video, open **Patterns → Data Science → Forecast assignments**. Choose **Use pattern** for a general data science project or **Make a copy** to [customize the steps](factory-patterns.md).

In a source checkout with the desktop dependencies installed, run `PYTHONPATH=. python scripts/forecast_preview.py --team`. This creates a local starter in `~/.kaos-checks-preview/DemandTeam`. You can also choose **Software Factory → New build → Advanced → Patterns → Data Science → Forecast assignments** with your own folder. The draft uses the example interfaces. Adjust the tasks, filenames, dependencies and tests to fit your project.

![Four roles and the order in which they start](../website/assets/factory/team-plan.webp)

| Worker | Required output | What happens |
| --- | --- | --- |
| 1. Data engineer | `features.py` | Reject future and late readings. Keep legitimate zeros. |
| 2. Model developer | `model.py` | Use the approved rows to compute last week’s estimate and the seven-day median. |
| 3. Evaluation engineer | `evaluate.py` | Compare both methods on complete pairs. Require evidence for the evening hours. |
| 4. Serving engineer | `serve.py` | Use the decision and predictions to return the selected values in request order. |

The model and evaluation workers can start together after the data worker finishes. The serving worker receives all three patches. Click a role to edit the task. If you change a required output, update the file named in the task too. **Use General** keeps the assignments and removes specialist procedures and output contracts.

![Qwen running the model and evaluation assignments in separate worker copies](../website/assets/factory/team-parallel.webp)

## Run and verify the change

1. Choose a configured model for each assignment. Each worker has up to 30 steps. Check the shared budget before approving. Hosted providers can receive project context and charge for calls. The draft makes no model calls.
2. Review **Verification plan**. For the starter, check that the two commands run the correct Python environment. The first checks every available component. The starter includes tests for delayed readings, missing values, evening error and rollback. The final test checks the four modules together. The acceptance script is visible in this teaching project.
3. Choose **Check assignments**. After reviewing the commands and project, approve work in temporary copies and start. Watch the worker states. A missing file or an extra edited file fails that assignment. Downstream workers need all their inputs.
4. Open the final acceptance output. A test reading of 400 kW arrives one hour late. It must be excluded. The baseline is 9 kW and the median is 5 kW. When the candidate improves the overall score but increases evening error, the service must return 9 kW.
5. Review the diff and the output digests. Kaos checks each worker’s file contents on the combined patch. Recheck if unrelated project files changed. Applying writes the reviewed changes to the local folder. It never deploys the service.

Factory applies your existing learning policy. Agent evolution starts off. Turn it on for an unlinked project to evaluate contributions and reuse the results.

## Let Kaos gather files and run the check

[Watch the one-minute tutorial on verified drafts and the agent pool](https://youtu.be/7aPtQOR03rQ) · [Captions](../media/project-agents.vtt)

Choose **Try verified drafts** before approving the team. This selects the experimental `science/2` procedure. General and earlier saved plans keep their current behavior.

For one small source file, Kaos collects its current contents and the outputs of the workers it depends on. If the assignment says “Read README.md”, Kaos includes that file too. The model gets the goal, assignment, applicable project instructions and those inputs. Kaos asks for one complete file. The model can defer to tools if it needs more context.

Kaos checks the proposed file in a disposable copy with your verification command. After a failure, the model gets one chance to repair it there. If the proposal is incomplete or still fails, the regular tools can use the remaining budget. A permission denial stops the attempt. The final acceptance test still runs on the combined code. Choose a verification command that works while later files are missing. Reserve tests that require the whole service for final acceptance.

This path supports Python, JavaScript, TypeScript, Rust, Go, Java, Kotlin, Swift and Ruby source files. Each input must fit in 6,000 bytes and the combined input in 10,000 characters. Multi-file assignments, configured tool hooks and larger inputs use the usual tool loop. The [measured tasks](../benchmarks/factory/science/README.md) cover Python.

## Reuse the agents on another project

1. Choose **Suggest plan**. When each assignment names one supported file, choose **Create file agents**. For a manual plan, open **Project agents and local pool**. For custom roles, begin each assignment with an explicit target such as `Edit only src/clean.ts. Drop duplicates by event ID.` Select prerequisites and choose **Create agents from assignments**. Kaos derives one agent per file locally, without a planning call.
2. After all gates pass, the team appears in that folder’s history. **Load assignments** restores the file names, tasks and dependencies. Review the current models and test commands before you start.
3. Select **Add to pool** to share the team on this device. Other projects see only roles, file types, procedure versions and dependencies. The pool excludes source code, prompts, paths, models, commands, learned checks and approvals.
4. In another project, write new assignments with matching file types in the same order. Select **Use team**. Check the dependency order, choose the models and review the destination’s tests. Starting the build requires fresh approval.
5. **Withdraw** removes that build’s contribution to the pool. Another shared build with an identical structure can still supply the template. Existing drafts and builds keep their assignments.

## Evaluate each change

[Watch the narrated tutorial](https://youtu.be/Xa7I051KWPo) · [Captions](../media/evolution.vtt)

An electricity meter reports its 9 a.m. reading at noon. You want the forecast made at 10 a.m. to ignore it. Put that requirement in the owner acceptance test. A syntax check alone cannot detect the mistake.

1. Open a trusted copy of [demand-team](../examples/demand-team) and choose **New build → Advanced → Patterns → Data Science → Forecast assignments**. Use a model you configured. Confirm the project test and final acceptance test are distinct. Use trusted, repeatable commands. Kaos runs the final test multiple times in temporary copies.
2. Set **Agent evolution** to **Evaluate contributions**, **Review learned checks** or **Automatic checks**. You can choose a mode before **Suggest plan**. For a manual assignment start with `Edit only features.py.` and describe the task. Choose **Select specialists** after changing files, dependencies, tests or models.
3. Inspect each selection. Kaos uses a matching project result first, then a compatible team structure you shared on this device. Otherwise it derives a role from the filename and task. Ambiguous inputs use a file-specific developer. Each specialist owns one source file. These are versioned procedures using your configured models. Selection costs no model calls.
4. Approve the plan. Factory checks the assembled result twice and repeats the owner test twice with one change removed at a time. Each verified file must turn both passes into failures with exit code 1. A missing module can cause that failure, so review the diff and test the behavior separately. A test that still passes gives no credit. Retries and model substitutions get no individual credit.
5. Inspect **Independent evaluation** and apply only the change you want. Select **Edit and rerun → Select specialists** to see which roles return. **View results** lets you freeze or restore a specialist. Frozen specialists and those with a recent attributed failure use the standard verified draft. A failed team test alone cannot identify one worker.

![Kaos evaluates each file independently](../website/assets/factory/evaluation.webp)

[Manage project controls and specialist revisions](factory-levels.md). The project setting limits each build. In Simple, an eligible file plan with independent verification can use a saved mode. Choose General to skip specialist selection.

### From two corrections to a check

Suppose two importers call `photos.insert(upload)` and save duplicates. Your fix replaces that call with `photos.upsert(upload)`. Both files must pass independent tests and appear in separate applied builds in the same folder and project, under the same verification command. The change must be an eligible single-line call substitution. With **Automatic checks** and **Automatic** project learning enabled on both builds, Kaos can activate the check. The next eligible draft using the old call gets a repair request before verification. The original owner command stays out of the prompt.

**Review learned checks** keeps the repeated substitution pending. **Evaluate contributions** skips learning that substitution. Existing project checks still apply. **Off** uses normal Factory behavior. [Inspect or retire a rule](learning-310.md). Freezing a specialist affects new selections separately from saved project checks.

Kaos reads up to 200 recent qualifying build records in the same project folder. The same input file and evaluator count once. Rechecks do not earn credit. A changed model configuration or acceptance command requires new evidence. Project history stays local. Sharing a team transfers only its structure.

[Compare General, fixed specialists and automatic selection](../benchmarks/factory/science/pipelines.md)

## Use the CLI or MCP

Run these commands from the source checkout with Kaos 3.12 installed. Replace `MODEL` with a configured name from `kaos models ls`. Keep the plan outside the project. Inspect it before using the approval flag.

```sh
cp -R examples/demand-team /tmp/my-demand-project
kaos factory specialists "Forecast hourly demand with an evening error limit" \
  --cwd /tmp/my-demand-project --model MODEL \
  --verify "python3 -B smoke.py" --acceptance "python3 -B acceptance.py" > team-plan.json
kaos factory preflight team-plan.json
kaos factory run team-plan.json --approve
```

For an MCP preview, call `harness_factory_workflow` with `{"goal":"Forecast hourly electricity demand","specialists":true}`. The response contains a draft with placeholder model names. For a completed build, use `harness_factory_show` with the project’s `cwd` and `run_id` to see the roles, procedure versions, output counts and digests. These tools cannot approve work.

Add `--direct` to `kaos factory specialists` or set `"direct":true` alongside `"specialists":true` for verified drafts. For a read-only list of portable teams, pass `{"goal":"Inspect teams","agent_pool":true}` to `harness_factory_workflow`.

```sh
kaos factory agents --cwd /tmp/my-demand-project
kaos factory agents --cwd /tmp/my-demand-project --share BUILD_ID
kaos factory agents --cwd ./another-project --draft next.json --team TEAM_ID > bound.json
kaos factory agents --cwd /tmp/my-demand-project --withdraw BUILD_ID
```

Use the destination project’s own plan for `next.json`. Omit `--team` to generate file agents directly from its assignments. Review `bound.json` before starting any work.

## What changed in testing

On 12 new Python tasks with the same local Qwen3.8 27B model, verified drafts passed all 12 using 31 calls. General passed 11 using 85 calls. The four-agent forecast example took one model call per file and passed 1,000 additional synthetic cases. These are small tasks on one model. [Read the results and limitations](../benchmarks/factory/science/README.md).

In [108 matched builds](../benchmarks/factory/science/README.md), General and role-only workers each completed 88.9% of tasks. Workers with full procedures completed 75.0%. General remains the default. The team draft uses the role and file contract (`science/0`). To try the longer procedure in a separate experiment, change the `procedure` values in the draft JSON to `science/1` and review the plan again.

## Evaluate project specialists

Use an unlinked plan with a distinct acceptance command and one output per assignment. The first command creates a draft for inspection. The second shows local evidence. Use `--mode review` or `--mode auto` to opt into repeated check suggestions or eligible activation. The default mode is `evaluate`.

```sh
kaos factory evolve --draft ../team.json > ../selected.json
kaos factory evolve --cwd .
kaos factory evolve --cwd . --freeze ID
kaos factory evolve --cwd . --restore ID
```

Review the selection, commands, folder and cost limit before using `kaos factory run ../selected.json --approve`. See the [forecast walkthrough](factory-specialists.md#evaluate-each-change).
